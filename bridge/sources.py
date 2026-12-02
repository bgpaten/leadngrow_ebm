"""Data sources: REST endpoints and uploaded files (PRD §4.1 Data & API Management Center).

Secrets: tokens are kept in the local SQLite file and never leave the bridge;
every payload sent to the browser masks them as '••••'.
"""
from __future__ import annotations

import asyncio
import base64
import hmac
import logging
import secrets
import time
import uuid
from pathlib import Path
from typing import Any, Awaitable, Callable
from urllib.parse import urlparse

import httpx

from .db import Store
from .hermes import HermesError, extract_json
from .ingest import normalize, parse_upload, records_from_json
from .pipeline import Pipeline

log = logging.getLogger("bridge.sources")

Emit = Callable[[dict[str, Any]], Awaitable[None]]
AUTH_TYPES = {"bearer", "apikey", "basic", "none"}
POLLING = {"hourly", "daily", "realtime"}


def public_source(src: dict[str, Any]) -> dict[str, Any]:
    out = {k: v for k, v in src.items() if k not in ("token", "items", "rawRows", "path")}
    if src.get("type") == "api":
        out["tokenMasked"] = "••••••••" if src.get("token") else "tanpa token"
    out["itemCount"] = len(src.get("items") or [])
    if src.get("sheets"):  # keep the payload small: positional head rows / column indexes stay server-side
        out["sheets"] = [{k: v for k, v in sh.items() if k not in ("rawHead", "colIdx")} for sh in src["sheets"]]
    return out


