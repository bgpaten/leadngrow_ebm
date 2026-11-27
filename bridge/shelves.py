"""M6a-2 — Arsip sebagai rak berlabel.

After a file is parsed (bigdata.py keeps every row positionally in `source_rows`), each sheet is
recognised and its content is filed onto typed shelves, with provenance (source, sheet, row):

  master_region   wilayah: PB1, % target promo, pembagi hari (from Target sheets)
  master_outlet   outlet + wilayah/area (Target sheets, sales reports)
  master_product  produk + kategori (COGS price table, sales reports)
  price_region    HPP & harga per produk per wilayah, versioned by valid_from (COGS right-hand table)
  recipe          resep/BOM per produk per wilayah (COGS left-hand table)
  promo_form      formulir pengajuan promo (judul, periode, pemohon, penyetuju, media)
  promo_package   paket promo + item, harga promo, profit, and a re-computation with the company
                  method (30% of margin, PB1 10%, rounding to Rp500) to check the extraction
  promo_target    target per outlet (penjualan, rata-rata harian, % target, paket, profit)
  promo_budget    biaya media promo
  sales_daily     laporan penjualan diringkas per tanggal × outlet × kanal × produk; when two uploads
                  cover the same date+outlet, the latest upload wins in the `sales_effective` view (no double
                  counting); older rows are kept, so deleting the newer file brings the older figures back

Sheets that are not recognised are reported as "belum dirak" instead of being guessed.
"""
from __future__ import annotations

import json
import math
import re
import sqlite3
import time
from datetime import date, datetime, timedelta
from typing import Any, Iterator

from .db import Store

SCHEMA = """
CREATE TABLE IF NOT EXISTS master_region (name TEXT PRIMARY KEY, pb1_pct REAL, target_pct REAL, days_divisor REAL,
  source_id TEXT, updated_at REAL);
CREATE TABLE IF NOT EXISTS master_outlet (name TEXT PRIMARY KEY, region TEXT, area TEXT, source_id TEXT, updated_at REAL);
CREATE TABLE IF NOT EXISTS master_product (name TEXT PRIMARY KEY, category TEXT, source_id TEXT, updated_at REAL);
CREATE TABLE IF NOT EXISTS price_region (product TEXT, region TEXT, hpp REAL, price_ex REAL, price_inc REAL,
  margin_rp REAL, margin_pct REAL, online_price REAL, valid_from TEXT, source_id TEXT, sheet TEXT, row_no INTEGER);
CREATE INDEX IF NOT EXISTS ix_price_region ON price_region(product, region, valid_from);
CREATE TABLE IF NOT EXISTS price_channel (product TEXT, region TEXT, channel TEXT, price REAL, valid_from TEXT,
  source_id TEXT, sheet TEXT, row_no INTEGER);
CREATE INDEX IF NOT EXISTS ix_price_channel ON price_channel(region, product);
CREATE TABLE IF NOT EXISTS recipe (product TEXT, region TEXT, ingredient TEXT, qty REAL, unit TEXT, unit_price REAL,
  total REAL, source_id TEXT, sheet TEXT, row_no INTEGER);
CREATE TABLE IF NOT EXISTS promo_form (id TEXT PRIMARY KEY, region TEXT, title TEXT, period TEXT, area_text TEXT,
  outlets_text TEXT, requested_by TEXT, requester_title TEXT, approvers TEXT, media TEXT, avg_profit_pct REAL,
  submitted_on TEXT, start_on TEXT, end_on TEXT, source_id TEXT, sheet TEXT);
CREATE TABLE IF NOT EXISTS promo_package (promo_id TEXT, pkg_no INTEGER, package TEXT, items TEXT, promo_price REAL,
  resto_price REAL, profit_pct REAL, price_in_tax REAL, recomputed_in_tax REAL, rounding_delta REAL, method_ok INTEGER,
  source_id TEXT, sheet TEXT, row_no INTEGER);
CREATE TABLE IF NOT EXISTS promo_target_summary (promo_id TEXT, region TEXT, outlets INTEGER, sum_sales REAL,
  sheet_total_sales REAL, sum_omset_daily REAL, sum_profit_daily REAL, declared_omset_daily REAL,
  declared_profit_daily REAL, declared_omset_30 REAL, declared_profit_30 REAL, source_id TEXT, sheet TEXT);
CREATE TABLE IF NOT EXISTS promo_target (promo_id TEXT, region TEXT, outlet TEXT, sales REAL, avg_daily REAL,
  target_pct REAL, target_omset REAL, target_pkgs REAL, profit REAL, days_divisor REAL, source_id TEXT, sheet TEXT, row_no INTEGER);
CREATE TABLE IF NOT EXISTS promo_budget (promo_id TEXT, region TEXT, category TEXT, item TEXT, qty REAL, price REAL,
  total REAL, source_id TEXT, sheet TEXT, row_no INTEGER);
CREATE TABLE IF NOT EXISTS sales_stage (source_id TEXT, date TEXT, outlet TEXT, area TEXT, channel TEXT, product TEXT,
  category TEXT, qty REAL, sales REAL, discount REAL, subtotal REAL, cogs REAL, rcpt TEXT, hour INTEGER);
CREATE TABLE IF NOT EXISTS sales_hourly (date TEXT, outlet TEXT, channel TEXT, hour INTEGER, receipts INTEGER, sales REAL,
  source_id TEXT, PRIMARY KEY (date, outlet, channel, hour, source_id));
CREATE TABLE IF NOT EXISTS sales_daily (date TEXT, outlet TEXT, area TEXT, channel TEXT, product TEXT, category TEXT,
  qty REAL, sales REAL, discount REAL, subtotal REAL, cogs REAL, lines INTEGER, promo_lines INTEGER, source_id TEXT,
  promo_qty REAL, promo_subtotal REAL,
  PRIMARY KEY (date, outlet, channel, product, source_id));
CREATE TABLE IF NOT EXISTS social_insight (date TEXT, platform TEXT, post TEXT, reach REAL, impressions REAL,
  engagement REAL, clicks REAL, source_id TEXT, sheet TEXT, row_no INTEGER);
CREATE INDEX IF NOT EXISTS ix_social_date ON social_insight(date);
CREATE INDEX IF NOT EXISTS ix_sales_daily_do ON sales_daily(date, outlet);
CREATE TABLE IF NOT EXISTS sales_cover (date TEXT, outlet TEXT, source_id TEXT, seq REAL, PRIMARY KEY (date, outlet, source_id));
CREATE INDEX IF NOT EXISTS ix_sales_cover ON sales_cover(date, outlet, seq);
CREATE VIEW IF NOT EXISTS sales_hourly_effective AS
  SELECT h.* FROM sales_hourly h WHERE h.source_id =
    (SELECT c.source_id FROM sales_cover c WHERE c.date = h.date AND c.outlet = h.outlet ORDER BY c.seq DESC LIMIT 1);
CREATE VIEW IF NOT EXISTS sales_effective AS
  SELECT d.* FROM sales_daily d WHERE d.source_id =
    (SELECT c.source_id FROM sales_cover c WHERE c.date = d.date AND c.outlet = d.outlet ORDER BY c.seq DESC LIMIT 1);
"""

# Daily omset per outlet: WIT product sales where they exist, the company sheets' daily omset (APC/TC dashboard,
# per-resto file) for the other days — so the Analyst works with a year of history even without WIT uploads.
OMSET_VIEWS = """
CREATE VIEW IF NOT EXISTS omset_daily AS
  SELECT outlet, date, SUM(sales) AS sales FROM sales_effective GROUP BY outlet, date
  UNION ALL
  SELECT o.location AS outlet, o.date, MAX(o.omset_wit) AS sales FROM outlet_daily o
   WHERE o.omset_wit > 0 AND NOT EXISTS (SELECT 1 FROM sales_cover c WHERE c.outlet = o.location AND c.date = o.date)
   GROUP BY o.location, o.date;
"""
LAST_DATE = ("SELECT MAX(m) FROM (SELECT MAX(date) m FROM sales_cover UNION ALL "
             "SELECT MAX(date) FROM outlet_daily WHERE omset_wit > 0)")

