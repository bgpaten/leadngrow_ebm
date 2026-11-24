"""M7b — Data operasional: PnL simulasi, target bulanan, stok akhir, mutasi stok (spec M7 §3.1).

The company's API is not available yet, so the format is fixed by **templates** (downloadable CSV) and the same column
names are accepted from an API source (JSON records) — once the API exists its fields are mapped to these names.
Column matching is tolerant (case/spacing, a few synonyms); unknown numeric columns of a PnL row are kept as expense
lines, so a company PnL with its own expense breakdown still fits.

Shelves (each row keeps its source + row number):
  pnl_outlet      outlet × period (month or date range): omset, COGS, expense total + breakdown, net profit
  target_monthly  outlet or region × month: target omset
  stock_snapshot  location (resto/gudang) × item × date: qty, unit, value, expiry
  stock_move      location × item × date: in / use / transfer / waste
"""
from __future__ import annotations

import json
import re
from datetime import date, timedelta
from typing import Any, Iterable

SCHEMA = """
CREATE TABLE IF NOT EXISTS pnl_outlet (outlet TEXT, period TEXT, period_start TEXT, period_end TEXT, omset REAL, cogs REAL,
  expense REAL, net_profit REAL, expenses TEXT, source_id TEXT, sheet TEXT, row_no INTEGER);
CREATE INDEX IF NOT EXISTS ix_pnl ON pnl_outlet(outlet, period_start);
CREATE TABLE IF NOT EXISTS target_monthly (scope_type TEXT, scope TEXT, month TEXT, target_omset REAL, source_id TEXT,
  sheet TEXT, row_no INTEGER);
CREATE INDEX IF NOT EXISTS ix_target ON target_monthly(month, scope);
CREATE TABLE IF NOT EXISTS stock_snapshot (location TEXT, location_type TEXT, item TEXT, qty REAL, unit TEXT, value REAL,
  date TEXT, expiry TEXT, source_id TEXT, sheet TEXT, row_no INTEGER);
CREATE INDEX IF NOT EXISTS ix_stock ON stock_snapshot(location, item, date);
CREATE TABLE IF NOT EXISTS stock_move (location TEXT, item TEXT, kind TEXT, qty REAL, unit TEXT, date TEXT, to_location TEXT,
  source_id TEXT, sheet TEXT, row_no INTEGER);
CREATE INDEX IF NOT EXISTS ix_move ON stock_move(location, item, date);
"""
TABLES = ["pnl_outlet", "target_monthly", "stock_snapshot", "stock_move"]

# template columns (what the downloadable CSV contains) — the parsers also accept the synonyms below
TEMPLATES = {
    "pnl": ["Outlet", "Bulan", "Tanggal Mulai", "Tanggal Selesai", "Omset", "COGS", "Gaji", "Sewa", "Utilitas",
            "Marketing", "Komisi Online", "Biaya Lain", "Total Expense", "Net Profit"],
    "target": ["Outlet", "Wilayah", "Bulan", "Target Omset"],
    "stok": ["Lokasi", "Jenis Lokasi", "Item", "Qty", "Satuan", "Nilai", "Tanggal", "Kedaluwarsa"],
    "mutasi": ["Lokasi", "Item", "Jenis Mutasi", "Qty", "Satuan", "Tanggal", "Lokasi Tujuan"],
}
TEMPLATE_HELP = {
    "pnl": "Satu baris per outlet per bulan (isi Bulan, mis. 2026-11) atau per minggu (isi Tanggal Mulai & Selesai). "
           "Kolom biaya boleh ditambah/diganti sesuai PnL perusahaan; Total Expense & Net Profit dihitung bila kosong.",
    "target": "Satu baris per outlet (atau per wilayah bila target hanya per wilayah) per bulan.",
    "stok": "Stok akhir per lokasi per tanggal. Jenis Lokasi: resto atau gudang. Kedaluwarsa boleh kosong.",
    "mutasi": "Jenis Mutasi: masuk, pakai, transfer, waste. Untuk transfer isi Lokasi Tujuan.",
}
SYN = {
    "outlet": ("outlet", "resto", "restoran", "nama outlet", "store"),
    "region": ("wilayah", "region", "area"),
    "month": ("bulan", "periode", "month", "period"),
    "start": ("tanggal mulai", "mulai", "start date", "dari"),
    "end": ("tanggal selesai", "selesai", "end date", "sampai"),
    "omset": ("omset", "omzet", "revenue", "sales", "penjualan", "pendapatan"),
    "cogs": ("cogs", "hpp", "cost of goods sold", "food cost"),
    "expense": ("total expense", "total biaya", "expense", "biaya operasional", "opex", "total opex"),
    "net": ("net profit", "laba bersih", "net income", "profit bersih", "nett profit"),
    "gross": ("gross profit", "laba kotor"),
    "target": ("target omset", "target", "target penjualan"),
    "location": ("lokasi", "outlet", "gudang", "location"),
    "loc_type": ("jenis lokasi", "tipe lokasi", "location type"),
    "item": ("item", "bahan", "nama item", "barang", "sku"),
    "qty": ("qty", "jumlah", "stok", "stock", "quantity"),
    "unit": ("satuan", "unit", "uom"),
    "value": ("nilai", "value", "nilai stok", "total nilai"),
    "date": ("tanggal", "date", "tgl"),
    "expiry": ("kedaluwarsa", "kadaluarsa", "expired", "exp date", "tanggal kedaluwarsa"),
    "move_kind": ("jenis mutasi", "mutasi", "tipe mutasi", "movement type"),   # not bare "jenis": "Jenis Lokasi"
    "to_location": ("lokasi tujuan", "tujuan", "to"),
}
MONTHS = {m: i + 1 for i, m in enumerate(["jan", "feb", "mar", "apr", "mei", "jun", "jul", "agu", "sep", "okt", "nov", "des"])}
MONTHS.update({"may": 5, "aug": 8, "oct": 10, "dec": 12, "agt": 8, "ags": 8})


