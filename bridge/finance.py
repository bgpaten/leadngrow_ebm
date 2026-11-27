"""M6c — Finance memakai metode perusahaan (spec §10) + antrean persetujuan Bos per kampanye.

Finance never invents a formula. It learns the method from the company's own promo forms in the archive
(promo_package): the margin cut is measured from the forms (margin setelah promo ÷ margin), and the method is
re-applied to every archived package to show it reproduces the forms ("metode cocok 26/26 paket"). No promo form in
the archive -> the campaign stops at Finance with a Data Request.

Per campaign of a Rencana Program (the SKUs of a campaign form one package, like the company's combos):
  §10.1 per item: ex = inc ÷ 1,1 · margin = ex − HPP · slashing = margin × potongan · after = ex − slashing
        package: Σ after × 1,1 -> rounded to the NEAREST Rp500 (decision #21); the Bos may adjust the final price,
        both numbers are kept. Profit = (harga ÷ 1,1 − Σ HPP) ÷ (harga ÷ 1,1).
  §10.2 per outlet: rata-rata omset harian = penjualan ÷ jumlah hari data (last 30 days of data) · target omset =
        rata-rata × % target wilayah · target paket = target omset ÷ harga promo · profit = target omset × profit%
        · total 30 hari = Σ × 30.
  §10.3 budget media: the region's latest budget sheet (qty × harga), compared with the expected profit.
Guard (§10.5): package profit must be >= the lowest profit approved in the archive's forms, else the campaign
goes back to Strategi. Missing HPP/harga for a SKU -> waits for data (see Kebutuhan HPP), never guessed.

Campaign status flow: menunggu_finance -> menunggu_data | kembali_ke_strategi | menunggu_bos
                      -> disetujui | revisi | ditolak (Bos, per campaign, queue ordered by nearest action date).
"""
from __future__ import annotations

import asyncio
import json
import logging
import math
import sqlite3
import statistics
import time
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Awaitable, Callable

from .db import Store
from .readiness import fmt_date, okey, short

log = logging.getLogger("bridge.finance")
Emit = Callable[[dict[str, Any]], Awaitable[None]]

PB1 = 0.10
TARGET_DAYS = 30            # basis for "rata-rata omset harian" and the 30-day total
OPEN = {"menunggu_finance", "menunggu_data", "kembali_ke_strategi", "menunggu_bos"}
DECIDED = {"disetujui", "revisi", "ditolak", "selesai"}


def round500(x: float) -> int:
    return int(math.floor(x / 500 + 0.5) * 500)


def calc_package(items: list[dict[str, Any]], cut: float) -> dict[str, Any]:
    """Company method §10.1 for one package. items: [{name, price_inc, hpp}] (1 of each)."""
    rows, after_sum, hpp_sum, normal = [], 0.0, 0.0, 0.0
    for it in items:
        inc, hpp = float(it["price_inc"]), float(it["hpp"])
        ex = inc / (1 + PB1)
        margin = ex - hpp
        slashing = margin * cut
        after = ex - slashing
        rows.append({"name": it["name"], "priceInc": inc, "priceEx": round(ex, 2), "hpp": hpp, "margin": round(margin, 2),
                     "marginAfter": round(margin - slashing, 2), "slashing": round(slashing, 2), "priceAfter": round(after, 2),
                     "profitPct": round((after - hpp) / after * 100, 2) if after else None})
        after_sum += after
        hpp_sum += hpp
        normal += inc
    in_tax = after_sum * (1 + PB1)
    price = round500(in_tax)
    return {"items": rows, "sumAfterEx": round(after_sum, 2), "inTax": round(in_tax, 2), "price": price,
            "roundingDelta": round(price - in_tax, 2), "hppSum": round(hpp_sum, 2), "normalPrice": round(normal, 2),
            **profit_of(price, hpp_sum, normal)}


def profit_of(price: float, hpp_sum: float, normal: float) -> dict[str, Any]:
    ex = price / (1 + PB1)
    return {"profitPct": round((ex - hpp_sum) / ex * 100, 2) if ex else None,
            "savingPct": round((normal - price) / normal * 100, 1) if normal else None}


