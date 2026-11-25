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
  outlet_org      resto -> SPV -> ACM (+ brand): DATABASE AREA COVER / DATA RESTO (kept like a master, not per source)

Two PnL layouts are accepted:
  * the template (absolute Rupiah per period), and
  * the company's "REKAP SIMULASI ALL RESTO" → DATA RESTO sheet (and its brand copies DATA RESTO NGEUMI / DSRUPUT):
    NAMA RESTO, SPV, ACM, PERIODE, OMSET (per hari), COGS %, EXPEND %, % PROFIT, NOMINAL PROFIT, zona per sisi,
    CAPAIAN POIN, STATUS RESTO, JUMLAH HARI, OMSET (total), COGS BOM. Its header sits under a group-header row
    ("TANGGAL UPDATE / SIMULASI CAPAIAN / STATUS") and repeats names (OMSET ×4, COGS ×2, EXPEND ×2): the columns are
    told apart by their values (date, zone text, per-day vs total). The percentages are stored as given — they decide
    the zones — and the Rupiah values are derived from them for the reports.
"""
from __future__ import annotations

import json
import re
from datetime import date, timedelta
from typing import Any, Iterable

SCHEMA = """
CREATE TABLE IF NOT EXISTS pnl_outlet (outlet TEXT, period TEXT, period_start TEXT, period_end TEXT, omset REAL, cogs REAL,
  expense REAL, net_profit REAL, expenses TEXT, source_id TEXT, sheet TEXT, row_no INTEGER, spv TEXT, acm TEXT, brand TEXT,
  days INTEGER, omset_day REAL, cogs_pct REAL, expense_pct REAL, net_pct REAL, cogs_bom_pct REAL, sheet_status TEXT,
  sheet_score REAL, upd_omset TEXT, upd_so TEXT, upd_order TEXT);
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
CREATE TABLE IF NOT EXISTS outlet_org (name TEXT PRIMARY KEY, spv TEXT, acm TEXT, brand TEXT, source_id TEXT, updated_at REAL);
-- per-resto PnL simulation file (Google Sheets): ingredient variance, PnL lines, daily transactions
CREATE TABLE IF NOT EXISTS item_variance (location TEXT, period TEXT, code TEXT, item TEXT, unit TEXT, price REAL,
  opening REAL, ordered REAL, ordered_value REAL, closing REAL, used REAL, should_use REAL, diff_qty REAL,
  diff_value REAL, source_id TEXT, sheet TEXT, row_no INTEGER);
CREATE INDEX IF NOT EXISTS ix_var ON item_variance(location, period);
CREATE TABLE IF NOT EXISTS pnl_line (location TEXT, period TEXT, line TEXT, amount REAL, pct REAL, source_id TEXT,
  sheet TEXT, row_no INTEGER);
CREATE INDEX IF NOT EXISTS ix_pnl_line ON pnl_line(location, period);
CREATE TABLE IF NOT EXISTS outlet_daily (location TEXT, date TEXT, tc REAL, apc REAL, tc_online REAL, apc_online REAL,
  tc_offline REAL, apc_offline REAL, omset_wit REAL, omset_ebm REAL, source_id TEXT, sheet TEXT, row_no INTEGER);
CREATE INDEX IF NOT EXISTS ix_outlet_daily ON outlet_daily(location, date);
CREATE TABLE IF NOT EXISTS outlet_channel_daily (location TEXT, date TEXT, channel TEXT, amount REAL, source_id TEXT,
  sheet TEXT, row_no INTEGER);
CREATE INDEX IF NOT EXISTS ix_chan_daily ON outlet_channel_daily(location, date);
CREATE TABLE IF NOT EXISTS product_month (location TEXT, month TEXT, channel TEXT, product TEXT, category TEXT, qty REAL,
  sales REAL, discount REAL, price REAL, hpp REAL, margin_pct REAL, area TEXT, source_id TEXT, sheet TEXT, row_no INTEGER);
