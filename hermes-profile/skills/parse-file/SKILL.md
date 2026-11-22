---
name: parse-file
description: "Parse uploaded files (Excel, CSV, PDF, Images) → structured JSON via Hermes multimodal engine"
version: 1.0.0
author: Lead n Grow Team
tags: [parsing, excel, csv, pdf, ocr, vision, multimodal]
---

# Parse File Skill

Handles multi-format file uploads: spreadsheets, PDFs, images (OCR), documents. Uses Hermes multimodal reasoning for extraction.

## Tool: `parse_file`

```yaml
name: parse_file
description: Parse uploaded file and extract structured data
parameters:
  type: object
  properties:
    file_base64:
      type: string
      description: Base64-encoded file content
    mime_type:
      type: string
      enum: ["application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "text/csv", "application/pdf", "image/png", "image/jpeg", "image/webp", "application/vnd.openxmlformats-officedocument.wordprocessingml.document", "text/plain"]
      description: MIME type of the file
    source:
      type: string
      enum: ["sales", "inventory", "competitor", "financial", "general"]
      description: Data source category for schema inference
    filename:
      type: string
      description: Original filename (for context)
  required: ["file_base64", "mime_type", "source"]
```

## Output Schema (Standardized JSON)

```json
{
  "source": "inventory",
  "filename": "stok_oktober.xlsx",
  "extracted_at": "2026-11-20T10:30:00Z",
  "parser": "tabular",
  "schema_detected": ["sku", "name", "category", "stock", "unit_cost", "days_idle"],
  "rows": 147,
  "data": [
    {"sku": "SKU001", "name": "Nasi Goreng Spesial", "category": "Makanan Utama", "stock": 245, "unit_cost": 12000, "days_idle": 67},
    {"sku": "SKU002", "name": "Es Teh Manis", "category": "Minuman", "stock": 500, "unit_cost": 2000, "days_idle": 12}
  ],
  "slow_moving_items": [
    {"sku": "SKU001", "name": "Nasi Goreng Spesial", "stock": 245, "days_idle": 67, "unit_cost": 12000}
  ],
  "summary": {
    "total_skus": 147,
    "slow_moving_count": 23,
    "total_idle_value": 18500000
  }
}
```

## Implementation (Python tool using Hermes multimodal)

