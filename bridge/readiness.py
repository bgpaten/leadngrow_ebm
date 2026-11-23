"""M6a-3 — Gerbang kecukupan data per wilayah + Permintaan Data.

An upload never starts a campaign any more. Every time the archive changes (a file is shelved, an API source
syncs, a source is deleted) the gate is evaluated per region from the shelves:

  blocking (needed to start the research cycle, spec §4 T1 / §7 #1)
    outlets   daftar outlet wilayah (master_outlet with region)
    prices    harga per wilayah (price_region)
    hpp       HPP per produk (price_region.hpp > 0)
    sales     penjualan >= 3 bulan (= 90 hari data) for the region's outlets (sales_cover)
  needed later (shown, not blocking)
    promo_calc  contoh perhitungan promo perusahaan (promo_package) — Finance copies its method

Horizon of the plan = months of sales data, max 12. When a region passes the gate for the first time it is
marked ready (the cycle itself — Scout/Strategy — starts in M6b).

Whatever is missing becomes a specific Data Request ("Penjualan Sumbar Agu–Okt 2026", "Tetapkan wilayah untuk 12
outlet"). Requests are kept with open/done status so the Bos sees what was asked and what got fulfilled.

Sales exports (WIT) carry outlet + area but no region. Outlets are matched to regions by name against the outlet
list of the Target sheets; anything else must be assigned by the Bos (per area or per outlet) — never guessed.
"""
from __future__ import annotations

import logging
import math
import re
import time
from datetime import date, timedelta
from typing import Any, Awaitable, Callable

from .db import Store

log = logging.getLogger("bridge.readiness")
Emit = Callable[[dict[str, Any]], Awaitable[None]]

MIN_DAYS = 90            # "3 bulan" penjualan
DAYS_PER_MONTH = 30
MAX_HORIZON = 12
MONTHS_ID = ["Jan", "Feb", "Mar", "Apr", "Mei", "Jun", "Jul", "Agu", "Sep", "Okt", "Nov", "Des"]


def okey(name: Any) -> str:
    """Outlet/area matching key: case and spacing do not matter."""
    return re.sub(r"\s+", " ", str(name or "")).strip().upper()


def month_span(start: date, end: date) -> str:
    """'Agu–Okt 2026' / 'Des 2025–Feb 2026' / 'Okt 2026'."""
    a, b = f"{MONTHS_ID[start.month - 1]}", f"{MONTHS_ID[end.month - 1]}"
    if (start.year, start.month) == (end.year, end.month):
        return f"{a} {end.year}"
    if start.year == end.year:
        return f"{a}–{b} {end.year}"
    return f"{a} {start.year}–{b} {end.year}"


def fmt_date(d: str | None) -> str:
    if not d:
        return "—"
    y, m, dd = d.split("-")
    return f"{int(dd)} {MONTHS_ID[int(m) - 1]} {y}"


