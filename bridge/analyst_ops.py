"""M7b detectors on operational data: resto sakit (PnL simulasi, 4 sisi), proyeksi target akhir bulan, stok menumpuk.

Used by Analyst.detect(). Resto sakit follows the company standard (health.py: zona → poin → bobot → capaian →
SEHAT / KURANG SEHAT / TIDAK SEHAT); every outlet that is not SEHAT is a problem. Other thresholds: analyst rules.
"""
from __future__ import annotations

import json
import sqlite3
from datetime import date, timedelta
from typing import Any, Callable

from .opsdata import short_name
from .readiness import okey

SIDE_PROGRAM = {
    "omset": "menaikkan transaksi: promo, event, kampanye lokal, aktivasi online",
    "expense": "efisiensi: jam operasional, penjadwalan tenaga, renegosiasi biaya",
    "cogs": "kontrol bahan: waste, stok, resep (BOM), harga menu",
    "net": "gabungan dari sisi yang paling menekan laba",
}
CONSUME = ("pakai", "transfer", "waste")


def pct(new: float, old: float) -> float | None:
    return round((new - old) / old * 100, 1) if old else None


def rp(v: float) -> str:
    return "Rp" + f"{round(v):,}".replace(",", ".")


def sick_standard(store: Any) -> tuple[dict[str, Any], bool]:
    """-> (company standard, changed_by_bos). See health.py."""
    from .health import standard
    return standard(store)


def _val(side: str, v: float | None) -> str:
    if v is None:
        return "tidak ada"
    if side == "omset":
        return rp(v) + "/hari"
    return f"{v:.2f}".rstrip("0").rstrip(".").replace(".", ",") + "%"


def health_rows(conn: sqlite3.Connection, std: dict[str, Any], org: Callable[[str], dict[str, Any]]) -> list[dict[str, Any]]:
    """Latest PnL period of every outlet, evaluated with the company zones (LIVE COUNT equivalent)."""
    from .health import evaluate
    rows = conn.execute(
        "SELECT outlet, period, period_start, period_end, omset, cogs, expense, net_profit, expenses, spv, acm, brand, "
        "days, omset_day, cogs_pct, expense_pct, net_pct, cogs_bom_pct, sheet_status, sheet_score, upd_omset "
        "FROM pnl_outlet ORDER BY outlet, period_start, rowid").fetchall()
    extra = _resto_detail(conn)
    newest = max((r[20] for r in rows if r[20]), default=None)
    by: dict[str, dict[str, tuple]] = {}
    for r in rows:                                    # one row per period start (latest upload wins); other brands
        k = okey(r[0]) if r[11] in (None, "D'Besto") else okey(f"{r[11]} · {r[0]}")   # (Ngeumi, D'Sruput) apart
        by.setdefault(k, {})[r[2]] = r
    latest: dict[str, str] = {}                      # newest period per brand: a resto missing from it has closed or
    for r in rows:                                    # been renamed — not counted as sick on months-old figures
        b = r[11] or "D'Besto"
        latest[b] = max(latest.get(b, ""), r[2] or "")
    out = []
    for key, periods in by.items():
        last = max(periods.values(), key=lambda p: p[2] or "")
        if (last[2] or "") < latest.get(last[11] or "D'Besto", ""):
            continue
        hist = []
        for p in sorted(periods.values(), key=lambda p: p[2]):
            (outlet, period, ps, pe, omset, cogs, expense, net, lines, spv, acm, brand, days, oday, cp, ep, npct, bom,
             sheet_status, sheet_score, upd) = p
            days = days or (date.fromisoformat(pe) - date.fromisoformat(ps)).days + 1
            if not omset and not oday:
                continue
            oday = oday if oday is not None else omset / max(1, days)
            rel = lambda v: (v / omset * 100) if (v is not None and omset) else None  # noqa: E731
            vals = {"omset": oday, "cogs": cp if cp is not None else rel(cogs),
                    "expense": ep if ep is not None else rel(expense), "net": npct if npct is not None else rel(net)}
            ev = evaluate(vals, std)
            amounts = {"omset": omset or oday * days, "cogs": cogs, "expense": expense, "net": net}
            for sd in ev["sides"]:
                sd["amount"] = amounts[sd["side"]]
                sd["detail"] = f"{_val(sd['side'], sd['value'])} · zona {sd['zoneLabel']}"
            o = org(outlet)
            hist.append({"outlet": outlet.strip() if brand in (None, "D'Besto") else f"{outlet.strip()} ({brand})",
                         "name": outlet.strip(), "key": key, "period": period, "from": ps, "to": pe, "days": days,
                         "spv": spv or o.get("spv"), "acm": acm or o.get("acm"),
                         "brand": brand or o.get("brand") or "D'Besto",
                         "netAmount": net, "cogsBomPct": bom, "lines": json.loads(lines or "{}"),
                         "sheetStatus": sheet_status, "sheetScore": sheet_score, "lastInput": upd,
                         "staleDays": (date.fromisoformat(newest) - date.fromisoformat(upd)).days if upd and newest else None,
                         **extra.get((short_name(outlet), period), {}), **ev})
        if hist:
            cur = hist[-1]
            cur["trend"] = [{"period": h["period"], "score": h["score"], "status": h["status"]} for h in hist[-3:]]
            out.append(cur)
    return out


