"""Company dashboards in Google Sheets (linked from LIVE COUNT → "DASHBOARD LAINNYA") -> shelves.

  DATA STATUS RESTO <year> (PNL FINANCE BASED)   one tab per month: NAMA RESTO | LINK | Omset | COGS | Biaya | Profit |
                                                  4 zones | PERSEN POIN | STATUS RESTO | SPV / JUMLAH KARYAWAN | AREA
                                                  -> pnl_outlet history (Jan … last month), judged with the same zones
  SEARCHING BAR APC/TC <year>                    hidden tab per month "APC/TC <BULAN>": Tanggal | AREA | NAMA RESTO |
                                                  Outlet | OMSET | TC/APC total, online, offline
                                                  -> outlet_daily (daily omset per outlet, a year of history) + master_outlet
  MARGIN PENJUALAN PRODUK <BULAN> <year>         DB PENJUALAN <BULAN>: Outlet | JenisTransaksi | Produk | Kategori |
                                                  Qty | Sales | Discount | HARGA | HPP | %MARGIN | … | AREA
                                                  -> product_month (+ price_region: HPP & price per area);
                                                  MARGIN PENJUALAN OFFLINE / ONLINE -> outlet_margin
  REKAP PENGGUNAAN BAHAN BAKU                    built from the area ORDER/BOM files the per-resto files already carry —
                                                  not read twice.

Pure functions: rows as the Sheets API returns them (UNFORMATTED_VALUE, serial dates) -> table rows.
"""
from __future__ import annotations

import calendar
import re
from datetime import date
from typing import Any, Callable

from .gsresto import num, pct
from .opsdata import _n, any_date, brand_of, short_name

BULAN = ["JANUARI", "FEBRUARI", "MARET", "APRIL", "MEI", "JUNI", "JULI", "AGUSTUS", "SEPTEMBER", "OKTOBER", "NOVEMBER",
         "DESEMBER"]


def kind_of(title: str) -> str | None:
    t = title.upper()
    if "STATUS RESTO" in t:
        return "status"
    if "APC" in t and "TC" in t:
        return "apctc"
    if "MARGIN" in t:
        return "margin"
    return None


def month_of(text: str, year: int) -> str | None:
    t = (text or "").upper()
    for i, b in enumerate(BULAN):
        if re.search(rf"\b{b}\b", t):
            return f"{year}-{i + 1:02d}"
    return None


def year_of(title: str, default: int) -> int:
    m = re.search(r"(20\d\d)", title or "")
    return int(m.group(1)) if m else default


def region_name(area: str) -> str:
    a = re.sub(r"\s+", " ", str(area or "")).strip()
    return a.capitalize() if a.isupper() and len(a) > 4 else a


def header_row(rows: list[list[Any]], *must: str, limit: int = 12) -> tuple[int, dict[str, int]] | None:
    """First row containing all `must` labels -> (index, {normalized label: first column})."""
    for i, row in enumerate(rows[:limit]):
        names: dict[str, int] = {}
        for j, v in enumerate(row):
            k = _n(v)
            if k and k not in names:
                names[k] = j
        if all(m in names for m in must):
            return i, names
    return None


def status_month(rows: list[list[Any]], month: str, sid: str, sheet: str,
                 canon: Callable[[str], str] = lambda n: n) -> list[tuple]:
    """A month tab of DATA STATUS RESTO -> pnl_outlet rows (same 26 columns as the rekap's)."""
    h = header_row(rows, "nama resto", "omset", "cogs", "biaya", "profit")
    if not h:
        return []
    i0, names = h
    hdr = [_n(v) for v in rows[i0]]
    first = lambda label: names.get(label)  # noqa: E731
    c_name, c_omset, c_cogs, c_biaya, c_profit = (first(k) for k in ("nama resto", "omset", "cogs", "biaya", "profit"))
    c_score, c_status = first("persen poin"), first("status resto")
    c_spv = first("spv")
    y, m = map(int, month.split("-"))
    days = calendar.monthrange(y, m)[1]
    ps, pe = f"{month}-01", f"{month}-{days:02d}"
    out = []
    for k, row in enumerate(rows[i0 + 1:], start=i0 + 2):
        g = lambda j: row[j] if j is not None and j < len(row) else None  # noqa: E731
        name = str(g(c_name) or "").strip()
        oday = num(g(c_omset))
        if not name or not oday or name.upper() == "RESUME":
            continue
        cp, ep, npct = pct(g(c_cogs)), pct(g(c_biaya)), pct(g(c_profit))
        omset = oday * days
        out.append((canon(short_name(name)), month, ps, pe, omset,
                    omset * cp / 100 if cp is not None else None, omset * ep / 100 if ep is not None else None,
                    omset * npct / 100 if npct is not None else None, "{}", sid, sheet, k,
                    (str(g(c_spv)).strip().upper() or None) if c_spv is not None and g(c_spv) else None, None,
                    brand_of(sheet), days, oday, cp, ep, npct, None,
                    (str(g(c_status) or "").strip().upper() or None), pct(g(c_score)), None, None, None))
    del hdr
    return out


