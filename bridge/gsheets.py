"""Google Sheets as a data source ("treat the sheets like an API"), read-only.

The company's real, live data is in Google Sheets: the rekap "REKAP SIMULASI ALL RESTO" links (smart chips) to one
"PNL SIMULASI" file per resto, which restos fill in daily. The bridge signs in with the Bos's own Google account
(OAuth, scope spreadsheets.readonly — Google itself refuses any write) and pulls on a schedule:

  rekap     DATA RESTO / DATA RESTO NGEUMI / DATA RESTO DSRUPUT / DATABASE AREA COVER -> pnl_outlet, outlet_org
  per resto (chip in column A) -> gsresto.parse -> stock_snapshot, stock_move, item_variance, pnl_line, outlet_daily
            re-read only when its update dates in the rekap change (or once a day), to stay inside Google's quota

Secrets (client secret, refresh token) stay in the local SQLite settings; nothing of it is sent to the browser.
OAuth client: a "Desktop app" client of the Bos's Google Cloud project (loopback redirect, PKCE).
"""
from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import logging
import os
import re
import secrets
import time
from typing import Any, Awaitable, Callable
from urllib.parse import urlencode

import httpx

from . import gsdash, gsresto
from .db import Store

log = logging.getLogger("bridge.gsheets")
Emit = Callable[[dict[str, Any]], Awaitable[None]]

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
REVOKE_URL = "https://oauth2.googleapis.com/revoke"
API = "https://sheets.googleapis.com/v4/spreadsheets"
SCOPES = ["https://www.googleapis.com/auth/spreadsheets.readonly", "openid", "email"]
REKAP_SHEETS = ["DATA RESTO", "DATA RESTO NGEUMI", "DATA RESTO DSRUPUT", "DATABASE AREA COVER"]
SOURCE_ID = "GS-REKAP"
PREFIX = "GS-"


def _month_add(month: str, k: int) -> str:
    y, m = map(int, month.split("-"))
    m += k
    y, m = y + (m - 1) // 12, (m - 1) % 12 + 1
    return f"{y}-{m:02d}"


def file_id(url_or_id: str) -> str | None:
    s = (url_or_id or "").strip()
    m = re.search(r"/spreadsheets/d/([\w-]{20,})", s)
    if m:
        return m.group(1)
    return s if re.fullmatch(r"[\w-]{20,}", s) else None


class GoogleError(RuntimeError):
    pass


