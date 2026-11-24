"""M7b detectors on operational data: resto sakit (PnL simulasi, 4 sisi), proyeksi target akhir bulan, stok menumpuk.

Used by Analyst.detect(). Every threshold comes from the company standard (setting `sickStandard`, set by the Bos) or
the analyst rules; until the Bos sets the standard, the provisional defaults are used and every problem says so.
"""
from __future__ import annotations

import json
import sqlite3
from datetime import date, timedelta
from typing import Any, Callable

from .readiness import okey

DEFAULT_SICK = {"maxCogsPct": 40.0, "maxExpensePct": 45.0, "minNetMarginPct": 0.0, "omsetDropPct": 10.0,
                "minTargetPct": 100.0}
SICK_LABEL = {"maxCogsPct": "COGS maksimal (% omset)", "maxExpensePct": "Expense maksimal (% omset)",
              "minNetMarginPct": "Margin laba bersih minimal (%)", "omsetDropPct": "Omset turun maksimal vs periode lalu (%)",
              "minTargetPct": "Capaian target omset minimal (%)"}
SIDE_PROGRAM = {
    "omset": "menaikkan transaksi: promo, event, kampanye lokal, aktivasi online",
    "expense": "efisiensi: jam operasional, penjadwalan tenaga, renegosiasi biaya",
    "cogs": "kontrol bahan: waste, stok, resep, harga menu",
    "net": "gabungan dari sisi yang paling menekan laba",
}
CONSUME = ("pakai", "transfer", "waste")


def pct(new: float, old: float) -> float | None:
    return round((new - old) / old * 100, 1) if old else None


def rp(v: float) -> str:
    return "Rp" + f"{round(v):,}".replace(",", ".")


def sick_standard(store: Any) -> tuple[dict[str, float], bool]:
    """-> (standard, set_by_company)."""
    s = store.get_setting("sickStandard")
    return ({**DEFAULT_SICK, **(s or {})}, bool(s))


def resto_sakit(conn: sqlite3.Connection, std: dict[str, float], official: bool, region_of: Callable[[str], str | None],
                make: Callable[..., dict[str, Any]]) -> list[dict[str, Any]]:
    rows = conn.execute("SELECT outlet, period, period_start, period_end, omset, cogs, expense, net_profit, expenses "
                        "FROM pnl_outlet ORDER BY outlet, period_start").fetchall()
    targets = {(okey(s), m): t for s, m, t in conn.execute(
        "SELECT scope, month, target_omset FROM target_monthly WHERE scope_type='outlet'").fetchall()}
    by: dict[str, list[tuple]] = {}
    for r in rows:
        by.setdefault(okey(r[0]), []).append(r)
    out = []
    note = "" if official else " (standar sementara — belum ditetapkan perusahaan)"
    for key, periods in by.items():
        periods = sorted({p[2]: p for p in periods}.values(), key=lambda p: p[2])   # one row per period (latest upload)
        cur = periods[-1]
        prev = periods[-2] if len(periods) > 1 else None
        outlet, period, ps, pe, omset, cogs, expense, net, lines = cur
        if not omset:
            continue
        sides: list[dict[str, Any]] = []
        tgt = targets.get((key, period))
        ach = round(omset / tgt * 100, 1) if tgt else None
        chg = pct(omset, prev[4]) if prev and prev[4] else None
        omset_bad = (ach is not None and ach < std["minTargetPct"]) or (chg is not None and chg < -std["omsetDropPct"])
        sides.append({"side": "omset", "label": "Omset", "value": omset, "bad": omset_bad,
                      "detail": (f"capaian target {ach:g}%" if ach is not None else "target belum ada")
                      + (f" · vs periode lalu {chg:+g}%" if chg is not None else ""),
                      "standard": f"target ≥ {std['minTargetPct']:g}% · turun ≤ {std['omsetDropPct']:g}%"})
        if cogs is not None:
            r = cogs / omset * 100
            sides.append({"side": "cogs", "label": "COGS", "value": cogs, "pct": round(r, 1), "bad": r > std["maxCogsPct"],
                          "detail": f"{r:.1f}% dari omset", "standard": f"≤ {std['maxCogsPct']:g}%"})
        if expense is not None:
            r = expense / omset * 100
            items = sorted(json.loads(lines or "{}").items(), key=lambda kv: -(kv[1] or 0))[:3]
            sides.append({"side": "expense", "label": "Expense", "value": expense, "pct": round(r, 1),
                          "bad": r > std["maxExpensePct"],
                          "detail": f"{r:.1f}% dari omset" + (" · terbesar: " + ", ".join(f"{k} {rp(v)}" for k, v in items)
                                                             if items else ""),
                          "standard": f"≤ {std['maxExpensePct']:g}%"})
        if net is not None:
            m = net / omset * 100
            sides.append({"side": "net", "label": "Net profit", "value": net, "pct": round(m, 1),
                          "bad": net < 0 or m < std["minNetMarginPct"],
                          "detail": ("RUGI " if net < 0 else "") + f"margin {m:.1f}%", "standard": f"margin ≥ {std['minNetMarginPct']:g}%"})
        trend = [{"period": p[1], "omset": p[4], "net": p[7]} for p in periods[-3:]]
        bad = [s for s in sides if s["bad"]]
        if not bad:
            continue
        sev = "tinggi" if (net is not None and net < 0) else "sedang" if len(bad) >= 2 else "rendah"
        out.append(make(
            "resto_sakit", f"outlet:{key}", region_of(outlet), 0, severity=sev,
            title=f"Resto sakit · {outlet.strip()}",
            summary=(f"periode {period}: " + "; ".join(f"{s['label']} {s['detail']}" for s in bad) + note + "."),
            impact=max(0.0, -(net or 0)) / max(1, (date.fromisoformat(pe) - date.fromisoformat(ps)).days + 1),
            evidence={"outlet": outlet.strip(), "period": period, "from": ps, "to": pe, "sides": sides, "trend": trend,
                      "standardOfficial": official, "standards": std},
            diagnosis={"sides": [s["side"] for s in bad],
                       "programDirection": [f"{s['label']}: {SIDE_PROGRAM[s['side']]}" for s in bad]}))
    return out


