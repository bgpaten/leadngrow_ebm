"""M6b — Siklus riset per wilayah: Scout terarah per produk + Strategi menyusun Rencana Program.

Starts automatically when a region passes the readiness gate (M6a-3), or when the Bos asks for a re-plan.
Nothing here invents numbers: every campaign carries the figures it was based on.

  1. Analisis (deterministic, read-only SQLite connection so the office stays responsive)
       sales_effective for the region's outlets -> product ranking (top seller, produk baru, penjualan turun,
       slow-moving), daily trend, weekday pattern, channel mix, outlet trend, seasonality (>= 12 months only).
  2. Scout  — priority products (top + baru + turun/lambat, max 7) -> competitor findings.
       Source order (spec §4 T2): findings already in the archive (< 7 days) -> Hermes web_search.
       No Hermes / no result -> the plan still goes ahead, marked "tanpa data kompetitor".
  3. Strategi — Rencana Program for horizon = readiness horizon (3–12 months): one campaign per month on the
       strongest moment of that month (+ a second one for a big moment), never overlapping a promo that is
       already in the archive (promo_form PERIODE). SKUs come only from the region's sales; a campaign without
       a SKU is not allowed. Optional Hermes pass rewrites names/hooks only; SKUs/dates/outlets stay.

Campaigns wait for Finance (M6c) with status `menunggu_finance`.
"""
from __future__ import annotations

import asyncio
import json
import logging
import re
import sqlite3
import statistics
import threading
import time
import uuid
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Awaitable, Callable

from .db import Store
from .hermes import Hermes, HermesError, extract_json
from .readiness import MONTHS_ID, base_key, fmt_date, is_addon, okey, short

log = logging.getLogger("bridge.research")
Emit = Callable[[dict[str, Any]], Awaitable[None]]

SCHEMA = """
CREATE TABLE IF NOT EXISTS research_plan (id TEXT PRIMARY KEY, region TEXT, status TEXT, created_at REAL, body TEXT);
CREATE INDEX IF NOT EXISTS ix_research_plan ON research_plan(region, status);
CREATE TABLE IF NOT EXISTS competitor_finding (region TEXT, product TEXT, competitor TEXT, item TEXT, price REAL,
  promo TEXT, url TEXT, published TEXT, source TEXT, found_at REAL);
CREATE INDEX IF NOT EXISTS ix_competitor ON competitor_finding(region, product, found_at);
"""

LEAD_DAYS = 7                 # Finance + Desain + Bos need a week before the first action date
SCOUT_TTL = 7 * 24 * 3600     # archive findings younger than this are reused
SCOUT_MAX = 7
SCOUT_CHUNK = 3               # products per Hermes run
ONLINE_RE = re.compile(r"food|grab|gojek|go-|shopee|online|delivery", re.I)
WEEKDAYS = ["Minggu", "Senin", "Selasa", "Rabu", "Kamis", "Jumat", "Sabtu"]
OBJ_LABEL = {"acquisition": "Akuisisi", "bonding": "Bonding", "reactivation": "Reaktivasi"}

# Hijri-calendar dates are estimates (pemerintah menetapkan lewat sidang isbat) — shown as "perkiraan".
VARIABLE = {
    "imlek": {2027: "2027-02-06", 2028: "2028-01-26", 2029: "2029-02-13"},
    "ramadan": {2027: "2027-02-08", 2028: "2028-01-28", 2029: "2029-01-16"},
    "idulfitri": {2027: "2027-03-10", 2028: "2028-02-27", 2029: "2029-02-14"},
    "iduladha": {2027: "2027-05-16", 2028: "2028-05-05", 2029: "2029-04-24"},
}


def _d(s: str) -> date:
    return date.fromisoformat(s)


def moments(start: date, end: date) -> list[dict[str, Any]]:
    """Calendar moments whose action window starts inside [start, end)."""
    out: list[dict[str, Any]] = []

    def add(key, label, s: date, days, weight, objective, est=False, online=False):
        if start <= s < end:
            out.append({"key": f"{key}-{s.isoformat()}", "kind": key, "label": label, "start": s,
                        "end": s + timedelta(days=days - 1), "weight": weight, "objective": objective,
                        "estimate": est, "online": online})

    for y in range(start.year, end.year + 2):
        add("tahun-baru", f"Tahun Baru {y}", date(y, 1, 1) - timedelta(days=3), 7, 7, "acquisition")
        add("valentine", "Valentine", date(y, 2, 10), 5, 3, "bonding")
        add("back-to-school", "Kembali Sekolah", date(y, 7, 13), 7, 4, "acquisition")
        add("hari-anak", "Hari Anak Nasional", date(y, 7, 20), 5, 3, "bonding")
        add("hut-ri", "HUT RI", date(y, 8, 14), 5, 6, "acquisition")
        for m in (9, 10, 11, 12):
            add(f"{m}.{m}", f"Promo {m}.{m}", date(y, m, m), 3, 5 if m == 12 else 4, "acquisition", online=True)
        add("natal", "Natal", date(y, 12, 22), 5, 5, "bonding")
        for m in range(1, 13):
            add("gajian", "Gajian", date(y, m, 25), 7, 1, "reactivation")
        if y in VARIABLE["imlek"]:
            add("imlek", "Imlek", _d(VARIABLE["imlek"][y]) - timedelta(days=2), 5, 3, "bonding", True)
        if y in VARIABLE["ramadan"]:
            add("ramadan", "Ramadan (buka puasa)", _d(VARIABLE["ramadan"][y]), 28, 10, "bonding", True)
        if y in VARIABLE["idulfitri"]:
            add("pasca-lebaran", "Pasca-Lebaran", _d(VARIABLE["idulfitri"][y]) + timedelta(days=7), 7, 8,
                "reactivation", True)
        if y in VARIABLE["iduladha"]:
            add("iduladha", "Idul Adha", _d(VARIABLE["iduladha"][y]) - timedelta(days=2), 5, 5, "bonding", True)
    return sorted(out, key=lambda m: m["start"])