# ------------------------------------------------------------------------------------------ auth
class GoogleAuth:
    def __init__(self, store: Store, http: Any = None):
        self.store = store
        self.http = http                      # injectable (tests)
        self._pending: dict[str, dict[str, Any]] = {}
        self._access: tuple[str, float] | None = None
        self._lock = asyncio.Lock()

    def client(self) -> tuple[str, str] | None:
        cid, sec = os.environ.get("GOOGLE_CLIENT_ID", "").strip(), os.environ.get("GOOGLE_CLIENT_SECRET", "").strip()
        if cid and sec:
            return cid, sec
        c = self.store.get_setting("googleClient") or {}
        return (c["id"], c["secret"]) if c.get("id") and c.get("secret") else None

    def set_client(self, cid: str, secret: str) -> None:
        cid, secret = cid.strip(), secret.strip()
        if not cid.endswith(".apps.googleusercontent.com") or not secret:
            raise ValueError("Client ID harus berakhiran .apps.googleusercontent.com dan secret wajib diisi")
        self.store.set_setting("googleClient", {"id": cid, "secret": secret})

    def status(self) -> dict[str, Any]:
        a = self.store.get_setting("googleAuth") or {}
        c = self.client()
        return {"configured": bool(c), "clientFromEnv": bool(os.environ.get("GOOGLE_CLIENT_ID")),
                "clientIdHint": (c[0][:12] + "…") if c else None, "connected": bool(a.get("refresh")),
                "email": a.get("email"), "connectedAt": a.get("at"), "scopes": a.get("scopes")}

    def begin(self, redirect_uri: str, return_to: str) -> str:
        c = self.client()
        if not c:
            raise ValueError("OAuth client belum diisi")
        state, verifier = secrets.token_urlsafe(24), secrets.token_urlsafe(64)
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
        now = time.time()
        self._pending = {k: v for k, v in self._pending.items() if now - v["at"] < 900}
        self._pending[state] = {"verifier": verifier, "redirect": redirect_uri, "returnTo": return_to, "at": now}
        return AUTH_URL + "?" + urlencode({
            "client_id": c[0], "redirect_uri": redirect_uri, "response_type": "code", "scope": " ".join(SCOPES),
            "access_type": "offline", "prompt": "consent", "state": state, "code_challenge": challenge,
            "code_challenge_method": "S256", "include_granted_scopes": "false"})

    async def _post(self, url: str, data: dict[str, str]) -> dict[str, Any]:
        if self.http:
            return await self.http(url, data)
        async with httpx.AsyncClient(timeout=20) as c:
            r = await c.post(url, data=data)
        body = r.json() if r.content else {}
        if r.status_code >= 400:
            raise GoogleError(body.get("error_description") or body.get("error") or f"HTTP {r.status_code}")
        return body

    async def finish(self, code: str, state: str) -> str:
        p = self._pending.pop(state, None)
        if not p:
            raise ValueError("sesi login Google kedaluwarsa — ulangi Hubungkan Google")
        cid, sec = self.client() or ("", "")
        tok = await self._post(TOKEN_URL, {"code": code, "client_id": cid, "client_secret": sec,
                                           "redirect_uri": p["redirect"], "grant_type": "authorization_code",
                                           "code_verifier": p["verifier"]})
        granted = set((tok.get("scope") or "").split())
        if "https://www.googleapis.com/auth/spreadsheets.readonly" not in granted:
            raise ValueError("izin baca Google Sheets tidak diberikan")
        if any(s.endswith("/auth/spreadsheets") or "/auth/drive" in s for s in granted):
            raise ValueError("izin yang diberikan lebih dari baca — dibatalkan")       # read-only, by construction
        email = None
        if tok.get("id_token"):
            try:
                payload = tok["id_token"].split(".")[1]
                email = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4))).get("email")
            except (ValueError, IndexError):
                pass
        if not tok.get("refresh_token"):
            raise ValueError("Google tidak memberi refresh token — cabut akses aplikasi di akun Google lalu ulangi")
        self.store.set_setting("googleAuth", {"refresh": tok["refresh_token"], "email": email, "at": time.time(),
                                              "scopes": sorted(granted)})
        self._access = (tok.get("access_token"), time.time() + float(tok.get("expires_in", 3600)) - 120)
        return p["returnTo"]

    async def token(self) -> str:
        async with self._lock:
            if self._access and self._access[1] > time.time():
                return self._access[0]
            a, c = self.store.get_setting("googleAuth") or {}, self.client()
            if not a.get("refresh") or not c:
                raise GoogleError("Google belum terhubung")
            tok = await self._post(TOKEN_URL, {"refresh_token": a["refresh"], "client_id": c[0], "client_secret": c[1],
                                               "grant_type": "refresh_token"})
            self._access = (tok["access_token"], time.time() + float(tok.get("expires_in", 3600)) - 120)
            return self._access[0]

    async def disconnect(self) -> None:
        a = self.store.get_setting("googleAuth") or {}
        if a.get("refresh"):
            try:
                await self._post(REVOKE_URL, {"token": a["refresh"]})
            except (GoogleError, httpx.HTTPError):
                pass
        self.store.set_setting("googleAuth", None)
        self._access = None


