"""Data ingestion for the Data & API Management Center (PRD §4.1 / §5).

- Tabular parsing: CSV (via the parse_file skill) and XLSX (stdlib reader below,
  so no openpyxl dependency).
- Smart header mapping: recognises column-name variants ("Stok", "Inventory",
  "Qty", "Stock_Count" ...) and normalises rows into the item schema the
  margin engine uses: sku, name, stock, unit_cost, current_price, days_idle.
- PDF / images / DOCX are accepted and stored but need OCR/vision (M4).
"""
from __future__ import annotations

import base64
import io
import re
import zipfile
import xml.etree.ElementTree as ET
from typing import Any

MAX_UPLOAD_BYTES = 5 * 1024 * 1024
MAX_ROWS = 2000

SYNONYMS: dict[str, list[str]] = {
    "sku": ["sku", "kode", "kode_barang", "kode_produk", "item_code", "product_code", "id_produk", "barcode", "plu"],
    "name": ["name", "nama", "nama_barang", "nama_produk", "product", "produk", "item", "description", "deskripsi"],
    "stock": ["stock", "stok", "qty", "quantity", "inventory", "stock_count", "jumlah", "persediaan", "on_hand", "sisa_stok"],
    "unit_cost": ["unit_cost", "cost", "hpp", "harga_pokok", "modal", "cogs", "harga_beli", "buy_price", "harga_modal"],
    "current_price": ["current_price", "price", "harga", "harga_jual", "selling_price", "retail_price", "sell_price", "hrg_jual"],
    "days_idle": ["days_idle", "hari_idle", "umur_stok", "aging", "days_since_sale", "idle_days", "hari_tidak_terjual"],
}
REQUIRED = ["sku", "stock", "unit_cost", "current_price"]


def norm_header(h: Any) -> str:
    return re.sub(r"[^a-z0-9]+", "_", str(h or "").strip().lower()).strip("_")


def map_columns(columns: list[str]) -> dict[str, str]:
    """field -> original column name, using exact synonym match first, then substring."""
    normed = {c: norm_header(c) for c in columns}
    mapping: dict[str, str] = {}
    for field, syns in SYNONYMS.items():
        exact = next((c for c, n in normed.items() if n in syns and c not in mapping.values()), None)
        if exact is None:
            exact = next((c for c, n in normed.items() if c not in mapping.values()
                          and any(s in n.split("_") or n.startswith(s) for s in syns)), None)
        if exact is not None:
            mapping[field] = exact
    return mapping


def to_number(v: Any) -> float | None:
    """Parse numbers in Indonesian/English formats: 'Rp 12.500', '12,500', '1.234,5', 45000."""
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
        s = s.replace(",", "") if re.fullmatch(r"-?\d{1,3}(,\d{3})+", s) else s.replace(",", ".")
    elif re.fullmatch(r"-?\d{1,3}(\.\d{3})+", s):
        s = s.replace(".", "")
    try:
        return float(s)
    except ValueError:
        return None


def normalize(rows: list[dict[str, Any]], columns: list[str]) -> dict[str, Any]:
    mapping = map_columns(columns)
    items: list[dict[str, Any]] = []
    for i, r in enumerate(rows):
        stock = to_number(r.get(mapping.get("stock", ""), None))
        cost = to_number(r.get(mapping.get("unit_cost", ""), None))
        if stock is None or cost is None or cost <= 0:
            continue
        price = to_number(r.get(mapping.get("current_price", ""), None)) or round(cost * 1.5, 2)
        sku = str(r.get(mapping.get("sku", ""), "") or f"ROW-{i + 1}").strip()
        items.append({
            "sku": sku,
            "name": str(r.get(mapping.get("name", ""), "") or sku).strip(),
            "stock": stock, "unit_cost": cost, "current_price": price,
            "days_idle": to_number(r.get(mapping.get("days_idle", ""), None)) or 0,
        })
    found = [f for f in REQUIRED if f in mapping]
    return {
        "mapping": mapping,
        "missing": [f for f in REQUIRED if f not in mapping],
        "schemaAccuracy": round(len(found) / len(REQUIRED) * 100, 1),
        "items": items,
    }


# ---------------------------------------------------------------- XLSX (stdlib)
_NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}


def _col_index(ref: str) -> int:
    n = 0
    for ch in re.match(r"[A-Z]+", ref).group(0):
        n = n * 26 + ord(ch) - 64
    return n - 1