```python
# ~/.hermes/profiles/leadngrow/skills/parse-file/parse_file.py
import os
import base64
import json
import pandas as pd
from io import BytesIO
from typing import Dict, Any, List, Optional
from pathlib import Path
from PIL import Image
import pdfplumber

SKILL_DIR = Path(__file__).parent

# Column name variations for auto-detection
COLUMN_ALIASES = {
    "sku": ["sku", "product_code", "item_code", "kode_produk", "kode_barang", "id"],
    "name": ["name", "product_name", "item_name", "nama_produk", "nama_barang", "title"],
    "category": ["category", "category_name", "kategori", "jenis", "group"],
    "stock": ["stock", "qty", "quantity", "stok", "qty_on_hand", "on_hand", "available"],
    "unit_cost": ["unit_cost", "cost", "harga_beli", "avg_cost", "average_cost", "modal"],
    "price": ["price", "selling_price", "harga_jual", "retail_price", "harga"],
    "days_idle": ["days_idle", "days_no_sale", "idle_days", "aging_days", "hari_diam", "umur_stok"],
    "date": ["date", "transaction_date", "tanggal", "created_at"],
    "qty": ["qty", "quantity", "jumlah", "qty_sold", "terjual"],
    "revenue": ["revenue", "total", "amount", "line_total", "subtotal", "pendapatan"],
    "channel": ["channel", "source", "platform", "saluran", "origin"],
    "competitor": ["competitor", "kompetitor", "brand", "merk"],
    "promo_type": ["promo_type", "type", "jenis_promo", "promotion_type"],
    "discount_pct": ["discount_pct", "discount", "disc", "potongan", "diskon_persen"],
    "start_date": ["start_date", "start", "mulai", "tanggal_mulai"],
    "end_date": ["end_date", "end", "selesai", "tanggal_selesai"],
}

def detect_columns(df: pd.DataFrame) -> Dict[str, str]:
    """Map dataframe columns to standard schema using aliases"""
    detected = {}
    cols_lower = {c.lower().strip(): c for c in df.columns}
    for std_name, aliases in COLUMN_ALIASES.items():
        for alias in aliases:
            if alias.lower() in cols_lower:
                detected[std_name] = cols_lower[alias.lower()]
                break
    return detected

def parse_excel_csv(file_bytes: bytes, mime_type: str) -> pd.DataFrame:
    if "spreadsheet" in mime_type or "excel" in mime_type:
        return pd.read_excel(BytesIO(file_bytes))
    elif "csv" in mime_type:
        return pd.read_csv(BytesIO(file_bytes))
    raise ValueError(f"Unsupported tabular mime: {mime_type}")

def parse_pdf(file_bytes: bytes) -> str:
    text_parts = []
    with pdfplumber.open(BytesIO(file_bytes)) as pdf:
        for page in pdf.pages:
            text = page.extract_text()
            if text:
                text_parts.append(text)
            # Also extract tables
            tables = page.extract_tables()
            for table in tables:
                if table:
                    text_parts.append("\n".join(["\t".join([str(c) for c in row]) for row in table]))
    return "\n\n".join(text_parts)

def parse_image(file_bytes: bytes) -> str:
    # OCR via Hermes multimodal - would call Hermes vision model
    # For now, return placeholder - actual OCR happens via Hermes tool calling
    return "[IMAGE - OCR via Hermes vision model]"

def parse_docx(file_bytes: bytes) -> str:
    from docx import Document
    doc = Document(BytesIO(file_bytes))
    return "\n".join([p.text for p in doc.paragraphs])

def infer_slow_moving(df: pd.DataFrame, col_map: Dict[str, str]) -> List[Dict]:
    """Identify slow-moving items: stock > 0 and days_idle > 60"""
    slow = []
    if "stock" in col_map and "days_idle" in col_map:
        stock_col = col_map["stock"]
        idle_col = col_map["days_idle"]
        sku_col = col_map.get("sku")
        name_col = col_map.get("name")
        cost_col = col_map.get("unit_cost")
        cat_col = col_map.get("category")
        
        for _, row in df.iterrows():
            stock = pd.to_numeric(row[stock_col], errors="coerce")
            idle = pd.to_numeric(row[idle_col], errors="coerce")
            if pd.notna(stock) and pd.notna(idle) and stock > 0 and idle > 60:
                item = {"stock": float(stock), "days_idle": float(idle)}
                if sku_col: item["sku"] = str(row[sku_col])
                if name_col: item["name"] = str(row[name_col])
                if cost_col: 
                    cost = pd.to_numeric(row[cost_col], errors="coerce")
                    if pd.notna(cost): item["unit_cost"] = float(cost)
                if cat_col: item["category"] = str(row[cat_col])
                slow.append(item)
    return slow

def parse_file(file_base64: str, mime_type: str, source: str, filename: str = "") -> Dict[str, Any]:
    file_bytes = base64.b64decode(file_base64)
    
    # Route by mime type
    if "spreadsheet" in mime_type or "excel" in mime_type or "csv" in mime_type:
        df = parse_excel_csv(file_bytes, mime_type)
        col_map = detect_columns(df)
        
        # Build standardized rows
        rows = []
        for _, row in df.iterrows():
            item = {}
            for std_name, actual_col in col_map.items():
                val = row[actual_col]
                if pd.notna(val):
                    if std_name in ["stock", "unit_cost", "price", "days_idle", "qty", "revenue", "discount_pct"]:
                        item[std_name] = float(pd.to_numeric(val, errors="coerce") or 0)
                    else:
                        item[std_name] = str(val)
            rows.append(item)
        
        slow_moving = infer_slow_moving(df, col_map) if source == "inventory" else []
        
        return {
            "source": source,
            "filename": filename,
            "extracted_at": pd.Timestamp.now(tz="UTC").isoformat(),
            "parser": "tabular",
            "schema_detected": list(col_map.keys()),
            "rows": len(rows),
            "data": rows,
            "slow_moving_items": slow_moving,
            "summary": {
                "total_skus": len(rows),
                "slow_moving_count": len(slow_moving),
                "total_idle_value": sum(i.get("stock", 0) * i.get("unit_cost", 0) for i in slow_moving)
            }
        }
    
    elif "pdf" in mime_type:
        text = parse_pdf(file_bytes)
        return {
            "source": source,
            "filename": filename,
            "extracted_at": pd.Timestamp.now(tz="UTC").isoformat(),
            "parser": "pdf_text",
            "raw_text": text[:10000],  # truncate
            "note": "Full text in raw_text; structured extraction via Hermes reasoning"
        }
    
    elif "image" in mime_type:
        # Save temp for Hermes vision
        import tempfile
        with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as f:
            f.write(file_bytes)
            img_path = f.name
        
        return {
            "source": source,
            "filename": filename,
            "extracted_at": pd.Timestamp.now(tz="UTC").isoformat(),
            "parser": "vision_ocr",
            "temp_path": img_path,
            "note": "Send temp_path to Hermes vision model for OCR extraction"
        }
    
    elif "wordprocessing" in mime_type:
        text = parse_docx(file_bytes)
        return {
            "source": source,
            "filename": filename,
            "extracted_at": pd.Timestamp.now(tz="UTC").isoformat(),
            "parser": "docx_text",
            "raw_text": text[:10000]
        }
    
    else:
        return {"error": f"Unsupported mime type: {mime_type}"}

def main(args: Dict[str, Any]) -> Dict[str, Any]:
    return parse_file(
        file_base64=args["file_base64"],
        mime_type=args["mime_type"],
        source=args["source"],
        filename=args.get("filename", "")
    )

if __name__ == "__main__":
    import sys
    print(json.dumps(main(json.loads(sys.argv[1]))))
```