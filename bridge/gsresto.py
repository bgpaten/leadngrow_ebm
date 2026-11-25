"""Per-resto "PNL SIMULASI" file (Google Sheets) -> shelves.

Every resto keeps one file per month made from the same template (read from the company sheets, Nov 2026):

  DAFTAR ISI                   E3 "KOTA - RESTO", E4 "BULAN NOVEMBER 2026", SUPERVISOR / ACM / AREA labels
  INPUT DATA SO                TANGGAL | BAHAN BAKU | SATUAN | STOK FISIK            (daily physical stock)
  INPUT ORDER                  Tanggal Kirim | Kode (status) | Bahan Baku | Satuan | Qty Terima   (goods received)
  INPUT DATA BOM               TANGGAL | BAHAN BAKU | JUMLAH | SATUAN                (usage by recipe × sales)
  Lap Data Order & Data Stock  per item: KODE, BAHAN BAKU, SATUAN, HARGA, stok awal, order per day, totals, stok
                               akhir, terpakai, penjualan (WIT), selisih (+ Rp); header cells: Update SO, COGS BOM,
                               STATUS COGS PNL (OVER USE / UNDER USE / SESUAI)
  Lap Laba_Rugi Harian         left: PnL lines (label | nominal | %), right: per day TC / APC (online, offline), omset

Input: {sheet title: rows (lists of cell values, as the Sheets API returns them — UNFORMATTED_VALUE with serial
dates, or formatted text)}. Output: rows for stock_snapshot, stock_move, item_variance, pnl_line, outlet_daily,
resto_file. Locations use the file's full name ("MEDAN - MATAHARI RAYA"), the same name as the sales export.
There is no main-warehouse stock at the company: stock is per resto.
"""
from __future__ import annotations

import re
from typing import Any

from .opsdata import MONTHS, _n, any_date

SHEETS = {
    "toc": "DAFTAR ISI",
    "so": "INPUT DATA SO",
    "order": "INPUT ORDER",
    "bom": "INPUT DATA BOM",
    "stock": "Lap Data Order & Data Stock",
    "pnl": "Lap Laba_Rugi Harian",
    "omset": "INPUT OMSET (RESTO)",
}
RANGES = {  # one batchGet per file
    "toc": "'DAFTAR ISI'!A1:G40",
    "so": "'INPUT DATA SO'!A1:D6000",
    "order": "'INPUT ORDER'!A1:E3000",
    "bom": "'INPUT DATA BOM'!A1:D6000",
    "stock": "'Lap Data Order & Data Stock'!A1:AX400",
    "pnl": "'Lap Laba_Rugi Harian'!A1:T80",
    "omset": "'INPUT OMSET (RESTO)'!A1:AI80",
}
CHANNELS = ["gofood", "grabfood", "shopeefood", "gopay", "shopeepay", "tiktok", "qris bri", "voucher", "qpon"]


def num(v: Any) -> float | None:
    """Sheets values: numbers as numbers (UNFORMATTED_VALUE) or id-ID text ('1.087', '(237.600)', '- 44', '72,55%')."""
    if v is None or v == "":
        return None
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).strip().replace(" ", " ")
    if s in ("-", "–", "#N/A", "#REF!", "#DIV/0!", "#VALUE!"):
        return None
    neg = s.startswith("(") and s.endswith(")") or bool(re.match(r"^-\s*\d", s))
    s = re.sub(r"[^\d,.]", "", s)
    if not s:
        return None
    if re.fullmatch(r"\d{1,3}(\.\d{3})+(,\d+)?", s) or ("," in s and "." not in s):
        s = s.replace(".", "").replace(",", ".")
    elif "," in s and "." in s:
        s = s.replace(".", "").replace(",", ".") if s.rfind(",") > s.rfind(".") else s.replace(",", "")
    try:
        x = float(s)
    except ValueError:
        return None
    return -x if neg else x


def pct(v: Any) -> float | None:
    """'72,55%' -> 72.55; 0.7255 (unformatted percent cell) -> 72.55."""
    x = num(v)
    if x is None:
        return None
    if isinstance(v, (int, float)) and abs(x) <= 1.5:
        return round(x * 100, 4)
    return x


def cell(rows: list[list[Any]], r: int, c: int) -> Any:
    return rows[r][c] if 0 <= r < len(rows) and 0 <= c < len(rows[r]) else None


def find(rows: list[list[Any]], text: str, limit: int = 60) -> tuple[int, int] | None:
    t = _n(text)
    for i, row in enumerate(rows[:limit]):
        for j, v in enumerate(row):
            if _n(v).startswith(t):
                return i, j
    return None