SHELVES: dict[str, str] = {
    "pnl_outlet": "Operasional · PnL simulasi per outlet",
    "target_monthly": "Operasional · Target bulanan",
    "stock_snapshot": "Operasional · Stok akhir resto & gudang",
    "stock_move": "Operasional · Mutasi stok",
    "item_variance": "Operasional · Selisih bahan baku per resto",
    "pnl_line": "Operasional · Rincian PnL per resto",
    "outlet_daily": "Operasional · Transaksi harian per resto (TC/APC)",
    "resto_file": "Operasional · File PnL simulasi per resto",
    "outlet_channel_daily": "Penjualan · Omset harian per kanal per resto",
    "product_month": "Penjualan · Produk per resto per bulan (qty, sales, HPP, margin)",
    "outlet_margin": "Penjualan · Margin per resto (online / offline)",
    "social_insight": "Sosmed · Insight (ekspor Meta/TikTok)",
    "master_region": "Master · Wilayah",
    "master_outlet": "Master · Outlet",
    "outlet_org": "Master · Resto → SPV → ACM",
    "master_product": "Master · Produk",
    "price_region": "Master · Harga & HPP per wilayah",
    "price_channel": "Master · Harga per kanal (GoFood, GrabFood, …)",
    "recipe": "Master · Resep / BOM",
    "promo_form": "Promo · Formulir pengajuan",
    "promo_package": "Promo · Paket & harga",
    "promo_target": "Promo · Target per outlet",
    "promo_target_summary": "Promo · Ringkasan target wilayah",
    "promo_budget": "Promo · Budget media",
    "sales_daily": "Penjualan · Ringkasan harian",
}
PER_SOURCE = ["price_region", "price_channel", "recipe", "promo_form", "promo_package", "promo_target", "promo_target_summary",
              "promo_budget", "sales_stage", "sales_daily", "sales_cover", "sales_hourly", "pnl_outlet", "target_monthly", "stock_snapshot", "stock_move", "social_insight",
              "item_variance", "pnl_line", "outlet_daily", "resto_file", "outlet_channel_daily", "product_month",
              "outlet_margin"]
PB1 = 0.10
STAGE_INSERT = ("INSERT INTO sales_stage(source_id, date, outlet, area, channel, product, category, qty, sales, discount, "
                "subtotal, cogs, rcpt, hour) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)")
SLASH = 0.30
EXCEL_EPOCH = datetime(1899, 12, 30)


# ------------------------------------------------------------------------- helpers
def norm(v: Any) -> str:
    return re.sub(r"\s+", " ", str(v or "")).strip().lower()


def num(v: Any) -> float | None:
    if v is None or v == "":
        return None
    if isinstance(v, (int, float)):
        return float(v)
    s = re.sub(r"[^0-9,.\-]", "", str(v))
    if not s or s in "-.,":
        return None
    if "," in s and "." in s:
        s = s.replace(".", "").replace(",", ".") if s.rfind(",") > s.rfind(".") else s.replace(",", "")
    elif "," in s:
        s = s.replace(",", ".") if re.fullmatch(r"-?\d+,\d{1,2}", s) else s.replace(",", "")
    try:
        return float(s)
    except ValueError:
        return None


def to_date(v: Any) -> str | None:
    """Excel serial (46327 / 46327.097), ISO, or DD/MM/YYYY -> 'YYYY-MM-DD'."""
    n = num(v) if not isinstance(v, str) or re.fullmatch(r"\s*\d+(\.\d+)?\s*", v or "") else None
    if n is not None and 20000 < n < 80000:
        return (EXCEL_EPOCH + timedelta(days=math.floor(n))).date().isoformat()
    s = str(v or "").strip()
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%Y/%m/%d", "%d/%m/%y"):
        try:
            return datetime.strptime(s[:10], fmt).date().isoformat()
        except ValueError:
            continue
    return None


def to_hour(v: Any) -> int | None:
    """Hour of day from an Excel serial with time (46327.0969 -> 2) or 'YYYY-MM-DD HH:MM[:SS]'."""
    n = num(v) if not isinstance(v, str) or re.fullmatch(r"\s*\d+(\.\d+)?\s*", v or "") else None
    if n is not None and 20000 < n < 80000:
        return min(23, int((n - math.floor(n)) * 24 + 1e-9))
    m = re.search(r"[ T](\d{1,2}):\d{2}", str(v or ""))
    return int(m.group(1)) % 24 if m else None


def region_of(sheet: str) -> str:
    r = re.sub(r"^(cogs|promo|target|budget|bugdet)\s*", "", sheet.strip(), flags=re.I).strip()
    return r.capitalize() if r.isupper() and len(r) > 4 else r


def round500(x: float) -> float:
    return math.floor(x / 500 + 0.5) * 500


def cell(row: list[Any], i: int) -> Any:
    return row[i] if 0 <= i < len(row) else None


def find_col(cols: list[str], *cands: str) -> str | None:
    low = {norm(c): c for c in cols}
    for c in cands:
        if norm(c) in low:
            return low[norm(c)]
    for c in cands:
        hit = next((orig for k, orig in low.items() if k.startswith(norm(c))), None)
        if hit:
            return hit
    return None


# ------------------------------------------------------------------------ menu prices
PRODUCT_COLS = ("nama menu", "menu", "nama produk", "produk", "product", "item", "nama item")
PRICE_COLS = ("harga jual normal", "harga normal", "harga jual", "harga menu", "harga resto", "harga dine in", "harga", "price")
ONLINE_COLS = ("harga online", "harga ojol", "harga gofood", "harga grabfood", "harga shopeefood",
               "harga jual gofood", "harga jual grabfood", "harga jual shopeefood", "harga jual online")
NOT_PRICE = ("harga beli", "harga pokok", "hpp", "harga modal")   # cost columns are never the selling price
CHANNEL_RE = re.compile(r"^harga (?:jual )?(gofood|grabfood|shopeefood|online|ojol|maxim|\d+)$")
REGION_COLS = ("wilayah", "area", "region", "kota", "cabang")


def menu_cols(cols: list[str], regions: set[str] | None = None) -> dict[str, Any] | None:
    """Menu price list layout: product column + a price column (long, with or without a region column) or one price
    column per region (wide). None when the columns do not look like a price list."""
    low = {norm(c): c for c in cols if c not in (None, "")}
    prod = next((low[k] for k in PRODUCT_COLS if k in low), None)
    if not prod or any("hpp" in k for k in low):
        return None
    online = next((low[k] for k in ONLINE_COLS if k in low), None)
    price = next((low[k] for k in PRICE_COLS if k in low), None) or \
        next((orig for k, orig in low.items() if k.startswith("harga") and orig != online
              and not k.startswith(NOT_PRICE) and not CHANNEL_RE.match(k)), None)
    region = next((low[k] for k in REGION_COLS if k in low), None)
    wide = [orig for k, orig in low.items() if regions and k in {norm(r) for r in regions}]
    channels = [orig for k, orig in low.items() if CHANNEL_RE.match(k) and orig != price]
    extra = {"channels": channels, "variant": low.get("varian") or low.get("variant"),
             "category": low.get("kategori") or low.get("category")}
    if price:
        return {"product": prod, "price": price, "online": online, "region": region, "wide": [], **extra}
    if len(wide) >= 1:
        return {"product": prod, "price": None, "online": None, "region": None, "wide": wide, **extra}
    return None


# numbered price columns of the POS "multi jual" export (confirmed by the company, 26 Nov 2026)
POS_CHANNELS = {"4": "shopeefood", "5": "online lain"}


def channel_name(col: str) -> str:
    """'Harga Jual GoFood' -> 'gofood'; 'Harga Jual 4' -> 'shopeefood'; other numbered columns keep their label."""
    m = CHANNEL_RE.match(norm(col))
    if not m:
        return str(col).strip()
    return POS_CHANNELS.get(m.group(1), str(col).strip()) if m.group(1).isdigit() else m.group(1)


