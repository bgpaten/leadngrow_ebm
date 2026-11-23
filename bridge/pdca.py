"""M6e — PDCA nyata: hasil kampanye dari laporan penjualan (+ insight sosmed), standar §10.5, Pola, usulan perombakan.

A campaign approved by the Bos is evaluated once its period has ended AND the archive holds sales for both the
campaign period and the comparison period (same length, right before the promo). Missing sales -> Data Request.

Measured from the sales shelves (spec §10.5, §11):
  omset wilayah   average daily omset of all the region's outlets, period vs comparison
  paket promo     WIT has no promo code, so packages are attributed by: package SKUs × campaign outlets × period
                  × discounted lines (Discount > 0). Packages sold = min over the package SKUs of the discounted
                  quantity (1 of each SKU per package); omset paket = packages × final price. A future ERP export with
                  a promo code can replace this attribution.
  per outlet      omset change vs comparison and package achievement vs its daily package target
Standard (editable by the Bos, setting `pdcaStandard`):
  omset wilayah naik (> regionUpliftPct) AND omset paket >= target omset promo
  resto sakit     outlet omset turun > outletDropPct OR capaian paket < minAchievementPct
  berhasil        omset wilayah naik AND omset paket >= target AND tidak ada resto sakit AND profit >= terendah disetujui
Then: berhasil -> Pola (moment, categories, mechanic, saving, channels, result) that Strategi reuses;
      kurang  -> usulan perombakan for the region's next campaign that has not started yet (outlet focus for sick
                 outlets, swap SKUs that did not sell, or switch to reactivation) — the Bos accepts or rejects; an
                 accepted proposal changes the campaign and sends it back through Finance -> Design -> Bos.
Social insights (Meta/TikTok) are shown, never part of the verdict, until the API connector exists.
"""
from __future__ import annotations

import asyncio
import logging
import sqlite3
import time
import uuid
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Awaitable, Callable

from .db import Store
from .readiness import fmt_date, okey, short

log = logging.getLogger("bridge.pdca")
Emit = Callable[[dict[str, Any]], Awaitable[None]]

DEFAULT_STANDARD = {"regionUpliftPct": 0.0, "outletDropPct": 5.0, "minAchievementPct": 50.0, "minCoveragePct": 80.0}
CONNECTORS = [
    {"id": "meta", "name": "Meta Graph Insights (Facebook/Instagram)", "metrics": ["reach", "impressions", "engagement", "clicks"]},
    {"id": "tiktok", "name": "TikTok Business API", "metrics": ["reach", "views", "engagement", "clicks"]},
]


def days(a: str, b: str) -> list[str]:
    d0, d1 = date.fromisoformat(a), date.fromisoformat(b)
    return [(d0 + timedelta(days=i)).isoformat() for i in range((d1 - d0).days + 1)]