def _resto_detail(conn: sqlite3.Connection) -> dict[tuple[str, str], dict[str, Any]]:
    """From the per-resto Google files: biggest ingredient variances, expense lines, and whether the closing stock
    was filled in (without it the PnL counts all stock as used and COGS looks too high)."""
    out: dict[tuple[str, str], dict[str, Any]] = {}
    try:
        var = conn.execute("SELECT location, period, item, unit, diff_qty, diff_value, closing FROM item_variance").fetchall()
        lines = conn.execute("SELECT location, period, line, amount, pct FROM pnl_line").fetchall()
        files = conn.execute("SELECT location, period, cogs_bom_pct, cogs_status, so_update FROM resto_file").fetchall()
    except sqlite3.OperationalError:
        return out
    for loc, period, item, unit, dq, dv, closing in var:
        d = out.setdefault((short_name(loc), period), {"variance": [], "closingFilled": False, "location": loc})
        if closing:
            d["closingFilled"] = True
        if dv and dv < 0:
            d["variance"].append({"item": item, "unit": unit, "qty": dq, "value": dv})
    for d in out.values():
        d["variance"] = sorted(d["variance"], key=lambda x: x["value"])[:8]
        d["varianceTotal"] = round(sum(x["value"] for x in d["variance"]))
    for loc, period, line, amount, pct_ in lines:
        d = out.setdefault((short_name(loc), period), {"variance": [], "closingFilled": False, "location": loc})
        d.setdefault("pnlLines", []).append({"line": line, "amount": amount, "pct": pct_})
        if line.strip().lower() == "persediaan akhir":
            d["closingStock"] = amount
    for loc, period, bom, status, so in files:
        d = out.setdefault((short_name(loc), period), {"variance": [], "closingFilled": False, "location": loc})
        d.update(cogsBomPct=bom, cogsStatus=status, soUpdate=so)
    return out


