"""M7a — Analis: mendeteksi masalah dari data perusahaan, terus-menerus (spec M7 §4–§5).

Runs whenever the archive changes and periodically. Reads the sales shelves on its own read-only SQLite connection
(never blocks the office). Each detector produces Problems with evidence (numbers + period); the same problem is
updated, never duplicated. A problem that is no longer detected is closed ("selesai"); if it comes back it is
"kambuh".

Detectors available with sales data alone (M7a):
  omset_turun      outlet / wilayah: average daily omset of the last 7 data days vs the 28 days before
  online_turun     wilayah: online channels' omset (GoFood/Grab/Shopee) dropping
  produk_lemah     wilayah: product whose omset falls clearly faster than its region
  produk_baru      wilayah: product first sold in the last 6 weeks that stays tiny
  peluang_momen    calendar: a big moment within the next 45 days (an opportunity, not a fault)
Each outlet problem gets a diagnosis: receipts/day vs value per receipt, channel, time of day, products behind it.
Detectors that need data not in the archive yet (PnL simulasi -> resto sakit, target bulanan -> proyeksi akhir bulan,
stok -> stok menumpuk) are listed in Kebutuhan Data (needs.py) instead of guessing.
Thresholds live in setting `analystRules` and can be changed by the Bos.
"""
from __future__ import annotations

import asyncio
import logging
import sqlite3
import time
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Awaitable, Callable

from .db import Store
from .readiness import fmt_date, is_addon, okey
from .research import ONLINE_RE, moments

log = logging.getLogger("bridge.analyst")
Emit = Callable[[dict[str, Any]], Awaitable[None]]

SCHEMA = """
CREATE TABLE IF NOT EXISTS problem (id TEXT PRIMARY KEY, kind TEXT, scope TEXT, region TEXT, severity TEXT,
  status TEXT, first_seen REAL, last_seen REAL, body TEXT);
CREATE INDEX IF NOT EXISTS ix_problem_status ON problem(status, severity);
"""
DEFAULT_RULES = {
    "recentDays": 7, "baseDays": 28,
    "outletDropPct": 10.0,        # outlet omset/day down more than this vs base -> problem
    "regionDropPct": 5.0,
    "onlineDropPct": 15.0,
    "productGapPct": 20.0,        # product change worse than its region by this many points
    "productMinSharePct": 1.0,    # only products that matter (share of region omset in the base period)
    "newProductWeeks": 6, "newProductMaxSharePct": 0.3,
    "momentDays": 45, "momentMinWeight": 5,
    "momentLeadBig": 60, "momentLeadSmall": 21, "momentBigWeight": 8,   # M9: start preparing per region this early
    "stockDaysResto": 14, "stockDaysGudang": 30, "expiryDays": 7,   # M7b stok menumpuk
    "targetMinDays": 7,           # proyeksi target: at least this many days of the month in the data
    "highPct": 25.0, "mediumPct": 15.0,
}
KIND_LABEL = {"ancaman_kompetitor": "Ancaman kompetitor", "resto_sakit": "Resto sakit", "target_bulanan": "Proyeksi target", "stok_menumpuk": "Stok menumpuk",
              "omset_turun": "Omset turun", "online_turun": "Penjualan online turun", "produk_lemah": "Produk melemah",
              "produk_baru": "Produk baru belum naik", "peluang_momen": "Peluang momen", "usulan_chat": "Permintaan Bos"}
SEV_RANK = {"tinggi": 0, "sedang": 1, "rendah": 2, "info": 3}
HOUR_BANDS = [("pagi", 0, 11), ("siang", 11, 15), ("sore", 15, 18), ("malam", 18, 24)]


def pct(new: float, old: float) -> float | None:
    return round((new - old) / old * 100, 1) if old else None


def rp(v: float) -> str:
    return "Rp" + f"{round(v):,}".replace(",", ".")


