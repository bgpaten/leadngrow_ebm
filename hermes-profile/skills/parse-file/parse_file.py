import base64
import io
import json
import csv
from typing import Dict, Any, List, Optional

def parse_file(file_base64: str, mime_type: str, source: str, filename: str = "") -> Dict[str, Any]:
    """Parse uploaded file (Excel/CSV/PDF/Image) → structured JSON"""
    
    try:
        file_bytes = base64.b64decode(file_base64)
    except Exception as e:
        return {"success": False, "error": f"Base64 decode failed: {e}"}
    
    if mime_type in ("text/csv", "application/csv") or filename.lower().endswith(".csv"):
        return parse_csv(file_bytes, source)
    elif mime_type in ("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                       "application/vnd.ms-excel") or filename.lower().endswith((".xlsx", ".xls")):
        return parse_excel(file_bytes, source)
    elif mime_type == "application/pdf" or filename.lower().endswith(".pdf"):
        return parse_pdf(file_bytes, source)
    elif mime_type.startswith("image/"):
        return parse_image(file_bytes, source, mime_type)
    else:
        return {"success": False, "error": f"Unsupported mime type: {mime_type}"}

def parse_csv(file_bytes: bytes, source: str) -> Dict[str, Any]:
    try:
        content = file_bytes.decode('utf-8-sig', errors='replace')
        reader = csv.DictReader(io.StringIO(content))
        rows = list(reader)
        return {
            "success": True,
            "source": source,
            "rows": rows,
            "columns": reader.fieldnames or [],
            "count": len(rows)
        }
    except Exception as e:
        return {"success": False, "error": f"CSV parse failed: {e}"}

def parse_excel(file_bytes: bytes, source: str) -> Dict[str, Any]:
    try:
        import openpyxl
        wb = openpyxl.load_workbook(io.BytesIO(file_bytes), data_only=True)
        sheets = {}
        for sheet_name in wb.sheetnames:
            ws = wb[sheet_name]
            rows = []
            headers = []
            for i, row in enumerate(ws.iter_rows(values_only=True)):
                if i == 0:
                    headers = [str(c) if c else f"col_{j}" for j, c in enumerate(row)]
                else:
                    rows.append({headers[j]: v for j, v in enumerate(row) if j < len(headers)})
            sheets[sheet_name] = {"headers": headers, "rows": rows, "count": len(rows)}
        return {
            "success": True,
            "source": source,
            "sheets": sheets,
            "sheet_names": list(sheets.keys())
        }
    except ImportError:
        return {"success": False, "error": "openpyxl not installed"}
    except Exception as e:
        return {"success": False, "error": f"Excel parse failed: {e}"}

def parse_pdf(file_bytes: bytes, source: str) -> Dict[str, Any]:
    try:
        import fitz
        doc = fitz.open(stream=file_bytes, filetype="pdf")
        pages = []
        for page_num in range(len(doc)):
            page = doc[page_num]
            text = page.get_text()
            pages.append({"page": page_num + 1, "text": text, "char_count": len(text)})
        doc.close()
        full_text = "\n".join(p["text"] for p in pages)
        return {
            "success": True,
            "source": source,
            "pages": pages,
            "page_count": len(pages),
            "full_text": full_text[:50000]
        }
    except ImportError:
        return {"success": False, "error": "pymupdf not installed"}
    except Exception as e:
        return {"success": False, "error": f"PDF parse failed: {e}"}

def parse_image(file_bytes: bytes, source: str, mime_type: str) -> Dict[str, Any]:
    return {
        "success": True,
        "source": source,
        "mime_type": mime_type,
        "size_bytes": len(file_bytes),
        "note": "Image uploaded - use vision_analyze for OCR/analysis"
    }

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