class Sources:
    def __init__(self, store: Store, pipeline: Pipeline, emit: Emit, upload_dir: Path | None = None):
        self.store = store
        self.pipeline = pipeline
        self.vision: Any = None          # bridge/vision.py — reads pictures directly when Hermes cannot
        self.emit = emit
        self.upload_dir = upload_dir or Path("uploads")
        self.triggers: Any = None  # set by app
        self.shelver: Any = None  # set by app (M6a-2)
        self.design: Any = None      # M6d: re-learn the house style when design references change
        self._jobs: set[asyncio.Task] = set()

    def _background(self, coro) -> None:
        t = asyncio.create_task(coro)
        self._jobs.add(t)
        t.add_done_callback(self._jobs.discard)

    async def shutdown(self) -> None:
        # background jobs (OCR, readiness → analyst → programs) run SQLite in threads: let them finish first
        if self._jobs:
            _, late = await asyncio.wait(list(self._jobs), timeout=30)
            for t in late:
                t.cancel()
            await asyncio.gather(*late, return_exceptions=True)

    async def _save(self, src: dict[str, Any]) -> dict[str, Any]:
        self.store.save_source(src)
        pub = public_source(src)
        await self.emit({"type": "source.upsert", "source": pub})
        return pub

    def list_public(self) -> list[dict[str, Any]]:
        return [public_source(s) for s in self.store.list_sources()]

    # ------------------------------------------------------------ API endpoints
    async def add_api(self, name: str, url: str, auth_type: str, token: str, polling: str, by: str) -> dict[str, Any]:
        name, url = name.strip(), url.strip()
        if not name:
            raise ValueError("nama koneksi wajib diisi")
        parsed = urlparse(url)
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            raise ValueError("URL harus diawali http:// atau https://")
        if auth_type not in AUTH_TYPES:
            raise ValueError(f"authType harus salah satu dari {sorted(AUTH_TYPES)}")
        if polling not in POLLING:
            raise ValueError(f"polling harus salah satu dari {sorted(POLLING)}")
        src = {"id": f"SRC-{uuid.uuid4().hex[:6].upper()}", "type": "api", "name": name, "url": url,
               "authType": auth_type, "token": token.strip(), "polling": polling, "status": "untested",
               "uploadedBy": by, "createdAt": time.time()}
        if polling == "realtime":
            src["webhookSecret"] = secrets.token_urlsafe(18)  # shown to the Bos to configure the sender
        await self.emit({"type": "log", "text": f"endpoint ditambahkan  {name} ({auth_type}, {polling})", "tone": "info"})
        return await self._save(src)

    @staticmethod
    def _headers(src: dict[str, Any]) -> dict[str, str]:
        tok, kind = src.get("token") or "", src.get("authType")
        if not tok or kind == "none":
            return {}
        if kind == "bearer":
            return {"Authorization": f"Bearer {tok}"}
        if kind == "apikey":
            return {"X-API-Key": tok}
        if kind == "basic":
            return {"Authorization": "Basic " + base64.b64encode(tok.encode()).decode()}
        return {}

    async def test_api(self, sid: str, reason: str = "manual") -> dict[str, Any]:
        src = self._get(sid, "api")
        try:
            async with httpx.AsyncClient(timeout=10, follow_redirects=True) as c:
                r = await c.get(src["url"], headers=self._headers(src))
            if r.status_code >= 400:
                raise ValueError(f"HTTP {r.status_code}")
            records = records_from_json(r.json())
            cols = sorted({k for rec in records[:50] for k in rec})
            norm = normalize(records, cols)
            src.update(status="connected", lastSync=time.time(), lastError=None, rows=len(records),
                       columns=cols, preview=records[:5], mapping=norm["mapping"], missing=norm["missing"],
                       schemaAccuracy=norm["schemaAccuracy"], items=norm["items"])
            if self.shelver:                       # M7b: PnL / target / stock pulled from an API go onto the shelves
                filed = await asyncio.to_thread(self.shelver.shelve_records, sid, src["name"], records)
                if filed:
                    src.update(classification=[{"sheet": src["name"], **filed}], warnings=filed["warnings"],
                               shelfSummary=filed["shelves"])
            await self.emit({"type": "data.ingested", "source": src["name"]})
            await self.emit({"type": "log", "tone": "ok",
                             "text": f"ingest_api  {src['name']} · {len(records)} baris · skema {norm['schemaAccuracy']:g}% ({reason})"})
        except (httpx.HTTPError, ValueError) as exc:
            src.update(status="error", lastError=str(exc)[:200], lastSync=time.time())
            await self.emit({"type": "log", "tone": "err", "text": f"ingest_api  {src['name']} gagal: {exc}"})
        pub = await self._save(src)
        if src["status"] == "connected" and self.triggers:
            await self.triggers.on_api_ingest(src)
            if src.get("shelfSummary"):
                await self.triggers.on_data_changed(src)
        return pub

    async def webhook(self, sid: str, secret: str, payload: Any) -> dict[str, Any]:
        """Realtime push from a WMS/POS: same normalisation + inventory trigger as polling."""
        src = self._get(sid, "api")
        expected = src.get("webhookSecret") or ""
        if not expected or not hmac.compare_digest(expected, secret or ""):
            raise PermissionError("secret webhook salah")
        records = records_from_json(payload)
        cols = sorted({k for rec in records[:50] for k in rec})
        norm = normalize(records, cols)
        src.update(status="connected", lastSync=time.time(), lastError=None, rows=len(records), columns=cols,
                   preview=records[:5], mapping=norm["mapping"], missing=norm["missing"],
                   schemaAccuracy=norm["schemaAccuracy"], items=norm["items"])
        await self.emit({"type": "data.ingested", "source": src["name"]})
        await self.emit({"type": "log", "tone": "ok", "text": f"webhook  {src['name']} · {len(records)} baris"})
        pub = await self._save(src)
        if self.triggers:
            await self.triggers.on_api_ingest(src)
        return pub

    # ---------------------------------------------------------------- uploads
    async def upload(self, filename: str, mime: str, content_b64: str, by: str, purpose: str = "data") -> dict[str, Any]:
        filename = (filename or "berkas").strip()[:160]
        if purpose == "design":
            return await self._upload_design(filename, mime, content_b64, by)
        res = parse_upload(self.pipeline.skills, filename, mime or "", content_b64)
        src = {"id": f"SRC-{uuid.uuid4().hex[:6].upper()}", "type": "file", "name": filename, "mime": mime,
               "uploadedBy": by, "createdAt": time.time(), "lastSync": time.time(), **res}
        tone = "ok" if res["status"] == "parsed" else "warn"
        detail = (f"{res['rows']} baris · skema {res['schemaAccuracy']:g}%" if res["kind"] == "table"
                  else res.get("note", res["status"]))
        await self.emit({"type": "log", "tone": tone, "text": f"parse_file  {filename} · {detail}"})
        if res["kind"] == "document":
            self.upload_dir.mkdir(parents=True, exist_ok=True)
            ext = Path(filename).suffix.lower()[:8]
            path = (self.upload_dir / f"{src['id']}{ext}").resolve()
            path.write_bytes(base64.b64decode(content_b64))
            src["path"] = str(path)
            is_image = path.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp")
            if is_image:          # every picture is also a design reference for the Desainer (the Bos can change it)
                src["designRole"] = "logo" if "logo" in filename.lower() else "contoh"
                src["designRoleBy"] = "auto"
            if self.pipeline.hermes.enabled or (is_image and self.vision is not None and self.vision.enabled):
                src["status"] = "extracting"
                pub = await self._save(src)
                self._background(self._extract_then_trigger(src["id"]))
                return pub
        pub = await self._save(src)
        if src.get("designRole") and self.design:
            self.design.request_refresh()
        if res["status"] == "parsed" and res["kind"] == "table" and self.triggers:
            self._background(self.triggers.on_data_changed(src))
        return pub

    async def _upload_design(self, filename: str, mime: str, content_b64: str, by: str) -> dict[str, Any]:
        """M6d: a company design (banner, feed, logo) for the Design studio — stored as a reference, no OCR."""
        ext = Path(filename).suffix.lower()[:8]
        if ext not in (".png", ".jpg", ".jpeg", ".webp"):
            raise ValueError("referensi desain harus gambar PNG/JPG/WEBP")
        self.upload_dir.mkdir(parents=True, exist_ok=True)
        sid = f"SRC-{uuid.uuid4().hex[:6].upper()}"
        path = (self.upload_dir / f"{sid}{ext}").resolve()
        path.write_bytes(base64.b64decode(content_b64))
        role = "logo" if "logo" in filename.lower() else "contoh"
        src = {"id": sid, "type": "file", "name": filename, "mime": mime, "uploadedBy": by, "createdAt": time.time(),
               "lastSync": time.time(), "kind": "design", "status": "design_ref", "designRole": role, "path": str(path),
               "bytes": path.stat().st_size, "note": f"Referensi desain ({role})"}
        pub = await self._save(src)
        await self.emit({"type": "log", "tone": "ok", "text": f"desain  referensi {filename} disimpan ({role})"})
        if self.design:
            self._background(self.design.refs_changed())
        return pub

    async def _extract_then_trigger(self, sid: str) -> None:
        try:
            await self.extract(sid)
        except Exception as exc:  # noqa: BLE001 — already reported on the source
            log.warning("extract %s: %s", sid, exc)
            src = self.store.get_source(sid)
            if src and src.get("designRole") and self.design:
                self.design.request_refresh()       # OCR failed, the picture still teaches the Desainer
            return
        src = self.store.get_source(sid)
        if src and (src.get("designRole") or src.get("designRoleBy")) and self.design:
            self.design.request_refresh()           # style + cut-outs (also drops a picture the OCR found is no design)
        if src and self.triggers:
            await self.triggers.on_data_changed(src)

    async def extract(self, sid: str) -> dict[str, Any]:
        """Vision & Document OCR (PRD §5.3) through Hermes: image -> vision_analyze, PDF/DOCX -> its file tools."""
        src = self._get(sid, "file")
        path = src.get("path")
        if not path or not Path(path).exists():
            raise ValueError("berkas asli tidak tersimpan — unggah ulang")
        is_image = Path(path).suffix.lower() in (".png", ".jpg", ".jpeg", ".webp")
        src["status"] = "extracting"
        await self._save(src)
        await self.pipeline._agent("data", "thinking", None, "hermes:ocr")
        if is_image and self.vision is not None and self.vision.enabled:
            return await self._extract_vision(src, Path(path))
        prompt = (f"Ekstrak data dari {'gambar' if is_image else 'dokumen'} lokal ini: {path}\n"
                  "Cari tabel produk / penjualan / stok (misal nota, laporan, flyer kompetitor).")
        instructions = (
            "Kamu adalah Vision & Document OCR Engine. "
            + ("Panggil tool vision_analyze dengan image_url = path lokal di atas. " if is_image else
               "Baca isi berkas di path lokal di atas dengan tool yang tersedia (jangan unggah ke internet). ")
            + 'Balas HANYA satu objek JSON: {"columns": ["nama kolom persis seperti di dokumen"], '
            '"rows": [{"kolom": "nilai"}], "summary": "1 kalimat"}. Salin angka persis; jangan mengarang. '
            "Jika tidak ada tabel, rows = [] dan jelaskan di summary."
        )
        try:
            out = await self.pipeline.hermes.run(prompt, instructions, agent="data")
            data = extract_json(out) or {}
            rows = [r for r in data.get("rows") or [] if isinstance(r, dict)]
            cols = [str(c) for c in data.get("columns") or []] or sorted({k for r in rows for k in r})
            norm = normalize(rows, cols)
            src.update(kind="table" if rows else "document", ocr=True, rows=len(rows), columns=cols,
                       preview=rows[:5], mapping=norm["mapping"], missing=norm["missing"],
                       schemaAccuracy=norm["schemaAccuracy"], items=norm["items"],
                       status="parsed" if rows else "needs_ocr", lastSync=time.time(), lastError=None,
                       note=str(data.get("summary") or "")[:300] or None)
            await self.emit({"type": "log", "tone": "ok" if rows else "warn",
                             "text": f"ocr  {src['name']} · {len(rows)} baris · skema {norm['schemaAccuracy']:g}%"})
            if rows and self.shelver:                        # a menu price picture -> the price shelf, like a sheet
                src.update(await asyncio.to_thread(self._ocr_prices, sid, src["name"], rows, cols, data.get("summary")))
        except HermesError as exc:
            src.update(status="needs_ocr", lastError=str(exc)[:200], note="OCR gagal — coba Ekstrak ulang")
            await self.emit({"type": "log", "tone": "err", "text": f"ocr  {src['name']} gagal: {exc}"})
            await self._save(src)
            raise
        finally:
            await self.pipeline._agent("data", "idle", None, None)
        return await self._save(src)

    async def _extract_vision(self, src: dict[str, Any], path: Path) -> dict[str, Any]:
        """OCR through a vision model (Hermes profile has no vision tool): the picture goes straight to the model."""
        from .vision import VisionError
        prompt = ("Kamu mesin OCR. Baca gambar ini (nota, laporan, daftar menu/harga, flyer). Bila ada tabel atau daftar "
                  "produk dengan angka, salin persis. Balas HANYA JSON: {\"columns\": [\"nama kolom\"], "
                  "\"rows\": [{\"kolom\": \"nilai\"}], \"summary\": \"1 kalimat isi gambar\"}. Angka persis seperti di gambar; "
                  "jangan mengarang. Daftar menu: kolom Produk, Harga (dan Kategori bila ada). Tanpa tabel: rows = []. "
                  "Tambahkan \"design\": \"contoh\" bila gambar ini materi promosi bergaya merek (flyer, poster, banner, "
                  "unggahan sosmed, daftar menu berdesain), \"logo\" bila isinya hanya logo, \"bukan\" bila nota, laporan, "
                  "tangkapan layar tabel, atau foto biasa.")
        try:
            data = await self.vision.ask_json(path, prompt)
            rows = [r for r in data.get("rows") or [] if isinstance(r, dict)]
            cols = [str(c) for c in data.get("columns") or []] or sorted({k for r in rows for k in r})
            norm = normalize(rows, cols)
            src.update(kind="table" if rows else "document", ocr=True, ocrBy="vision", rows=len(rows), columns=cols,
                       preview=rows[:5], mapping=norm["mapping"], missing=norm["missing"],
                       schemaAccuracy=norm["schemaAccuracy"], items=norm["items"],
                       status="parsed" if rows else "needs_ocr", lastSync=time.time(), lastError=None,
                       note=str(data.get("summary") or "")[:300] or ("Tidak ada tabel/angka di gambar ini." if not rows else None))
            kind = str(data.get("design") or "").strip().lower()
            if src.get("designRoleBy") != "bos" and kind in ("contoh", "logo", "bukan"):
                src.update(designRole=None if kind == "bukan" else kind, designRoleBy="auto")
            await self.emit({"type": "log", "tone": "ok" if rows else "warn",
                             "text": f"ocr  {src['name']} · {len(rows)} baris (model vision)"})
            if rows and self.shelver:
                src.update(await asyncio.to_thread(self._ocr_prices, src["id"], src["name"], rows, cols, data.get("summary")))
        except VisionError as exc:
            src.update(status="needs_ocr", lastError=str(exc)[:200], note="OCR gagal — coba Ekstrak ulang")
            await self.emit({"type": "log", "tone": "err", "text": f"ocr  {src['name']} gagal: {exc}"})
            await self._save(src)
            raise HermesError(str(exc)) from exc
        finally:
            await self.pipeline._agent("data", "idle", None, None)
        return await self._save(src)

    def _ocr_prices(self, sid: str, name: str, rows: list[dict[str, Any]], cols: list[str], summary: Any) -> dict[str, Any]:
        from datetime import date as _date
        from .shelves import menu_cols, menu_rows
        lay = menu_cols(cols, self.shelver.known_regions())
        if not lay:
            return {}
        self.shelver.purge(sid)
        region = self.shelver.region_in(name, str(summary or ""))
        prices, products, w = menu_rows(rows, lay, region, sid, "ocr", _date.today().isoformat())
        counts = self.shelver.shelve_prices(sid, prices, products)
        return {"classification": [{"sheet": "ocr", "type": "menu_price", "region": region, "shelves": counts, "warnings": w}],
                "shelfSummary": counts, "warnings": w}

    # -------------------------------------------------------- send to stage 1
    async def commit(self, sid: str, draft: dict[str, Any]) -> dict[str, Any]:
        src = self._get(sid)
        items = src.get("items") or []
        if src.get("kind") == "table" or src.get("type") == "api":
            if not items:
                missing = ", ".join(src.get("missing") or []) or "baris valid"
                raise ValueError(f"tidak ada item yang bisa dihitung — kolom wajib tidak ditemukan: {missing}")
        objective = draft.get("objective") or "reactivation"
        campaign = await self.pipeline.create({
            "title": draft.get("title") or src["name"],
            "objective": objective,
            "scheduleType": draft.get("scheduleType") or "incidental",
            "discountPct": draft.get("discountPct", 25),
            "dataSources": [("API " if src["type"] == "api" else "Upload ") + src["name"]],
            "items": items or None,  # None -> sample inventory, flagged on the campaign
        })
        src.update(status="committed", campaignId=campaign["id"], committedAt=time.time())
        await self.emit({"type": "trigger.fired", "trigger": f"data-inflow · {src['name']}"})
        await self._save(src)
        return campaign

    async def delete(self, sid: str) -> None:
        src = self._get(sid)
        self.store.delete_source(sid)

        def purge() -> None:  # millions of rows: run off the event loop, in slices so other requests interleave
            while True:
                with self.store._lock, self.store._conn:
                    self.store._conn.execute("CREATE TABLE IF NOT EXISTS source_rows (source_id TEXT, sheet TEXT, row_no INTEGER, data TEXT)")
                    cur = self.store._conn.execute(
                        "DELETE FROM source_rows WHERE rowid IN (SELECT rowid FROM source_rows WHERE source_id=? LIMIT 20000)", (sid,))
                if cur.rowcount < 20000:
                    break
            if self.shelver:
                self.shelver.purge(sid)
                if src.get("type") == "gsheet":            # rows of every per-resto Google file
                    from .gsheets import PREFIX
                    self.shelver.purge_prefix(PREFIX)
                    self.store.set_setting("googleFiles", None)
            if src.get("path"):
                Path(src["path"]).unlink(missing_ok=True)
        await asyncio.to_thread(purge)
        await self.emit({"type": "source.deleted", "sourceId": sid})
        if src.get("designRole") and self.design:
            self.design.request_refresh(delay=0.5)
        if self.triggers:
            await self.triggers.on_data_changed(None)

    def _get(self, sid: str, kind: str | None = None) -> dict[str, Any]:
        src = self.store.get_source(sid)
        if not src or (kind and src.get("type") != kind):
            raise KeyError(sid)
        return src