class Finance:
    def __init__(self, store: Store, emit: Emit, research: Any, readiness: Any):
        self.store = store
        self.emit = emit
        self.research = research
        self.readiness = readiness
        self._lock = asyncio.Lock()
        self.design: Any = None     # M6d: banners for campaigns that reach the Bos

    # ------------------------------------------------------------- the method
    def method(self) -> dict[str, Any]:
        """Learn the margin cut from the company's forms and prove it reproduces them."""
        with self.store._lock:
            rows = self.store._conn.execute(
                "SELECT promo_id, package, items, price_in_tax, profit_pct, sheet FROM promo_package").fetchall()
            forms = self.store._conn.execute("SELECT id, region, title, period, approvers FROM promo_form").fetchall()
        if not rows:
            return {"ok": False, "reason": "belum ada contoh perhitungan promo (formulir promo perusahaan) di arsip"}
        cuts = []
        for _, _, items, _, _, _ in rows:
            for it in json.loads(items or "[]"):
                ex = (it.get("price_inc") or 0) / (1 + PB1)
                m = ex - (it.get("hpp") or 0)
                if it.get("margin_after") is not None and m > 0:
                    cuts.append(round(1 - it["margin_after"] / m, 4))
        if not cuts:
            return {"ok": False, "reason": "formulir promo di arsip tidak memuat kolom margin setelah promo"}
        cut = statistics.median(cuts)
        same = sum(1 for c in cuts if abs(c - cut) < 0.005)
        checked = matched = 0
        for _, _, items, in_tax, _, _ in rows:
            its = json.loads(items or "[]")
            if in_tax is None or not its or any(i.get("price_inc") is None or i.get("hpp") is None for i in its):
                continue
            checked += 1
            got = calc_package([{"name": i["name"], "price_inc": i["price_inc"], "hpp": i["hpp"]} for i in its], cut)
            matched += abs(got["inTax"] - in_tax) <= 1
        profits = [p for *_, p, _ in rows if p is not None and p > 0]
        approvers = []
        for f in forms:
            try:
                approvers = json.loads(f[4] or "[]") or approvers
            except ValueError:
                pass
        return {"ok": True, "cutPct": round(cut * 100, 2), "cutSamples": len(cuts), "cutAgree": same,
                "packagesChecked": checked, "packagesMatched": matched, "rounding": "Rp500 terdekat, Bos boleh menyesuaikan",
                "minProfitPct": round(min(profits), 2) if profits else None,
                "forms": [{"id": f[0], "region": f[1], "title": f[2], "period": f[3]} for f in forms],
                "approvers": approvers}

    # ----------------------------------------------------------------- inputs
    def _prices(self, region: str) -> dict[str, tuple[str, float, float, str | None, int | None]]:
        """okey(product) -> (product, hpp, price_inc, sheet, row_no); later rows (newer uploads) win. HPP and the selling
        price may come from different files (COGS sheet + menu price list): each takes its newest value, joined per product."""
        with self.store._lock:
            rows = self.store._conn.execute(
                "SELECT product, hpp, price_inc, sheet, row_no FROM price_region WHERE region=? AND (hpp > 0 OR price_inc > 0) "
                "ORDER BY valid_from, rowid", (region,)).fetchall()
        hpp: dict[str, tuple[str, float]] = {}
        price: dict[str, tuple[str, float, str | None, int | None]] = {}
        for p, h, inc, sh, rn in rows:
            if h and h > 0:
                hpp[okey(p)] = (p, h)
            if inc and inc > 0:
                price[okey(p)] = (p, inc, sh, rn)
        out = {}
        for k, (p, inc, sh, rn) in price.items():
            # 'X TA' = take-away version of X (same recipe): without its own HPP it uses X's
            base = k[:-3].strip() if k.endswith(" TA") else None
            got = hpp.get(k) or (hpp.get(base) if base else None)
            if got:
                out[k] = (p, got[1], inc, sh, rn)
                out.setdefault(okey(short(p)), (p, got[1], inc, sh, rn))
        return out

    def _region_params(self, region: str) -> tuple[float | None, float | None]:
        with self.store._lock:
            r = self.store._conn.execute("SELECT target_pct, days_divisor FROM master_region WHERE name=?",
                                         (region,)).fetchone()
        return (r[0], r[1]) if r else (None, None)

    def _budget(self, region: str) -> dict[str, Any] | None:
        with self.store._lock:
            pid = self.store._conn.execute(
                "SELECT b.promo_id FROM promo_budget b WHERE b.region=? ORDER BY b.rowid DESC LIMIT 1", (region,)).fetchone()
            if not pid:
                return None
            rows = self.store._conn.execute(
                "SELECT category, item, qty, price, total, sheet, row_no FROM promo_budget WHERE promo_id=? AND region=? "
                "ORDER BY row_no", (pid[0], region)).fetchall()
        items = [{"category": c, "item": i, "qty": q, "price": p, "total": t if t is not None else (q or 0) * (p or 0),
                  "source": f"{sh} baris {rn}"} for c, i, q, p, t, sh, rn in rows]
        return {"fromPromo": pid[0], "items": items, "total": round(sum(i["total"] or 0 for i in items))}

    def _outlet_sales(self, region: str, outlets: list[str]) -> tuple[list[dict[str, Any]], str | None, str | None]:
        names = {okey(n): n for n in self.readiness.sales_outlets(region)}
        raw = [names[okey(o)] for o in outlets if okey(o) in names]
        if not raw:
            return [], None, None
        conn = sqlite3.connect(Path(self.store.path).resolve().as_uri() + "?mode=ro", uri=True, check_same_thread=False)
        try:
            ph = ",".join("?" * len(raw))
            end = conn.execute(f"SELECT MAX(date) FROM sales_cover WHERE outlet IN ({ph})", raw).fetchone()[0]
            start = (date.fromisoformat(end) - timedelta(days=TARGET_DAYS - 1)).isoformat()
            rows = conn.execute(f"SELECT outlet, SUM(sales), COUNT(DISTINCT date) FROM sales_effective "
                                f"WHERE outlet IN ({ph}) AND date >= ? GROUP BY outlet", [*raw, start]).fetchall()
        finally:
            conn.close()
        return [{"outlet": o.strip(), "sales": s or 0, "days": d} for o, s, d in rows], start, end

    # -------------------------------------------------------------- calculate
    def calc_campaign(self, c: dict[str, Any], method: dict[str, Any] | None = None) -> dict[str, Any]:
        region = c["region"]
        method = method or self.method()
        fin: dict[str, Any] = {"at": time.time(), "method": {k: method.get(k) for k in (
            "cutPct", "cutSamples", "cutAgree", "packagesChecked", "packagesMatched", "rounding", "minProfitPct")},
            "missing": [], "warnings": []}
        if not method["ok"]:
            fin.update(status="menunggu_data", missing=[{"kind": "promo_calc", "text": method["reason"]}])
            return fin
        prices = self._prices(region)
        items, sources = [], []
        for s in c["skus"]:
            hit = prices.get(okey(s["product"])) or prices.get(okey(short(s["product"])))
            if not hit:
                fin["missing"].append({"kind": "hpp", "product": s["product"], "candidate": s.get("priceCandidate"),
                                       "text": f"HPP & harga {region} untuk {s['product']}"})
                continue
            items.append({"name": s["product"], "price_inc": hit[2], "hpp": hit[1]})
            sources.append({"product": s["product"], "priceRow": hit[0], "source": f"{hit[3]} baris {hit[4]}" if hit[3] else "arsip"})
        target_pct, divisor = self._region_params(region)
        if target_pct is None:
            fin["missing"].append({"kind": "target_pct", "text": f"% target promo {region} (sheet Target {region})"})
        if fin["missing"]:
            fin["status"] = "menunggu_data"
            return fin
        pkg = calc_package(items, method["cutPct"] / 100)
        pkg["sources"] = sources
        fin["package"] = pkg
        fin["status"] = "menunggu_bos"
        floor = method.get("minProfitPct")
        if floor is not None and pkg["profitPct"] is not None and pkg["profitPct"] < floor:
            fin["status"] = "kembali_ke_strategi"
            fin["warnings"].append(f"Profit paket {pkg['profitPct']:.1f}% di bawah profit terendah yang pernah disetujui "
                                   f"({floor:.1f}%) — kembali ke Strategi.")
        outs, d0, d1 = self._outlet_sales(region, c["outlets"]["list"])
        fin["targets"] = self._targets(outs, target_pct, pkg["price"], pkg["profitPct"], d0, d1, divisor)
        if len(outs) < c["outlets"]["count"]:
            fin["warnings"].append(f"{c['outlets']['count'] - len(outs)} outlet kampanye tanpa data penjualan 30 hari "
                                   "terakhir — tidak diberi target.")
        b = self._budget(region)
        if b:
            b["vsProfit30"] = round(fin["targets"]["profit30"] - b["total"])
            fin["budget"] = b
        else:
            fin["warnings"].append(f"Belum ada sheet Budget {region} di arsip — budget media belum dihitung.")
        return fin

    @staticmethod
    def _targets(outs, target_pct, price, profit_pct, d0, d1, divisor) -> dict[str, Any]:
        rows = []
        for o in sorted(outs, key=lambda x: -x["sales"]):
            avg = o["sales"] / o["days"] if o["days"] else 0
            tgt = avg * target_pct / 100
            rows.append({"outlet": o["outlet"], "sales": round(o["sales"]), "days": o["days"], "avgDaily": round(avg),
                         "targetOmset": round(tgt), "targetPkgs": round(tgt / price, 2) if price else None,
                         "profit": round(tgt * (profit_pct or 0) / 100)})
        omset = sum(r["targetOmset"] for r in rows)
        profit = sum(r["profit"] for r in rows)
        return {"from": d0, "to": d1, "targetPct": target_pct, "sheetDivisor": divisor, "outlets": rows,
                "omsetDaily": omset, "profitDaily": profit, "omset30": omset * TARGET_DAYS, "profit30": profit * TARGET_DAYS,
                "pkgsDaily": round(sum(r["targetPkgs"] or 0 for r in rows), 1)}

    def apply_price(self, fin: dict[str, Any], price: float) -> None:
        """Bos adjustment: keep Finance's price, recompute profit & targets with the final price."""
        pkg = fin["package"]
        pkg["finalPrice"] = price
        pkg.update({f"final{k[0].upper()}{k[1:]}": v for k, v in profit_of(price, pkg["hppSum"], pkg["normalPrice"]).items()})
        t = fin.get("targets")
        if t:
            for r in t["outlets"]:
                r["finalPkgs"] = round(r["targetOmset"] / price, 2)
                r["finalProfit"] = round(r["targetOmset"] * pkg["finalProfitPct"] / 100)
            t["finalProfit30"] = sum(r["finalProfit"] for r in t["outlets"]) * TARGET_DAYS

    # ------------------------------------------------------------ orchestration
    async def run_plan(self, plan_id: str, only_open: bool = True) -> dict[str, Any] | None:
        async with self._lock:
            plan = self.research.get(plan_id)
            if not plan or plan["status"] != "active":
                return None
            method = await asyncio.to_thread(self.method)
            results: dict[str, dict[str, Any]] = {}
            for c in plan["campaigns"]:
                if only_open and c["status"] in DECIDED:
                    continue
                results[c["id"]] = await asyncio.to_thread(self.calc_campaign, c, method)
            if not results:
                return plan

            def apply(p: dict[str, Any]) -> None:
                for c in p["campaigns"]:
                    fin = results.get(c["id"])
                    if fin and not (only_open and c["status"] in DECIDED):   # a Bos decision meanwhile wins
                        c["finance"] = fin
                        c["status"] = fin["status"]
            plan, _ = await asyncio.to_thread(self.research.patch, plan_id, apply)
            if not plan:
                return None
        await self.emit({"type": "plan.updated", "plan": plan})
        if self.design:
            self.design.schedule(plan["id"])
        counts: dict[str, int] = {}
        for c in plan["campaigns"]:
            counts[c["status"]] = counts.get(c["status"], 0) + 1
        await self.emit({"type": "log", "tone": "ok", "text": f"finance  {plan['region']}: " + ", ".join(
            f"{n} {s.replace('_', ' ')}" for s, n in sorted(counts.items()))})
        return plan

    async def refresh(self) -> None:
        """Data changed (HPP uploaded, new forms): re-run campaigns still waiting for Finance or data."""
        for p in self.research.plans():
            if any(c["status"] in OPEN - {"menunggu_bos"} for c in p["campaigns"]):
                await self.run_plan(p["id"])

    def queue(self) -> list[dict[str, Any]]:
        out = []
        for p in self.research.plans():
            for c in p["campaigns"]:
                out.append({**c, "planId": p["id"]})
        rank = {"selesai": 7, "menunggu_bos": 0, "kembali_ke_strategi": 1, "menunggu_data": 2, "menunggu_finance": 3,
                "revisi": 4, "disetujui": 5, "ditolak": 6}
        return sorted(out, key=lambda c: (c["status"] in DECIDED, c["actionDate"], rank.get(c["status"], 9)))

    async def decide(self, cid: str, decision: str, notes: str = "", price: float | None = None,
                     by: str = "Bos") -> dict[str, Any]:
        if decision not in ("approve", "revise", "reject"):
            raise ValueError("decision harus approve / revise / reject")
        async with self._lock:
            plan = next((p for p in self.research.plans() if any(c["id"] == cid for c in p["campaigns"])), None)
            if not plan:
                raise KeyError(cid)
            plan, c = await asyncio.to_thread(self.research.patch, plan["id"],
                                              lambda p: self._decide(p, cid, decision, notes, price, by))
            if not plan:
                raise KeyError(cid)
        await self.emit({"type": "plan.updated", "plan": plan})
        if self.design and decision == "approve":
            self.design.schedule(plan["id"])       # re-compose with the final price (hero image reused)
        txt = {"approve": "disetujui", "revise": "diminta revisi", "reject": "ditolak"}[decision]
        extra = ""
        if decision == "approve":
            fp, pp = c["decision"]["finalPrice"], c["decision"]["financePrice"]
            extra = f" · harga Rp{fp:,.0f}".replace(",", ".") + (f" (Finance Rp{pp:,.0f}, disesuaikan Bos)".replace(",", ".")
                                                                 if fp != pp else "")
        await self.emit({"type": "log", "tone": "ok" if decision == "approve" else "warn",
                         "text": f"bos  {c['name']} ({fmt_date(c['actionDate'])}) {txt}{extra}"})
        return c

    def _decide(self, plan: dict[str, Any], cid: str, decision: str, notes: str, price: float | None,
                by: str) -> dict[str, Any]:
        """Runs inside research.patch on the current plan; raising leaves the plan untouched."""
        c = next((x for x in plan["campaigns"] if x["id"] == cid), None)
        if c is None:
            raise KeyError(cid)
        if c["status"] in DECIDED:
            raise ValueError(f"kampanye sudah diputuskan ({c['status']})")
        fin = c.get("finance") or {}
        if decision == "approve":
            if c["status"] != "menunggu_bos" or not fin.get("package"):
                raise ValueError("hanya kampanye berstatus 'menunggu Bos' (Finance lengkap) yang bisa disetujui")
            final = float(price) if price else fin["package"]["price"]
            if final <= 0:
                raise ValueError("harga harus > 0")
            self.apply_price(fin, final)
        if decision == "revise" and not notes.strip():
            raise ValueError("catatan revisi wajib diisi")
        c["status"] = {"approve": "disetujui", "revise": "revisi", "reject": "ditolak"}[decision]
        c["decision"] = {"decision": decision, "notes": notes.strip(), "by": by, "at": time.time(),
                         "financePrice": (fin.get("package") or {}).get("price"),
                         "finalPrice": (fin.get("package") or {}).get("finalPrice")}
        return c