def read_xlsx(data: bytes) -> tuple[list[str], list[dict[str, Any]]]:
    """First worksheet -> (headers, rows). Handles shared/inline strings and numbers."""
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        shared: list[str] = []
        if "xl/sharedStrings.xml" in z.namelist():
            root = ET.fromstring(z.read("xl/sharedStrings.xml"))
            for si in root.findall("m:si", _NS):
                shared.append("".join(t.text or "" for t in si.iter(f"{{{_NS['m']}}}t")))
        sheets = sorted(n for n in z.namelist() if re.fullmatch(r"xl/worksheets/sheet\d+\.xml", n))
        if not sheets:
            raise ValueError("workbook has no worksheets")
        root = ET.fromstring(z.read(sheets[0]))
    grid: list[list[Any]] = []
    for row in root.iter(f"{{{_NS['m']}}}row"):
        cells: dict[int, Any] = {}
        for c in row.findall("m:c", _NS):
            t, v = c.get("t"), c.find("m:v", _NS)
            if t == "s" and v is not None:
                val: Any = shared[int(v.text)]
            elif t == "inlineStr":
                val = "".join(x.text or "" for x in c.iter(f"{{{_NS['m']}}}t"))
            elif v is not None:
                val = to_number(v.text) if t != "str" else v.text
            else:
                val = None
            cells[_col_index(c.get("r", "A1"))] = val
        if cells:
            grid.append([cells.get(i) for i in range(max(cells) + 1)])
        if len(grid) > MAX_ROWS:
            break
    if not grid:
        return [], []
    headers = [str(h) if h not in (None, "") else f"col_{i}" for i, h in enumerate(grid[0])]
    rows = [{headers[i]: v for i, v in enumerate(r) if i < len(headers)} for r in grid[1:]]
    return headers, rows


def parse_upload(skills, filename: str, mime: str, content_b64: str) -> dict[str, Any]:
    """Returns {kind, status, columns, rows(count), preview, items, mapping, ...}."""
    try:
        data = base64.b64decode(content_b64, validate=False)
    except Exception as exc:  # noqa: BLE001
        raise ValueError(f"base64 tidak valid: {exc}") from exc
    if len(data) > MAX_UPLOAD_BYTES:
        raise ValueError(f"berkas {len(data) // 1024} KB melebihi batas {MAX_UPLOAD_BYTES // 1024 // 1024} MB")
    low = filename.lower()
    columns: list[str] = []
    rows: list[dict[str, Any]] = []
    if low.endswith(".csv") or mime in ("text/csv", "application/csv"):
        res = skills.call("parse_file", file_base64=content_b64, mime_type="text/csv", source="inventory", filename=filename)
        if not res.get("success"):
            raise ValueError(res.get("error", "CSV gagal diparsing"))
        columns, rows = list(res.get("columns") or []), list(res.get("rows") or [])[:MAX_ROWS]
    elif low.endswith(".xlsx"):
        try:
            columns, rows = read_xlsx(data)
        except (zipfile.BadZipFile, ET.ParseError, ValueError, KeyError) as exc:
            raise ValueError(f"XLSX gagal dibaca: {exc}") from exc
    elif low.endswith(".txt"):
        text = data.decode("utf-8", errors="replace")
        return {"kind": "text", "status": "parsed", "columns": [], "rows": 0, "preview": [text[:600]],
                "items": [], "mapping": {}, "missing": REQUIRED, "schemaAccuracy": 0.0, "bytes": len(data)}
    else:
        # .xls (legacy binary), .pdf, images, .docx: stored, extraction needs OCR/vision (M4).
        return {"kind": "document", "status": "needs_ocr", "columns": [], "rows": 0, "preview": [],
                "items": [], "mapping": {}, "missing": REQUIRED, "schemaAccuracy": 0.0, "bytes": len(data),
                "note": "Berkas asli disimpan di bridge; isi dibaca lewat OCR/vision Hermes."}
    norm = normalize(rows, columns)
    return {"kind": "table", "status": "parsed", "columns": columns, "rows": len(rows),
            "preview": rows[:5], "bytes": len(data), **norm}


def records_from_json(payload: Any) -> list[dict[str, Any]]:
    """Find the list of records in an API response (top-level list or first list of objects)."""
    if isinstance(payload, list):
        return [r for r in payload if isinstance(r, dict)][:MAX_ROWS]
    if isinstance(payload, dict):
        for key in ("data", "items", "results", "records", "rows", "products"):
            if isinstance(payload.get(key), list):
                return records_from_json(payload[key])
        for v in payload.values():
            if isinstance(v, list) and v and isinstance(v[0], dict):
                return records_from_json(v)
    return []