def _n(v: Any) -> str:
    return re.sub(r"\s+", " ", str(v or "")).strip().lower()


def col(cols: list[str], key: str) -> str | None:
    low = {_n(c): c for c in cols}
    for s in SYN[key]:
        if s in low:
            return low[s]
    for s in SYN[key]:
        hit = next((orig for k, orig in low.items() if k.startswith(s)), None)
        if hit:
            return hit
    return None


def classify_cols(cols: list[str]) -> str | None:
    c = {_n(x) for x in cols}
    has = lambda key: col(list(c), key) is not None  # noqa: E731
    if has("move_kind") and has("item") and has("qty"):
        return "stock_move"
    if has("item") and has("qty") and has("date") and (has("location") or has("loc_type")):
        return "stock_snapshot"
    if has("omset") and has("net") and (has("cogs") or has("expense")) and has("outlet"):
        return "pnl"
    if has("target") and has("month") and (has("outlet") or has("region")) and not has("cogs"):
        return "target"
    return None


def to_month(v: Any) -> str | None:
    """'2026-11' / '2026-11-01' / 'Nov 2026' / 'November 2026' / 11/2026 / Excel serial -> 'YYYY-MM'."""
    from .shelves import to_date
    s = _n(v)
    if not s:
        return None
    m = re.fullmatch(r"(20\d\d)[-/](\d{1,2})(?:[-/]\d{1,2})?(?: .*)?", s)
    if m:
        return f"{m.group(1)}-{int(m.group(2)):02d}"
    m = re.fullmatch(r"(\d{1,2})[-/](20\d\d)", s)
    if m:
        return f"{m.group(2)}-{int(m.group(1)):02d}"
    m = re.fullmatch(r"([a-z]+)\.?\s*(20\d\d)", s)
    if m and m.group(1)[:3] in MONTHS:
        return f"{m.group(2)}-{MONTHS[m.group(1)[:3]]:02d}"
    d = to_date(v)
    return d[:7] if d else None


def month_range(month: str) -> tuple[str, str]:
    y, m = map(int, month.split("-"))
    start = date(y, m, 1)
    end = (date(y + (m == 12), m % 12 + 1, 1) - timedelta(days=1))
    return start.isoformat(), end.isoformat()