def proyeksi_target(conn: sqlite3.Connection, std: dict[str, float], region_of: Callable[[str], str | None],
                    make: Callable[..., dict[str, Any]], R: dict[str, float]) -> list[dict[str, Any]]:
    tg = conn.execute("SELECT scope_type, scope, month, target_omset FROM target_monthly").fetchall()
    if not tg:
        return []
    end_s = conn.execute("SELECT MAX(date) FROM sales_cover").fetchone()[0]
    if not end_s:
        return []
    end = date.fromisoformat(end_s)
    month = end_s[:7]
    m_start = end.replace(day=1)
    m_end = (date(end.year + (end.month == 12), end.month % 12 + 1, 1) - timedelta(days=1))
    remaining = [m_end - timedelta(days=i) for i in range((m_end - end).days)]
    hist0 = (end - timedelta(days=27)).isoformat()
    rows = conn.execute("SELECT outlet, date, SUM(sales) FROM sales_effective WHERE date BETWEEN ? AND ? GROUP BY 1, 2",
                        (min(hist0, m_start.isoformat()), end_s)).fetchall()
    per: dict[str, dict[str, float]] = {}
    names: dict[str, str] = {}
    for o, d, s in rows:
        per.setdefault(okey(o), {})[d] = s or 0
        names[okey(o)] = o
    if (end - m_start).days + 1 < int(R.get("targetMinDays", 7)):
        return []

    def project(keys: list[str]) -> tuple[float, float, int]:
        mtd = sum(v for k in keys for d, v in per.get(k, {}).items() if d >= m_start.isoformat())
        # weekday-aware run rate: average daily total (all outlets of the scope) per weekday over the last 4 weeks
        totals: dict[str, float] = {}
        for k in keys:
            for d, v in per.get(k, {}).items():
                if d >= hist0:
                    totals[d] = totals.get(d, 0) + v
        wd: dict[int, list[float]] = {}
        for d, v in totals.items():
            wd.setdefault(date.fromisoformat(d).weekday(), []).append(v)
        daily_by_wd = {w: sum(v) / len(v) for w, v in wd.items()}
        avg = sum(daily_by_wd.values()) / len(daily_by_wd) if daily_by_wd else 0
        rest = sum(daily_by_wd.get(d.weekday(), avg) for d in remaining)
        days_done = len({d for k in keys for d in per.get(k, {}) if d >= m_start.isoformat()})
        return mtd, mtd + rest, days_done

    out = []
    region_keys: dict[str, list[str]] = {}
    for k, o in names.items():
        r = region_of(o)
        if r:
            region_keys.setdefault(r, []).append(k)
    for scope_type, scope, m, target in tg:
        if m != month or not target:
            continue
        keys = [okey(scope)] if scope_type == "outlet" else region_keys.get(scope, region_keys.get(scope.title(), []))
        keys = [k for k in keys if k in per]
        if not keys:
            continue
        mtd, proj, done = project(keys)
        reach = proj / target * 100
        if reach >= std["minTargetPct"]:
            continue
        need_daily = (target - mtd) / len(remaining) if remaining else None
        cur_daily = mtd / done if done else 0
        short = 100 - reach
        label = names.get(keys[0], scope).strip() if scope_type == "outlet" else f"wilayah {scope}"
        out.append(make(
            "target_bulanan", f"{scope_type}:{okey(scope)}:{month}", region_of(names.get(keys[0], scope)) if scope_type == "outlet" else scope,
            short, R, severity="tinggi" if short >= 10 else "sedang" if short >= 5 else "rendah",
            title=f"Diproyeksikan tidak capai target {month} · {label}",
            summary=(f"s.d. {end_s}: {rp(mtd)} ({done} hari); proyeksi akhir bulan {rp(proj)} = {reach:.0f}% dari target {rp(target)}"
                     + (f"; perlu {rp(need_daily)}/hari di {len(remaining)} hari tersisa (sekarang {rp(cur_daily)}/hari)" if need_daily else "")
                     + "."),
            impact=(target - proj) / max(1, len(remaining) or 1),
            evidence={"scopeType": scope_type, "scope": scope, "month": month, "target": target, "mtd": round(mtd),
                      "projection": round(proj), "reachPct": round(reach, 1), "daysDone": done, "daysLeft": len(remaining),
                      "neededDaily": round(need_daily) if need_daily else None, "currentDaily": round(cur_daily), "to": end_s}))
    return out


