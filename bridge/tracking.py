"""M7f — Pengawalan program terpilih sampai tujuan (spec M7 §7).

After the Bos picks a program it is followed every time the Analyst scans (data change + hourly):
  dipilih  -> berjalan (start date reached) -> tercapai | tidak tercapai (period over, judged on data)
  while running: progress vs the goal; behind schedule (≥ 3 data days, < 50% of the way) -> "melenceng" and an
  update proposal for the Bos (add the best alternative, or extend the program). Accepted proposals change the
  program(s) and are logged; the Bos stays the one who decides (spec M6 decision #8).
Goals are measured on the same shelves the problem came from:
  omset per hari (outlet / wilayah / online / produk) · pangsa produk baru · omset bulan ini vs target ·
  4 sisi PnL periode berikutnya · hari persediaan stok.
A program that reaches its goal becomes a **pattern** (realised uplift per program kind) that later program
calculations use instead of the starting assumptions; if the problem comes back, the pattern counts a relapse.
"""
from __future__ import annotations

import json
import logging
import sqlite3
import time
import uuid
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Awaitable, Callable

from .db import Store
from .readiness import okey

log = logging.getLogger("bridge.tracking")
Emit = Callable[[dict[str, Any]], Awaitable[None]]

ACTIVE = ("dipilih", "berjalan", "melenceng")
FINAL = ("tercapai", "tidak tercapai")
MIN_DATA_DAYS = 3
OFF_TRACK = 0.5


def rp(v: float | None) -> str:
    return "-" if v is None else ("-" if v < 0 else "") + "Rp" + f"{abs(round(v)):,}".replace(",", ".")