def parse(kind: str, rows: Iterable[dict[str, Any]], cols: list[str], sid: str, sheet: str,
          first_row: int = 1) -> tuple[str, list[tuple], list[str]]:
    """-> (table, rows to insert, warnings)."""
    from .shelves import num, to_date
    c = {k: col(cols, k) for k in SYN}
    out: list[tuple] = []
    bad = 0
    row_no = first_row
    if kind == "pnl":
        known = {c[k] for k in ("outlet", "month", "start", "end", "omset", "cogs", "expense", "net", "gross", "region") if c[k]}
        for r in rows:
            row_no += 1
            outlet = str(r.get(c["outlet"]) or "").strip()
            month = to_month(r.get(c["month"])) if c["month"] else None
            s, e = (to_date(r.get(c["start"])) if c["start"] else None), (to_date(r.get(c["end"])) if c["end"] else None)
            if not (s and e) and month:
                s, e = month_range(month)
            omset = num(r.get(c["omset"]))
            if not outlet or not s or omset is None:
                bad += 1
                continue
            lines = {k: num(v) for k, v in r.items() if k not in known and num(v) is not None and str(k).strip()}
            cogs = num(r.get(c["cogs"])) if c["cogs"] else None
            expense = num(r.get(c["expense"])) if c["expense"] else None
            if expense is None and lines:
                expense = sum(lines.values())
            net = num(r.get(c["net"])) if c["net"] else None
            if net is None and cogs is not None and expense is not None:
                net = omset - cogs - expense
            out.append((outlet, month or s[:7], s, e, omset, cogs, expense, net, json.dumps(lines, ensure_ascii=False),
                        sid, sheet, row_no))
        return "pnl_outlet", out, ([f"{bad} baris PnL tanpa outlet/periode/omset dilewati."] if bad else [])
    if kind == "target":
        for r in rows:
            row_no += 1
            month = to_month(r.get(c["month"]))
            tgt = num(r.get(c["target"]))
            outlet = str(r.get(c["outlet"]) or "").strip() if c["outlet"] else ""
            region = str(r.get(c["region"]) or "").strip() if c["region"] else ""
            if not month or tgt is None or not (outlet or region):
                bad += 1
                continue
            out.append(("outlet" if outlet else "wilayah", outlet or region, month, tgt, sid, sheet, row_no))
        return "target_monthly", out, ([f"{bad} baris target tanpa bulan/target/outlet dilewati."] if bad else [])
    if kind == "stock_snapshot":
        for r in rows:
            row_no += 1
            loc, item, d = (str(r.get(c["location"]) or "").strip(), str(r.get(c["item"]) or "").strip(),
                            to_date(r.get(c["date"])))
            qty = num(r.get(c["qty"]))
            if not loc or not item or not d or qty is None:
                bad += 1
                continue
            lt = _n(r.get(c["loc_type"])) if c["loc_type"] else ""
            lt = "gudang" if "gudang" in lt or "gudang" in _n(loc) or "warehouse" in lt else "resto"
            out.append((loc, lt, item, qty, (str(r.get(c["unit"]) or "").strip() or None) if c["unit"] else None,
                        num(r.get(c["value"])) if c["value"] else None, d,
                        to_date(r.get(c["expiry"])) if c["expiry"] else None, sid, sheet, row_no))
        return "stock_snapshot", out, ([f"{bad} baris stok tanpa lokasi/item/tanggal/qty dilewati."] if bad else [])
    if kind == "stock_move":
        for r in rows:
            row_no += 1
            loc, item, d = (str(r.get(c["location"]) or "").strip(), str(r.get(c["item"]) or "").strip(),
                            to_date(r.get(c["date"])))
            qty = num(r.get(c["qty"]))
            k = _n(r.get(c["move_kind"]))
            k = ("masuk" if k.startswith(("masuk", "in", "terima")) else "pakai" if k.startswith(("pakai", "use", "keluar", "jual"))
                 else "transfer" if k.startswith(("transfer", "kirim", "pindah")) else "waste" if k.startswith(("waste", "buang", "rusak"))
                 else k or None)
            if not loc or not item or not d or qty is None or not k:
                bad += 1
                continue
            out.append((loc, item, k, qty, (str(r.get(c["unit"]) or "").strip() or None) if c["unit"] else None, d,
                        (str(r.get(c["to_location"]) or "").strip() or None) if c["to_location"] else None, sid, sheet, row_no))
        return "stock_move", out, ([f"{bad} baris mutasi tidak lengkap dilewati."] if bad else [])
    raise ValueError(kind)


def template_csv(kind: str) -> str:
    return ";".join(TEMPLATES[kind]) + "\n"