def right_of(rows: list[list[Any]], text: str, limit: int = 60) -> Any:
    """First non-empty cell to the right of a label ('COGS BOM :' -> '75,52%')."""
    pos = find(rows, text, limit)
    if not pos:
        return None
    i, j = pos
    return next((v for v in rows[i][j + 1:] if v not in (None, "")), None)


def toc(rows: list[list[Any]]) -> dict[str, Any]:
    """DAFTAR ISI -> location ('MEDAN - MATAHARI RAYA'), month ('2026-11'), spv, acm, area."""
    out: dict[str, Any] = {"location": None, "month": None}
    for row in rows[:8]:
        for v in row:
            s = str(v or "").strip()
            m = re.fullmatch(r"(?i)bulan\s+([a-z]+)\s+(20\d\d)", s)
            if m and m.group(1)[:3].lower() in MONTHS:
                out["month"] = f"{m.group(2)}-{MONTHS[m.group(1)[:3].lower()]:02d}"
            elif " - " in s and not out["location"] and "evalinda" not in s.lower():
                out["location"] = re.sub(r"\s+", " ", s)          # as in the sales export ("BANDUNG - Cijerah")
    for key, label in (("spv", "supervisor"), ("acm", "acm"), ("area", "area")):
        v = right_of(rows, label, 40)
        out[key] = str(v).strip().upper() if v else None
    return out