def stok_menumpuk(conn: sqlite3.Connection, region_of: Callable[[str], str | None], make: Callable[..., dict[str, Any]],
                  R: dict[str, float]) -> list[dict[str, Any]]:
    last = conn.execute("SELECT location, MAX(date) FROM stock_snapshot GROUP BY location").fetchall()
    out = []
    for loc, d in last:
        snap = conn.execute("SELECT item, qty, unit, value, expiry, location_type FROM stock_snapshot WHERE location=? AND date=?",
                            (loc, d)).fetchall()
        d0 = (date.fromisoformat(d) - timedelta(days=27)).isoformat()
        moves = {i: q for i, q in conn.execute(
            f"SELECT item, SUM(qty) FROM stock_move WHERE location=? AND kind IN ({','.join('?' * len(CONSUME))}) "
            "AND date BETWEEN ? AND ? GROUP BY item", (loc, *CONSUME, d0, d)).fetchall()}
        mv_days = conn.execute("SELECT MIN(date) FROM stock_move WHERE location=? AND date BETWEEN ? AND ?",
                               (loc, d0, d)).fetchone()[0]
        span = (date.fromisoformat(d) - date.fromisoformat(mv_days)).days + 1 if mv_days else 0
        prev = {i: (q, pd) for i, q, pd in conn.execute(
            "SELECT item, qty, date FROM stock_snapshot WHERE location=? AND date < ? AND date >= ? ORDER BY date",
            (loc, d, (date.fromisoformat(d) - timedelta(days=60)).isoformat())).fetchall()}
        ltype = snap[0][5] if snap else "resto"
        limit = R["stockDaysGudang"] if ltype == "gudang" else R["stockDaysResto"]
        heavy, expiring = [], []
        for item, qty, unit, value, expiry, _ in snap:
            if not qty or qty <= 0:
                continue
            usage, basis = None, None
            if item in moves and span:
                usage, basis = moves[item] / span, "mutasi"
            elif item in prev:
                pq, pdte = prev[item]
                days = (date.fromisoformat(d) - date.fromisoformat(pdte)).days
                if days > 0:
                    usage, basis = max(0.0, (pq - qty) / days), "selisih stok"
            dos = qty / usage if usage else None
            row = {"item": item, "qty": qty, "unit": unit, "value": value, "daysOfSupply": round(dos, 1) if dos else None,
                   "usagePerDay": round(usage, 2) if usage is not None else None, "basis": basis, "expiry": expiry}
            if expiry:
                left = (date.fromisoformat(expiry) - date.fromisoformat(d)).days
                if left <= R["expiryDays"] and (usage is None or usage * max(left, 0) < qty):
                    expiring.append({**row, "daysToExpiry": left})
                    continue
            if (dos is not None and dos > limit) or (usage == 0 and basis):
                heavy.append(row)
        if not heavy and not expiring:
            continue
        value = sum((x["value"] or 0) for x in heavy + expiring)
        sev = "tinggi" if expiring else "sedang" if len(heavy) >= 3 else "rendah"
        parts = []
        if expiring:
            parts.append(f"{len(expiring)} item akan kedaluwarsa sebelum habis terpakai")
        if heavy:
            parts.append(f"{len(heavy)} item persediaan > {limit:g} hari")
        out.append(make(
            "stok_menumpuk", f"lokasi:{okey(loc)}", region_of(loc), 0, R, severity=sev,
            title=f"Stok menumpuk · {loc.strip()} ({ltype})",
            summary=f"per {d}: " + "; ".join(parts) + (f"; nilai ±{rp(value)}" if value else "") + ".",
            impact=0,
            evidence={"location": loc.strip(), "locationType": ltype, "date": d, "limitDays": limit,
                      "items": sorted(heavy, key=lambda x: -(x["daysOfSupply"] or 9999))[:20],
                      "expiring": sorted(expiring, key=lambda x: x["daysToExpiry"])[:20], "value": round(value)},
            diagnosis={"programDirection": ["menu/paket penghabis stok", "transfer stok ke outlet yang pemakaiannya tinggi",
                                            "promo terbatas waktu sebelum kedaluwarsa"]}))
    return out