def price_num(v: Any) -> float | None:
    """Rupiah price: 'Rp 19.000' / '19.000' / '19,000' -> 19000 (thousands separators, no cents on menu prices)."""
    if isinstance(v, (int, float)):
        return float(v)
    t = re.sub(r"[^0-9.,]", "", str(v or ""))
    if re.fullmatch(r"\d{1,3}([.,]\d{3})+", t):
        return float(re.sub(r"[.,]", "", t))
    return num(t)


def menu_rows(rows: list[dict[str, Any]], lay: dict[str, Any], region: str | list[str] | None, sid: str, sheet: str,
              today: str, channel_rows: list[tuple] | None = None) -> tuple[list[tuple], set[tuple[str, Any]], list[str]]:
    """-> price_region rows (no HPP: price list only), products (+ category), warnings. Channel prices (GoFood,
    GrabFood, …) go to channel_rows. A price of 0 means 'not sold there' and is skipped. Spice-level variants (Lv1–3)
    share one price per product."""
    prices, products, no_region, bad = [], set(), 0, 0
    seen: set[tuple[str, str]] = set()
    fixed = [x for x in (region if isinstance(region, list) else [region]) if x]   # one list for several regions
    for i, r in enumerate(rows, 1):
        prod = str(r.get(lay["product"]) or "").strip()
        if not prod:
            continue
        cat = str(r.get(lay.get("category")) or "").strip() or None if lay.get("category") else None
        regs = [str(r.get(lay["region"]) or "").strip()] if lay.get("region") else (fixed or [None])
        if lay.get("channels") and channel_rows is not None:
            for reg0 in regs:
                for col in lay["channels"]:
                    v = price_num(r.get(col))
                    if reg0 and v and v > 0 and (prod, reg0, col) not in seen:
                        seen.add((prod, reg0, col))
                        channel_rows.append((prod, reg0, channel_name(col), v, today, sid, sheet, i))
        pairs = [(c, r.get(c)) for c in lay["wide"]] if lay["wide"] else [(g, r.get(lay["price"])) for g in regs]
        for reg, val in pairs:
            inc = price_num(val)
            if inc is None or inc == 0:
                continue
            if inc < 0:
                bad += 1
                continue
            if not reg:
                no_region += 1
                continue
            if (prod, reg) in seen:                       # another variant row of the same product
                continue
            seen.add((prod, reg))
            onl = price_num(r.get(lay["online"])) if lay["online"] else None
            prices.append((prod, reg, None, round(inc / 1.1, 2), inc, None, None, onl or None, today, sid, sheet, i))
            products.add((prod, cat))
    w = []
    if no_region:
        w.append(f"{no_region} harga di '{sheet}' tanpa wilayah — beri kolom Wilayah atau sebut wilayah di nama sheet/berkas.")
    if bad:
        w.append(f"{bad} harga di '{sheet}' ≤ 0 — dilewati.")
    return prices, products, w


# ------------------------------------------------------------------------ classifier
# Former companies, now merged into Evalinda Berkah Mandiri (spec §7 #22): their sheets are history, not live data.
LEGACY_RE = re.compile(r"\bSBA\b|sultan\s*adam", re.I)


def ops_header(info: dict[str, Any]) -> tuple[int, list[int], list[str], str] | None:
    """Operational sheets whose header is not the first filled row (company sheets put a title or a group-header
    row above it): -> (position among the sheet's first rows, column indexes, names, kind)."""
    from .bigdata import _clean_header
    from .opsdata import classify_cols
    for i, row in enumerate(info.get("rawHead") or []):
        hdr = _clean_header(row)
        kind = classify_cols([h for _, h in hdr]) if len(hdr) >= 3 else None
        if kind:
            return i, [j for j, _ in hdr], [h for _, h in hdr], kind
    return None


def classify(info: dict[str, Any]) -> str:
    from .opsdata import classify_cols
    ops = classify_cols(list(info.get("columns") or []))
    if ops:
        return ops                  # M7b: pnl / target / stock_snapshot / stock_move / area_cover
    found = ops_header(info)
    if found:
        return found[3]
    cols = {norm(c) for c in info.get("columns") or []}
    head = " | ".join(norm(c) for row in info.get("rawHead") or [] for c in row if c not in (None, ""))
    if {"produk", "qty", "sales"} <= cols and any(c.startswith("tanggal") or c == "date" for c in cols):
        return "sales"
    if any(c in cols for c in ("reach", "jangkauan", "impressions", "tayangan")) and \
            any(c.startswith(("tanggal", "date")) for c in cols):
        return "social_insight"     # export of Meta/TikTok insights (until the API connector exists)
    if {"wilayah", "produk", "hpp"} <= cols:
        return "hpp_list"           # the HPP template the bridge hands out (Pusat Data → Kecukupan), filled in
    if "bahan baku" in cols and "hpp" in cols:
        return "cogs"
    if "formulir pengajuan" in head or "slashing value" in head or "harga in pb1" in head:
        return "promo_form"
    if "harga promo produk" in head or "target pencapaian promo" in head:
        return "promo_target"
    if {"deskripsi", "jml", "harga", "total"} <= cols:
        return "promo_budget"
    if menu_cols(list(info.get("columns") or [])):
        return "menu_price"          # daftar harga jual menu (per wilayah: kolom Wilayah, atau satu kolom per wilayah)
    return "unknown"