class Pdca:
    def __init__(self, store: Store, emit: Emit, research: Any, readiness: Any, finance: Any):
        self.store = store
        self.emit = emit
        self.research = research
        self.readiness = readiness
        self.finance = finance
        self._lock = asyncio.Lock()

    # ----------------------------------------------------------- settings
    def standard(self) -> dict[str, float]:
        return {**DEFAULT_STANDARD, **(self.store.get_setting("pdcaStandard") or {})}

    def set_standard(self, patch: dict[str, float]) -> dict[str, float]:
        cur = self.standard()
        for k, v in patch.items():
            if k not in DEFAULT_STANDARD or v is None:
                continue
            if not -100 <= float(v) <= 1000:
                raise ValueError(f"{k} di luar rentang")
            cur[k] = float(v)
        self.store.set_setting("pdcaStandard", cur)
        return cur

    def patterns(self) -> list[dict[str, Any]]:
        return self.store.get_setting("patterns") or []

    def proposals(self) -> list[dict[str, Any]]:
        return self.store.get_setting("changeProposals") or []

    def connectors(self) -> list[dict[str, Any]]:
        with self.store._lock:
            n, lo, hi = self.store._conn.execute("SELECT COUNT(*), MIN(date), MAX(date) FROM social_insight").fetchone()
        return [{**c, "status": "belum dikonfigurasi", "note": "API belum tersedia — sementara unggah ekspor CSV insight"}
                for c in CONNECTORS] + [{"id": "csv", "name": "Ekspor insight (CSV/XLSX)", "status": "aktif" if n else "kosong",
                                         "rows": n, "dateFrom": lo, "dateTo": hi}]

    def state(self) -> dict[str, Any]:
        return {"standard": self.standard(), "patterns": self.patterns()[-50:], "proposals": self.proposals()[-50:],
                "connectors": self.connectors()}

    # ----------------------------------------------------------- measure
    def _conn(self) -> sqlite3.Connection:
        return sqlite3.connect(Path(self.store.path).resolve().as_uri() + "?mode=ro", uri=True, check_same_thread=False)

    def measure(self, c: dict[str, Any]) -> dict[str, Any]:
        """Measure one approved campaign. Returns {status: 'menunggu_data'|'dievaluasi', ...}."""
        std = self.standard()
        start, end = c["actionDate"], c["endDate"]
        n = len(days(start, end))
        cmp_end = (date.fromisoformat(start) - timedelta(days=1)).isoformat()
        cmp_start = (date.fromisoformat(start) - timedelta(days=n)).isoformat()
        region = c["region"]
        region_outlets = self.readiness.sales_outlets(region)
        by_key = {okey(o): o for o in region_outlets}
        camp = [by_key[okey(o)] for o in c["outlets"]["list"] if okey(o) in by_key]
        out: dict[str, Any] = {"at": time.time(), "period": {"from": start, "to": end, "days": n},
                               "comparison": {"from": cmp_start, "to": cmp_end, "days": n}, "standard": std}
        if not region_outlets or not camp:
            out.update(status="menunggu_data", missing=f"penjualan outlet {region}")
            return out
        conn = self._conn()
        try:
            ph = ",".join("?" * len(region_outlets))
            cov = dict(conn.execute(f"SELECT CASE WHEN date >= ? THEN 'p' ELSE 'c' END, COUNT(DISTINCT date) FROM sales_cover "
                                    f"WHERE outlet IN ({ph}) AND date BETWEEN ? AND ? GROUP BY 1",
                                    [start, *region_outlets, cmp_start, end]).fetchall())
            out["coverage"] = {"period": cov.get("p", 0), "comparison": cov.get("c", 0)}
            need = std["minCoveragePct"] / 100 * n
            if cov.get("p", 0) < need or cov.get("c", 0) < need:
                out.update(status="menunggu_data", missing=(
                    f"laporan penjualan {fmt_date(cmp_start)} – {fmt_date(end)} untuk outlet {region} "
                    f"(periode kampanye {cov.get('p', 0)}/{n} hari, pembanding {cov.get('c', 0)}/{n} hari ada)"))
                return out
            reg = dict(conn.execute(
                f"SELECT CASE WHEN date >= ? THEN 'p' ELSE 'c' END, SUM(sales) / COUNT(DISTINCT date) FROM sales_effective "
                f"WHERE outlet IN ({ph}) AND date BETWEEN ? AND ? GROUP BY 1", [start, *region_outlets, cmp_start, end]).fetchall())
            ph2 = ",".join("?" * len(camp))
            outl = conn.execute(
                f"SELECT outlet, CASE WHEN date >= ? THEN 'p' ELSE 'c' END, SUM(sales), COUNT(DISTINCT date) FROM sales_effective "
                f"WHERE outlet IN ({ph2}) AND date BETWEEN ? AND ? GROUP BY 1, 2", [start, *camp, cmp_start, end]).fetchall()
            skus = [s["product"] for s in c["skus"]]
            ph3 = ",".join("?" * len(skus))
            promo = conn.execute(
                f"SELECT outlet, product, SUM(COALESCE(promo_qty, qty * promo_lines * 1.0 / lines)), "
                f"SUM(promo_qty IS NULL), SUM(qty) FROM sales_effective WHERE outlet IN ({ph2}) AND product IN ({ph3}) "
                f"AND date BETWEEN ? AND ? GROUP BY 1, 2", [*camp, *skus, start, end]).fetchall()
            sku_prev = dict(conn.execute(
                f"SELECT product, SUM(qty) FROM sales_effective WHERE outlet IN ({ph2}) AND product IN ({ph3}) "
                f"AND date BETWEEN ? AND ? GROUP BY 1", [*camp, *skus, cmp_start, cmp_end]).fetchall())
            social = conn.execute(
                "SELECT platform, COUNT(*), SUM(reach), SUM(impressions), SUM(engagement), SUM(clicks) FROM social_insight "
                "WHERE date BETWEEN ? AND ? GROUP BY platform", (start, end)).fetchall()
        finally:
            conn.close()

        fin = c.get("finance") or {}
        pkg = fin.get("package") or {}
        price = pkg.get("finalPrice") or pkg.get("price") or 0
        profit_pct = pkg.get("finalProfitPct") if pkg.get("finalPrice") else pkg.get("profitPct")
        tgt_rows = {okey(t["outlet"]): t for t in (fin.get("targets") or {}).get("outlets") or []}
        estimated = any(r[3] for r in promo)
        per_sku_total: dict[str, float] = {}
        per_outlet_sku: dict[str, dict[str, float]] = {}
        for o, p, q, _, _ in promo:
            per_sku_total[p] = per_sku_total.get(p, 0) + (q or 0)
            per_outlet_sku.setdefault(o, {})[p] = q or 0
        pkgs_total = min((per_sku_total.get(s, 0) for s in skus), default=0)
        pkg_omset = pkgs_total * price
        target_omset = sum(t["targetOmset"] for t in tgt_rows.values()) * n
        rp_, rc = reg.get("p") or 0, reg.get("c") or 0
        uplift = round((rp_ - rc) / rc * 100, 1) if rc else None

        o_p: dict[str, tuple[float, int]] = {}
        o_c: dict[str, tuple[float, int]] = {}
        for o, k, s, d in outl:
            (o_p if k == "p" else o_c)[o] = (s or 0, d or 0)
        outlets = []
        for o in camp:
            sp, dp = o_p.get(o, (0, 0))
            sc, dc = o_c.get(o, (0, 0))
            avg_p, avg_c = (sp / dp if dp else 0), (sc / dc if dc else 0)
            chg = round((avg_p - avg_c) / avg_c * 100, 1) if avg_c else None
            pk = min((per_outlet_sku.get(o, {}).get(s, 0) for s in skus), default=0)
            t = tgt_rows.get(okey(o)) or {}
            tgt_pk = (t.get("finalPkgs") or t.get("targetPkgs") or 0) * n
            ach = round(pk / tgt_pk * 100, 1) if tgt_pk else None
            sick_reasons = []
            if chg is not None and chg < -std["outletDropPct"]:
                sick_reasons.append(f"omset {chg:+g}%")
            if ach is not None and ach < std["minAchievementPct"]:
                sick_reasons.append(f"capaian paket {ach:g}%")
            outlets.append({"outlet": o.strip(), "avgDaily": round(avg_p), "avgDailyBefore": round(avg_c), "changePct": chg,
                            "pkgs": round(pk, 1), "targetPkgs": round(tgt_pk, 1), "achievementPct": ach,
                            "sick": bool(sick_reasons), "reasons": sick_reasons})
        sick = [o for o in outlets if o["sick"]]
        min_profit = (self.finance.method() if self.finance else {}).get("minProfitPct")
        checks = {
            "regionUp": uplift is not None and uplift > std["regionUpliftPct"],
            "packageTarget": target_omset > 0 and pkg_omset >= target_omset,
            "noSickOutlet": not sick,
            "profit": min_profit is None or (profit_pct or 0) >= min_profit,
        }
        out.update(
            status="dievaluasi", success=all(checks.values()), checks=checks,
            region={"avgDaily": round(rp_), "avgDailyBefore": round(rc), "upliftPct": uplift, "outlets": len(region_outlets)},
            package={"price": price, "sold": round(pkgs_total, 1), "omset": round(pkg_omset), "targetOmset": round(target_omset),
                     "achievementPct": round(pkg_omset / target_omset * 100, 1) if target_omset else None,
                     "profitPct": profit_pct, "minProfitPct": min_profit, "estimated": estimated,
                     "skus": [{"product": s, "promoQty": round(per_sku_total.get(s, 0), 1), "qtyBefore": round(sku_prev.get(s) or 0)}
                              for s in skus]},
            outlets=sorted(outlets, key=lambda o: (not o["sick"], o["changePct"] if o["changePct"] is not None else 0)),
            sickOutlets=[o["outlet"] for o in sick],
            social=[{"platform": p or "-", "posts": k, "reach": r, "impressions": i, "engagement": e, "clicks": cl}
                    for p, k, r, i, e, cl in social],
            attribution=("produk paket × outlet kampanye × periode × baris berdiskon"
                         + (" (sebagian diperkirakan dari proporsi baris berdiskon — upload lama)" if estimated else "")),
        )
        return out

    # --------------------------------------------------------- evaluate all
    async def refresh(self) -> list[str]:
        """Evaluate approved campaigns whose period ended. Idempotent; re-run when the archive changes."""
        today = self.research.today().isoformat()
        done: list[str] = []
        async with self._lock:
            for plan in self.research.plans():
                for c in plan["campaigns"]:
                    if c["status"] not in ("disetujui", "selesai") or c["endDate"] >= today:
                        continue
                    prev = c.get("pdca") or {}
                    if prev.get("status") == "dievaluasi" and prev.get("final"):
                        continue
                    res = await asyncio.to_thread(self.measure, c)
                    if res["status"] == "dievaluasi":
                        res["final"] = True
                    await self._store_result(plan["id"], c["id"], res)
                    if res["status"] == "dievaluasi":
                        done.append(c["id"])
                        await self._after(plan["id"], c["id"], res)
        return done

    async def evaluate(self, cid: str) -> dict[str, Any]:
        """Manual re-evaluation (Bos) — also allowed before the period ended (interim reading, not final)."""
        plan = next((p for p in self.research.plans() if any(c["id"] == cid for c in p["campaigns"])), None)
        if not plan:
            raise KeyError(cid)
        c = next(x for x in plan["campaigns"] if x["id"] == cid)
        if c["status"] not in ("disetujui", "selesai"):
            raise ValueError("hanya kampanye yang sudah disetujui yang bisa dievaluasi")
        async with self._lock:
            res = await asyncio.to_thread(self.measure, c)
            res["final"] = res["status"] == "dievaluasi" and c["endDate"] < self.research.today().isoformat()
            await self._store_result(plan["id"], cid, res)
            if res["final"]:
                await self._after(plan["id"], cid, res)
        return res

    async def _store_result(self, plan_id: str, cid: str, res: dict[str, Any]) -> None:
        def apply(p: dict[str, Any]) -> None:
            for c in p["campaigns"]:
                if c["id"] == cid:
                    c["pdca"] = res
                    if res.get("final"):
                        c["status"] = "selesai"
        plan, _ = await asyncio.to_thread(self.research.patch, plan_id, apply)
        if plan:
            await self.emit({"type": "plan.updated", "plan": plan})
        c = next((x for x in (plan or {}).get("campaigns", []) if x["id"] == cid), None)
        if c and res["status"] == "dievaluasi":
            verdict = "BERHASIL" if res["success"] else "belum berhasil"
            await self.emit({"type": "log", "tone": "ok" if res["success"] else "warn", "text": (
                f"pdca  {c['name']}: {verdict} · omset wilayah {res['region']['upliftPct']:+g}% · paket "
                f"{res['package']['achievementPct'] or 0:g}% target · resto sakit {len(res['sickOutlets'])}")})

    # ------------------------------------------------- pattern / proposals
    async def _after(self, plan_id: str, cid: str, res: dict[str, Any]) -> None:
        plan = self.research.get(plan_id)
        c = next(x for x in plan["campaigns"] if x["id"] == cid)
        if res["success"]:
            await self._save_pattern(c, res)
            return
        today = self.research.today().isoformat()
        nxt = next((x for x in sorted(plan["campaigns"], key=lambda x: x["actionDate"])
                    if x["actionDate"] > today and x["id"] != cid and x["status"] not in ("ditolak", "selesai")), None)
        if not nxt:
            await self.emit({"type": "log", "tone": "warn", "text": f"pdca  {c['name']} belum berhasil — tidak ada kampanye "
                                                                     f"{c['region']} berikutnya untuk dirombak (susun ulang rencana)."})
            return
        props = []
        if res["sickOutlets"]:
            props.append({"kind": "outlet_focus", "changes": {"objective": "reactivation", "outlets": res["sickOutlets"]},
                          "text": (f"Fokuskan '{nxt['name']}' ({fmt_date(nxt['actionDate'])}) ke {len(res['sickOutlets'])} resto sakit "
                                   f"dari '{c['name']}': {', '.join(res['sickOutlets'][:5])}{'…' if len(res['sickOutlets']) > 5 else ''} "
                                   "— tujuan reaktivasi.")})
        weak = [s["product"] for s in res["package"]["skus"] if s["promoQty"] < (res["package"]["sold"] or 0) * 1.05 + 1]
        overlap = [s["product"] for s in nxt["skus"] if s["product"] in {x["product"] for x in c["skus"]}]
        if not res["checks"]["packageTarget"] and overlap:
            props.append({"kind": "ganti_sku", "changes": {"dropSkus": overlap},
                          "text": (f"Ganti SKU {', '.join(short(s) for s in overlap)} di '{nxt['name']}': paket yang sama di "
                                   f"'{c['name']}' hanya mencapai {res['package']['achievementPct'] or 0:g}% target omset.")})
        if not res["checks"]["regionUp"] and not res["sickOutlets"] and nxt["objective"] != "reactivation":
            props.append({"kind": "objective", "changes": {"objective": "reactivation"},
                          "text": (f"Ubah tujuan '{nxt['name']}' menjadi reaktivasi: omset {c['region']} selama '{c['name']}' "
                                   f"{res['region']['upliftPct']:+g}% dibanding periode sebelumnya.")})
        if not props:
            return
        cur = self.proposals()
        now = time.time()
        for p in props:
            if any(x["fromCampaign"] == cid and x["kind"] == p["kind"] for x in cur):
                continue
            cur.append({"id": f"CHG-{uuid.uuid4().hex[:6].upper()}", "region": c["region"], "planId": plan_id,
                        "fromCampaign": cid, "targetCampaign": nxt["id"], "targetName": nxt["name"],
                        "status": "open", "createdAt": now, "weakSkus": weak, **p})
        self.store.set_setting("changeProposals", cur)
        await self.emit({"type": "pdca.updated", "pdca": self.state()})
        await self.emit({"type": "log", "tone": "warn", "text": f"strategi  {len(props)} usulan perombakan untuk "
                                                                f"'{nxt['name']}' menunggu Bos"})

    async def _save_pattern(self, c: dict[str, Any], res: dict[str, Any]) -> None:
        pats = self.patterns()
        if any(p["campaignId"] == c["id"] for p in pats):
            return
        pkg = (c.get("finance") or {}).get("package") or {}
        pats.append({
            "id": f"POLA-{uuid.uuid4().hex[:6].upper()}", "campaignId": c["id"], "region": c["region"], "at": time.time(),
            "moment": c["moment"], "momentKind": c["momentKind"], "objective": c["objective"],
            "skus": [s["product"] for s in c["skus"]], "categories": sorted({s.get("category") or "-" for s in c["skus"]}),
            "mechanic": f"paket {len(c['skus'])} item, potong {((c.get('finance') or {}).get('method') or {}).get('cutPct', 30):g}% margin",
            "price": pkg.get("finalPrice") or pkg.get("price"), "savingPct": pkg.get("finalSavingPct") or pkg.get("savingPct"),
            "channels": c.get("channels") or [], "result": {"regionUpliftPct": res["region"]["upliftPct"],
                                                            "achievementPct": res["package"]["achievementPct"],
                                                            "profitPct": res["package"]["profitPct"]},
        })
        self.store.set_setting("patterns", pats)
        await self.emit({"type": "pdca.updated", "pdca": self.state()})
        await self.emit({"type": "log", "tone": "ok", "text": f"pola  disimpan dari '{c['name']}' ({c['moment']}, {c['region']})"})

    async def decide_proposal(self, pid: str, accept: bool, by: str = "Bos") -> dict[str, Any]:
        cur = self.proposals()
        p = next((x for x in cur if x["id"] == pid), None)
        if not p:
            raise KeyError(pid)
        if p["status"] != "open":
            raise ValueError(f"usulan sudah {p['status']}")
        if accept:
            def apply(plan: dict[str, Any]) -> bool:
                c = next((x for x in plan["campaigns"] if x["id"] == p["targetCampaign"]), None)
                if not c or c["status"] in ("selesai", "ditolak") or c["actionDate"] <= self.research.today().isoformat():
                    raise ValueError("kampanye sasaran sudah berjalan/selesai — usulan tidak bisa diterapkan")
                ch = p["changes"]
                if "objective" in ch:
                    c["objective"] = ch["objective"]
                if "outlets" in ch:
                    c["outlets"] = {"mode": "focus", "count": len(ch["outlets"]), "list": ch["outlets"]}
                if "dropSkus" in ch:
                    keep = [s for s in c["skus"] if s["product"] not in ch["dropSkus"]]
                    pool = ((plan.get("insights") or {}).get("pools") or {})
                    used = {s["product"] for s in c["skus"]}
                    repl = [n for n in pool.get("top", []) + pool.get("slow", []) if n not in used and n not in ch["dropSkus"]]
                    by_name = {t["product"]: t for t in plan.get("topProducts") or []}
                    for n in repl[: len(c["skus"]) - len(keep)]:
                        t = by_name.get(n, {})
                        keep.append({"product": n, "category": t.get("category"), "role": "pengganti (PDCA)",
                                     "hasPrice": bool(t.get("hasPrice")), "priceCandidate": t.get("priceCandidate"),
                                     "priceInc": None, "hpp": None,
                                     "evidence": {k: t.get(k) for k in ("qty", "sales", "share", "trendPct")} | {"outlets": None}})
                    c["skus"] = keep or c["skus"]
                c["rationale"] = list(c.get("rationale") or []) + [f"Dirombak setelah PDCA ({p['id']}): {p['text']}"]
                c.pop("finance", None)
                c.pop("design", None)
                c.pop("decision", None)                  # re-submitted to the Bos (decision #8)
                c["status"] = "menunggu_finance"
                return True
            plan, _ = await asyncio.to_thread(self.research.patch, p["planId"], apply)
            if not plan:
                raise ValueError("rencana sudah tidak aktif")
            await self.emit({"type": "plan.updated", "plan": plan})
            if self.finance:
                await self.finance.run_plan(p["planId"])
        p.update(status="diterima" if accept else "ditolak", decidedAt=time.time(), decidedBy=by)
        self.store.set_setting("changeProposals", cur)
        await self.emit({"type": "pdca.updated", "pdca": self.state()})
        await self.emit({"type": "log", "tone": "ok" if accept else "info",
                         "text": f"bos  usulan perombakan {pid} {'diterima — kampanye dihitung ulang' if accept else 'ditolak'}"})
        return p