ID_MONTHS = {m.lower(): i + 1 for i, m in enumerate(
    ["januari", "februari", "maret", "april", "mei", "juni", "juli", "agustus", "september", "oktober",
     "november", "desember"])}
ID_MONTHS.update({m.lower(): i + 1 for i, m in enumerate(MONTHS_ID)})
ID_MONTHS.update({"agust": 8, "sept": 9, "okt": 10, "nop": 11, "des": 12})


def parse_period(text: Any) -> tuple[date, date] | None:
    """'16 November – 16 Desember 2026' / '1-15 Des 2026' / '16 Nov 2026 s/d 3 Jan 2027' -> (start, end)."""
    s = str(text or "").lower()
    parts = re.findall(r"(\d{1,2})\s*([a-z]+)?\.?\s*(20\d\d)?", s)
    pts = [(int(d), ID_MONTHS.get(m or ""), int(y) if y else None) for d, m, y in parts
           if (not m or m in ID_MONTHS) and 1 <= int(d) <= 31]
    pts = [p for p in pts if p[1] or p[2] is None][:2]
    if len(pts) < 2:
        return None
    (d1, m1, y1), (d2, m2, y2) = pts
    m1 = m1 or m2
    y2 = y2 or y1
    if not (m1 and m2 and y2):
        return None
    y1 = y1 or (y2 - 1 if m1 > m2 else y2)
    try:
        a, b = date(y1, m1, d1), date(y2, m2, d2)
    except ValueError:
        return None
    return (a, b) if a <= b else None


def pct(new: float, old: float) -> float | None:
    return round((new - old) / old * 100, 1) if old else None


def rp(v: float) -> str:
    return "Rp" + f"{round(v):,}".replace(",", ".")