class Tracker:
    def __init__(self, store: Store, emit: Emit, programs: Any, readiness: Any = None):
        self.store = store
        self.emit = emit
        self.programs = programs
        self.readiness = readiness
        self.today: Callable[[], date] = date.today

    # ------------------------------------------------------------- state
    def proposals(self) -> list[dict[str, Any]]:
        return self.store.get_setting("programProposals") or []

    def patterns(self) -> list[dict[str, Any]]:
        return self.store.get_setting("programPatterns") or []

    def state(self) -> dict[str, Any]:
        return {"proposals": self.proposals()[-60:], "patterns": self.patterns()[-60:]}

    def _put(self, prog: dict[str, Any]) -> None:
        with self.store._lock, self.store._conn:
            r = self.store._conn.execute("SELECT json_extract(body, '$.execution'), json_extract(body, '$.materials') "
                                         "FROM program WHERE id=?", (prog["id"],)).fetchone()
            for i, k in enumerate(("execution", "materials")):   # the Executor's / Materials' parts — never overwrite
                if r and r[i]:
                    prog[k] = json.loads(r[i])
            self.store._conn.execute("UPDATE program SET status=?, body=? WHERE id=?",
                                     (prog["status"], json.dumps(prog, ensure_ascii=False), prog["id"]))

    def _conn(self) -> sqlite3.Connection:
        return sqlite3.connect(Path(self.store.path).resolve().as_uri() + "?mode=ro", uri=True, check_same_thread=False)

    # ----------------------------------------------------------- measure
    def _outlets(self, scope: str, region: str | None) -> list[str]:
        if scope.startswith("outlet:") and self.readiness:
            key = scope.split(":", 1)[1]
            return [n for n in self.readiness.outlet_regions() if okey(n) == key]
        return self.readiness.sales_outlets(region) if self.readiness and region else []

    def _daily(self, conn: sqlite3.Connection, outlets: list[str], d0: str, d1: str, product: str | None = None,
               online: bool = False) -> tuple[float, int]:
        if not outlets:
            return 0.0, 0
        ph = ",".join("?" * len(outlets))
        if not product and not online:            # totals: WIT + the sheets' daily omset (omset_daily)
            s, days = conn.execute(f"SELECT SUM(sales), COUNT(DISTINCT date) FROM omset_daily WHERE outlet IN ({ph}) "
                                   "AND date BETWEEN ? AND ?", [*outlets, d0, d1]).fetchone()
            return ((s or 0) / days if days else 0.0), days
        days = conn.execute(f"SELECT COUNT(DISTINCT date) FROM sales_cover WHERE outlet IN ({ph}) AND date BETWEEN ? AND ?",
                            [*outlets, d0, d1]).fetchone()[0]
        extra, args = "", []
        if product:
            extra, args = " AND product = ?", [product]
        if online:
            extra += " AND (lower(channel) LIKE '%food%' OR lower(channel) LIKE '%grab%' OR lower(channel) LIKE '%shopee%')"
        s = conn.execute(f"SELECT SUM(sales) FROM sales_effective WHERE outlet IN ({ph}) AND date BETWEEN ? AND ?{extra}",
                         [*outlets, d0, d1, *args]).fetchone()[0] or 0
        return (s / days if days else 0.0), days

    def measure(self, prog: dict[str, Any], problem: dict[str, Any] | None) -> dict[str, Any]:
        """-> {status, progressPct, actual, note, dataTo, dataDays, final(bool), achieved(bool)}"""
        e = (problem or {}).get("evidence") or prog.get("problemEvidence") or {}
        pk = (problem or {}).get("kind") or prog.get("problemKind") or prog["problemId"].split(":", 1)[0]
        scope = (problem or {}).get("scope") or prog["problemId"].split(":", 1)[1]
        start, end = prog["start"], prog["end"]
        conn = self._conn()
        try:
            from .shelves import LAST_DATE
            data_to = conn.execute(LAST_DATE).fetchone()[0]
            res: dict[str, Any] = {"dataTo": data_to, "dataDays": 0, "final": False, "achieved": False}
            if pk in ("omset_turun", "online_turun", "produk_lemah", "produk_baru", "ancaman_kompetitor", "peluang_momen", "usulan_chat"):
                outlets = self._outlets(scope, prog.get("region"))
                hi = min(end, data_to) if data_to else end
                if not data_to or data_to < start:
                    return {**res, "note": "menunggu data penjualan periode program"}
                product = e.get("product") if pk in ("produk_lemah", "produk_baru") else None
                actual, days = self._daily(conn, outlets, start, hi, product, online=pk == "online_turun")
                res.update(dataDays=days, actual=round(actual))
                if pk == "produk_baru":
                    region_daily, _ = self._daily(conn, outlets, start, hi)
                    share = actual / region_daily * 100 if region_daily else 0
                    res.update(actual=round(share, 2), unit="%", progressPct=round(min(100.0, share / 1.0 * 100), 1),
                               target=1.0, baseline=e.get("sharePct"))
                    res["achieved"] = share >= 1.0
                else:
                    base = prog["goal"].get("baseline") or e.get("avgDaily") or 0
                    tgt = prog["goal"].get("target") or e.get("avgDailyBefore") or base * 1.1
                    if pk == "ancaman_kompetitor":
                        tgt = base * 1.0                    # hold the line against the competitor promo
                    span = tgt - base
                    prog_pct = 100.0 if span <= 0 and actual >= tgt else ((actual - base) / span * 100 if span > 0 else 0.0)
                    res.update(baseline=round(base), target=round(tgt), progressPct=round(max(-100.0, min(150.0, prog_pct)), 1))
                    res["achieved"] = actual >= tgt * 0.98
                res["final"] = data_to >= end
                return res
            if pk == "target_bulanan":
                outlets = self._outlets(scope.rsplit(":", 1)[0], prog.get("region"))
                month = e.get("month")
                if not month or not data_to or data_to[:7] < month:
                    return {**res, "note": "menunggu data bulan target"}
                m0 = f"{month}-01"
                m_end = (date.fromisoformat(m0).replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
                hi = min(data_to, m_end.isoformat())
                ph = ",".join("?" * len(outlets)) or "''"
                mtd = conn.execute(f"SELECT SUM(sales) FROM omset_daily WHERE outlet IN ({ph}) AND date BETWEEN ? AND ?",
                                   [*outlets, m0, hi]).fetchone()[0] or 0
                done = (date.fromisoformat(hi) - date.fromisoformat(m0)).days + 1
                left = (m_end - date.fromisoformat(hi)).days
                proj = mtd + (mtd / done if done else 0) * left
                tgt = e.get("target") or 1
                res.update(actual=round(proj), target=round(tgt), baseline=e.get("projection"), dataDays=done,
                           progressPct=round(proj / tgt * 100, 1), note=f"s.d. {hi}: {rp(mtd)}; proyeksi {rp(proj)}")
                res["final"] = data_to >= m_end.isoformat()
                res["achieved"] = (mtd if res["final"] else proj) >= tgt
                return res
            if pk == "resto_sakit":
                from .analyst_ops import health_rows, sick_standard
                std, _ = sick_standard(self.store)
                mine = next((h for h in health_rows(conn, std, lambda _n: {}) if h["key"] == (e.get("key") or okey(e.get("outlet", "")))), None)
                if not mine or mine["to"] <= start:
                    return {**res, "note": "menunggu PnL simulasi sesudah program dimulai"}
                base = e.get("score") or 0
                goal = std["sehatPct"]
                bad = {s["side"] for s in e.get("sides", []) if s["bad"]}
                fixed = [s["label"] for s in mine["sides"] if s["side"] in bad and not s["bad"]]
                res.update(dataTo=mine["to"], actual=mine["score"], target=goal, baseline=base,
                           progressPct=round(max(0.0, (mine["score"] - base) / max(1e-9, goal - base)) * 100, 1),
                           final=mine["to"] >= end or mine["status"] == "SEHAT", achieved=mine["status"] == "SEHAT",
                           note=(f"PnL {mine['period']} s.d. {mine['to']}: capaian {mine['score']:g}% ({mine['status']})"
                                 + (f"; sudah hijau/putih: {', '.join(fixed)}" if fixed else "")))
                return res
            if pk == "stok_menumpuk":
                loc = e.get("location")
                last = conn.execute("SELECT MAX(date) FROM stock_snapshot WHERE location=?", (loc,)).fetchone()[0]
                if not last or last < start:
                    return {**res, "note": "menunggu data stok sesudah program dimulai"}
                items = {x["item"]: x for x in (e.get("items") or []) + (e.get("expiring") or [])}
                rows = conn.execute("SELECT item, qty FROM stock_snapshot WHERE location=? AND date=?", (loc, last)).fetchall()
                ok = 0
                for item, qty in rows:
                    if item in items:
                        use = items[item].get("usagePerDay") or 0
                        if (use and qty / use <= (e.get("limitDays") or 14)) or qty <= 0:
                            ok += 1
                total = max(1, len([i for i in items if i in {r[0] for r in rows}]) or len(items))
                res.update(progressPct=round(ok / total * 100, 1), final=last >= end, achieved=ok >= total,
                           note=f"stok {last}: {ok} dari {total} item normal")
                return res
        finally:
            conn.close()
        return {**{"dataTo": None, "final": False, "achieved": False}, "note": "jenis masalah ini belum dipantau"}

    # ------------------------------------------------------------ update
    def update(self, problems: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
        """Called after each Analyst scan (in a worker thread)."""
        by_id = {p["id"]: p for p in problems}
        today = self.today().isoformat()
        changes: dict[str, list[dict[str, Any]]] = {"started": [], "offtrack": [], "achieved": [], "failed": [], "relapsed": []}
        for prog in self.programs.list_programs(include_old=True):
            st = prog["status"]
            prob = by_id.get(prog["problemId"])
            if st == "tercapai" and prob and prob["status"] == "aktif" and prob.get("relapses", 0) > prog.get("relapsesSeen", 0):
                prog["relapsesSeen"] = prob["relapses"]
                self._relapse(prog)
                changes["relapsed"].append(prog)
                self._put(prog)
                continue
            if st not in ACTIVE:
                continue
            if prob:                                     # keep the evidence the goal was set against
                prog.setdefault("problemEvidence", prob.get("evidence"))
                prog.setdefault("problemKind", prob.get("kind"))
            if today < prog["start"]:
                continue
            m = self.measure(prog, prob)
            prog["tracking"] = {**m, "at": time.time()}
            hist = prog.setdefault("trackingHistory", [])
            if not hist or hist[-1].get("progressPct") != m.get("progressPct") or hist[-1].get("dataTo") != m.get("dataTo"):
                hist.append({"at": time.time(), "dataTo": m.get("dataTo"), "progressPct": m.get("progressPct"), "actual": m.get("actual")})
                del hist[:-30]
            if st == "dipilih":
                prog["status"] = "berjalan"
                changes["started"].append(prog)
            if m.get("final"):
                prog["status"] = "tercapai" if m["achieved"] else "tidak tercapai"
                prog["finishedAt"] = time.time()
                (changes["achieved"] if m["achieved"] else changes["failed"]).append(prog)
                if m["achieved"]:
                    self._pattern(prog, m)
                else:
                    self._propose(prog, "tidak tercapai")
            elif (m.get("dataDays") or 0) >= MIN_DATA_DAYS and m.get("progressPct") is not None:
                behind = m["progressPct"] < OFF_TRACK * 100
                if behind and prog["status"] != "melenceng":
                    prog["status"] = "melenceng"
                    changes["offtrack"].append(prog)
                    self._propose(prog, "melenceng")
                elif not behind and prog["status"] == "melenceng":
                    prog["status"] = "berjalan"
            self._put(prog)
        return changes

    # ------------------------------------------------- proposals & patterns
    def _propose(self, prog: dict[str, Any], why: str) -> None:
        cur = self.proposals()
        if any(p["programId"] == prog["id"] and p["status"] == "open" for p in cur):
            return
        sibs = [p for p in self.programs.list_programs() if p["problemId"] == prog["problemId"] and p["status"] == "tidak dipilih"]
        sibs = sorted([p for p in sibs if p["projection"]["net"] > 0], key=lambda p: -p["projection"]["net"])  # only worth it
        m = prog.get("tracking") or {}
        state = f"progres {m.get('progressPct', '-')}%" + (f"; {m['note']}" if m.get("note") else "")
        if sibs:
            alt = sibs[0]
            prop = {"action": "tambah_alternatif", "altId": alt["id"],
                    "text": f"Program '{prog['title']}' {why} ({state}). Usul: jalankan juga '{alt['title']}' "
                            f"(manfaat bersih {rp(alt['projection']['net'])})."}
        elif why == "melenceng":
            extra = max(3, prog["durationDays"] // 2)
            prop = {"action": "perpanjang", "days": extra,
                    "text": f"Program '{prog['title']}' {why} ({state}). Usul: perpanjang {extra} hari dan naikkan intensitas aksinya."}
        else:
            prop = {"action": "susun_ulang",
                    "text": f"Program '{prog['title']}' {why} ({state}). Analis akan menyusun usulan program baru untuk masalah ini."}
        cur.append({"id": f"UPD-{uuid.uuid4().hex[:6].upper()}", "programId": prog["id"], "problemId": prog["problemId"],
                    "reason": why, "status": "open", "createdAt": time.time(), **prop})
        self.store.set_setting("programProposals", cur)

    def _pattern(self, prog: dict[str, Any], m: dict[str, Any]) -> None:
        pats = self.patterns()
        if any(p["programId"] == prog["id"] for p in pats):
            return
        base, actual = m.get("baseline"), m.get("actual")
        uplift = round((actual - base) / base * 100, 1) if base and actual is not None and m.get("unit") != "%" else None
        pats.append({"id": f"POLA-P-{uuid.uuid4().hex[:5].upper()}", "programId": prog["id"], "kind": prog["kind"],
                     "kindLabel": prog["kindLabel"], "problemKind": prog["problemId"].split(":", 1)[0],
                     "region": prog.get("region"), "upliftPct": uplift, "cost": prog["cost"]["total"],
                     "at": time.time(), "relapses": 0, "title": prog["title"]})
        self.store.set_setting("programPatterns", pats)

    def _relapse(self, prog: dict[str, Any]) -> None:
        pats = self.patterns()
        for p in pats:
            if p["programId"] == prog["id"]:
                p["relapses"] = p.get("relapses", 0) + 1
        self.store.set_setting("programPatterns", pats)

    async def decide(self, pid: str, accept: bool, by: str = "Bos") -> dict[str, Any]:
        cur = self.proposals()
        p = next((x for x in cur if x["id"] == pid), None)
        if not p:
            raise KeyError(pid)
        if p["status"] != "open":
            raise ValueError(f"usulan sudah {p['status']}")
        if accept:
            lead = int(self.programs.params()["leadDays"])
            start = self.today() + timedelta(days=lead)
            if p["action"] == "tambah_alternatif":
                alt = self.programs.get(p["altId"])
                if not alt or alt["status"] not in ("tidak dipilih", "usulan"):
                    raise ValueError("alternatif sudah tidak tersedia")
                alt.update(status="dipilih", start=start.isoformat(),
                           end=(start + timedelta(days=alt["durationDays"] - 1)).isoformat(),
                           decision={"decision": "choose", "notes": f"dari usulan {pid}", "by": by, "at": time.time()})
                self._put(alt)
                if getattr(self.programs, "executor", None):
                    self.programs.executor.start(alt["id"])        # same preparation as a direct pick
            elif p["action"] == "perpanjang":
                prog = self.programs.get(p["programId"])
                if prog and prog["status"] in ACTIVE:
                    prog["end"] = (date.fromisoformat(prog["end"]) + timedelta(days=p["days"])).isoformat()
                    prog["durationDays"] += p["days"]
                    prog.setdefault("updates", []).append({"at": time.time(), "text": f"diperpanjang {p['days']} hari ({pid})"})
                    self._put(prog)
        p.update(status="diterima" if accept else "ditolak", decidedAt=time.time(), decidedBy=by)
        self.store.set_setting("programProposals", cur)
        await self.emit({"type": "programs.updated", "programs": self.programs.state()})
        await self.emit({"type": "log", "tone": "ok" if accept else "info",
                         "text": f"bos  usulan pembaruan {pid} {'diterima' if accept else 'ditolak'}"})
        return p