class Readiness:
    def __init__(self, store: Store, emit: Emit):
        self.store = store
        self.emit = emit
        self.triggers: Any = None   # for the trigger history entry when a region becomes ready
        self.research: Any = None   # M6b: starts Scout + Strategy for a region that just became ready

    # -------------------------------------------------------------- assignments
    def assignments(self) -> dict[str, dict[str, str]]:
        a = self.store.get_setting("outletRegion") or {}
        return {"areas": dict(a.get("areas") or {}), "outlets": dict(a.get("outlets") or {})}

    def assign(self, region: str, areas: list[str] | None = None, outlets: list[str] | None = None) -> dict[str, Any]:
        """Bos assigns sales outlets to a region, per area (all its outlets) or per outlet. Empty region = unassign."""
        region = region.strip()
        known = {r.lower(): r for r in self.regions()}
        if region and region.lower() not in known:
            raise ValueError(f"wilayah '{region}' belum ada di arsip — unggah sheet Target/COGS wilayah itu dulu")
        region = known.get(region.lower(), region)
        cur = self.assignments()
        for kind, names in (("areas", areas or []), ("outlets", outlets or [])):
            for n in names:
                if region:
                    cur[kind][okey(n)] = region
                else:
                    cur[kind].pop(okey(n), None)
        self.store.set_setting("outletRegion", cur)
        return cur

    def regions(self) -> list[str]:
        """Regions = the ones with an outlet list (Target sheets). A COGS sheet alone does not make a region —
        e.g. 'COGS SBA' is a menu line, not an area (spec §12)."""
        with self.store._lock:
            rows = self.store._conn.execute(
                "SELECT name FROM master_region UNION SELECT DISTINCT region FROM master_outlet WHERE region IS NOT NULL"
            ).fetchall()
        return sorted({r[0] for r in rows if r[0]})

    @staticmethod
    def _mapper(master: list, asg: dict[str, dict[str, str]]):
        """outlet -> region: Target-sheet outlet list (by name), then Bos assignments (outlet beats area)."""
        by_name = {okey(n): r for n, r, _ in master if r}
        area_of = {okey(n): a for n, _, a in master if a}

        def region_for(outlet: str) -> str | None:
            k = okey(outlet)
            return asg["outlets"].get(k) or by_name.get(k) or asg["areas"].get(okey(area_of.get(k)))
        return region_for, area_of

    def sales_outlets(self, region: str) -> list[str]:
        """Outlet names exactly as they appear in the sales shelves, for one region (used by M6b research)."""
        with self.store._lock:
            master = self.store._conn.execute("SELECT name, region, area FROM master_outlet").fetchall()
            names = [r[0] for r in self.store._conn.execute("SELECT DISTINCT outlet FROM sales_cover").fetchall()]
        region_for, _ = self._mapper(master, self.assignments())
        return sorted(n for n in names if region_for(n) == region)

    # ---------------------------------------------------------------- evaluate
    def evaluate(self) -> dict[str, Any]:
        q = lambda sql, *a: self.store._conn.execute(sql, a).fetchall()  # noqa: E731
        with self.store._lock:
            master = q("SELECT name, region, area FROM master_outlet")
            price = {r: (n, h) for r, n, h in q("SELECT region, COUNT(*), SUM(CASE WHEN hpp > 0 THEN 1 ELSE 0 END) "
                                                "FROM price_region GROUP BY region")}
            cover = q("SELECT DISTINCT date, outlet FROM sales_cover")
            promo_calc = q("SELECT COUNT(*), COUNT(DISTINCT promo_id) FROM promo_package")[0]
            region_params = {r: (pct, div) for r, pct, div in q("SELECT name, target_pct, days_divisor FROM master_region")}
        regions = self.regions()
        asg = self.assignments()
        region_for, area_of = self._mapper(master, asg)
        region_outlets: dict[str, set[str]] = {r: set() for r in regions}
        for n, r, _ in master:
            if r:
                region_outlets.setdefault(r, set()).add(okey(n))

        sales_dates: dict[str, set[str]] = {}
        sales_outlets: dict[str, set[str]] = {}
        unassigned: dict[str, dict[str, Any]] = {}
        for d, outlet in cover:
            r = region_for(outlet)
            if r:
                sales_dates.setdefault(r, set()).add(d)
                sales_outlets.setdefault(r, set()).add(okey(outlet))
                region_outlets.setdefault(r, set()).add(okey(outlet))
            else:
                u = unassigned.setdefault(okey(outlet), {"outlet": outlet.strip(), "area": area_of.get(okey(outlet)), "days": 0})
                u["days"] += 1
        all_dates = sorted({d for d, _ in cover})

        prev = {r["region"]: r for r in (self.store.get_setting("readiness") or {}).get("regions") or []}
        out_regions = []
        for r in regions:
            dates = sorted(sales_dates.get(r, set()))
            days = len(dates)
            n_out = len(region_outlets.get(r, set()))
            n_sales_out = len(sales_outlets.get(r, set()))
            n_price, n_hpp = price.get(r, (0, 0))
            months = days / DAYS_PER_MONTH
            checks = [
                {"key": "outlets", "label": "Daftar outlet", "ok": n_out > 0, "blocking": True,
                 "detail": f"{n_out} outlet" if n_out else "belum ada (sheet Target wilayah ini)"},
                {"key": "prices", "label": "Harga per wilayah", "ok": n_price > 0, "blocking": True,
                 "detail": f"{n_price} produk" if n_price else "belum ada (sheet COGS wilayah ini)"},
                {"key": "hpp", "label": "HPP produk", "ok": (n_hpp or 0) > 0, "blocking": True,
                 "detail": f"{n_hpp} produk ber-HPP" if n_hpp else "belum ada (kolom HPP di sheet COGS)"},
                {"key": "sales", "label": "Penjualan ≥ 3 bulan", "ok": days >= MIN_DAYS, "blocking": True,
                 "detail": (f"{days} hari ({fmt_date(dates[0])} – {fmt_date(dates[-1])}) dari {n_sales_out} outlet · "
                            f"≈ {months:.1f} bulan") if days else "belum ada laporan penjualan outlet wilayah ini"},
                {"key": "promo_calc", "label": "Contoh perhitungan promo (Finance)", "ok": promo_calc[0] > 0,
                 "blocking": False, "detail": f"{promo_calc[0]} paket dari {promo_calc[1]} formulir" if promo_calc[0]
                 else "belum ada formulir promo perusahaan"},
            ]
            ready = all(c["ok"] for c in checks if c["blocking"])
            p = prev.get(r) or {}
            out_regions.append({
                "region": r, "ready": ready, "checks": checks,
                "salesDays": days, "salesFrom": dates[0] if dates else None, "salesTo": dates[-1] if dates else None,
                "months": round(months, 1), "horizonMonths": min(MAX_HORIZON, math.floor(months)) if ready else 0,
                "outlets": n_out, "salesOutlets": n_sales_out,
                "targetPct": (region_params.get(r) or (None, None))[0], "daysDivisor": (region_params.get(r) or (None, None))[1],
                "readySince": (p.get("readySince") or time.time()) if ready else None,
            })

        requests = self._requests(out_regions, unassigned)
        state = {
            "evaluatedAt": time.time(),
            "minDays": MIN_DAYS,
            "salesFrom": all_dates[0] if all_dates else None, "salesTo": all_dates[-1] if all_dates else None,
            "regions": out_regions,
            "unassigned": {"count": len(unassigned), "days": sum(u["days"] for u in unassigned.values()),
                           "areas": sorted({u["area"] for u in unassigned.values() if u["area"]}),
                           "outlets": sorted(unassigned.values(), key=lambda u: (u["area"] or "", u["outlet"]))[:300]},
            "assignments": asg,
            "requests": requests,
        }
        self.store.set_setting("readiness", state)
        return state

    def _requests(self, regions: list[dict[str, Any]], unassigned: dict[str, Any]) -> list[dict[str, Any]]:
        need: dict[str, dict[str, Any]] = {}
        for r in regions:
            name = r["region"]
            c = {x["key"]: x for x in r["checks"]}
            if not c["outlets"]["ok"]:
                need[f"{name}:outlets"] = {"region": name, "kind": "outlets",
                                           "text": f"Daftar outlet {name}: unggah sheet Target {name} (nama outlet per wilayah)."}
            if not c["prices"]["ok"] or not c["hpp"]["ok"]:
                need[f"{name}:cogs"] = {"region": name, "kind": "cogs",
                                        "text": f"Harga & HPP {name}: unggah sheet COGS {name} (daftar produk, HPP, harga resto)."}
            if not c["sales"]["ok"]:
                missing = MIN_DAYS - r["salesDays"]
                if r["salesFrom"]:
                    end = date.fromisoformat(r["salesFrom"]) - timedelta(days=1)
                    start = end - timedelta(days=missing - 1)
                    text = (f"Penjualan {name} {month_span(start, end)}: data baru {r['salesDays']} hari "
                            f"(mulai {fmt_date(r['salesFrom'])}); butuh {MIN_DAYS} hari — unggah laporan penjualan "
                            f"{fmt_date(start.isoformat())} – {fmt_date(end.isoformat())} untuk outlet {name}.")
                else:
                    text = f"Penjualan {name}: belum ada; unggah laporan penjualan minimal 3 bulan terakhir untuk outlet {name}."
                need[f"{name}:sales"] = {"region": name, "kind": "sales", "text": text, "missingDays": missing}
        if unassigned:
            areas = sorted({u["area"] for u in unassigned.values() if u["area"]})
            need["*:assign"] = {"region": None, "kind": "assign",
                                "text": (f"Tetapkan wilayah untuk {len(unassigned)} outlet di laporan penjualan yang tidak ada di "
                                         f"sheet Target ({len(areas)} area: {', '.join(areas[:6])}{'…' if len(areas) > 6 else ''}).")}

        now = time.time()
        saved = {x["id"]: x for x in self.store.get_setting("dataRequests") or []}
        for rid, body in need.items():
            cur = saved.get(rid)
            if cur and cur["status"] == "open":
                cur.update(body)                         # same request, refreshed numbers
            else:
                saved[rid] = {"id": rid, **body, "status": "open", "createdAt": now, "doneAt": None}
        for rid, cur in saved.items():
            if rid not in need and cur["status"] == "open":
                cur.update(status="done", doneAt=now)
        items = sorted(saved.values(), key=lambda x: (x["status"] != "open", -(x["doneAt"] or x["createdAt"])))
        items = [x for x in items if x["status"] == "open"] + [x for x in items if x["status"] == "done"][:30]
        self.store.set_setting("dataRequests", items)
        return items

    # ---------------------------------------------------------- async wrapper
    async def refresh(self, reason: str = "") -> dict[str, Any]:
        import asyncio
        before = self.store.get_setting("readiness") or {}
        was_ready = {r["region"] for r in before.get("regions") or [] if r.get("ready")}
        open_before = {x["id"] for x in before.get("requests") or [] if x["status"] == "open"}
        state = await asyncio.to_thread(self.evaluate)
        await self.emit({"type": "readiness.updated", "readiness": state})
        for r in state["regions"]:
            if r["ready"] and r["region"] not in was_ready:
                text = (f"Data {r['region']} cukup — {r['salesDays']} hari penjualan, horizon rencana "
                        f"{r['horizonMonths']} bulan. Siklus riset siap dimulai (Scout).")
                await self.emit({"type": "log", "tone": "ok", "text": f"readiness  {text}"})
                if self.triggers:
                    await self.triggers._record("readiness", f"data cukup · {r['region']}", None, text)
                if self.research:
                    self.research.start(r["region"], "auto")
        new = [x for x in state["requests"] if x["status"] == "open" and x["id"] not in open_before]
        for x in new:
            await self.emit({"type": "log", "tone": "warn", "text": f"permintaan data  {x['text']}"})
        if reason:
            log.info("readiness after %s: %s", reason,
                     ", ".join(f"{r['region']}={'siap' if r['ready'] else 'belum'}" for r in state["regions"]) or "kosong")
        return state

    def cached(self) -> dict[str, Any]:
        return self.store.get_setting("readiness") or {}