class Research:
    def __init__(self, store: Store, hermes: Hermes, emit: Emit, readiness: Any, settings: Any = None,
                 pipeline: Any = None):
        self.store = store
        self.hermes = hermes
        self.emit = emit
        self.readiness = readiness
        self.s = settings
        self.pipeline = pipeline
        self.today: Callable[[], date] = lambda: datetime.now(timezone(timedelta(hours=7))).date()
        self.finance: Any = None    # M6c: runs right after a plan is saved
        self._wlock = threading.Lock()  # Finance, Bos and Design all edit campaigns of the same plan
        self.tasks: dict[str, asyncio.Task] = {}
        self.status: dict[str, dict[str, Any]] = {}
        with store._lock, store._conn:
            store._conn.executescript(SCHEMA)

    # ------------------------------------------------------------------ queries
    def plans(self) -> list[dict[str, Any]]:
        with self.store._lock:
            rows = self.store._conn.execute(
                "SELECT body FROM research_plan WHERE status='active' ORDER BY region").fetchall()
        return [self._decorate(json.loads(r[0])) for r in rows]

    def get(self, pid: str) -> dict[str, Any] | None:
        with self.store._lock:
            row = self.store._conn.execute("SELECT body FROM research_plan WHERE id=?", (pid,)).fetchone()
        return self._decorate(json.loads(row[0])) if row else None

    def history(self, region: str) -> list[dict[str, Any]]:
        with self.store._lock:
            rows = self.store._conn.execute("SELECT id, status, created_at FROM research_plan WHERE region=? "
                                            "ORDER BY created_at DESC LIMIT 20", (region,)).fetchall()
        return [{"id": i, "status": s, "createdAt": c} for i, s, c in rows]

    def state(self) -> dict[str, Any]:
        return {"plans": self.plans(), "running": list(self.status.values())}

    def _decorate(self, plan: dict[str, Any]) -> dict[str, Any]:
        """A plan is stale once the archive holds newer sales for its region than the plan was built on."""
        rs = {r["region"]: r for r in (self.readiness.cached().get("regions") or [])}.get(plan["region"]) or {}
        plan["stale"] = bool(rs.get("salesTo") and rs["salesTo"] > (plan["basis"].get("salesTo") or ""))
        return plan

    # -------------------------------------------------------------------- start
    def start(self, region: str, trigger: str = "manual") -> bool:
        """Schedule a research run. False when one is already running for the region."""
        rs = {r["region"].lower(): r for r in (self.readiness.cached().get("regions") or [])}.get(region.lower())
        if not rs:
            raise ValueError(f"wilayah '{region}' tidak dikenal")
        if not rs["ready"]:
            raise ValueError(f"data {rs['region']} belum cukup — lihat Pusat Data → Kecukupan")
        region = rs["region"]
        t = self.tasks.get(region)
        if t and not t.done():
            return False
        self.status[region] = {"region": region, "step": "antre", "trigger": trigger, "startedAt": time.time()}
        self.tasks[region] = asyncio.get_running_loop().create_task(self._run(region, trigger, rs))
        return True

    def resume(self) -> list[str]:
        """On startup: ready regions without an active plan get one (the cycle starts automatically)."""
        have = {p["region"] for p in self.plans()}
        started = []
        for r in self.readiness.cached().get("regions") or []:
            if r["ready"] and r["region"] not in have and self.start(r["region"], "auto"):
                started.append(r["region"])
        return started

    async def wait_idle(self) -> None:
        while any(not t.done() for t in self.tasks.values()):
            await asyncio.gather(*[t for t in self.tasks.values() if not t.done()], return_exceptions=True)

    async def _step(self, region: str, step: str, agent: str | None = None, tool: str | None = None) -> None:
        self.status[region] = {**self.status.get(region, {"region": region}), "step": step}
        await self.emit({"type": "research.status", "region": region, "step": step, "running": True})
        if agent and self.pipeline:
            await self.pipeline._agent(agent, "working", None, tool)

    async def _idle(self, *agents: str) -> None:
        if self.pipeline:
            for a in agents:
                await self.pipeline._agent(a, "idle", None, None)

    async def _run(self, region: str, trigger: str, rs: dict[str, Any]) -> None:
        try:
            await self._step(region, "analisis data", "data", "sales_effective")
            analysis = await asyncio.to_thread(self.analyze, region)
            await self._idle("data")
            await self._step(region, "scout kompetitor", "scout", "hermes:web_search")
            scout = await self.scout(region, analysis)
            await self._idle("scout")
            await self.emit({"type": "archive.fetch", "agentId": "strategi", "what": f"riwayat promo & penjualan {region}"})
            await self._step(region, "menyusun rencana", "strategi", "program_plan")
            plan = await asyncio.to_thread(self.build_plan, region, analysis, scout, rs, trigger)
            await self._polish(plan)
            await asyncio.to_thread(self._save, plan)
            await self._idle("strategi")
            await self.emit({"type": "plan.updated", "plan": self._decorate(plan)})
            if self.finance:
                await self.emit({"type": "archive.fetch", "agentId": "kalkulus", "what": f"harga & HPP {region}"})
                await self._step(region, "finance menghitung", "kalkulus", "company_method")
                await self.finance.run_plan(plan["id"])
                await self._idle("kalkulus")
            n = len(plan["campaigns"])
            first = plan["campaigns"][0]["actionDate"] if n else None
            await self.emit({"type": "log", "tone": "ok", "text": (
                f"strategi  Rencana Program {region} ({plan['basis']['horizonMonths']} bln, "
                f"{fmt_date(plan['window']['start'])} – {fmt_date(plan['window']['end'])}): {n} kampanye"
                + (f", aksi terdekat {fmt_date(first)}" if first else ""))})
        except Exception as exc:  # noqa: BLE001 — a failed run must not kill the bridge
            log.exception("research %s failed", region)
            await self.emit({"type": "log", "tone": "err", "text": f"riset {region} gagal: {exc}"})
            await self._idle("data", "scout", "strategi", "kalkulus")
        finally:
            self.status.pop(region, None)
            await self.emit({"type": "research.status", "region": region, "step": None, "running": False})

    # ----------------------------------------------------------------- analysis
    def analyze(self, region: str) -> dict[str, Any]:
        outlets = self.readiness.sales_outlets(region)
        conn = sqlite3.connect(Path(self.store.path).resolve().as_uri() + "?mode=ro", uri=True, check_same_thread=False)
        try:
            return self._analyze(conn, region, outlets)
        finally:
            conn.close()

    def _analyze(self, conn: sqlite3.Connection, region: str, outlets: list[str]) -> dict[str, Any]:
        if not outlets:
            return {"region": region, "outlets": [], "products": [], "daily": []}
        ph = ",".join("?" * len(outlets))
        daily = conn.execute(f"SELECT date, SUM(sales), SUM(qty) FROM sales_effective WHERE outlet IN ({ph}) "
                             "GROUP BY date ORDER BY date", outlets).fetchall()
        d_end = _d(daily[-1][0])
        d_start = _d(daily[0][0])
        r0 = (d_end - timedelta(days=29)).isoformat()          # last 30 days
        p0 = (d_end - timedelta(days=59)).isoformat()          # the 30 days before
        span = (d_end - d_start).days + 1
        trend_ok = span >= 60
        prod = conn.execute(
            f"""SELECT product, MAX(category), SUM(qty), SUM(sales), MIN(date), MAX(date), COUNT(DISTINCT outlet),
                       SUM(CASE WHEN date >= ? THEN sales ELSE 0 END),
                       SUM(CASE WHEN date >= ? AND date < ? THEN sales ELSE 0 END),
                       SUM(promo_lines), SUM(lines)
                FROM sales_effective WHERE outlet IN ({ph}) GROUP BY product""",
            [r0, p0, r0, *outlets]).fetchall()
        chan = conn.execute(f"SELECT channel, SUM(sales), SUM(qty) FROM sales_effective WHERE outlet IN ({ph}) "
                            "GROUP BY channel ORDER BY 2 DESC", outlets).fetchall()
        outl = conn.execute(
            f"""SELECT outlet, SUM(sales), COUNT(DISTINCT date),
                       SUM(CASE WHEN date >= ? THEN sales ELSE 0 END),
                       SUM(CASE WHEN date >= ? AND date < ? THEN sales ELSE 0 END)
                FROM sales_effective WHERE outlet IN ({ph}) GROUP BY outlet""", [r0, p0, r0, *outlets]).fetchall()
        prices: dict[str, tuple[str, Any, Any]] = {}
        for p, h, inc in conn.execute("SELECT product, hpp, price_inc FROM price_region WHERE region=? ORDER BY valid_from, rowid",
                                      (region,)).fetchall():
            old = prices.get(okey(p), (p, None, None))     # HPP and price may come from different files
            prices[okey(p)] = (p, h if h else old[1], inc if inc else old[2])

        by_base: dict[str, str] = {}
        for k, (p, _, _) in prices.items():
            by_base.setdefault(base_key(p), p)
        n_out = len(outl)
        products = []
        for name, cat, qty, sales, first, last, n_o, recent, prior, promo_l, lines in prod:
            if not sales or sales <= 0 or not qty:
                continue
            avg = sales / qty
            addon = is_addon(name, cat, avg)
            pr = prices.get(okey(name)) or prices.get(okey(short(name)))
            products.append({
                "product": name, "category": cat, "qty": round(qty), "sales": round(sales), "avgPrice": round(avg),
                "firstSeen": first, "lastSeen": last, "outlets": n_o, "outletShare": round(n_o / n_out, 2) if n_out else 0,
                "recent30": round(recent or 0), "prior30": round(prior or 0),
                "trendPct": pct(recent or 0, prior or 0) if trend_ok else None,
                "promoLinePct": round((promo_l or 0) / lines * 100, 1) if lines else 0,
                "addon": addon, "hasPrice": bool(pr),
                "priceCandidate": None if pr else by_base.get(base_key(name)), "hpp": pr[1] if pr else None, "priceInc": pr[2] if pr else None,
            })
        products.sort(key=lambda p: -p["sales"])
        menu = [p for p in products if not p["addon"]]
        total = sum(p["sales"] for p in products)
        for i, p in enumerate(products):
            p["share"] = round(p["sales"] / total * 100, 2) if total else 0

        top = menu[:5]
        new = [p for p in menu if "BARU" in str(p["category"] or "").upper()
               or (span >= 60 and p["firstSeen"] >= r0)][:3]
        prior_total = sum(m["prior30"] for m in menu)
        declining = sorted([p for p in menu if p["trendPct"] is not None and p["trendPct"] <= -15
                            and p["prior30"] >= 0.01 * prior_total],          # ignore tiny items
                           key=lambda p: p["recent30"] - p["prior30"])[:3]
        wide = [p for p in menu if p["outletShare"] >= 0.5 and p not in top]
        cut = statistics.quantiles([p["qty"] for p in wide], n=5)[0] if len(wide) >= 5 else None
        slow = sorted([p for p in wide if cut is not None and p["qty"] <= cut], key=lambda p: p["qty"])[:3]

        # daily pattern
        dsales = {d: s for d, s, _ in daily}
        wd: dict[int, list[float]] = {}
        for d, s, _ in daily:
            wd.setdefault((_d(d).weekday() + 1) % 7, []).append(s)
        wd_avg = {k: statistics.mean(v) for k, v in wd.items()}
        mean_all = statistics.mean(wd_avg.values()) if wd_avg else 0
        weekday = [{"day": WEEKDAYS[k], "idx": round(wd_avg[k] / mean_all * 100) if mean_all else 0}
                   for k in sorted(wd_avg)]
        best = max(weekday, key=lambda w: w["idx"]) if weekday else None
        worst = min(weekday, key=lambda w: w["idx"]) if weekday else None
        rec = sum(s for d, s in dsales.items() if d >= r0)
        pri = sum(s for d, s in dsales.items() if p0 <= d < r0)
        months: dict[str, list[float]] = {}
        for d, s in dsales.items():
            months.setdefault(d[:7], []).append(s)
        monthly = [{"month": m, "sales": round(sum(v)), "days": len(v), "avgDaily": round(sum(v) / len(v))}
                   for m, v in sorted(months.items())]
        season = None
        if span >= 365:
            by_cal: dict[int, list[float]] = {}
            for m in monthly:
                by_cal.setdefault(int(m["month"][5:]), []).append(m["avgDaily"])
            cal = {k: statistics.mean(v) for k, v in by_cal.items()}
            ranked = sorted(cal, key=lambda k: cal[k])
            third = max(1, len(ranked) // 3)
            season = {"low": ranked[:third], "high": ranked[-third:],
                      "index": {MONTHS_ID[k - 1]: round(v / statistics.mean(cal.values()) * 100) for k, v in sorted(cal.items())}}
        csum = sum(c[1] or 0 for c in chan)
        channels = [{"channel": c, "share": round((s or 0) / csum * 100, 1) if csum else 0,
                     "online": bool(ONLINE_RE.search(c or ""))} for c, s, _ in chan]
        outlets_out = sorted([{"outlet": o.strip(), "sales": round(s or 0), "days": d,
                               "trendPct": pct(r or 0, p or 0) if trend_ok else None} for o, s, d, r, p in outl],
                             key=lambda o: -o["sales"])
        return {
            "region": region, "salesFrom": d_start.isoformat(), "salesTo": d_end.isoformat(), "days": len(daily),
            "span": span, "trendAvailable": trend_ok,
            "totalSales": round(total), "avgDaily": round(total / len(daily)) if daily else 0,
            "trend30Pct": pct(rec, pri) if trend_ok else None,
            "weekday": weekday, "bestDay": best, "worstDay": worst,
            "monthly": monthly, "season": season, "channels": channels,
            "outlets": outlets_out,
            "outletsDeclining": [o for o in outlets_out if o["trendPct"] is not None and o["trendPct"] <= -5],
            "products": products[:60], "productCount": len(products), "menuCount": len(menu),
            "priced": sum(1 for p in menu if p["hasPrice"]),
            "candidates": sum(1 for p in menu if p["priceCandidate"]),
            "pools": {"top": [p["product"] for p in top], "new": [p["product"] for p in new],
                      "declining": [p["product"] for p in declining], "slow": [p["product"] for p in slow]},
        }

    # -------------------------------------------------------------------- scout
    def priority(self, a: dict[str, Any]) -> list[dict[str, Any]]:
        pools = a.get("pools") or {}
        by = {p["product"]: p for p in a.get("products") or []}
        order: list[tuple[str, str]] = ([(n, "top seller") for n in pools.get("top", [])[:3]]
                                        + [(n, "produk baru") for n in pools.get("new", [])[:2]]
                                        + [(n, "penjualan turun") for n in pools.get("declining", [])[:2]]
                                        + [(n, "slow-moving") for n in pools.get("slow", [])[:1]])
        out, seen = [], set()
        for n, why in order:
            if n in seen or n not in by:
                continue
            seen.add(n)
            out.append({"product": n, "why": why, "category": by[n]["category"], "avgPrice": by[n]["avgPrice"]})
        return out[:SCOUT_MAX]

    def cached_findings(self, region: str, product: str) -> list[dict[str, Any]] | None:
        with self.store._lock:
            rows = self.store._conn.execute(
                "SELECT competitor, item, price, promo, url, published, source, found_at FROM competitor_finding "
                "WHERE region=? AND product=? AND found_at > ? ORDER BY found_at DESC",
                (region, product, time.time() - SCOUT_TTL)).fetchall()
        if not rows:
            return None
        return [{"competitor": c, "item": i, "price": p, "promo": pr, "url": u, "date": d, "source": s, "foundAt": f}
                for c, i, p, pr, u, d, s, f in rows if c != "__none__"]

    async def scout(self, region: str, a: dict[str, Any]) -> dict[str, Any]:
        targets = self.priority(a)
        result = {"products": [], "source": "arsip", "note": ""}
        todo = []
        for t in targets:
            f = self.cached_findings(region, t["product"])
            if f is None:
                todo.append(t)
            result["products"].append({**t, "findings": f or [], "cached": f is not None})
        if not todo:
            return result
        if not self.hermes.enabled:
            result["note"] = (f"{len(todo)} produk belum diriset: web tidak tersedia (Hermes mati). Rencana tetap "
                              "disusun tanpa data kompetitor.")
            return result
        cities = sorted({o["outlet"].split(" - ")[0].title() for o in a.get("outlets") or [] if " - " in o["outlet"]})[:4]
        result["source"] = "arsip + web"
        for i in range(0, len(todo), SCOUT_CHUNK):
            chunk = todo[i:i + SCOUT_CHUNK]
            found = await self._web(region, cities, chunk)
            for t in chunk:
                fs = found.get(okey(t["product"]))
                self._remember(region, t["product"], fs or [])
                item = next(x for x in result["products"] if x["product"] == t["product"])
                item["findings"] = fs or []
        if any(not x["findings"] for x in result["products"]):
            result["note"] = "Sebagian produk tidak menemukan promo kompetitor baru (≤ 60 hari) di web."
        return result

    async def _web(self, region: str, cities: list[str], chunk: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
        today = self.today().isoformat()
        lines = "\n".join(f"- {t['product']} (kategori {t['category'] or '-'}, harga rata-rata kita {rp(t['avgPrice'])})"
                          for t in chunk)
        prompt = (f"Hari ini {today}. Wilayah {region} (kota: {', '.join(cities) or region}). Untuk tiap produk restoran "
                  f"kami di bawah, cari kompetitor lokal/nasional yang menjual produk sejenis: harga dan promo aktif "
                  f"(GoFood/GrabFood/ShopeeFood/Instagram/berita), maksimal 3 temuan per produk, hanya 60 hari terakhir.\n{lines}")
        instructions = (
            "Kamu Scout riset kompetitor F&B Indonesia. Gunakan web_search (dan web_extract bila perlu). Jangan login. "
            'Balas HANYA JSON: {"products": [{"product": "nama persis seperti diminta", "findings": [{"competitor": '
            '"nama brand", "item": "nama menu", "price": angka rupiah atau null, "promo": "promo aktif atau null", '
            '"url": "tautan sumber", "date": "YYYY-MM-DD"}]}]}. Setiap temuan wajib punya url yang benar-benar kamu '
            "temukan. Tidak ada temuan = findings kosong. Jangan mengarang.")
        try:
            out = await self.hermes.run(prompt, instructions, agent="scout")
        except HermesError as exc:
            await self.emit({"type": "log", "tone": "warn", "text": f"scout  {region}: web gagal ({exc})"})
            return {}
        data = extract_json(out) or {}
        got: dict[str, list[dict[str, Any]]] = {}
        for p in data.get("products") or []:
            if not isinstance(p, dict):
                continue
            fs = [{"competitor": str(f.get("competitor") or "")[:80], "item": str(f.get("item") or "")[:120],
                   "price": f.get("price") if isinstance(f.get("price"), (int, float)) else None,
                   "promo": (str(f["promo"])[:200] if f.get("promo") else None), "url": str(f.get("url") or "")[:400],
                   "date": str(f.get("date") or "")[:10], "source": "web"}
                  for f in p.get("findings") or [] if isinstance(f, dict) and f.get("competitor") and
                  str(f.get("url") or "").startswith("http")][:3]
            got[okey(p.get("product"))] = fs
        return got

    def _remember(self, region: str, product: str, findings: list[dict[str, Any]]) -> None:
        now = time.time()
        rows = [(region, product, f["competitor"], f["item"], f["price"], f["promo"], f["url"], f["date"], "web", now)
                for f in findings] or [(region, product, "__none__", None, None, None, None, None, "web", now)]
        with self.store._lock, self.store._conn:
            self.store._conn.executemany("INSERT INTO competitor_finding VALUES(?,?,?,?,?,?,?,?,?,?)", rows)

    # ----------------------------------------------------------------- strategy
    def running_promos(self, region: str) -> list[dict[str, Any]]:
        with self.store._lock:
            rows = self.store._conn.execute(
                "SELECT id, title, period FROM promo_form WHERE region=?", (region,)).fetchall()
        out = []
        for pid, title, period in rows:
            p = parse_period(period)
            if p:
                out.append({"id": pid, "title": title, "start": p[0].isoformat(), "end": p[1].isoformat()})
        return out

    def build_plan(self, region: str, a: dict[str, Any], scout: dict[str, Any], rs: dict[str, Any],
                   trigger: str) -> dict[str, Any]:
        horizon = max(1, int(rs.get("horizonMonths") or 3))
        start = self.today() + timedelta(days=LEAD_DAYS)
        y, m = start.year, start.month + horizon
        end = date(y + (m - 1) // 12, (m - 1) % 12 + 1, min(start.day, 28))
        pid = f"PLN-{re.sub(r'[^A-Z]', '', region.upper())[:6]}-{uuid.uuid4().hex[:4].upper()}"
        promos = [p for p in self.running_promos(region) if p["end"] >= start.isoformat()]   # still relevant
        by = {p["product"]: p for p in a.get("products") or []}
        pools = {k: [n for n in v if n in by] for k, v in (a.get("pools") or {}).items()}
        comp = {x["product"]: x["findings"] for x in scout.get("products") or []}
        season = a.get("season")
        notes: list[str] = []
        if not a.get("trendAvailable"):
            notes.append("Data < 60 hari: tren 30 hari & produk turun belum bisa dihitung.")
        if not season:
            notes.append(f"Musim tahunan belum terbaca (data {a.get('span', 0)} hari < 12 bulan) — momen memakai kalender umum.")
        if scout.get("note"):
            notes.append(scout["note"])
        unpriced = a.get("menuCount", 0) - a.get("priced", 0)
        if unpriced:
            notes.append(f"{unpriced} dari {a.get('menuCount', 0)} menu terjual belum punya harga/HPP {region} dengan nama yang sama "
                         f"(mis. varian 'Hot' / '(Lv3)'); {a.get('candidates', 0)} punya kandidat nama mirip di sheet COGS — "
                         "perlu dikonfirmasi sebelum Finance.")
        if any(mo["estimate"] for mo in moments(start, end)):
            notes.append("Tanggal hari besar Islam & Imlek = perkiraan; cek kalender resmi sebelum eksekusi.")

        def overlaps(s: date, e: date, taken: list[tuple[date, date]]) -> bool:
            return any(s <= b and a_ <= e for a_, b in taken)

        taken: list[tuple[date, date]] = [(_d(p["start"]), _d(p["end"])) for p in promos]
        chosen, skipped = [], []
        cands = moments(start, end)
        for mo in cands:                       # notable moments lost to a promo that is already running
            blocker = next((p for p in promos if mo["start"] <= _d(p["end"]) and _d(p["start"]) <= mo["end"]), None)
            if blocker and mo["weight"] >= 4:
                skipped.append({"moment": mo["label"], "date": mo["start"].isoformat(),
                                "reason": f"bentrok dengan promo berjalan '{blocker['title']}' ({fmt_date(blocker['start'])} – "
                                          f"{fmt_date(blocker['end'])})"})
        months_in = sorted({(mo["start"].year, mo["start"].month) for mo in cands})
        for ym in months_in:
            mon = sorted([mo for mo in cands if (mo["start"].year, mo["start"].month) == ym], key=lambda mo: -mo["weight"])
            picked = 0
            for mo in mon:
                if picked and (picked >= 2 or mo["weight"] < 7):
                    break
                if overlaps(mo["start"], mo["end"], taken):
                    continue
                chosen.append(mo)
                taken.append((mo["start"], mo["end"]))
                picked += 1

        rot = {k: 0 for k in pools}

        def take(pool: str, n: int, avoid: set[str]) -> list[str]:
            names = pools.get(pool) or []
            out: list[str] = []
            for _ in range(len(names)):
                if len(out) >= n:
                    break
                nm = names[rot[pool] % len(names)]
                rot[pool] += 1
                if nm not in avoid and nm not in out:
                    out.append(nm)
            return out

        trend = a.get("trend30Pct")
        all_pats = self.store.get_setting("patterns") or []
        patterns = [p for p in all_pats if p["region"] == region] or all_pats
        online = sum(c["share"] for c in a.get("channels") or [] if c["online"])
        campaigns = []
        last_skus: set[str] = set()
        for i, mo in enumerate(chosen):
            obj = mo["objective"]
            cm = mo["start"].month
            if season and mo["kind"] == "gajian":
                obj = "reactivation" if cm in season["low"] else "bonding" if cm in season["high"] else obj
            if i == 0 and trend is not None and trend <= -5:
                obj = "reactivation"
            if obj == "acquisition":
                skus = take("new", 1, last_skus) + take("top", 1, last_skus)
            elif obj == "bonding":
                skus = take("top", 2, last_skus)
            else:
                skus = take("declining", 1, last_skus) or take("slow", 1, last_skus)
                skus += take("top", 1, last_skus | set(skus))
            pat = next((p for p in reversed(patterns) if p["momentKind"] == mo["kind"]), None)
            if pat:                               # M6e: a promo that worked at this moment before is reused
                obj = pat["objective"]
                pskus = [s for s in pat["skus"] if s in by][:3]
                if pskus:
                    skus = pskus
            if len(skus) < 2:
                skus += take("top", 2 - len(skus), set(skus))
            if not skus:
                skipped.append({"moment": mo["label"], "date": mo["start"].isoformat(), "reason": "tidak ada SKU dari data"})
                continue
            last_skus = set(skus)
            focus = obj == "reactivation" and len(a.get("outletsDeclining") or []) >= 3
            outlet_list = [o["outlet"] for o in (a["outletsDeclining"] if focus else a.get("outlets") or [])]
            chans = (["gofood", "instagram"] if mo["online"] or online >= 50 else []) + \
                    (["poster outlet", "whatsapp"] if not mo["online"] else [])
            sku_rows = []
            why: list[str] = []
            for nm in skus:
                p = by[nm]
                tag = next((k for k, v in (("produk baru", "new"), ("penjualan turun", "declining"),
                                           ("slow-moving", "slow"), ("top seller", "top")) if nm in pools.get(v, [])), "")
                sku_rows.append({"product": nm, "category": p["category"], "role": tag, "hasPrice": p["hasPrice"],
                                 "priceCandidate": p.get("priceCandidate"),
                                 "priceInc": p["priceInc"], "hpp": p["hpp"],
                                 "evidence": {"qty": p["qty"], "sales": p["sales"], "share": p["share"],
                                              "trendPct": p["trendPct"], "outlets": p["outlets"]}})
                bits = [f"{short(nm)}: {tag}", f"{rp(p['sales'])} ({p['share']:g}% omset wilayah)", f"{p['qty']:,} porsi".replace(",", ".")]
                if p["trendPct"] is not None:
                    bits.append(f"tren 30 hari {p['trendPct']:+g}%")
                why.append(", ".join(bits))
            why.append(f"Momen: {mo['label']} ({fmt_date(mo['start'].isoformat())}{', perkiraan' if mo['estimate'] else ''})"
                       f" → tujuan {OBJ_LABEL[obj].lower()}.")
            if pat:
                r = pat.get("result") or {}
                why.append(f"Pola berhasil {pat['moment']} {pat['region']} ({pat['id']}): omset wilayah "
                           f"{r.get('regionUpliftPct') or 0:+g}%, capaian paket {r.get('achievementPct') or 0:g}% — tujuan & SKU "
                           "mengikuti pola bila produknya masih terjual.")
            if obj == "reactivation" and focus:
                why.append(f"Fokus {len(outlet_list)} outlet dengan omset 30 hari turun ≥ 5%.")
            if trend is not None and i == 0 and trend <= -5:
                why.append(f"Omset wilayah 30 hari terakhir {trend:+g}% vs 30 hari sebelumnya.")
            if a.get("bestDay"):
                why.append(f"Puncak penjualan hari {a['bestDay']['day']} (indeks {a['bestDay']['idx']}), terendah "
                           f"{a['worstDay']['day']} ({a['worstDay']['idx']}).")
            if online:
                why.append(f"Kanal online {online:g}% omset.")
            refs = [dict(f, product=nm) for nm in skus for f in (comp.get(nm) or [])][:4]
            if refs:
                why.append("Kompetitor: " + "; ".join(
                    f"{r['competitor']} {r['item']}" + (f" {rp(r['price'])}" if r.get("price") else "")
                    + (f" ({r['promo']})" if r.get("promo") else "") for r in refs[:2]))
            missing = [short(s["product"]) + (f" (kandidat: {s['priceCandidate']} — perlu konfirmasi)" if s["priceCandidate"] else "")
                       for s in sku_rows if not s["hasPrice"]]
            if missing:
                why.append(f"Harga/HPP {region} belum ada untuk {', '.join(missing)} → Finance akan meminta data.")
            label = " + ".join(short(s)[:28] for s in skus)
            name = {"acquisition": f"{mo['label']}: Coba {label}", "bonding": f"Paket {mo['label']}: {label}",
                    "reactivation": f"Balik Lagi {mo['label']}: {label}"}[obj]
            campaigns.append({
                "id": f"{pid}-K{len(campaigns) + 1:02d}", "planId": pid, "region": region, "name": name, "hook": "",
                "objective": obj, "moment": mo["label"], "momentKind": mo["kind"], "estimate": mo["estimate"],
                "actionDate": mo["start"].isoformat(), "endDate": mo["end"].isoformat(),
                "skus": sku_rows, "outlets": {"mode": "focus" if focus else "all", "count": len(outlet_list),
                                              "list": outlet_list},
                "channels": chans, "rationale": why, "competitors": refs,
                "status": "menunggu_finance", "source": "template",
            })
        return {
            "id": pid, "region": region, "status": "active", "createdAt": time.time(), "trigger": trigger,
            "basis": {"salesFrom": a.get("salesFrom"), "salesTo": a.get("salesTo"), "salesDays": a.get("days", 0),
                      "horizonMonths": horizon, "outlets": len(a.get("outlets") or []),
                      "products": a.get("productCount", 0), "menu": a.get("menuCount", 0), "priced": a.get("priced", 0),
                      "candidates": a.get("candidates", 0)},
            "window": {"start": start.isoformat(), "end": end.isoformat()},
            "insights": {k: a.get(k) for k in ("totalSales", "avgDaily", "trend30Pct", "weekday", "bestDay", "worstDay",
                                               "monthly", "season", "channels", "outletsDeclining", "pools")},
            "topProducts": [{k: p[k] for k in ("product", "category", "qty", "sales", "share", "trendPct", "hasPrice", "priceCandidate")}
                            for p in (a.get("products") or []) if not p["addon"]][:10],
            "scout": scout, "runningPromos": promos, "skipped": skipped, "notes": notes,
            "campaigns": campaigns,
        }

    async def _polish(self, plan: dict[str, Any]) -> None:
        """Optional Hermes pass (Strategi): better names + one-line hook. Dates, SKUs, outlets never change."""
        if not plan["campaigns"] or not self.hermes.enabled or (self.s and 3 not in self.s.hermes_stages):
            return
        brief = [{"id": c["id"], "moment": c["moment"], "objective": c["objective"],
                  "skus": [short(s["product"]) for s in c["skus"]], "draftName": c["name"]} for c in plan["campaigns"]]
        try:
            out = await self.hermes.run(
                f"Wilayah {plan['region']}. Perbaiki nama kampanye agar menarik dan buat hook 1 kalimat (maks 15 kata). "
                f"Data: {json.dumps(brief, ensure_ascii=False)}",
                "Kamu Lead Marketing F&B Indonesia. Jangan memanggil tool. Jangan ubah produk, tanggal, atau tujuan. "
                'Balas HANYA JSON: {"campaigns": [{"id": "...", "name": "maks 60 karakter", "hook": "..."}]}.', agent="strategi")
        except HermesError as exc:
            await self.emit({"type": "log", "tone": "warn", "text": f"strategi  nama kampanye pakai template ({exc})"})
            return
        got = {str(c.get("id")): c for c in (extract_json(out) or {}).get("campaigns") or [] if isinstance(c, dict)}
        for c in plan["campaigns"]:
            g = got.get(c["id"])
            if g and str(g.get("name") or "").strip():
                c["name"] = str(g["name"]).strip()[:80]
                c["hook"] = str(g.get("hook") or "").strip()[:160]
                c["source"] = "hermes"

    def patch(self, plan_id: str, mutate: Callable[[dict[str, Any]], Any]) -> tuple[dict[str, Any] | None, Any]:
        """Read the CURRENT plan, apply `mutate`, write it back — atomically, so concurrent writers (Finance,
        a Bos decision, Design) never overwrite each other's fields with a stale copy."""
        with self._wlock:
            plan = self.get(plan_id)
            if not plan or plan["status"] != "active":
                return None, None
            result = mutate(plan)
            self.write(plan)
            return self._decorate(plan), result

    def write(self, plan: dict[str, Any]) -> None:
        """Rewrite a plan in place (Finance results, Bos decisions)."""
        body = {k: v for k, v in plan.items() if k not in ("stale", "history")}
        with self.store._lock, self.store._conn:
            self.store._conn.execute("UPDATE research_plan SET body=? WHERE id=?",
                                     (json.dumps(body, ensure_ascii=False), plan["id"]))

    def _save(self, plan: dict[str, Any]) -> None:
        body = {k: v for k, v in plan.items() if k != "stale"}
        with self.store._lock, self.store._conn:
            self.store._conn.execute("UPDATE research_plan SET status='superseded' WHERE region=? AND status='active'",
                                     (plan["region"],))
            self.store._conn.execute("INSERT INTO research_plan VALUES(?,?,?,?,?)",
                                     (plan["id"], plan["region"], "active", plan["createdAt"],
                                      json.dumps(body, ensure_ascii=False)))