# ----------------------------------------------------------------------------- shelver
class Shelver:
    def __init__(self, store: Store, bigdata: Any):
        self.store = store
        self.bd = bigdata
        from .opsdata import SCHEMA as OPS_SCHEMA
        with store._lock, store._conn:
            store._conn.executescript(SCHEMA)
            store._conn.executescript(OPS_SCHEMA)
            from .opsdata import migrate
            migrate(store._conn)
            store._conn.executescript(OMSET_VIEWS)
            store._conn.execute("DELETE FROM price_region WHERE region LIKE '#%'")   # '#N/A (… XLOOKUP …)' is not a region
            have = {r[1] for r in store._conn.execute("PRAGMA table_info(sales_daily)")}
            for col in ("promo_qty", "promo_subtotal"):        # M6e: archives shelved before PDCA existed
                if col not in have:
                    store._conn.execute(f"ALTER TABLE sales_daily ADD COLUMN {col} REAL")
            stage = {r[1] for r in store._conn.execute("PRAGMA table_info(sales_stage)")}
            for col, typ in (("rcpt", "TEXT"), ("hour", "INTEGER")):  # M7a: receipts & hour of day
                if col not in stage:
                    store._conn.execute(f"ALTER TABLE sales_stage ADD COLUMN {col} {typ}")

    # -- generic access for the API ---------------------------------------------------
    def summary(self) -> list[dict[str, Any]]:
        out = []
        with self.store._lock:
            for t, label in SHELVES.items():
                n = self.store._conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
                item: dict[str, Any] = {"name": t, "label": label, "rows": n}
                if t == "sales_daily" and n:
                    lo, hi, outlets, days = self.store._conn.execute(
                        "SELECT MIN(date), MAX(date), COUNT(DISTINCT outlet), COUNT(DISTINCT date) FROM sales_cover").fetchone()
                    item.update(dateFrom=lo, dateTo=hi, outlets=outlets, days=days)
                out.append(item)
        return out

    def browse(self, shelf: str, limit: int = 50, offset: int = 0, q: str = "", region: str = "") -> dict[str, Any]:
        if shelf not in SHELVES:
            raise KeyError(shelf)
        with self.store._lock:
            cols = [r[1] for r in self.store._conn.execute(f"PRAGMA table_info({shelf})")]
            where, args = [], []
            if region and "region" in cols:
                where.append("region = ?")
                args.append(region)
            if q:
                text_cols = [c for c in cols if c in ("name", "product", "outlet", "ingredient", "title", "package", "item")]
                if text_cols:
                    where.append("(" + " OR ".join(f"{c} LIKE ?" for c in text_cols) + ")")
                    args += [f"%{q}%"] * len(text_cols)
            sql_where = (" WHERE " + " AND ".join(where)) if where else ""
            total = self.store._conn.execute(f"SELECT COUNT(*) FROM {shelf}{sql_where}", args).fetchone()[0]
            rows = self.store._conn.execute(f"SELECT * FROM {shelf}{sql_where} LIMIT ? OFFSET ?", args + [limit, offset]).fetchall()
        return {"shelf": shelf, "label": SHELVES[shelf], "columns": cols, "total": total,
                "rows": [dict(zip(cols, r)) for r in rows]}

    def purge(self, sid: str) -> None:
        """Remove everything a deleted source put on the shelves (masters keep their rows)."""
        with self.store._lock, self.store._conn:
            for t in PER_SOURCE:
                self.store._conn.execute(f"DELETE FROM {t} WHERE source_id=?", (sid,))

    # -- entry point (runs in the ingest worker thread) --------------------------------
    def shelve(self, sid: str) -> dict[str, Any]:
        src = self.store.get_source(sid) or {}
        self.purge(sid)
        results, warnings, sales_sheets = [], [], []
        for info in src.get("sheets") or []:
            kind = classify(info)
            key = info.get("key", info.get("name", ""))
            name = info.get("name") or key
            if kind == "unknown" and menu_cols(list(info.get("columns") or []), self.known_regions()):
                kind = "menu_price"       # wide price list: one column per known region
            if kind == "menu_price" and LEGACY_RE.search(name):
                kind = "unknown"          # former companies' price lists never reach the price shelf
            region = region_of(name) if kind in ("cogs", "promo_form", "promo_target", "promo_budget") else None
            res: dict[str, Any] = {"sheet": name, "type": kind, "region": region, "shelves": {}}
            ai = info.get("aiDecision")
            if ai:
                res["ai"] = ai
            if kind == "menu_price":
                regs = info.get("regions") or self.regions_in(name, src.get("name") or "")
                res["region"] = ", ".join(regs) or None
            if kind == "unknown" and ai and ai.get("type") == "skip":
                res["type"] = "skip"
                results.append({**res, "warnings": []})
                continue
            try:
                if kind == "cogs":
                    res["shelves"], w = self._cogs(sid, key, region)
                elif kind == "promo_form":
                    res["shelves"], w = self._promo_form(sid, key, region)
                elif kind == "promo_target":
                    res["shelves"], w = self._promo_target(sid, key, region)
                elif kind == "promo_budget":
                    res["shelves"], w = self._promo_budget(sid, key, region)
                elif kind in ("pnl", "target", "stock_snapshot", "stock_move", "area_cover"):
                    res["shelves"], w = self._ops(sid, key, kind)
                elif kind == "social_insight":
                    res["shelves"], w = self._social(sid, key)
                elif kind == "hpp_list":
                    res["shelves"], w = self._hpp_list(sid, key)
                elif kind == "menu_price":
                    res["shelves"], w = self._menu_price(sid, key, name, src.get("name") or "")
                elif kind == "sales":
                    staged, w = self._sales_stage(sid, key)
                    res["shelves"], res["staged"] = {}, staged
                    sales_sheets.append(res)
                elif ai and ai.get("rejected"):
                    w = [f"Sheet '{name}' belum dirak — agent mengusulkan {ai.get('proposed') or '?'}, tetapi {ai.get('reason')}."]
                else:
                    w = [f"Sheet '{name}' belum dirak — jenisnya belum dikenali."]
            except Exception as exc:  # noqa: BLE001 — one odd sheet must not stop the others
                w = [f"Sheet '{name}' gagal dirak: {exc}"]
                res["type"] = "error"
            if LEGACY_RE.search(name):
                w = list(w) + [f"Sheet '{name.strip()}' berasal dari perusahaan lama (SBA / Sultan Adam, sudah tidak "
                               "beroperasi) — disimpan sebagai arsip, tidak dipakai Finance."]
                res["legacy"] = True
            res["warnings"] = w
            warnings += w
            results.append(res)
        if sales_sheets:
            # one sales export may span several sheets (Excel stops at 1,048,576 rows): aggregate them together
            try:
                shelves, w, coverage = self._sales_finalize(sid)
                sales_sheets[0]["shelves"] = shelves
                for r in sales_sheets:
                    r["coverage"] = coverage
                sales_sheets[0]["warnings"] += w
                warnings += w
            except Exception as exc:  # noqa: BLE001
                warnings.append(f"Ringkasan penjualan gagal dibuat: {exc}")
        summary: dict[str, int] = {}
        for r in results:
            for shelf, n in r["shelves"].items():
                summary[shelf] = summary.get(shelf, 0) + n
        src = self.store.get_source(sid) or src
        src.update(classification=results, shelfSummary=summary, warnings=warnings, shelvedAt=time.time())
        self.store.save_source(src)
        return src

    def _exec_many(self, sql: str, rows: list[tuple]) -> None:
        if rows:
            with self.store._lock, self.store._conn:
                self.store._conn.executemany(sql, rows)

    def _upsert_outlets(self, rows: list[tuple[str, str | None, str | None]], sid: str) -> None:
        now = time.time()
        self._exec_many(
            "INSERT INTO master_outlet(name, region, area, source_id, updated_at) VALUES(?,?,?,?,?) "
            "ON CONFLICT(name) DO UPDATE SET region=COALESCE(excluded.region, region), area=COALESCE(excluded.area, area), "
            "source_id=excluded.source_id, updated_at=excluded.updated_at",
            [(n, r, a, sid, now) for n, r, a in rows])

    def _upsert_products(self, rows: list[tuple[str, str | None]], sid: str) -> None:
        now = time.time()
        self._exec_many(
            "INSERT INTO master_product(name, category, source_id, updated_at) VALUES(?,?,?,?) "
            "ON CONFLICT(name) DO UPDATE SET category=COALESCE(excluded.category, category), "
            "source_id=excluded.source_id, updated_at=excluded.updated_at",
            [(n, c, sid, now) for n, c in rows])

    # -- COGS: recipe (left) + price list (right) -------------------------------------
    def _cogs(self, sid: str, sheet: str, region: str) -> tuple[dict[str, int], list[str]]:
        info = next(sh for sh in self.store.get_source(sid)["sheets"] if sh.get("key", sh.get("name")) == sheet)
        cols = info["columns"]
        c_prod, c_ing = find_col(cols, "Produk"), find_col(cols, "Bahan Baku")
        c_qty = find_col(cols, "Jumlah", "Gramasi")
        c_unit, c_uprice, c_total = find_col(cols, "Satuan"), find_col(cols, "Harga Satuan"), find_col(cols, "Harga Total")
        c_prod2 = next((c for c in cols if norm(c).startswith("produk") and c != c_prod), None)
        c_hpp = find_col(cols, "HPP")
        c_ex, c_inc = find_col(cols, "Harga Jual Resto Exc Resto Tax"), find_col(cols, "Harga Jual Resto Inc Resto Tax")
        c_mrp, c_mpct = find_col(cols, "Margin (Rp)"), find_col(cols, "Margin (%)")
        c_online = find_col(cols, "Pembulatan Harga Online") or find_col(cols, "Harga Online 50%")
        today = date.today().isoformat()
        recipe, prices, products, tagged = [], [], set(), 0
        row_no = int(info["headerRow"])
        for r in self.bd.iter_data_rows(sid, sheet):
            row_no += 1
            prod, ing = str(r.get(c_prod) or "").strip(), str(r.get(c_ing) or "").strip()
            if prod and ing:
                recipe.append((prod, region, ing, num(r.get(c_qty)), r.get(c_unit), num(r.get(c_uprice)),
                               num(r.get(c_total)), sid, sheet, row_no))
            p2 = str(r.get(c_prod2) or "").strip() if c_prod2 else ""
            if p2 and (num(r.get(c_hpp)) is not None or num(r.get(c_inc)) is not None):
                mp = num(r.get(c_mpct))
                prices.append((p2, region, num(r.get(c_hpp)), num(r.get(c_ex)), num(r.get(c_inc)), num(r.get(c_mrp)),
                               mp * 100 if mp is not None and abs(mp) <= 1.5 else mp, num(r.get(c_online)),
                               today, sid, sheet, row_no))
                products.add(p2)
                if region and region.lower() != "sumbar" and "(sumbar)" in p2.lower():
                    tagged += 1
        self._exec_many("INSERT INTO recipe VALUES(?,?,?,?,?,?,?,?,?,?)", recipe)
        self._exec_many("INSERT INTO price_region VALUES(?,?,?,?,?,?,?,?,?,?,?,?)", prices)
        self._upsert_products([(p, None) for p in products], sid)
        w = []
        if tagged:
            w.append(f"{tagged} produk di sheet '{sheet}' berlabel '(SUMBAR)' padahal wilayah {region} — perlu dicek.")
        return {"recipe": len(recipe), "price_region": len(prices), "master_product": len(products)}, w

    # -- M7b operational data (PnL, target, stock) ---------------------------------------
    def _ops(self, sid: str, sheet: str, kind: str) -> tuple[dict[str, int], list[str]]:
        from .opsdata import classify_cols, org_rows, parse
        info = next(sh for sh in self.store.get_source(sid)["sheets"] if sh.get("key", sh.get("name")) == sheet)
        if classify_cols(list(info["columns"])) == kind:
            data, cols, hdr_row = self.bd.iter_data_rows(sid, sheet), info["columns"], int(info["headerRow"])
        else:                                   # header found further down (under a title / group-header row)
            pos, idx, cols, _ = ops_header(info)
            raw = self.bd.raw_rows(sid, sheet, limit=1_000_000)
            hdr_row = raw[pos][0]
            data = ({n: (vals[i] if i < len(vals) else None) for i, n in zip(idx, cols)} for r, vals in raw if r > hdr_row)
        table, rows, w = parse(kind, data, cols, sid, sheet, hdr_row)
        res = {table: len(rows)}
        if table == "outlet_org":
            self._upsert_org(rows, sid)
            return res, w
        if rows:
            self._exec_many(f"INSERT INTO {table} VALUES({','.join('?' * len(rows[0]))})", rows)
        org = org_rows(table, rows)
        if org:
            self._upsert_org(org, sid)
            res["outlet_org"] = len(org)
        return res, w

    def shelve_table(self, sid: str, name: str, rows: list[list[Any]]) -> dict[str, Any]:
        """A sheet read from Google Sheets (2-D values): find its header among the first rows, then file it like an
        uploaded operational sheet. Rows of `sid` are not purged here (the caller purges once per pass)."""
        from .bigdata import _clean_header
        from .opsdata import classify_cols, org_rows, parse
        for i, row in enumerate(rows[:12]):
            hdr = _clean_header(row)
            kind = classify_cols([h for _, h in hdr]) if len(hdr) >= 3 else None
            if kind:
                break
        else:
            return {"type": "unknown", "shelves": {}, "warnings": [f"Sheet '{name}' belum dikenali (tidak ditebak)."]}
        idx, cols = [j for j, _ in hdr], [h for _, h in hdr]
        data = ({n: (vals[j] if j < len(vals) else None) for j, n in zip(idx, cols)} for vals in rows[i + 1:])
        table, out, w = parse(kind, data, cols, sid, name, i + 1)
        res = {table: len(out)}
        if table == "outlet_org":
            self._upsert_org(out, sid)
        elif out:
            self._exec_many(f"INSERT INTO {table} VALUES({','.join('?' * len(out[0]))})", out)
            org = org_rows(table, out)
            if org:
                self._upsert_org(org, sid)
                res["outlet_org"] = len(org)
        return {"type": kind, "shelves": res, "warnings": w}

    def replace_rows(self, sid: str, tables: dict[str, list[tuple]]) -> dict[str, int]:
        """Replace everything `sid` filed before with these rows (one Google file = one pull), in one transaction."""
        with self.store._lock, self.store._conn:
            for t in PER_SOURCE:
                self.store._conn.execute(f"DELETE FROM {t} WHERE source_id=?", (sid,))
            for t, rows in tables.items():
                if rows:
                    self.store._conn.executemany(f"INSERT INTO {t} VALUES({','.join('?' * len(rows[0]))})", rows)
        return {t: len(r) for t, r in tables.items() if r}

    def purge_prefix(self, prefix: str) -> None:
        with self.store._lock, self.store._conn:
            for t in PER_SOURCE:
                self.store._conn.execute(f"DELETE FROM {t} WHERE source_id LIKE ?", (prefix + "%",))

    def _upsert_org(self, rows: list[tuple], sid: str) -> None:
        now = time.time()
        self._exec_many(
            "INSERT INTO outlet_org(name, spv, acm, brand, source_id, updated_at) VALUES(?,?,?,?,?,?) "
            "ON CONFLICT(name) DO UPDATE SET spv=COALESCE(excluded.spv, spv), acm=COALESCE(excluded.acm, acm), "
            "brand=COALESCE(excluded.brand, brand), source_id=excluded.source_id, updated_at=excluded.updated_at",
            [(n, s, a, b, sid, now) for n, s, a, b in rows])

    def shelve_records(self, sid: str, name: str, records: list[dict[str, Any]]) -> dict[str, Any] | None:
        """API source (JSON records): file PnL / target / stock rows onto the same shelves. Replaces what this
        source filed before (each sync is a full pull). None when the records are not operational data."""
        from .opsdata import classify_cols, parse
        cols = sorted({k for r in records[:200] for k in r})
        kind = classify_cols(cols)
        if not kind:
            return None
        self.purge(sid)
        table, rows, w = parse(kind, records, cols, sid, name, 0)
        from .opsdata import org_rows
        if table == "outlet_org":
            self._upsert_org(rows, sid)
        elif rows:
            self._exec_many(f"INSERT INTO {table} VALUES({','.join('?' * len(rows[0]))})", rows)
            if org_rows(table, rows):
                self._upsert_org(org_rows(table, rows), sid)
        return {"type": kind, "shelves": {table: len(rows)}, "warnings": w}

    # -- Social insight export (Meta / TikTok) ------------------------------------------
    def _social(self, sid: str, sheet: str) -> tuple[dict[str, int], list[str]]:
        info = next(sh for sh in self.store.get_source(sid)["sheets"] if sh.get("key", sh.get("name")) == sheet)
        cols = info["columns"]
        c = {k: find_col(cols, *v) for k, v in {
            "date": ("Tanggal", "Date", "Tanggal Publikasi", "Publish time"), "platform": ("Platform", "Kanal", "Channel"),
            "post": ("Postingan", "Post", "Judul", "Caption", "Permalink"),
            "reach": ("Reach", "Jangkauan"), "impressions": ("Impressions", "Tayangan", "Views"),
            "engagement": ("Engagement", "Interaksi", "Keterlibatan"), "clicks": ("Clicks", "Klik", "Link clicks")}.items()}
        rows, bad = [], 0
        row_no = int(info["headerRow"])
        for r in self.bd.iter_data_rows(sid, sheet):
            row_no += 1
            d = to_date(r.get(c["date"])) if c["date"] else None
            if not d:
                bad += 1
                continue
            rows.append((d, str(r.get(c["platform"]) or "").strip() or None, str(r.get(c["post"]) or "").strip()[:200] or None,
                         num(r.get(c["reach"])), num(r.get(c["impressions"])), num(r.get(c["engagement"])),
                         num(r.get(c["clicks"])), sid, sheet, row_no))
        self._exec_many("INSERT INTO social_insight VALUES(?,?,?,?,?,?,?,?,?,?)", rows)
        return {"social_insight": len(rows)}, ([f"{bad} baris insight tanpa tanggal dilewati."] if bad else [])

    # -- menu price list (harga jual per wilayah) --------------------------------------
    def known_regions(self) -> set[str]:
        with self.store._lock:
            q = lambda sql: [r[0] for r in self.store._conn.execute(sql).fetchall() if r[0]]  # noqa: E731
            return set(q("SELECT name FROM master_region") + q("SELECT DISTINCT region FROM master_outlet")
                       + q("SELECT DISTINCT region FROM price_region"))

    def regions_in(self, *texts: str) -> list[str]:
        """Every known region named in the sheet / file name — one price list can serve several regions."""
        regs = sorted(self.known_regions(), key=len, reverse=True)
        for t in texts:
            low = norm(t)
            hits = [r for r in regs if norm(r) and re.search(rf"\b{re.escape(norm(r))}\b", low)]
            if hits:
                return hits
        return []

    def region_in(self, *texts: str) -> str | None:
        """A known region named in a sheet / file name ('Harga Menu Sumbar.xlsx' -> Sumbar)."""
        regs = sorted(self.known_regions(), key=len, reverse=True)
        for t in texts:
            low = norm(t)
            hit = next((r for r in regs if norm(r) and re.search(rf"\b{re.escape(norm(r))}\b", low)), None)
            if hit:
                return hit
        return None

    def _menu_price(self, sid: str, sheet: str, name: str, file_name: str) -> tuple[dict[str, int], list[str]]:
        info = next(sh for sh in self.store.get_source(sid)["sheets"] if sh.get("key", sh.get("name")) == sheet)
        lay = menu_cols(info["columns"], self.known_regions())
        if not lay:
            return {}, [f"Sheet '{name}' tidak terbaca sebagai daftar harga."]
        rows = list(self.bd.iter_data_rows(sid, sheet))
        chans: list[tuple] = []
        regions = info.get("regions") or self.regions_in(name, file_name)
        prices, products, w = menu_rows(rows, lay, regions, sid, sheet, date.today().isoformat(), chans)
        unnamed = sorted({c[2] for c in chans if c[2].lower().startswith("harga")})
        if unnamed:
            w.append(f"Kolom {', '.join(unnamed)} berisi harga tapi kanalnya belum diketahui — disimpan dengan nama kolomnya.")
        return self.shelve_prices(sid, prices, products, chans), w

    def shelve_prices(self, sid: str, prices: list[tuple], products: set[tuple[str, Any]],
                      channels: list[tuple] | None = None) -> dict[str, int]:
        self._exec_many("INSERT INTO price_region VALUES(?,?,?,?,?,?,?,?,?,?,?,?)", prices)
        if channels:
            self._exec_many("INSERT INTO price_channel VALUES(?,?,?,?,?,?,?,?)", channels)
        self._upsert_products(sorted(products, key=lambda x: x[0]), sid)
        return {"price_region": len(prices), **({"price_channel": len(channels)} if channels else {}),
                "master_product": len(products)}

    # -- HPP list (filled-in template) -------------------------------------------------
    def _hpp_list(self, sid: str, sheet: str) -> tuple[dict[str, int], list[str]]:
        info = next(sh for sh in self.store.get_source(sid)["sheets"] if sh.get("key", sh.get("name")) == sheet)
        cols = info["columns"]
        c_reg, c_prod, c_cat, c_hpp = (find_col(cols, "Wilayah"), find_col(cols, "Produk"), find_col(cols, "Kategori"),
                                       find_col(cols, "HPP"))
        c_inc = find_col(cols, "Harga Resto Inc PB1") or find_col(cols, "Harga")
        today = date.today().isoformat()
        prices, products, empty, bad = [], set(), 0, 0
        row_no = int(info["headerRow"])
        for r in self.bd.iter_data_rows(sid, sheet):
            row_no += 1
            reg, prod = str(r.get(c_reg) or "").strip(), str(r.get(c_prod) or "").strip()
            if not reg or not prod:
                continue
            hpp, inc = num(r.get(c_hpp)), num(r.get(c_inc)) if c_inc else None
            if hpp is None:
                empty += 1
                continue
            if hpp <= 0 or (inc is not None and inc <= 0):
                bad += 1
                continue
            ex = round(inc / 1.1, 2) if inc else None
            prices.append((prod, reg, hpp, ex, inc, round(ex - hpp, 2) if ex else None,
                           round((ex - hpp) / ex * 100, 2) if ex else None, None, today, sid, sheet, row_no))
            products.add((prod, r.get(c_cat) if c_cat else None))
        self._exec_many("INSERT INTO price_region VALUES(?,?,?,?,?,?,?,?,?,?,?,?)", prices)
        self._upsert_products(sorted(products), sid)
        w = []
        if empty:
            w.append(f"{empty} baris di '{sheet}' HPP-nya masih kosong — dilewati, tetap tercatat sebagai Permintaan Data.")
        if bad:
            w.append(f"{bad} baris di '{sheet}' berisi HPP/harga ≤ 0 — dilewati.")
        return {"price_region": len(prices), "master_product": len(products)}, w

    # -- Promo form ---------------------------------------------------------------------
    def _promo_form(self, sid: str, sheet: str, region: str) -> tuple[dict[str, int], list[str]]:
        rows = self.bd.raw_rows(sid, sheet)

        def after(label: str, row: list[Any]) -> Any:
            for i, c in enumerate(row):
                if norm(c) == norm(label):
                    return next((x for x in row[i + 1:] if x not in (None, "")), None)
            return None

        def value(label: str) -> Any:
            for _, row in rows:
                v = after(label, row)
                if v is not None:
                    return v
            return None

        title = next((str(c).strip() for _, row in rows for c in row
                      if isinstance(c, str) and c.strip().upper().startswith("PROMO ")), None)
        period, area = value("PERIODE"), value("UNTUK KEPERLUAN")
        outlets = next((after("RESTO", row) for _, row in rows if any(norm(c) == "untuk keperluan" for c in row)), None)
        pid = f"{sid}:{region}"

        packages, warnings = [], []
        i = 0
        while i < len(rows):
            rno, row = rows[i]
            labels = {norm(c): j for j, c in enumerate(row) if isinstance(c, str)}
            if "harga in pb1" not in labels:
                i += 1
                continue
            col = {k: labels.get(k) for k in labels}
            c_in = labels["harga in pb1"]
            c_hpp = labels.get("hpp")
            c_round = next((j for k, j in labels.items() if k.startswith("pembulatan harga promo")), None)
            c_resto = next((j for k, j in labels.items() if k.startswith("pembulatan 20%")), None)
            pkg_name = str(cell(row, c_in - 1) or f"Paket {len(packages) + 1}").strip()
            pkg_no = num(cell(row, c_in - 2))
            c_intax = labels.get("harga in tax pb1")
            items, promo_price, resto_price, profit, in_tax = [], None, None, None, None
            j = i + 1
            while j < len(rows):
                _, r = rows[j]
                name = cell(r, c_in - 1)
                if norm(name) == "total":
                    break
                if name not in (None, "") and num(cell(r, c_in)) is not None:
                    items.append({"name": str(name).strip(), "price_inc": num(cell(r, c_in)),
                                  "hpp": num(cell(r, c_hpp)) if c_hpp is not None else None,
                                  "margin_after": num(cell(r, col.get("margin setelah promo", -1))),
                                  "slashing": num(cell(r, col.get("slashing value", -1))),
                                  "price_after": num(cell(r, col.get("harga setelah pot", -1)))})
                    if promo_price is None and c_round is not None and num(cell(r, c_round)) is not None:
                        promo_price = num(cell(r, c_round))
                        resto_price = num(cell(r, c_resto)) if c_resto is not None else None
                        in_tax = num(cell(r, c_intax)) if c_intax is not None else None
                j += 1
            for k in range(j, min(j + 4, len(rows))):
                _, r = rows[k]
                if any(norm(c) == "customer discount" for c in r):
                    profit = num(cell(r, c_resto)) if c_resto is not None else next((num(c) for c in reversed(r) if num(c) is not None), None)
                    break
            # Re-compute with the company method (spec §10.1: slash 30% of margin ex-PB1, PB1 back on) and compare
            # with the form's own "Harga In TAX pb1" — that checks the method and the extraction. The final
            # "Pembulatan" is a human choice in the forms seen so far (within one Rp500 step), so it is reported
            # as rounding_delta, not as an error.
            recomputed, ok, delta = None, None, None
            if items and all(it["price_inc"] is not None and it["hpp"] is not None for it in items):
                after_sum = 0.0
                for it in items:
                    ex = it["price_inc"] / (1 + PB1)
                    after_sum += ex - (ex - it["hpp"]) * SLASH
                recomputed = round(after_sum * (1 + PB1), 2)
                if in_tax is not None:
                    ok = int(abs(recomputed - in_tax) <= 1)
                    if not ok:
                        warnings.append(f"{pkg_name}: hitung ulang metode perusahaan Rp{recomputed:,.0f} ≠ 'Harga In TAX' "
                                        f"di formulir Rp{in_tax:,.0f} — rumus atau HPP berbeda, perlu dicek.")
                if promo_price is not None:
                    delta = round(promo_price - (in_tax if in_tax is not None else recomputed), 2)
                    if abs(delta) > 500:
                        warnings.append(f"{pkg_name}: harga promo Rp{promo_price:,.0f} berselisih Rp{delta:,.0f} dari harga "
                                        "hitungan — lebih dari satu langkah pembulatan Rp500.")
            if pkg_name in {p[2] for p in packages}:
                warnings.append(f"Nama paket '{pkg_name}' muncul lebih dari sekali di '{sheet.strip()}' (isi berbeda) — "
                                "disimpan dengan nomor paketnya.")
            packages.append((pid, int(pkg_no) if pkg_no is not None else len(packages) + 1, pkg_name,
                             json.dumps(items, ensure_ascii=False), promo_price, resto_price,
                             profit * 100 if profit is not None and abs(profit) <= 1.5 else profit,
                             in_tax, recomputed, delta, ok, sid, sheet, rno))
            i = j + 1

        approvers, media = [], []
        for k, (rno, row) in enumerate(rows):
            if any(norm(c) == "media promo" for c in row):
                for _, r in rows[k + 1:k + 6]:
                    if any(norm(c).startswith("mengajukan") for c in r):
                        break
                    media += [str(c).strip() for c in r if isinstance(c, str) and c.strip()]
            if any(norm(c).startswith("mengajukan") for c in row):
                roles = {j: str(c).strip(" ,") for j, c in enumerate(row) if isinstance(c, str) and c.strip()}
                rest = [r for _, r in rows[k + 1:] if any(cell(r, j) not in (None, "") for j in roles)]
                names, titles = (rest + [[], []])[0], (rest + [[], []])[1]
                approvers = [{"role": roles[j], "name": cell(names, j), "title": cell(titles, j)} for j in sorted(roles)]
        avg = next((num(c) for _, row in rows if any(norm(x) == "rata-rata discount" for x in row)
                    for c in row if num(c) is not None and 0 < (num(c) or 0) <= 1.5), None)
        requester = next((a for a in approvers if norm(a["role"]).startswith("mengajukan")), None)
        submitted, start, end = to_date(value("Tanggal Pengajuan")), to_date(value("Tanggal Mulai")), to_date(value("Tanggal Selesai"))
        years = re.findall(r"20\d\d", str(period or ""))
        if start and years and start[:4] not in years:
            warnings.append(f"'Tanggal Mulai' ({start}) tidak cocok dengan PERIODE '{period}' di '{sheet.strip()}' — "
                            "kemungkinan tanggal sisa template; PERIODE yang dipakai.")
        with self.store._lock, self.store._conn:
            self.store._conn.execute(
                "INSERT OR REPLACE INTO promo_form VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (pid, region, title, str(period) if period is not None else None, area, outlets,
                 (requester or {}).get("name") or value("Nama Pemohon"), (requester or {}).get("title") or value("Jabatan"),
                 json.dumps(approvers, ensure_ascii=False), json.dumps(media, ensure_ascii=False),
                 avg * 100 if avg is not None else None, submitted, start, end, sid, sheet))
        self._exec_many("INSERT INTO promo_package VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)", packages)
        if not packages:
            warnings.append(f"Tidak menemukan blok paket di '{sheet}'.")
        if period is None:
            warnings.append(f"Periode promo tidak ditemukan di '{sheet}'.")
        return {"promo_form": 1, "promo_package": len(packages)}, warnings

    # -- Target per outlet --------------------------------------------------------------
    def _promo_target(self, sid: str, sheet: str, region: str) -> tuple[dict[str, int], list[str]]:
        rows = self.bd.raw_rows(sid, sheet)
        hdr = next(((k, row) for k, (_, row) in enumerate(rows)
                    if {"sales", "omset", "profit"} <= {norm(c) for c in row if isinstance(c, str)}), None)
        if hdr is None:
            return {}, [f"Header Sales/Omset/Profit tidak ditemukan di '{sheet}'."]
        k0, hrow = hdr
        c_sales = next(j for j, c in enumerate(hrow) if norm(c) == "sales")
        divisor, pct = num(cell(hrow, c_sales - 2)), num(cell(hrow, c_sales - 1))
        pid = f"{sid}:{region}"
        out, outlets = [], []
        for rno, r in rows[k0 + 1:]:
            outlet = cell(r, c_sales - 4)
            sales = num(cell(r, c_sales - 3))
            if not isinstance(outlet, str) or not outlet.strip() or sales is None:
                continue
            if norm(outlet) in ("grand total", "avg", "total"):
                continue
            name = outlet.strip()
            out.append((pid, region, name, sales, num(cell(r, c_sales - 2)), pct, num(cell(r, c_sales - 1)),
                        num(cell(r, c_sales)), num(cell(r, c_sales + 2)), divisor, sid, sheet, rno))
            outlets.append((name, region, None))
        self._exec_many("INSERT INTO promo_target VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)", out)
        self._upsert_outlets(outlets, sid)

        # What the sheet itself declares (GRAND TOTAL row + "Target ... 30 Hari" lines) vs. the sum of its outlet rows
        def labelled(label: str) -> float | None:
            for _, r in rows[k0 + 1:]:
                if any(norm(c) == norm(label) for c in r):
                    return next((num(c) for c in reversed(r) if num(c) is not None), None)
            return None
        grand = next((r for _, r in rows[k0 + 1:] if any(norm(c) == "grand total" for c in r)), None)
        sheet_total = num(cell(grand, c_sales - 3)) if grand else None
        sum_sales = sum(o[3] for o in out)
        sum_omset = sum(o[6] or 0 for o in out)
        sum_profit = sum(o[8] or 0 for o in out)
        declared = [labelled(x) for x in ("Target Omset Promo", "Target Profit Promo",
                                          "Target Omset Promo 30 Hari", "Target Profit Promo 30 Hari")]
        self._exec_many("INSERT INTO promo_target_summary VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        [(pid, region, len(out), sum_sales, sheet_total, sum_omset, sum_profit, *declared, sid, sheet)])
        w = []
        if sheet_total is not None and sum_sales and abs(sheet_total - sum_sales) > max(1.0, 0.005 * sum_sales):
            # find which trailing outlets the sheet's total leaves out (typical stale SUM range)
            acc, tail = sum_sales, []
            for o in reversed(out):
                if abs(acc - sheet_total) <= 1:
                    break
                acc -= o[3]
                tail.append(o[2])
            hint = (f" — tampaknya {len(tail)} outlet terakhir ({', '.join(reversed(tail))}) tidak ikut dijumlah"
                    if abs(acc - sheet_total) <= 1 and tail else "")
            w.append(f"GRAND TOTAL di '{sheet}' Rp{sheet_total:,.0f} ≠ jumlah {len(out)} outlet Rp{sum_sales:,.0f}{hint}. "
                     "Target per outlet disimpan apa adanya; total wilayah perlu dicek.")
        if declared[0] and sum_omset and abs(declared[0] - sum_omset) > max(1.0, 0.005 * sum_omset):
            w.append(f"'Target Omset Promo' di '{sheet}' Rp{declared[0]:,.0f}/hari, sedangkan jumlah target {len(out)} outlet "
                     f"Rp{sum_omset:,.0f}/hari (30 hari: Rp{declared[2] or 0:,.0f} vs Rp{sum_omset * 30:,.0f}).")
        if declared[1] and sum_profit and abs(declared[1] - sum_profit) > max(1.0, 0.005 * sum_profit):
            w.append(f"'Target Profit Promo' di '{sheet}' Rp{declared[1]:,.0f}/hari ≠ jumlah outlet Rp{sum_profit:,.0f}/hari.")
        with self.store._lock, self.store._conn:
            self.store._conn.execute(
                "INSERT INTO master_region(name, pb1_pct, target_pct, days_divisor, source_id, updated_at) VALUES(?,?,?,?,?,?) "
                "ON CONFLICT(name) DO UPDATE SET target_pct=excluded.target_pct, days_divisor=excluded.days_divisor, "
                "source_id=excluded.source_id, updated_at=excluded.updated_at",
                (region, PB1 * 100, pct * 100 if pct is not None else None, divisor, sid, time.time()))
        if not out:
            w.append(f"Tidak ada baris outlet di '{sheet}'.")
        return {"promo_target": len(out), "promo_target_summary": 1, "master_outlet": len(outlets), "master_region": 1}, w

    # -- Budget -------------------------------------------------------------------------
    def _promo_budget(self, sid: str, sheet: str, region: str) -> tuple[dict[str, int], list[str]]:
        rows = self.bd.raw_rows(sid, sheet)
        hdr = next(((k, row) for k, (_, row) in enumerate(rows)
                    if {"deskripsi", "jml", "harga", "total"} <= {norm(c) for c in row if isinstance(c, str)}), None)
        if hdr is None:
            return {}, [f"Header budget tidak ditemukan di '{sheet}'."]
        k0, hrow = hdr
        col = {norm(c): j for j, c in enumerate(hrow) if isinstance(c, str)}
        pid, category, out = f"{sid}:{region}", None, []
        for rno, r in rows[k0 + 1:]:
            desc = cell(r, col["deskripsi"])
            if any(isinstance(c, str) and norm(c).startswith("total biaya") for c in r):
                break
            if isinstance(desc, str) and desc.strip():
                qty, price = num(cell(r, col["jml"])), num(cell(r, col["harga"]))
                if qty is None and price is None:
                    category = desc.strip()
                    continue
                out.append((pid, region, category, desc.strip(), qty, price, num(cell(r, col["total"])), sid, sheet, rno))
        self._exec_many("INSERT INTO promo_budget VALUES(?,?,?,?,?,?,?,?,?,?)", out)
        return {"promo_budget": len(out)}, []

    # -- Sales report -> daily aggregate ------------------------------------------------
    def _sales_stage(self, sid: str, sheet: str) -> tuple[int, list[str]]:
        info = next(sh for sh in self.store.get_source(sid)["sheets"] if sh.get("key", sh.get("name")) == sheet)
        cols = info["columns"]
        c = {k: find_col(cols, *v) for k, v in {
            "date": ("TanggalOperasional", "TanggalTransaksi", "Tanggal", "Date"), "outlet": ("Outlet",),
            "area": ("Area",), "channel": ("JenisTransaksi", "Channel", "Kanal"), "product": ("Produk", "Product"),
            "category": ("Kategori", "Category"), "qty": ("Qty",), "sales": ("Sales",), "discount": ("Discount", "Diskon"),
            "subtotal": ("Subtotal",), "cogs": ("COGS", "HPP"), "ts": ("TanggalTransaksi", "Waktu Transaksi", "Jam"),
            "cashier": ("Kasir", "Cashier")}.items()}
        if c["ts"] == c["date"]:
            c["ts"] = None
        conn = sqlite3.connect(self.store.path, check_same_thread=False)
        bad, batch, staged = 0, [], 0
        try:
            for r in self.bd.iter_data_rows(sid, sheet):
                d = to_date(r.get(c["date"])) if c["date"] else None
                outlet = str(r.get(c["outlet"]) or "").strip()
                product = str(r.get(c["product"]) or "").strip()
                if not d or not outlet or not product:
                    bad += 1
                    continue
                batch.append((sid, d, outlet, str(r.get(c["area"]) or "").strip() or None,
                              str(r.get(c["channel"]) or "").strip() or "-", product,
                              str(r.get(c["category"]) or "").strip() or None,
                              num(r.get(c["qty"])) or 0, num(r.get(c["sales"])) or 0, num(r.get(c["discount"])) or 0,
                              num(r.get(c["subtotal"])) or 0, num(r.get(c["cogs"])) or 0,
                              # one receipt = outlet + exact transaction time + cashier (WIT has no receipt number)
                              f"{r.get(c['ts'])}|{r.get(c['cashier']) or ''}" if c["ts"] and r.get(c["ts"]) not in (None, "") else None,
                              to_hour(r.get(c["ts"])) if c["ts"] else None))
                if len(batch) >= 5000:
                    conn.executemany(STAGE_INSERT, batch)
                    conn.commit()
                    staged += len(batch)
                    batch = []
            if batch:
                conn.executemany(STAGE_INSERT, batch)
                conn.commit()
                staged += len(batch)
        finally:
            conn.close()
        w = [f"{bad:,} baris di '{sheet}' dilewati (tanggal/outlet/produk kosong atau tidak terbaca)."] if bad else []
        return staged, w

    def _sales_finalize(self, sid: str) -> tuple[dict[str, int], list[str], dict[str, Any]]:
        conn = sqlite3.connect(self.store.path, check_same_thread=False)
        try:
            conn.execute("""
                INSERT INTO sales_daily(date, outlet, area, channel, product, category, qty, sales, discount, subtotal, cogs,
                                        lines, promo_lines, source_id, promo_qty, promo_subtotal)
                SELECT date, outlet, MAX(area), channel, product, MAX(category), SUM(qty), SUM(sales), SUM(discount),
                       SUM(subtotal), SUM(cogs), COUNT(*), SUM(CASE WHEN discount > 0 THEN 1 ELSE 0 END), source_id,
                       SUM(CASE WHEN discount > 0 THEN qty ELSE 0 END), SUM(CASE WHEN discount > 0 THEN subtotal ELSE 0 END)
                FROM sales_stage WHERE source_id=? GROUP BY date, outlet, channel, product""", (sid,))
            conn.execute("""
                INSERT INTO sales_hourly(date, outlet, channel, hour, receipts, sales, source_id)
                SELECT date, outlet, channel, hour, COUNT(DISTINCT rcpt), SUM(sales), source_id FROM sales_stage
                WHERE source_id=? AND hour IS NOT NULL GROUP BY date, outlet, channel, hour""", (sid,))
            # latest upload wins for any date+outlet it covers (see the sales_effective view)
            conn.execute("INSERT OR REPLACE INTO sales_cover SELECT DISTINCT date, outlet, source_id, ? FROM sales_daily "
                         "WHERE source_id=?", (time.time(), sid))
            replaced = conn.execute("""
                SELECT COUNT(*) FROM sales_cover a WHERE a.source_id=? AND EXISTS
                  (SELECT 1 FROM sales_cover b WHERE b.date=a.date AND b.outlet=a.outlet AND b.source_id<>a.source_id)""",
                                    (sid,)).fetchone()[0]
            outlets = conn.execute("SELECT DISTINCT outlet, MAX(area) FROM sales_stage WHERE source_id=? GROUP BY outlet", (sid,)).fetchall()
            products = conn.execute("SELECT DISTINCT product, MAX(category) FROM sales_stage WHERE source_id=? GROUP BY product", (sid,)).fetchall()
            lo, hi, days, n_daily = conn.execute(
                "SELECT MIN(date), MAX(date), COUNT(DISTINCT date), COUNT(*) FROM sales_daily WHERE source_id=?", (sid,)).fetchone()
            conn.execute("DELETE FROM sales_stage WHERE source_id=?", (sid,))
            conn.commit()
        finally:
            conn.close()
        self._upsert_outlets([(o, None, a) for o, a in outlets], sid)
        self._upsert_products([(p, cat) for p, cat in products], sid)
        w = []
        if replaced:
            w.append(f"{replaced:,} pasangan tanggal+outlet juga ada di upload sebelumnya — angka dari berkas terbaru "
                     "ini yang dipakai (yang lama disimpan).")
        coverage = {"dateFrom": lo, "dateTo": hi, "days": days, "outlets": len(outlets), "products": len(products)}
        return {"sales_daily": n_daily, "master_outlet": len(outlets), "master_product": len(products)}, w, coverage