def parse(sheets: dict[str, list[list[Any]]], sid: str, file_name: str = "") -> dict[str, Any]:
    """-> {"meta": {...}, "tables": {table: rows}, "warnings": [...]}"""
    meta = toc(sheets.get("toc") or [])
    warn: list[str] = []
    loc = meta.get("location")
    if not loc:            # fall back to the file name: 'MATAHARI RAYA_2026.11_PNL SIMULASI'
        loc = file_name.split("_")[0].strip().upper() or None
        warn.append(f"{file_name}: nama resto tidak ada di DAFTAR ISI, dipakai nama file")
    if not meta.get("month"):
        m = re.search(r"_(20\d\d)\.(\d\d)_", file_name)
        meta["month"] = f"{m.group(1)}-{m.group(2)}" if m else None
    month = meta["month"]
    tables: dict[str, list[tuple]] = {k: [] for k in ("stock_snapshot", "stock_move", "item_variance", "pnl_line",
                                                       "outlet_daily", "resto_file", "outlet_channel_daily",
                                                       "target_monthly")}
    if not loc or not month:
        return {"meta": meta, "tables": tables, "warnings": warn + [f"{file_name}: resto/bulan tidak terbaca"]}

    # --- Lap Data Order & Data Stock: prices + per-item variance ----------------------------------------
    st = sheets.get("stock") or []
    price: dict[str, float] = {}
    hdr = find(st, "kode", 20)
    totals = find(st, "total qty order", 20)
    if hdr:
        hi = hdr[0]
        tot_row = totals[0] if totals else hi - 1
        labels = {_n(v): j for j, v in enumerate(st[tot_row]) if v not in (None, "")} if 0 <= tot_row < len(st) else {}

        def at(row: list[Any], *names: str) -> Any:
            j = next((labels[k] for k in labels if any(k.startswith(n) for n in names)), None)
            return row[j] if j is not None and j < len(row) else None

        for k, row in enumerate(st[hi + 1:], start=hi + 2):
            item = str(cell(st, k - 1, 1) or "").strip()
            if not item:
                continue
            p_ = num(cell(st, k - 1, 3))
            if p_:
                price[_n(item)] = p_
            tables["item_variance"].append((
                loc, month, str(cell(st, k - 1, 0) or "").strip() or None, item, str(cell(st, k - 1, 2) or "").strip() or None,
                p_, num(cell(st, k - 1, 4)), num(at(row, "total qty order")), num(at(row, "nominal order")),
                num(at(row, "total qty stok akhir")), num(at(row, "terpakai")), num(at(row, "penjualan")),
                num(at(row, "selisih")), num(at(row, "nominal selisih")), sid, SHEETS["stock"], k))
    else:
        warn.append(f"{loc}: tabel Data Order & Data Stock tidak terbaca")
    tables["resto_file"].append((loc, month, pct(right_of(st, "cogs bom", 6)),
                                 (str(right_of(st, "status  cogs pnl", 6) or right_of(st, "status cogs pnl", 6) or "")
                                  .strip().upper() or None),
                                 any_date(cell(st, (find(st, "update so", 4) or (0, 0))[0] + 1,
                                               (find(st, "update so", 4) or (0, 0))[1])) if find(st, "update so", 4) else None,
                                 meta.get("spv"), meta.get("acm"), None, sid, SHEETS["toc"], 0))

    # --- INPUT DATA SO: daily physical stock ------------------------------------------------------------
    for i, row in enumerate(sheets.get("so") or []):
        if i == 0:
            continue
        d, item, unit, qty = (any_date(cell([row], 0, 0)), str(cell([row], 0, 1) or "").strip(),
                              str(cell([row], 0, 2) or "").strip() or None, num(cell([row], 0, 3)))
        if d and item and qty is not None:
            p_ = price.get(_n(item))
            tables["stock_snapshot"].append((loc, "resto", item, qty, unit, qty * p_ if p_ else None, d, None,
                                             sid, SHEETS["so"], i + 1))

    # --- INPUT ORDER (masuk) and INPUT DATA BOM (pakai) -----------------------------------------------
    for i, row in enumerate(sheets.get("order") or []):
        if i == 0:
            continue
        d, item, unit, qty = (any_date(cell([row], 0, 0)), str(cell([row], 0, 2) or "").strip(),
                              str(cell([row], 0, 3) or "").strip() or None, num(cell([row], 0, 4)))
        if d and item and qty:
            tables["stock_move"].append((loc, item, "masuk", qty, unit, d, None, sid, SHEETS["order"], i + 1))
    for i, row in enumerate(sheets.get("bom") or []):
        if i == 0:
            continue
        d, item, qty, unit = (any_date(cell([row], 0, 0)), str(cell([row], 0, 1) or "").strip(),
                              num(cell([row], 0, 2)), str(cell([row], 0, 3) or "").strip() or None)
        if d and item and qty:
            tables["stock_move"].append((loc, item, "pakai", qty, unit, d, None, sid, SHEETS["bom"], i + 1))

    # --- Lap Laba_Rugi Harian: PnL lines (A:C) + daily TC/APC (I:S) ----------------------------------------
    pl = sheets.get("pnl") or []
    start = find(pl, "pendapatan", 30)
    if start:
        for i in range(start[0] + 1, len(pl)):
            label, amount = str(cell(pl, i, 0) or "").strip(), num(cell(pl, i, 1))
            if label and amount is not None and not label.lower().startswith(("kelengkapan", "periode")):
                tables["pnl_line"].append((loc, month, label, amount, pct(cell(pl, i, 2)), sid, SHEETS["pnl"], i + 1))
    th = find(pl, "tanggal", 6)
    if th:
        i0, j0 = th
        names = {_n(v): j for j, v in enumerate(pl[i0]) if v not in (None, "")}

        def g(row: list[Any], name: str) -> float | None:
            j = names.get(name)
            return num(row[j]) if j is not None and j < len(row) else None

        for i in range(i0 + 1, len(pl)):
            row = pl[i]
            d = any_date(cell(pl, i, j0))
            if not d:
                continue
            tc = g(row, "tc total")
            if not tc and not g(row, "omset wit"):
                continue                                   # day not filled in yet
            tables["outlet_daily"].append((loc, d, tc, g(row, "apc total"), g(row, "tc online"), g(row, "apc online"),
                                           g(row, "tc offline"), g(row, "apc offline"), g(row, "omset wit"),
                                           g(row, "omset ebmsystem"), sid, SHEETS["pnl"], i + 1))
    # --- INPUT OMSET (RESTO): omset per channel per day + monthly target (when the resto filled it in) ---------
    om = sheets.get("omset") or []
    oh = None
    for i, row in enumerate(om[:10]):
        names = [_n(v) for v in row]
        if "tanggal" in names and "omset kotor" in names:
            oh = (i, names)
            break
    if oh:
        i0, names = oh
        cols = {c: names.index(c) for c in CHANNELS if c in names}
        kotor = [j for j, n_ in enumerate(names) if n_ == "omset kotor"]
        for i in range(i0 + 1, len(om)):
            d = any_date(cell(om, i, 0))
            total = num(cell(om, i, kotor[0])) if kotor else None
            if not d or not total:
                continue
            online = 0.0
            for c, j in cols.items():
                v = num(cell(om, i, j))
                if v:
                    tables["outlet_channel_daily"].append((loc, d, c, v, sid, SHEETS["omset"], i + 1))
                    online += v
            tables["outlet_channel_daily"].append((loc, d, "total", total, sid, SHEETS["omset"], i + 1))
    tgt = num(right_of(om, "target omset per bulan", 80))
    if tgt and tgt > 0:
        tables["target_monthly"].append(("outlet", loc, month, tgt, sid, SHEETS["omset"], 0))
    else:
        daily_t = num(right_of(om, "target omset harian", 80))
        if daily_t and daily_t > 0:
            y, m = map(int, month.split("-"))
            import calendar
            tables["target_monthly"].append(("outlet", loc, month, daily_t * calendar.monthrange(y, m)[1], sid,
                                             SHEETS["omset"], 0))
    meta["hasTarget"] = bool(tables["target_monthly"])
    meta["location"] = loc
    return {"meta": meta, "tables": tables, "warnings": warn}