def apctc_month(rows: list[list[Any]], sid: str, sheet: str) -> tuple[list[tuple], list[tuple]]:
    """APC/TC <BULAN> -> outlet_daily rows + (outlet, region, area) for master_outlet."""
    h = header_row(rows, "tanggal", "outlet", "omset", "tc total")
    if not h:
        return [], []
    i0, n = h
    col = lambda r, k: r[n[k]] if k in n and n[k] < len(r) else None  # noqa: E731
    daily, outlets = [], {}
    for k, row in enumerate(rows[i0 + 1:], start=i0 + 2):
        loc, d = str(col(row, "outlet") or "").strip(), any_date(col(row, "tanggal"))
        omset = num(col(row, "omset"))
        if not loc or not d or not omset:
            continue
        daily.append((loc, d, num(col(row, "tc total")), num(col(row, "apc total")), num(col(row, "tc online")),
                      num(col(row, "apc online")), num(col(row, "tc offline")), num(col(row, "apc offline")), omset, None,
                      sid, sheet, k))
        area = str(col(row, "area") or "").strip()
        if area.startswith("#"):                       # '#N/A (Did not find value … in XLOOKUP …)': lookup error, no region
            area = ""
        if area:
            outlets[loc] = (loc, region_name(area), area.upper())
    return daily, list(outlets.values())


def product_db(rows: list[list[Any]], month: str, sid: str, sheet: str) -> tuple[list[tuple], list[tuple]]:
    """DB PENJUALAN <BULAN> -> product_month rows + price_region rows (product, region: HPP & price)."""
    h = header_row(rows, "outlet", "produk", "hpp produk")
    if not h:
        return [], []
    i0, n = h
    col = lambda r, k: r[n[k]] if k in n and n[k] < len(r) else None  # noqa: E731
    out, prices = [], {}
    today = date.today().isoformat()
    for k, row in enumerate(rows[i0 + 1:], start=i0 + 2):
        loc, prod = str(col(row, "outlet") or "").strip(), str(col(row, "produk") or "").strip()
        if not loc or not prod:
            continue
        price, hpp = num(col(row, "harga produk")), num(col(row, "hpp produk"))
        area = str(col(row, "area") or "").strip()
        out.append((loc, month, str(col(row, "jenistransaksi") or "").strip() or None, prod,
                    str(col(row, "kategori") or "").strip() or None, num(col(row, "sum of qty")), num(col(row, "sum of sales")),
                    num(col(row, "sum of discount")), price, hpp, pct(col(row, "%margin")), area.upper() or None,
                    sid, sheet, k))
        if area and hpp and price and _n(col(row, "jenistransaksi")) == "point of sales":
            margin = (price - hpp) / price * 100
            prices[(prod, region_name(area))] = (prod, region_name(area), hpp, round(price / 1.1), price,
                                                 price - hpp, round(margin, 2), None, today, sid, sheet, k)
    return out, list(prices.values())


def outlet_margin(rows: list[list[Any]], month: str, channel: str, sid: str, sheet: str) -> list[tuple]:
    """MARGIN PENJUALAN OFFLINE / ONLINE -> outlet_margin rows (outlet short name, month, channel, …)."""
    h = header_row(rows, "outlet", "penjualan net", "%margin")
    if not h:
        return []
    i0, n = h
    col = lambda r, k: r[n[k]] if k in n and n[k] < len(r) else None  # noqa: E731
    out = []
    for k, row in enumerate(rows[i0 + 1:], start=i0 + 2):
        name = str(col(row, "outlet") or "").strip()
        net = num(col(row, "penjualan net"))
        if not name or not net:
            continue
        cogs_key = next((x for x in n if x.startswith("cogs ") and x.endswith(("offline", "online"))), None)
        disc = pct(col(row, "%diskon")) if "%diskon" in n else None
        out.append((short_name(name), month, channel, net, num(col(row, cogs_key)) if cogs_key else None,
                    pct(col(row, "%margin")), disc, str(col(row, "status margin") or "").strip() or None, sid, sheet, k))
    return out