class Analyst:
    def __init__(self, store: Store, emit: Emit, readiness: Any, research: Any = None, pipeline: Any = None):
        self.store = store
        self.emit = emit
        self.readiness = readiness
        self.research = research
        self.pipeline = pipeline
        self.today: Callable[[], date] = lambda: (research.today() if research else date.today())
        self._lock = asyncio.Lock()
        self._asked = 0     # scans requested
        self._covered = 0   # newest request a finished scan already covered (several uploads -> one rescan, not six)
        self._task: asyncio.Task | None = None
        self.programs: Any = None     # M7c: regenerates program suggestions after every scan
        self.competitors: Any = None  # M7d: competitor threats + research when a region gets a serious new problem
        self.casefiles: Any = None    # M8: signals go to the region casefile instead of straight to the Bos
        self.profiles: Any = None     # M9: moments weighted per region (profiles.py) -> one moment signal per region
        with store._lock, store._conn:
            store._conn.executescript(SCHEMA)

    # ---------------------------------------------------------------- settings
    def rules(self) -> dict[str, float]:
        return {**DEFAULT_RULES, **(self.store.get_setting("analystRules") or {})}

    def set_sick_standard(self, patch: dict[str, Any]) -> dict[str, Any]:
        """Bos edit of the company resto-sehat standard (zones / weights / status limits, health.py).
        {"reset": true} goes back to the company standard."""
        from .health import standard, validate
        if patch.get("reset"):
            self.store.set_setting("sickStandard", None)
            return standard(self.store)[0]
        cur, _ = standard(self.store)
        new = validate(patch, cur)
        self.store.set_setting("sickStandard", {"sides": {k: {"bounds": v["bounds"], "weight": v["weight"]}
                                                          for k, v in new["sides"].items()},
                                                "sehatPct": new["sehatPct"], "kurangPct": new["kurangPct"],
                                                "minTargetPct": new["minTargetPct"]})
        return standard(self.store)[0]

    def set_rules(self, patch: dict[str, Any]) -> dict[str, float]:
        cur = self.rules()
        for k, v in patch.items():
            if k in DEFAULT_RULES and v is not None:
                if not 0 <= float(v) <= 1000:
                    raise ValueError(f"{k} di luar rentang")
                cur[k] = float(v)
        self.store.set_setting("analystRules", cur)
        return cur

    # ---------------------------------------------------------------- queries
    def problems(self, status: str | None = None) -> list[dict[str, Any]]:
        import json
        with self.store._lock:
            sql = "SELECT body FROM problem" + (" WHERE status=?" if status else "")
            rows = self.store._conn.execute(sql, (status,) if status else ()).fetchall()
        out = [json.loads(r[0]) for r in rows]
        return sorted(out, key=lambda p: (p["status"] != "aktif", SEV_RANK.get(p["severity"], 9), -p.get("impact", 0)))

    def state(self) -> dict[str, Any]:
        probs = self.problems()
        from .health import ZONE_LABEL, ZONES, standard
        std, changed = standard(self.store)
        return {"rules": self.rules(), "lastRun": self.store.get_setting("analystLastRun"),
                "sickStandard": std, "sickStandardChanged": changed,
                "zones": [{"key": z, "label": ZONE_LABEL[z], "point": std["points"][i]} for i, z in enumerate(ZONES)],
                "health": self.store.get_setting("healthSummary"), "healthRows": self.store.get_setting("healthRows") or [],
                "problems": [p for p in probs if p["status"] == "aktif"] + [p for p in probs if p["status"] != "aktif"][:30]}

    # ------------------------------------------------------------------ run
    def start(self, interval_s: float = 3600) -> None:
        """Periodic watch (spec M7 §5): internal data checks cost nothing, so they run every hour."""
        async def loop() -> None:
            while True:
                await asyncio.sleep(interval_s)
                try:
                    await self.run("berkala")
                except Exception:  # noqa: BLE001
                    log.exception("analyst periodic run failed")
        self._task = asyncio.get_running_loop().create_task(loop())

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)

    async def run(self, reason: str = "") -> dict[str, Any]:
        self._asked += 1
        mine = self._asked
        async with self._lock:
            if self._covered >= mine:        # a scan that started after this request already saw the same data
                return {"coalesced": True}
            upto = self._asked
            if self.pipeline:
                await self.pipeline._agent("data", "thinking", None, "analyst_scan")
            try:
                found = await asyncio.to_thread(self.detect)
                changes = await asyncio.to_thread(self._save, found)
            finally:
                if self.pipeline:
                    await self.pipeline._agent("data", "idle", None, None)
            self._covered = upto
        self.store.set_setting("analystLastRun", {"at": time.time(), "reason": reason, "found": len(found),
                                                  "dataTo": (found[0]["evidence"].get("to") if found else None)})
        await self.emit({"type": "problems.updated", "analyst": self.state()})
        if self.casefiles:
            # M8: Data only flags signals. Scout → Strategi + Finance → Desainer → Bos happens in the region casefile.
            if self.programs and self.programs.tracker:
                tr = await asyncio.to_thread(self.programs.tracker.update, self.problems())
                changes["tracking"] = {k: [p["id"] for p in v] for k, v in tr.items()}
                await self._tracking_events(tr)
            changes["casefiles"] = self.casefiles.on_signals(self.problems(), reason or "sinyal baru")
            if self.programs:
                await self.emit({"type": "programs.updated", "programs": self.programs.state()})
        elif self.competitors:
            started = self.competitors.on_problems(self.problems(), {p["id"] for p in changes["new"] + changes["relapsed"]})
            if started:
                changes["competitorResearch"] = started
        if self.programs and not self.casefiles:
            if self.programs.tracker:                     # M7f: follow the chosen programs first — a program that just
                tr = await asyncio.to_thread(self.programs.tracker.update, self.problems())   # ended frees its problem
                changes["tracking"] = {k: [p["id"] for p in v] for k, v in tr.items()}
                await self._tracking_events(tr)
            made = await asyncio.to_thread(self.programs.refresh, self.problems())
            changes["programs"] = made
            await self.emit({"type": "programs.updated", "programs": self.programs.state()})
        for p in changes["new"] + changes["relapsed"]:
            await self.emit({"type": "log", "tone": "warn" if p["severity"] in ("tinggi", "sedang") else "info",
                             "text": f"analis  {'KAMBUH · ' if p in changes['relapsed'] else ''}{p['title']} — {p['summary']}"})
        if changes["closed"]:
            await self.emit({"type": "log", "tone": "ok", "text": f"analis  {len(changes['closed'])} masalah tidak terdeteksi lagi (selesai)"})
        return changes | {"total": len(found)}

    async def _tracking_events(self, tr: dict[str, list[dict[str, Any]]]) -> None:
        for p in tr["started"]:
            await self.emit({"type": "log", "tone": "info", "text": f"program  mulai berjalan: {p['title']}"})
        for p in tr["offtrack"]:
            await self.emit({"type": "log", "tone": "warn", "text": f"program  MELENCENG: {p['title']} — progres "
                                                                    f"{(p.get('tracking') or {}).get('progressPct')}%; usulan pembaruan ke Bos"})
        for p in tr["achieved"]:
            await self.emit({"type": "log", "tone": "ok", "text": f"program  TERCAPAI: {p['title']} — disimpan sebagai pola"})
        for p in tr["failed"]:
            await self.emit({"type": "log", "tone": "warn", "text": f"program  tidak tercapai: {p['title']}"})
        for p in tr["relapsed"]:
            await self.emit({"type": "log", "tone": "warn", "text": f"program  masalah kambuh setelah '{p['title']}' tercapai"})

    # --------------------------------------------------------------- detect
    def _conn(self) -> sqlite3.Connection:
        return sqlite3.connect(Path(self.store.path).resolve().as_uri() + "?mode=ro", uri=True, check_same_thread=False)

    def detect(self) -> list[dict[str, Any]]:
        """Problems found + per problem the data that would make it more precise (gaps.py)."""
        from . import gaps
        found = self._detect()
        conn = self._conn()
        try:
            ctx = gaps.Context(conn)
        finally:
            conn.close()
        for p in found:
            p["dataGaps"] = gaps.problem(p, ctx)
        return found

    def _detect(self) -> list[dict[str, Any]]:
        R = self.rules()
        mapping = self.readiness.outlet_regions()
        out: list[dict[str, Any]] = self._moments(R) + self._ops(R)
        if self.competitors:
            out += self.competitors.threats(lambda *a, **k: self._problem(*a, R=R, **k))
        if not mapping:
            return out
        conn = self._conn()
        try:
            from .shelves import LAST_DATE
            end_s = conn.execute(LAST_DATE).fetchone()[0]
            if not end_s:
                return out
            end = date.fromisoformat(end_s)
            r0 = end - timedelta(days=int(R["recentDays"]) - 1)
            b1 = r0 - timedelta(days=1)
            b0 = r0 - timedelta(days=int(R["baseDays"]))
            win = {"recentFrom": r0.isoformat(), "to": end.isoformat(), "baseFrom": b0.isoformat(), "baseTo": b1.isoformat()}
            q = """SELECT outlet, CASE WHEN date >= ? THEN 'r' ELSE 'b' END, SUM(sales), COUNT(DISTINCT date)
                   FROM omset_daily WHERE date BETWEEN ? AND ? GROUP BY 1, 2"""
            per = conn.execute(q, (win["recentFrom"], win["baseFrom"], win["to"])).fetchall()
            chan = conn.execute("""SELECT outlet, channel, CASE WHEN date >= ? THEN 'r' ELSE 'b' END, SUM(sales)
                                   FROM sales_effective WHERE date BETWEEN ? AND ? GROUP BY 1, 2, 3""",
                                (win["recentFrom"], win["baseFrom"], win["to"])).fetchall()
            prod = conn.execute("""SELECT outlet, product, MAX(category), CASE WHEN date >= ? THEN 'r' ELSE 'b' END,
                                          SUM(sales), SUM(qty)
                                   FROM sales_effective WHERE date BETWEEN ? AND ? GROUP BY 1, 2, 4""",
                                (win["recentFrom"], win["baseFrom"], win["to"])).fetchall()
            hourly = conn.execute("""SELECT outlet, hour, CASE WHEN date >= ? THEN 'r' ELSE 'b' END, SUM(receipts), SUM(sales)
                                     FROM sales_hourly_effective WHERE date BETWEEN ? AND ? GROUP BY 1, 2, 3""",
                                  (win["recentFrom"], win["baseFrom"], win["to"])).fetchall()
            first_seen = dict(conn.execute("SELECT product, MIN(date) FROM sales_effective GROUP BY product").fetchall())
        finally:
            conn.close()

        # --- per outlet & region daily averages
        o: dict[str, dict[str, list[float]]] = {}
        for outlet, k, s, d in per:
            o.setdefault(outlet, {})[k] = [s or 0, d or 0]
        enough = lambda x: x.get("r", [0, 0])[1] >= max(3, int(R["recentDays"]) * 0.6) and \
            x.get("b", [0, 0])[1] >= max(7, int(R["baseDays"]) * 0.6)  # noqa: E731
        avg = lambda x, k: (x[k][0] / x[k][1]) if x.get(k) and x[k][1] else 0.0  # noqa: E731
        region_tot: dict[str, dict[str, float]] = {}
        for outlet, x in o.items():
            reg = mapping.get(outlet)
            if not reg or not enough(x):
                continue
            t = region_tot.setdefault(reg, {"r": 0.0, "b": 0.0, "n": 0})
            t["r"] += avg(x, "r")
            t["b"] += avg(x, "b")
            t["n"] += 1
        region_chg = {r: pct(t["r"], t["b"]) for r, t in region_tot.items()}

        diag_src = {"chan": chan, "prod": prod, "hourly": hourly}
        for outlet, x in o.items():
            reg = mapping.get(outlet)
            if not enough(x):
                continue
            ar, ab = avg(x, "r"), avg(x, "b")
            chg = pct(ar, ab)
            if chg is None or chg > -R["outletDropPct"]:
                continue
            rc = region_chg.get(reg)
            diag = self._diagnose(outlet, diag_src, x, win)
            lost = (ab - ar)
            summary = (f"omset {chg:+g}% ({rp(ab)} → {rp(ar)}/hari, {win['recentFrom']} – {win['to']} vs 28 hari sebelumnya)"
                       + (f"; wilayah {reg} {rc:+g}%" if rc is not None else "") + ".")
            out.append(self._problem("omset_turun", f"outlet:{okey(outlet)}", reg, abs(chg), R,
                                     title=f"Omset turun · {outlet.strip()}", summary=summary, impact=lost,
                                     evidence={**win, "outlet": outlet.strip(), "avgDaily": round(ar), "avgDailyBefore": round(ab),
                                               "changePct": chg, "regionChangePct": rc,
                                               "worseThanRegion": (rc is not None and chg - rc <= -5)},
                                     diagnosis=diag))
        for reg, t in region_tot.items():
            chg = region_chg.get(reg)
            if chg is not None and chg <= -R["regionDropPct"]:
                out.append(self._problem("omset_turun", f"wilayah:{okey(reg)}", reg, abs(chg) * 2, R,
                                         title=f"Omset wilayah {reg} turun",
                                         summary=f"omset {t['n']} outlet {chg:+g}% ({rp(t['b'])} → {rp(t['r'])}/hari).",
                                         impact=t["b"] - t["r"],
                                         evidence={**win, "avgDaily": round(t["r"]), "avgDailyBefore": round(t["b"]),
                                                   "changePct": chg, "outlets": t["n"]}))

        # --- online channels per region
        on: dict[str, dict[str, float]] = {}
        days = {outlet: x for outlet, x in o.items() if enough(x)}
        for outlet, ch, k, s in chan:
            reg = mapping.get(outlet)
            if not reg or outlet not in days or not ONLINE_RE.search(ch or ""):
                continue
            d = days[outlet][k][1] if days[outlet].get(k) else 0
            if d:
                on.setdefault(reg, {"r": 0.0, "b": 0.0})[k] += (s or 0) / d
        for reg, t in on.items():
            chg = pct(t["r"], t["b"])
            if chg is not None and chg <= -R["onlineDropPct"] and t["b"] > 0:
                out.append(self._problem("online_turun", f"wilayah:{okey(reg)}", reg, abs(chg), R,
                                         title=f"Penjualan online {reg} turun",
                                         summary=f"GoFood/Grab/Shopee {chg:+g}% ({rp(t['b'])} → {rp(t['r'])}/hari); "
                                                 f"omset wilayah {region_chg.get(reg) or 0:+g}%.",
                                         impact=t["b"] - t["r"], evidence={**win, "changePct": chg, "avgDaily": round(t["r"]),
                                                                            "avgDailyBefore": round(t["b"]),
                                                                            "regionChangePct": region_chg.get(reg)}))

        # --- products per region
        pr: dict[tuple[str, str], dict[str, Any]] = {}
        for outlet, p, cat, k, s, qy in prod:
            reg = mapping.get(outlet)
            if not reg or outlet not in days:
                continue
            d = days[outlet][k][1] if days[outlet].get(k) else 0
            if not d:
                continue
            e = pr.setdefault((reg, p), {"cat": cat, "r": 0.0, "b": 0.0, "qty": 0.0, "sales": 0.0})
            e[k] += (s or 0) / d
            e["qty"] += qy or 0
            e["sales"] += s or 0
        reg_base = {r: t["b"] for r, t in region_tot.items()}
        reg_recent = {r: t["r"] for r, t in region_tot.items()}
        cutoff = (end - timedelta(weeks=int(R["newProductWeeks"]))).isoformat()
        # "new" = first sold clearly after the archive starts; with a short archive everything would look new
        data_start = min(first_seen.values()) if first_seen else end.isoformat()
        new_after = (date.fromisoformat(data_start) + timedelta(days=7)).isoformat()
        for (reg, p), e in pr.items():
            if e["qty"] and is_addon(p, e["cat"], e["sales"] / e["qty"]):
                continue
            share_b = e["b"] / reg_base[reg] * 100 if reg_base.get(reg) else 0
            share_r = e["r"] / reg_recent[reg] * 100 if reg_recent.get(reg) else 0
            chg, rc = pct(e["r"], e["b"]), region_chg.get(reg)
            fs = first_seen.get(p) or ""
            if fs >= cutoff and fs >= new_after and fs <= (end - timedelta(days=14)).isoformat():
                # the base window starts before the launch, so a "change" would mislead: judge by its share only
                if share_r < R["newProductMaxSharePct"]:
                    out.append(self._problem("produk_baru", f"produk:{okey(reg)}:{okey(p)}", reg, 5, R,
                                             title=f"Produk baru belum naik · {p} ({reg})",
                                             summary=f"dijual sejak {fmt_date(fs)}, baru {share_r:.2f}% omset wilayah.",
                                             impact=0, evidence={**win, "product": p, "category": e["cat"], "since": fs,
                                                                 "sharePct": round(share_r, 2), "changePct": chg,
                                                                 "avgDaily": round(e["r"]), "regionDaily": round(reg_recent.get(reg) or 0)}))
                continue
            if share_b < R["productMinSharePct"] or chg is None or rc is None:
                continue
            if chg - rc <= -R["productGapPct"]:
                out.append(self._problem("produk_lemah", f"produk:{okey(reg)}:{okey(p)}", reg, abs(chg - rc), R,
                                         title=f"Produk melemah · {p} ({reg})",
                                         summary=f"omset produk {chg:+g}% sementara wilayah {rc:+g}% "
                                                 f"(pangsa {share_b:.1f}% → {share_r:.1f}%).",
                                         impact=e["b"] - e["r"],
                                         evidence={**win, "product": p, "category": e["cat"], "changePct": chg,
                                                   "regionChangePct": rc, "shareBefore": round(share_b, 2),
                                                   "share": round(share_r, 2), "avgDaily": round(e["r"]),
                                                   "avgDailyBefore": round(e["b"])}))
        return out

    def _ops(self, R: dict[str, float]) -> list[dict[str, Any]]:
        """M7b: resto sakit (PnL), proyeksi target bulanan, stok menumpuk — only when that data is in the archive."""
        from . import analyst_ops as ops
        with self.store._lock:
            master = {okey(n): r for n, r in self.store._conn.execute("SELECT name, region FROM master_outlet").fetchall()}
        mapping = {okey(k): v for k, v in self.readiness.outlet_regions().items()}
        from .opsdata import short_name
        short: dict[str, str] = {}                # PnL sheets use the short name ('AIR DINGIN' for 'PADANG - AIR DINGIN')
        for k, v in list(master.items()) + list(mapping.items()):
            if v:
                short.setdefault(short_name(k), v)
        region_of = lambda name: mapping.get(okey(name)) or master.get(okey(name)) or short.get(short_name(name))  # noqa: E731
        with self.store._lock:
            try:
                orgs = {r[0]: {"spv": r[1], "acm": r[2], "brand": r[3]}
                        for r in self.store._conn.execute("SELECT name, spv, acm, brand FROM outlet_org").fetchall()}
            except sqlite3.OperationalError:          # no shelver in this process yet (table not created)
                orgs = {}
        org = lambda name: orgs.get(short_name(name), {})  # noqa: E731
        std, changed = ops.sick_standard(self.store)
        conn = self._conn()
        try:
            health = ops.health_rows(conn, std, org)
            self.store.set_setting("healthSummary", ops.health_summary(health) if health else None)
            self.store.set_setting("healthRows", [
                {"outlet": h["outlet"], "key": h["key"], "region": region_of(h["name"]), "acm": h.get("acm"),
                 "spv": h.get("spv"), "brand": h["brand"], "period": h["period"], "to": h["to"], "score": h["score"],
                 "status": h["status"], "zones": [s["zone"] for s in h["sides"]],
                 "values": [s["value"] for s in h["sides"]], "sheetStatus": h.get("sheetStatus"),
                 "lastInput": h.get("lastInput"), "staleDays": h.get("staleDays")}
                for h in sorted(health, key=lambda h: h["score"])])
            return (ops.resto_sakit(health, std, changed, region_of, lambda *a, **k: self._problem(*a, R=R, **k))
                    + ops.proyeksi_target(conn, std, region_of, lambda *a, **k: self._problem(*a, **k), R)
                    + ops.stok_menumpuk(conn, region_of, lambda *a, **k: self._problem(*a, **k), R))
        finally:
            conn.close()

    def _moments(self, R: dict[str, float]) -> list[dict[str, Any]]:
        if self.profiles and self.casefiles:
            return self._region_moments(R)
        t = self.today()
        out = []
        for m in moments(t, t + timedelta(days=int(R["momentDays"]))):
            if m["weight"] < R["momentMinWeight"]:
                continue
            out.append(self._problem("peluang_momen", f"momen:{m['key']}", None, 0, R, severity="info",
                                     title=f"Peluang · {m['label']} ({fmt_date(m['start'].isoformat())})",
                                     summary=f"{(m['start'] - t).days} hari lagi{' (tanggal perkiraan)' if m['estimate'] else ''} — "
                                             "siapkan program sebelum momen ini.",
                                     impact=0, evidence={"moment": m["label"], "date": m["start"].isoformat(),
                                                         "estimate": m["estimate"]}))
        return out

    def _region_moments(self, R: dict[str, float]) -> list[dict[str, Any]]:
        """M9 jalur otomatis: every region gets its own moment signals, weighted by its profile (Natal strong in Manado,
        Ramadan strong in Muslim-majority regions). Big moments are prepared 60 days ahead, small ones 21 days."""
        t = self.today()
        regions = sorted({r["region"] for r in (self.readiness.cached().get("regions") or [])}) if self.readiness else []
        out = []
        for region in regions:
            for m in self.profiles.weighted_moments(region, t, t + timedelta(days=int(R["momentLeadBig"]) + 1)):
                if m["weight"] < R["momentMinWeight"] or m["kind"] == "gajian":
                    continue
                lead = int(R["momentLeadBig"] if m["weight"] >= R["momentBigWeight"] else R["momentLeadSmall"])
                days_left = (m["start"] - t).days
                if days_left > lead or days_left < 0:
                    continue
                f = m["factor"]
                why = (f" · {'lebih kuat' if f['value'] > 1 else 'lebih lemah'} di {region} ×{f['value']:g} ({f['source']})"
                       if f["value"] != 1 else "")
                big = m["weight"] >= R["momentBigWeight"]
                out.append(self._problem(
                    "peluang_momen", f"momen:{okey(region)}:{m['key']}", region, 0, R, severity="sedang" if big else "rendah",
                    title=f"Momen · {m['label']} di {region} ({fmt_date(m['start'].isoformat())})",
                    summary=f"{days_left} hari lagi{' (tanggal perkiraan)' if m['estimate'] else ''}; bobot {m['weight']:g}{why}.",
                    impact=0, evidence={"moment": m["label"], "momentKind": m["kind"], "date": m["start"].isoformat(),
                                        "end": m["end"].isoformat(), "days": (m["end"] - m["start"]).days + 1,
                                        "estimate": m["estimate"], "weight": m["weight"], "factor": f,
                                        "objective": m.get("objective"), "local": bool(m.get("local"))}))
        return out

    @staticmethod
    def _diagnose(outlet: str, src: dict[str, list], x: dict[str, list[float]], win: dict[str, str]) -> dict[str, Any]:
        """Why did this outlet drop? receipts vs ticket, channel, time of day, products (spec M7 §4 Diagnosis)."""
        dr, db = x["r"][1], x["b"][1]
        rec = {"r": 0.0, "b": 0.0}
        bands: dict[str, dict[str, float]] = {}
        for o, h, k, n, s in src["hourly"]:
            if o != outlet:
                continue
            rec[k] += n or 0
            band = next(b for b, lo, hi in HOUR_BANDS if lo <= (h or 0) < hi)
            bands.setdefault(band, {"r": 0.0, "b": 0.0})[k] += s or 0
        d: dict[str, Any] = {}
        if rec["b"]:
            rr, rb = rec["r"] / dr, rec["b"] / db
            tr, tb = x["r"][0] / rec["r"] if rec["r"] else 0, x["b"][0] / rec["b"]
            d["receipts"] = {"perDay": round(rr, 1), "perDayBefore": round(rb, 1), "changePct": pct(rr, rb)}
            d["ticket"] = {"value": round(tr), "valueBefore": round(tb), "changePct": pct(tr, tb)}
            d["mainCause"] = ("jumlah transaksi" if abs(pct(rr, rb) or 0) >= abs(pct(tr, tb) or 0) else "nilai per transaksi")
            d["hours"] = sorted([{"band": b, "changePct": pct(v["r"] / dr, v["b"] / db)} for b, v in bands.items()],
                                key=lambda z: z["changePct"] if z["changePct"] is not None else 0)
        else:
            d["note"] = "Jumlah struk & jam belum tersedia untuk data ini — unggah ulang laporan penjualan (format WIT) agar terbaca."
        ch: dict[str, dict[str, float]] = {}
        for o, c, k, s in src["chan"]:
            if o == outlet:
                ch.setdefault(c, {"r": 0.0, "b": 0.0})[k] += (s or 0) / (dr if k == "r" else db)
        d["channels"] = sorted([{"channel": c, "avgDaily": round(v["r"]), "avgDailyBefore": round(v["b"]),
                                 "changePct": pct(v["r"], v["b"])} for c, v in ch.items()],
                               key=lambda z: z["avgDaily"] - z["avgDailyBefore"])
        pd: dict[str, dict[str, float]] = {}
        for o, p, _, k, s, _ in src["prod"]:
            if o == outlet:
                pd.setdefault(p, {"r": 0.0, "b": 0.0})[k] += (s or 0) / (dr if k == "r" else db)
        drops = sorted(((p, v["r"] - v["b"]) for p, v in pd.items()), key=lambda z: z[1])[:5]
        d["products"] = [{"product": p, "lossPerDay": round(-v)} for p, v in drops if v < 0]
        return d

    def _problem(self, kind: str, scope: str, region: str | None, size: float, R: dict[str, float] | None = None, *,
                 title: str, summary: str, impact: float, evidence: dict[str, Any],
                 diagnosis: dict[str, Any] | None = None, severity: str | None = None) -> dict[str, Any]:
        R = R or self.rules()
        sev = severity or ("tinggi" if size >= R["highPct"] else "sedang" if size >= R["mediumPct"] else "rendah")
        return {"id": f"{kind}:{scope}", "kind": kind, "kindLabel": KIND_LABEL.get(kind, kind), "scope": scope,
                "region": region, "severity": sev, "title": title, "summary": summary, "impact": round(impact or 0),
                "evidence": evidence, "diagnosis": diagnosis or {}}

    def _save(self, found: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
        import json
        now = time.time()
        seen = {p["id"]: p for p in found}
        new, relapsed, closed = [], [], []
        with self.store._lock, self.store._conn:
            cur = {r[0]: json.loads(r[1]) for r in self.store._conn.execute("SELECT id, body FROM problem").fetchall()}
            for pid, p in seen.items():
                old = cur.get(pid)
                hist = (old or {}).get("history", [])
                hist = (hist + [{"at": now, "severity": p["severity"], "summary": p["summary"]}])[-10:]
                if not old:
                    p.update(status="aktif", firstSeen=now, relapses=0)
                    new.append(p)
                elif old["status"] == "selesai":
                    p.update(status="aktif", firstSeen=old["firstSeen"], relapses=old.get("relapses", 0) + 1)
                    relapsed.append(p)
                else:
                    p.update(status="aktif", firstSeen=old["firstSeen"], relapses=old.get("relapses", 0),
                             handledBy=old.get("handledBy"))
                p.update(lastSeen=now, history=hist)
                self.store._conn.execute("INSERT OR REPLACE INTO problem VALUES(?,?,?,?,?,?,?,?,?)",
                                         (pid, p["kind"], p["scope"], p["region"], p["severity"], p["status"],
                                          p["firstSeen"], now, json.dumps(p, ensure_ascii=False)))
            for pid, old in cur.items():
                if pid not in seen and old["status"] == "aktif":
                    old.update(status="selesai", resolvedAt=now)
                    closed.append(old)
                    self.store._conn.execute("UPDATE problem SET status='selesai', body=? WHERE id=?",
                                             (json.dumps(old, ensure_ascii=False), pid))
        return {"new": new, "relapsed": relapsed, "closed": closed}