CREATE INDEX IF NOT EXISTS ix_product_month ON product_month(location, month);
CREATE TABLE IF NOT EXISTS outlet_margin (outlet TEXT, month TEXT, channel TEXT, sales_net REAL, cogs REAL, margin_pct REAL,
  discount_pct REAL, status TEXT, source_id TEXT, sheet TEXT, row_no INTEGER);
CREATE TABLE IF NOT EXISTS resto_file (location TEXT, period TEXT, cogs_bom_pct REAL, cogs_status TEXT, so_update TEXT,
  spv TEXT, acm TEXT, file_id TEXT, source_id TEXT, sheet TEXT, row_no INTEGER);
"""
TABLES = ["pnl_outlet", "target_monthly", "stock_snapshot", "stock_move", "item_variance", "pnl_line", "outlet_daily",
          "resto_file", "outlet_channel_daily", "product_month", "outlet_margin"]
PNL_EXTRA = [("spv", "TEXT"), ("acm", "TEXT"), ("brand", "TEXT"), ("days", "INTEGER"), ("omset_day", "REAL"),
             ("cogs_pct", "REAL"), ("expense_pct", "REAL"), ("net_pct", "REAL"), ("cogs_bom_pct", "REAL"),
             ("sheet_status", "TEXT"), ("sheet_score", "REAL"), ("upd_omset", "TEXT"), ("upd_so", "TEXT"),
             ("upd_order", "TEXT")]
PNL_COLS = 12 + len(PNL_EXTRA)


def migrate(conn: Any) -> None:
    """Archives shelved before the company PnL format was known: add the new pnl_outlet columns."""
    have = {r[1] for r in conn.execute("PRAGMA table_info(pnl_outlet)")}
    for c, t in PNL_EXTRA:
        if c not in have:
            conn.execute(f"ALTER TABLE pnl_outlet ADD COLUMN {c} {t}")


def brand_of(sheet: str) -> str:
    s = re.sub(r"[^a-z]", "", (sheet or "").lower())
    return "Ngeumi" if "ngeumi" in s else "D'Sruput" if "sruput" in s else "D'Besto"


def short_name(name: str) -> str:
    """'PADANG - AIR DINGIN' -> 'AIR DINGIN' (the PnL sheet uses the short name, the sales export the long one)."""
    return re.sub(r"\s+", " ", str(name or "").split(" - ", 1)[-1]).strip().upper()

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
    "outlet": ("outlet", "resto", "restoran", "nama outlet", "nama resto", "store"),
    "region": ("wilayah", "region", "area"),
    "month": ("bulan", "periode", "month", "period"),
    "start": ("tanggal mulai", "mulai", "start date", "dari"),
    "end": ("tanggal selesai", "selesai", "end date", "sampai"),
    "omset": ("omset", "omzet", "revenue", "sales", "penjualan", "pendapatan"),
    "cogs": ("cogs", "hpp", "cost of goods sold", "food cost"),
    "expense": ("total expense", "total biaya", "expense", "biaya operasional", "opex", "total opex", "expend"),
    "net": ("net profit", "laba bersih", "net income", "profit bersih", "nett profit", "nominal profit", "% profit"),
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
    "spv": ("spv", "supervisor"),
    "acm": ("acm", "area manager", "area coach"),
}
SIM_MARK = ("capaian poin", "status resto", "jumlah hari", "% profit")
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
    if has("outlet") and has("acm") and not has("omset"):
        return "area_cover"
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
    if kind == "pnl" and any(_n(x) in SIM_MARK for x in cols):
        return parse_sim(list(rows), cols, sid, sheet, first_row)
    if kind == "area_cover":
        seen: dict[str, tuple] = {}
        for r in rows:
            row_no += 1
            name = str(r.get(c["outlet"]) or "").strip()
            if not name:
                continue
            seen[short_name(name)] = (short_name(name), str(r.get(c["spv"]) or "").strip() or None if c["spv"] else None,
                                      str(r.get(c["acm"]) or "").strip() or None, brand_of(sheet))
        return "outlet_org", list(seen.values()), []
    if kind == "pnl":
        known ={c[k] for k in ("outlet", "month", "start", "end", "omset", "cogs", "expense", "net", "gross", "region") if c[k]}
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
                        sid, sheet, row_no) + (None,) * len(PNL_EXTRA))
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


def any_date(v: Any) -> str | None:
    """to_date + '15-Nov-2026' / '15 Agu 2026' (how Google Sheets shows dates)."""
    from .shelves import to_date
    d = to_date(v)
    if d:
        return d
    m = re.fullmatch(r"(\d{1,2})[- /]([a-z]+)\.?[- /](20\d\d)", _n(v))
    if m and m.group(2)[:3] in MONTHS:
        try:
            return date(int(m.group(3)), MONTHS[m.group(2)[:3]], int(m.group(1))).isoformat()
        except ValueError:
            return None
    return None


def parse_sim(rows: list[dict[str, Any]], cols: list[str], sid: str, sheet: str,
              first_row: int) -> tuple[str, list[tuple], list[str]]:
    """DATA RESTO (Rekap Simulasi All Resto) -> pnl_outlet rows with the per-side percentages."""
    from .shelves import num as num0

    def num(v: Any) -> float | None:
        """Google Sheets (id-ID) shows 923.919 / -2.154.058 / 71,07%: dots are thousands there."""
        t = str(v).strip().replace(" ", "") if isinstance(v, str) else ""
        if re.fullmatch(r"-?(Rp)?\d{1,3}(\.\d{3})+(,\d+)?%?", t):
            return float(t.replace("Rp", "").replace(".", "").replace(",", ".").rstrip("%"))
        return num0(v)
    base = lambda name: re.sub(r"_\d+$", "", _n(name))  # noqa: E731  ('OMSET_3' -> 'omset')
    sample = [r for r in rows if any(v not in (None, "") for v in r.values())][:200]

    def role(column: str) -> str:
        vals = [r.get(column) for r in sample if r.get(column) not in (None, "")]
        if not vals:
            return "empty"
        if sum("zone" in _n(v) for v in vals) > len(vals) / 2:
            return "zone"
        def is_date(v: Any) -> bool:
            if isinstance(v, str) and any_date(v) and not re.fullmatch(r"[\d.,%\-\s]+", v):
                return True                   # '24-Nov-2026' / '2026-11-24' (csv export)
            n = num0(v) if not isinstance(v, str) or re.fullmatch(r"\s*\d+(\.\d+)?\s*", v) else None
            return n is not None and 40000 < n < 60000   # xlsx export: Excel serial (2009–2064)
        if sum(1 for v in vals if is_date(v)) > len(vals) / 2:
            return "date"
        nums = [num(v) for v in vals]
        return "num" if sum(x is not None for x in nums) > len(vals) / 2 else "text"

    def family(*names: str) -> list[str]:
        return [x for x in cols if base(x) in names]

    def median(column: str) -> float:
        v = sorted(abs(num(r.get(column)) or 0) for r in sample if num(r.get(column)) is not None)
        return v[len(v) // 2] if v else 0

    def pct_col(column: str | None) -> tuple[str | None, float]:
        """(column, factor): a column of fractions (0.7186 from an xlsx percent cell) is scaled to percent."""
        if not column:
            return None, 1
        raw = [r.get(column) for r in sample if r.get(column) not in (None, "")]
        plain = [num(v) for v in raw if not (isinstance(v, str) and "%" in v) and num(v) is not None]
        return column, (100 if plain and len(plain) == len(raw) and max(abs(x) for x in plain) <= 1.5 else 1)

    def first(names: tuple[str, ...], want: str) -> str | None:
        return next((x for x in family(*names) if role(x) == want), None)

    c_out = col(cols, "outlet")
    c_spv, c_acm = col(cols, "spv"), col(cols, "acm")
    c_period = next((x for x in family("periode", "period") if role(x) == "date"), None)
    omsets = sorted((x for x in family("omset", "omzet") if role(x) == "num"), key=median)
    c_day, c_total = (omsets[0] if omsets else None), (omsets[-1] if len(omsets) > 1 else None)
    c_cogs, f_cogs = pct_col(first(("cogs",), "num"))
    c_exp, f_exp = pct_col(first(("expend", "expense", "biaya"), "num"))
    c_net, f_net = pct_col(first(("% profit", "profit %", "persen profit"), "num"))
    c_bom, f_bom = pct_col(first(("cogs bom",), "num"))
    c_score, f_score = pct_col(first(("capaian poin", "capaian"), "num"))
    c_nom = first(("nominal profit", "net profit"), "num")
    c_status = first(("status resto",), "text")
    c_days = first(("jumlah hari",), "num")
    c_upd_omset = next((x for x in family("omset", "omzet") if role(x) == "date"), None)   # TANGGAL UPDATE group
    c_upd_so, c_upd_order = first(("so",), "date"), first(("data order",), "date")
    warn: list[str] = []
    if not (c_out and c_day and c_cogs and c_exp and c_net):
        missing = [n for n, v in (("NAMA RESTO", c_out), ("OMSET per hari", c_day), ("COGS %", c_cogs),
                                  ("EXPEND %", c_exp), ("% PROFIT", c_net)) if not v]
        return "pnl_outlet", [], [f"Sheet '{sheet}' mirip DATA RESTO tetapi kolom {', '.join(missing)} tidak terbaca."]
    brand = brand_of(sheet)
    out, bad, row_no = [], 0, first_row
    for r in rows:
        row_no += 1
        name = str(r.get(c_out) or "").strip()
        day = num(r.get(c_day))
        p_end = any_date(r.get(c_period)) if c_period else None
        if not name or day is None or not p_end:
            if name or day is not None:
                bad += 1
            continue
        ps = p_end[:8] + "01"
        days = int(num(r.get(c_days)) or 0) if c_days else 0
        pe = (date.fromisoformat(ps) + timedelta(days=days - 1)).isoformat() if 0 < days <= 31 else p_end
        days = days or (date.fromisoformat(pe) - date.fromisoformat(ps)).days + 1

        def p(column: str | None, factor: float) -> float | None:
            v = num(r.get(column)) if column else None
            return round(v * factor, 4) if v is not None else None

        cp, ep, npct = p(c_cogs, f_cogs), p(c_exp, f_exp), p(c_net, f_net)
        omset = (num(r.get(c_total)) if c_total else None) or day * days
        nominal = num(r.get(c_nom)) if c_nom else None
        out.append((short_name(name), p_end[:7], ps, pe, omset,
                    omset * cp / 100 if cp is not None else None, omset * ep / 100 if ep is not None else None,
                    nominal if nominal is not None else (omset * npct / 100 if npct is not None else None),
                    "{}", sid, sheet, row_no,
                    (str(r.get(c_spv) or "").strip() or None) if c_spv else None,
                    (str(r.get(c_acm) or "").strip() or None) if c_acm else None,
                    brand, days, day, cp, ep, npct, p(c_bom, f_bom),
                    (str(r.get(c_status) or "").strip().upper() or None) if c_status else None, p(c_score, f_score),
                    *(any_date(r.get(c)) if c else None for c in (c_upd_omset, c_upd_so, c_upd_order))))
    if bad:
        warn.append(f"{bad} baris DATA RESTO tanpa nama/omset/periode dilewati.")
    return "pnl_outlet", out, warn


def org_rows(table: str, rows: list[tuple]) -> list[tuple]:
    """(name, spv, acm, brand) for outlet_org from a parsed DATA RESTO sheet."""
    if table != "pnl_outlet":
        return []
    return [(r[0], r[12], r[13], r[14]) for r in rows if len(r) > 14 and (r[12] or r[13])]


def template_csv(kind: str) -> str:
    return ";".join(TEMPLATES[kind]) + "\n"