def health_summary(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Counts per status, overall and per ACM (like the LIVE COUNT sheet)."""
    def count(rs: list[dict[str, Any]]) -> dict[str, Any]:
        c = {"SEHAT": 0, "KURANG SEHAT": 0, "TIDAK SEHAT": 0}
        for r in rs:
            c[r["status"]] += 1
        return {"total": len(rs), "sehat": c["SEHAT"], "kurang": c["KURANG SEHAT"], "tidak": c["TIDAK SEHAT"],
                "avgScore": round(sum(r["score"] for r in rs) / len(rs), 1) if rs else None}
    acms: dict[str, list[dict[str, Any]]] = {}
    for r in rows:
        acms.setdefault(r.get("acm") or "(tanpa ACM)", []).append(r)
    by_acm = sorted(({"acm": a, **count(rs)} for a, rs in acms.items()), key=lambda x: (x["avgScore"] or 0))
    return {**count(rows), "byAcm": by_acm, "brands": sorted({r["brand"] for r in rows}),
            "periods": sorted({r["period"] for r in rows}),
            "mismatch": [{"outlet": r["outlet"], "sheet": r["sheetStatus"], "sheetScore": r["sheetScore"],
                          "computed": r["status"], "score": r["score"]}
                         for r in rows if r.get("sheetStatus") and r["sheetStatus"] != r["status"]][:20]}


def resto_sakit(rows: list[dict[str, Any]], std: dict[str, Any], changed: bool, region_of: Callable[[str], str | None],
                make: Callable[..., dict[str, Any]]) -> list[dict[str, Any]]:
    out = []
    for h in rows:
        if h["status"] == "SEHAT":
            continue
        bad = [s for s in h["sides"] if s["bad"]]
        net = h["netAmount"] or 0
        who = " · ".join(x for x in (f"ACM {h['acm']}" if h.get("acm") else "",
                                     f"SPV {h['spv']}" if h.get("spv") else "") if x)
        note = ""
        if h.get("sheetStatus") and h["sheetStatus"] != h["status"]:
            note = f" Catatan: di sheet tertulis {h['sheetStatus']} ({h['sheetScore'] or 0:g}%) — mohon dicek."
        if (h.get("staleDays") or 0) >= 3:
            note += f" Input omset terakhir {h['lastInput']} ({h['staleDays']} hari sebelum resto lain)."
        if h.get("closingStock") == 0 or (h.get("pnlLines") and not h.get("closingFilled") and h.get("closingStock") is None):
            note += " Stok akhir belum diisi — COGS dihitung tanpa persediaan akhir"
            note += f" (COGS menurut BOM {h['cogsBomPct']:g}%).".replace(".", ",", 1) if h.get("cogsBomPct") else "."
        if changed:
            note += " (standar diubah Bos)"
        out.append(make(
            "resto_sakit", f"outlet:{h['key']}", region_of(h["name"]), 0,
            severity="tinggi" if h["status"] == "TIDAK SEHAT" else "sedang",
            title=f"Resto sakit · {h['outlet']} — {h['status']} {h['score']:g}%",
            summary=(f"periode {h['period']} ({h['from'][8:]}–{h['to'][8:]}): capaian {h['score']:g}% — "
                     + ", ".join(f"{s['label']} {s['detail']}" for s in h["sides"])
                     + (f"; {who}" if who else "") + "." + note),
            impact=(-net if net < 0 else 0) / max(1, h["days"]),
            evidence={"outlet": h["outlet"], "key": h["key"], "period": h["period"], "from": h["from"], "to": h["to"], "days": h["days"],
                      "sides": h["sides"], "score": h["score"], "status": h["status"], "trend": h.get("trend", []),
                      "spv": h.get("spv"), "acm": h.get("acm"), "brand": h.get("brand"), "cogsBomPct": h.get("cogsBomPct"),
                      "sheetStatus": h.get("sheetStatus"), "sheetScore": h.get("sheetScore"),
                      "lastInput": h.get("lastInput"), "staleDays": h.get("staleDays"), "variance": h.get("variance") or [],
                      "varianceTotal": h.get("varianceTotal"), "cogsStatus": h.get("cogsStatus"),
                      "closingStock": h.get("closingStock"), "location": h.get("location"),
                      "topExpenses": sorted([x for x in h.get("pnlLines") or [] if x["line"].lower().startswith("biaya")
                                             and x["amount"]], key=lambda x: -x["amount"])[:5],
                      "standardChanged": changed, "standards": std},
            diagnosis={"sides": [s["side"] for s in bad],
                       "programDirection": [f"{s['label']} ({s['zoneLabel']}): {SIDE_PROGRAM[s['side']]}" for s in bad]}))
    return out


def proyeksi_target(conn: sqlite3.Connection, std: dict[str, float], region_of: Callable[[str], str | None],
                    make: Callable[..., dict[str, Any]], R: dict[str, float]) -> list[dict[str, Any]]:
    tg = conn.execute("SELECT scope_type, scope, month, target_omset FROM target_monthly").fetchall()
    if not tg:
        return []
    from .shelves import LAST_DATE
    end_s = conn.execute(LAST_DATE).fetchone()[0]
    if not end_s:
        return []
    end = date.fromisoformat(end_s)
    month = end_s[:7]
    m_start = end.replace(day=1)
    m_end = (date(end.year + (end.month == 12), end.month % 12 + 1, 1) - timedelta(days=1))
    remaining = [m_end - timedelta(days=i) for i in range((m_end - end).days)]
    hist0 = (end - timedelta(days=27)).isoformat()
    rows = conn.execute("SELECT outlet, date, SUM(sales) FROM omset_daily WHERE date BETWEEN ? AND ? GROUP BY 1, 2",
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
    found: list[dict[str, Any]] = []
    items_at: dict[str, dict[str, dict[str, Any]]] = {}       # location -> item -> row (for transfer recipients)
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
            if qty is None or qty < 0:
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
            items_at.setdefault(loc, {})[item.upper()] = row
            if expiry:
                left = (date.fromisoformat(expiry) - date.fromisoformat(d)).days
                if left <= R["expiryDays"] and (usage is None or usage * max(left, 0) < qty):
                    expiring.append({**row, "daysToExpiry": left})
                    continue
            if qty > 0 and ((dos is not None and dos > limit) or (usage == 0 and basis)):
                heavy.append(row)
        if not heavy and not expiring:
            continue
        found.append({"loc": loc, "d": d, "ltype": ltype, "limit": limit, "heavy": heavy, "expiring": expiring})
    for f in found:
        loc, d, ltype, limit, heavy, expiring = f["loc"], f["d"], f["ltype"], f["limit"], f["heavy"], f["expiring"]
        recipients = _recipients(loc, heavy + expiring, items_at, limit)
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
                      "expiring": sorted(expiring, key=lambda x: x["daysToExpiry"])[:20], "value": round(value),
                      "recipients": recipients},
            diagnosis={"programDirection": ["menu/paket penghabis stok"]
                       + ([f"transfer ke resto terdekat yang butuh: {', '.join(sorted({r['to'] for r in recipients})[:3])}"]
                          if recipients else ["transfer antar-resto (belum ada resto sekota yang kekurangan)"])
                       + ["promo terbatas waktu sebelum kedaluwarsa"]}))
    return out


def city_of(location: str) -> str:
    return location.split(" - ", 1)[0].strip().upper() if " - " in location else ""


def _recipients(loc: str, rows: list[dict[str, Any]], items_at: dict[str, dict[str, dict[str, Any]]],
                limit: float) -> list[dict[str, Any]]:
    """There is no main warehouse: excess goes to another resto of the same city that is short of the item
    (< 7 days of supply, or out of stock while it uses it). Amount = the smaller of the excess and its 7-day need."""
    city = city_of(loc)
    out = []
    for row in rows:
        use = row.get("usagePerDay") or 0
        excess = row["qty"] - use * limit if use else row["qty"] * 0.5
        if excess <= 0:
            continue
        best = []
        for other, items in items_at.items():
            if other == loc or (city and city_of(other) != city):
                continue
            o = items.get(row["item"].upper())
            if not o or not o.get("usagePerDay"):
                continue
            o_dos = o["qty"] / o["usagePerDay"] if o["usagePerDay"] else None
            if o_dos is not None and o_dos < 7:
                need = max(0.0, o["usagePerDay"] * 7 - o["qty"])
                if need > 0:
                    best.append((o_dos, other, need, o))
        for o_dos, other, need, o in sorted(best)[:2]:
            qty = round(min(excess, need), 1)
            if qty <= 0:
                continue
            unit_value = (row["value"] / row["qty"]) if row.get("value") and row["qty"] else None
            out.append({"item": row["item"], "unit": row.get("unit"), "from": loc.strip(), "to": other.strip(), "qty": qty,
                        "value": round(qty * unit_value) if unit_value else None,
                        "toDaysOfSupply": round(o_dos, 1)})
            excess -= qty
    return out[:20]