# ---------------------------------------------------------------------------------------- reader
class SheetsReader:
    """Sheets API v4, read only. ≤ 50 requests a minute (Google allows 60 per user per minute)."""

    def __init__(self, auth: GoogleAuth, get: Any = None, per_minute: int = 50):
        self.auth = auth
        self._get = get                       # injectable: async (path, params) -> json
        self.gap = 60.0 / per_minute
        self._next = 0.0
        self._lock = asyncio.Lock()
        self.calls = 0

    async def _call(self, path: str, params: list[tuple[str, str]]) -> dict[str, Any]:
        self.calls += 1
        if self._get:
            return await self._get(path, params)
        for attempt in range(5):
            async with self._lock:
                wait = self._next - time.monotonic()
                if wait > 0:
                    await asyncio.sleep(wait)
                self._next = time.monotonic() + self.gap
            tok = await self.auth.token()
            async with httpx.AsyncClient(timeout=60) as c:
                r = await c.get(f"{API}/{path}", params=params, headers={"Authorization": f"Bearer {tok}"})
            if r.status_code == 429 or r.status_code >= 500:
                await asyncio.sleep(min(60, 5 * 2 ** attempt))
                continue
            if r.status_code >= 400:
                try:
                    msg = r.json().get("error", {}).get("message")
                except ValueError:
                    msg = None
                raise GoogleError(f"{msg or 'HTTP ' + str(r.status_code)}")
            return r.json()
        raise GoogleError("kuota Google penuh — dicoba lagi nanti")

    async def titles(self, fid: str) -> tuple[str, list[str]]:
        j = await self._call(fid, [("fields", "properties.title,sheets.properties.title")])
        return j["properties"]["title"], [s["properties"]["title"] for s in j.get("sheets", [])]

    async def values(self, fid: str, ranges: list[str]) -> list[list[list[Any]]]:
        params = [("ranges", r) for r in ranges] + [("valueRenderOption", "UNFORMATTED_VALUE"),
                                                    ("dateTimeRenderOption", "SERIAL_NUMBER")]
        j = await self._call(f"{fid}/values:batchGet", params)
        return [vr.get("values", []) for vr in j.get("valueRanges", [])]

    async def chips(self, fid: str, rng: str) -> list[tuple[str, str]]:
        """(cell text, linked spreadsheet id) for smart chips / hyperlinks in a column."""
        j = await self._call(fid, [("ranges", rng), ("includeGridData", "true"),
                                   ("fields", "sheets.data.rowData.values(formattedValue,hyperlink,"
                                              "chipRuns.chip.richLinkProperties.uri)")])
        out = []
        for sh in j.get("sheets", []):
            for d in sh.get("data", []):
                for row in d.get("rowData", []):
                    for v in row.get("values", []):
                        uri = v.get("hyperlink") or next(
                            (((c.get("chip") or {}).get("richLinkProperties") or {}).get("uri")
                             for c in v.get("chipRuns") or [] if c.get("chip")), None)
                        fid2 = file_id(uri or "")
                        if fid2:
                            out.append((v.get("formattedValue") or "", fid2))
        return out


# ------------------------------------------------------------------------------------------ sync
class GoogleSync:
    def __init__(self, store: Store, emit: Emit, shelver: Any, auth: GoogleAuth, reader: SheetsReader | None = None):
        self.store, self.emit, self.shelver, self.auth = store, emit, shelver, auth
        self.reader = reader or SheetsReader(auth)
        self.triggers: Any = None
        self.pipeline: Any = None
        self.running = False
        self.progress: dict[str, Any] | None = None   # live: phase, done/total, current item — shown in the panel
        self._task: asyncio.Task | None = None
        self._loop: asyncio.Task | None = None

    # -- config ------------------------------------------------------------------------------------
    def config(self) -> dict[str, Any]:
        return {"rekapId": None, "intervalMin": 60, "fullEveryHours": 24, "enabled": True,
                **(self.store.get_setting("googleSync") or {})}

    def set_config(self, patch: dict[str, Any]) -> dict[str, Any]:
        cfg = self.config()
        if "rekap" in patch:
            fid = file_id(patch["rekap"] or "")
            if patch["rekap"] and not fid:
                raise ValueError("link Google Sheets tidak dikenali")
            cfg["rekapId"] = fid
        if patch.get("intervalMin") is not None:
            cfg["intervalMin"] = max(15, min(1440, int(patch["intervalMin"])))
        if patch.get("enabled") is not None:
            cfg["enabled"] = bool(patch["enabled"])
        self.store.set_setting("googleSync", cfg)
        return cfg

    def state(self) -> dict[str, Any]:
        cfg = self.config()
        files = self.store.get_setting("googleFiles") or {}
        last = self.store.get_setting("googleSyncLast")
        return {"auth": self.auth.status(), "config": {k: cfg[k] for k in ("rekapId", "intervalMin", "enabled")},
                "running": self.running, "progress": self.progress if self.running else None, "last": last,
                "files": len(files),
                "filesFailed": [{"name": f["name"], "error": f["error"]} for f in files.values() if f.get("error")][:30],
                "readOnly": True}

    # -- loop --------------------------------------------------------------------------------------
    def start(self) -> None:
        async def loop() -> None:
            await asyncio.sleep(30)
            while True:
                cfg = self.config()
                if cfg["enabled"] and cfg["rekapId"] and self.auth.status()["connected"]:
                    try:
                        await self.run("terjadwal")
                    except Exception:  # noqa: BLE001 — the watch keeps running
                        log.exception("google sync failed")
                await asyncio.sleep(60 * cfg["intervalMin"])
        self._loop = asyncio.get_running_loop().create_task(loop())

    async def stop(self) -> None:
        for t in (self._loop, self._task):
            if t and not t.done():
                t.cancel()
                try:
                    await t
                except (asyncio.CancelledError, Exception):  # noqa: BLE001
                    pass

    def run_background(self, reason: str, full: bool = False) -> bool:
        if self.running:
            return False
        if not self.config()["rekapId"]:
            raise ValueError("link file rekap belum diisi")
        self._begin()                        # running before the reply, so the panel shows it at once
        self._task = asyncio.get_running_loop().create_task(self._run(reason, full))
        return True

    def _begin(self) -> None:
        self.running = True
        self.progress = {"phase": "rekap", "label": "Membaca file rekap", "done": 0, "total": 0, "item": None,
                         "startedAt": time.time(), "perMinute": round(60 / getattr(self.reader, "gap", 1.2))}

    async def _step(self, phase: str, label: str, done: int = 0, total: int = 0, item: str | None = None) -> None:
        self.progress = {**(self.progress or {}), "phase": phase, "label": label, "done": done, "total": total, "item": item}
        await self.emit({"type": "google.sync", "running": True, "progress": self.progress})

    # -- one pass ----------------------------------------------------------------------------------
    async def run(self, reason: str = "manual", full: bool = False) -> dict[str, Any]:
        if self.running:
            raise ValueError("sinkron Google sedang berjalan")
        if not self.config()["rekapId"]:
            raise ValueError("link file rekap belum diisi")
        self._begin()
        return await self._run(reason, full)

    async def _run(self, reason: str, full: bool) -> dict[str, Any]:
        cfg = self.config()
        t0, calls0 = time.time(), self.reader.calls
        res: dict[str, Any] = {"at": t0, "reason": reason, "rekap": {}, "read": 0, "skipped": 0, "failed": 0,
                               "rows": {}, "warnings": []}
        if self.pipeline:
            self.pipeline.hold("data", "gsheet_sync")      # Data stays at work for the whole pull
        await self._agent("working", "gsheet_sync")
        await self._step("rekap", "Membaca file rekap")
        try:
            title, tabs = await self.reader.titles(cfg["rekapId"])
            wanted = [t for t in REKAP_SHEETS if t in tabs]
            tables = await self.reader.values(cfg["rekapId"], [f"'{t}'!A1:Z400" for t in wanted])
            filed = await asyncio.to_thread(self._file_rekap, wanted, tables)
            res["rekap"] = {"title": title, "sheets": filed}
            stamps = await asyncio.to_thread(self._stamps)
            links: list[tuple[str, str, str]] = []
            for t in ("DATA RESTO", "DATA RESTO DSRUPUT", "DATA RESTO NGEUMI"):
                if t in tabs:
                    links += [(t, n, fid) for n, fid in await self.reader.chips(cfg["rekapId"], f"'{t}'!A1:A400")
                              if "PNL SIMULASI" in n.upper()]
            files = self.store.get_setting("googleFiles") or {}
            seen = set()
            todo = len({fid for _, _, fid in links})
            await self._step("files", "Memeriksa file resto", 0, todo)
            for sheet, name, fid in links:
                if fid in seen:
                    continue
                seen.add(fid)
                short = name.split("_")[0].strip().upper()
                f = files.get(fid, {"name": name})
                stamp = stamps.get(short)
                fresh = (not full and f.get("stamp") == stamp and stamp is not None and not f.get("error")
                         and time.time() - f.get("readAt", 0) < cfg["fullEveryHours"] * 3600)
                if fresh:
                    res["skipped"] += 1
                    continue
                await self._step("files", "Membaca file resto", len(seen) - 1, todo, name.split("_")[0].strip())
                try:
                    got = await self._read_resto(fid, name)
                    f.update(name=name, sheet=sheet, location=got["meta"].get("location"), stamp=stamp,
                             readAt=time.time(), error=None, counts=got["counts"])
                    for k, v in got["counts"].items():
                        res["rows"][k] = res["rows"].get(k, 0) + v
                    res["warnings"] += got["warnings"][:3]
                    res["read"] += 1
                except (GoogleError, httpx.HTTPError, KeyError, ValueError) as exc:
                    f.update(name=name, error=str(exc)[:200], readAt=time.time())
                    res["failed"] += 1
                files[fid] = f
                self.store.set_setting("googleFiles", files)
            if "LIVE COUNT" in tabs:
                await self._step("dash", "Membaca dashboard LIVE COUNT")
                res["dashboards"] = await self._read_dashboards(cfg["rekapId"], full)
            res.update(files=len(seen), apiCalls=self.reader.calls - calls0, seconds=round(time.time() - t0, 1))
            res["archive"] = {"files": len(files), "rows": await asyncio.to_thread(self._source_record, res, title)}
            await self.emit({"type": "log", "tone": "ok" if not res["failed"] else "warn",
                             "text": f"google_sheets  {title}: {res['read']} file resto dibaca, {res['skipped']} tidak berubah, "
                                     f"{res['failed']} gagal ({reason})"})
            if self.triggers:                                  # readiness -> analyst -> programs, still "running"
                src = self.store.get_source(SOURCE_ID)
                if src:
                    await self._step("analysis", "Analis menghitung resto sakit, stok & program")
                    await self.triggers.on_data_changed(src)
                    res["analysis"] = await asyncio.to_thread(self._analysis)
            res["seconds"] = round(time.time() - t0, 1)
        except (GoogleError, httpx.HTTPError, ValueError) as exc:
            res["error"] = str(exc)[:300]
            await self.emit({"type": "log", "tone": "err", "text": f"google_sheets  gagal: {exc}"})
        finally:
            self.running = False
            self.progress = None
            self.store.set_setting("googleSyncLast", res)
            if self.pipeline:
                await self.pipeline.release("data")
            else:
                await self._agent("idle", None)
            await self.emit({"type": "google.sync", "running": False, "state": self.state()})
        return res

    def _analysis(self) -> dict[str, Any]:
        """What the Analyst made of the archive after this pull — shown next to the pull result."""
        with self.store._lock:
            q = lambda sql: self.store._conn.execute(sql).fetchall()  # noqa: E731
            try:
                kinds = dict(q("SELECT kind, COUNT(*) FROM problem WHERE status='aktif' GROUP BY kind"))
                programs = q("SELECT COUNT(*) FROM program WHERE status IN ('usulan', 'diajukan')")[0][0]
            except Exception:  # noqa: BLE001 — tables not created in this process
                kinds, programs = {}, 0
        from .analyst import KIND_LABEL
        h = self.store.get_setting("healthSummary") or {}
        return {"problems": sum(kinds.values()), "programs": programs,
                "byKind": [{"kind": k, "label": KIND_LABEL.get(k, k), "count": n}
                           for k, n in sorted(kinds.items(), key=lambda x: -x[1])],
                "health": {k: h.get(k) for k in ("total", "sehat", "kurang", "tidak")} if h else None}

    async def _agent(self, state: str, tool: str | None) -> None:
        if self.pipeline:
            try:
                await self.pipeline._agent("data", state, None, tool)
            except Exception:  # noqa: BLE001 — the avatar is cosmetic
                pass

    async def _read_resto(self, fid: str, name: str) -> dict[str, Any]:
        keys = list(gsresto.RANGES)
        try:
            tables = await self.reader.values(fid, [gsresto.RANGES[k] for k in keys])
        except GoogleError as exc:
            if "Unable to parse range" not in str(exc):
                raise
            _, tabs = await self.reader.titles(fid)                    # older template: read what exists
            keys = [k for k in keys if gsresto.SHEETS[k] in tabs]
            tables = await self.reader.values(fid, [gsresto.RANGES[k] for k in keys])
        sid = PREFIX + fid[:16]
        parsed = gsresto.parse(dict(zip(keys, tables)), sid, name)
        for r in parsed["tables"]["resto_file"]:
            parsed["tables"]["resto_file"] = [r[:7] + (fid,) + r[8:]]
        counts = await asyncio.to_thread(self.shelver.replace_rows, sid, parsed["tables"])
        return {"meta": parsed["meta"], "counts": counts, "warnings": parsed["warnings"]}

    async def _read_dashboards(self, rekap: str, full: bool) -> list[dict[str, Any]]:
        """Dashboards linked from LIVE COUNT: past months are read once, the latest two again every day."""
        seen: dict[str, dict[str, Any]] = self.store.get_setting("googleDash") or {}
        out = []
        now = time.time()
        this_month = time.strftime("%Y-%m")
        links = {fid: n for n, fid in await self.reader.chips(rekap, "'LIVE COUNT'!A1:O60")}
        known = await asyncio.to_thread(self._known_names)
        canon = lambda n: known.get(n) or next((k for k in sorted(known, key=len, reverse=True)  # noqa: E731
                                               if n.startswith(k + " ")), n)
        for fid, label in links.items():
            try:
                title, tabs = await self.reader.titles(fid)
            except GoogleError as exc:
                out.append({"title": label, "error": str(exc)[:200]})
                continue
            kind = gsdash.kind_of(title)
            if not kind:
                out.append({"title": title, "skipped": "tidak dipakai (datanya sudah dari file resto)"})
                continue
            year = gsdash.year_of(title, int(this_month[:4]))
            todo = []
            for tab in tabs:
                month = gsdash.month_of(tab, year) if kind != "margin" else gsdash.month_of(title, year)
                if not month:
                    continue
                if kind == "status" and (tab.upper() not in gsdash.BULAN or month >= this_month):
                    continue                    # REKAP <BULAN> helper tabs; the running month comes from the rekap
                if kind == "apctc" and not tab.upper().startswith("APC/TC"):
                    continue
                if kind == "margin" and not tab.upper().startswith(("DB PENJUALAN", "MARGIN PENJUALAN")):
                    continue
                key = f"{fid}:{tab}"
                prev = seen.get(key) or {}
                recent = month >= _month_add(this_month, -1)
                if not full and prev.get("readAt") and (not recent or now - prev["readAt"] < 20 * 3600):
                    continue
                todo.append((tab, month, key))
            stat = {"title": title, "kind": kind, "read": 0, "rows": 0, "tabs": len(todo)}
            for i, (tab, month, key) in enumerate(todo):
                await self._step("dash", f"Dashboard {title}", i, len(todo), tab)
                try:
                    rows = (await self.reader.values(fid, [f"'{tab}'!A1:T60000"]))[0]
                except GoogleError as exc:
                    seen[key] = {"readAt": now, "error": str(exc)[:200]}
                    continue
                n = await asyncio.to_thread(self._file_dash, kind, fid, tab, month, rows, canon)
                seen[key] = {"readAt": now, "month": month, "rows": n}
                stat["read"] += 1
                stat["rows"] += n
                self.store.set_setting("googleDash", seen)
            out.append(stat)
        return out

    def _known_names(self) -> dict[str, str]:
        with self.store._lock:
            names = [r[0] for r in self.store._conn.execute(
                "SELECT DISTINCT outlet FROM pnl_outlet WHERE source_id=?", (SOURCE_ID,)).fetchall()]
        return {n.upper(): n for n in names}

    def _file_dash(self, kind: str, fid: str, tab: str, month: str, rows: list[list[Any]],
                   canon: Callable[[str], str]) -> int:
        sid = f"{PREFIX}D-{fid[:10]}-{re.sub(r'[^A-Z0-9]', '', tab.upper())[:20]}"
        if kind == "status":
            data = {"pnl_outlet": gsdash.status_month(rows, month, sid, tab, canon)}
        elif kind == "apctc":
            daily, outlets = gsdash.apctc_month(rows, sid, tab)
            data = {"outlet_daily": daily}
            if outlets:
                self.shelver._upsert_outlets(outlets, sid)
        elif tab.upper().startswith("DB PENJUALAN"):
            prod, prices = gsdash.product_db(rows, month, sid, tab)
            data = {"product_month": prod, "price_region": prices}
        else:
            channel = "online" if "ONLINE" in tab.upper() else "offline"
            data = {"outlet_margin": gsdash.outlet_margin(rows, month, channel, sid, tab)}
        return sum(self.shelver.replace_rows(sid, data).values())

    def _file_rekap(self, names: list[str], tables: list[list[list[Any]]]) -> list[dict[str, Any]]:
        self.shelver.purge(SOURCE_ID)
        out = []
        for name, rows in zip(names, tables):
            out.append({"sheet": name, **self.shelver.shelve_table(SOURCE_ID, name, rows)})
        return out

    def _stamps(self) -> dict[str, Any]:
        """Short resto name -> its update dates in the rekap: a file is re-read when they change."""
        with self.store._lock:
            rows = self.store._conn.execute(
                "SELECT outlet, upd_omset, upd_so, upd_order, period_end FROM pnl_outlet WHERE source_id=?",
                (SOURCE_ID,)).fetchall()
        return {r[0].upper(): "|".join(str(x) for x in r[1:]) for r in rows}

    def _source_record(self, res: dict[str, Any], title: str) -> None:
        src = self.store.get_source(SOURCE_ID) or {"id": SOURCE_ID, "type": "gsheet", "createdAt": time.time()}
        summary: dict[str, int] = {}
        for s in res["rekap"].get("sheets", []):
            for k, v in (s.get("shelves") or {}).items():
                summary[k] = summary.get(k, 0) + v
        with self.store._lock:
            for t in ("stock_snapshot", "stock_move", "item_variance", "pnl_line", "outlet_daily", "outlet_channel_daily",
                      "product_month", "outlet_margin", "target_monthly"):
                summary[t] = self.store._conn.execute(f"SELECT COUNT(*) FROM {t} WHERE source_id LIKE ?",
                                                      (PREFIX + "%",)).fetchone()[0]
        src.update(name=f"Google Sheets · {title}", status="connected" if not res.get("failed") else "partial",
                   lastSync=time.time(), lastError=None, rows=sum(summary.values()), shelfSummary=summary,
                   classification=[{"sheet": s["sheet"], "type": s.get("type"), "shelves": s.get("shelves", {}),
                                    "warnings": s.get("warnings", [])} for s in res["rekap"].get("sheets", [])],
                   warnings=res["warnings"][:20], polling="hourly", readOnly=True)
        self.store.save_source(src)
        return summary
