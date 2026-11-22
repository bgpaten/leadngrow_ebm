"""Data Center tests: header mapping, number formats, XLSX, API endpoints, upload -> Stage 1, chat, signature."""
from __future__ import annotations

import base64
import io
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

import httpx
from fastapi.testclient import TestClient

from bridge.app import create_app
from bridge.config import Settings
from bridge.ingest import map_columns, normalize, read_xlsx, to_number


def settings(tmp: str) -> Settings:
    return Settings(hermes_enabled=False, db_path=Path(tmp) / "t.db", stage_delay=0, scheduler_enabled=False)


def b64(data: bytes) -> str:
    return base64.b64encode(data).decode()


def make_xlsx(rows: list[list]) -> bytes:
    """Smallest valid-enough XLSX: inline strings + numbers on sheet1."""
    def cell(ci: int, ri: int, v) -> str:
        ref = f"{chr(65 + ci)}{ri}"
        if isinstance(v, str):
            return f'<c r="{ref}" t="inlineStr"><is><t>{v}</t></is></c>'
        return f'<c r="{ref}"><v>{v}</v></c>'
    body = "".join(f'<row r="{ri}">' + "".join(cell(ci, ri, v) for ci, v in enumerate(r)) + "</row>"
                   for ri, r in enumerate(rows, start=1))
    sheet = ('<?xml version="1.0"?><worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
             f"<sheetData>{body}</sheetData></worksheet>")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("xl/worksheets/sheet1.xml", sheet)
    return buf.getvalue()


CSV = ("Kode Barang,Nama Produk,Stok,HPP,Harga Jual,Umur Stok\n"
       "A1,Kopi Botol,120,\"Rp 11.000\",20.000,45\n"
       "A2,Roti Cokelat,80,8500,16000,30\n"
       "A3,Tanpa Harga Pokok,10,,15000,5\n").encode()


class IngestUnitTest(unittest.TestCase):
    def test_header_synonyms(self) -> None:
        m = map_columns(["Kode Barang", "Nama Produk", "Qty", "Harga Pokok", "Harga Jual"])
        self.assertEqual(m, {"sku": "Kode Barang", "name": "Nama Produk", "stock": "Qty",
                             "unit_cost": "Harga Pokok", "current_price": "Harga Jual"})
        self.assertEqual(map_columns(["Stock_Count"])["stock"], "Stock_Count")
        self.assertEqual(map_columns(["Inventory"])["stock"], "Inventory")

    def test_number_formats(self) -> None:
        self.assertEqual(to_number("Rp 12.500"), 12500)
        self.assertEqual(to_number("12,500"), 12500)
        self.assertEqual(to_number("1.234,5"), 1234.5)
        self.assertEqual(to_number("7,5"), 7.5)
        self.assertEqual(to_number(45000), 45000)
        self.assertIsNone(to_number("-"))

    def test_normalize_skips_rows_without_cost(self) -> None:
        cols = ["SKU", "Stok", "HPP"]
        out = normalize([{"SKU": "A", "Stok": "5", "HPP": "1000"}, {"SKU": "B", "Stok": "3", "HPP": ""}], cols)
        self.assertEqual(len(out["items"]), 1)
        self.assertEqual(out["items"][0]["current_price"], 1500)  # cost * 1.5 when price column missing
        self.assertEqual(out["missing"], ["current_price"])
        self.assertEqual(out["schemaAccuracy"], 75.0)

    def test_xlsx_reader(self) -> None:
        headers, rows = read_xlsx(make_xlsx([["SKU", "Inventory", "Cost", "Price"], ["X1", 50, 9000, 15000]]))
        self.assertEqual(headers, ["SKU", "Inventory", "Cost", "Price"])
        self.assertEqual(rows[0]["Inventory"], 50)


class DataCenterApiTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.client_cm = TestClient(create_app(settings(self.tmp.name)))
        self.client = self.client_cm.__enter__()

    def tearDown(self) -> None:
        self.client_cm.__exit__(None, None, None)
        self.tmp.cleanup()

    def test_csv_upload_then_commit_uses_real_items(self) -> None:
        r = self.client.post("/bridge/sources/upload", json={"filename": "stok.csv", "mime": "text/csv", "contentBase64": b64(CSV)})
        self.assertEqual(r.status_code, 201, r.text)
        src = r.json()
        self.assertEqual(src["status"], "parsed")
        self.assertEqual(src["rows"], 3)
        self.assertEqual(src["itemCount"], 2)
        self.assertEqual(src["schemaAccuracy"], 100.0)
        self.assertNotIn("items", src)  # bulky rows stay server-side
        c = self.client.post(f"/bridge/sources/{src['id']}/commit", json={"discountPct": 25}).json()
        self.assertFalse(c["itemsAreSample"])
        self.assertEqual(c["dataSources"], ["Upload stok.csv"])
        snap = self.client.get("/bridge/snapshot").json()
        self.assertEqual(snap["sources"][0]["status"], "committed")

    def test_xlsx_and_missing_columns(self) -> None:
        good = make_xlsx([["Kode", "Stok", "Modal", "Harga"], ["K1", 10, 5000, 9000]])
        r = self.client.post("/bridge/sources/upload", json={"filename": "a.xlsx", "contentBase64": b64(good)})
        self.assertEqual(r.json()["itemCount"], 1)
        bad = b64(b"Produk,Catatan\nKopi,laris\n")
        sid = self.client.post("/bridge/sources/upload", json={"filename": "b.csv", "contentBase64": bad}).json()["id"]
        r = self.client.post(f"/bridge/sources/{sid}/commit", json={})
        self.assertEqual(r.status_code, 422)
        self.assertIn("stock", r.json()["detail"])

    def test_pdf_is_stored_for_ocr_and_can_still_trigger_stage1(self) -> None:
        src = self.client.post("/bridge/sources/upload", json={"filename": "Laporan.pdf", "mime": "application/pdf",
                                                                "contentBase64": b64(b"%PDF-1.4 dummy")}).json()
        self.assertEqual(src["status"], "needs_ocr")
        c = self.client.post(f"/bridge/sources/{src['id']}/commit", json={}).json()
        self.assertTrue(c["itemsAreSample"])  # flagged: numbers come from sample inventory until OCR exists

    def test_api_endpoint_masks_token_and_ingests(self) -> None:
        r = self.client.post("/bridge/sources/api", json={"name": "WMS", "url": "ftp://x", "token": "s3cret"})
        self.assertEqual(r.status_code, 422)
        src = self.client.post("/bridge/sources/api", json={"name": "WMS", "url": "https://wms.test/stock",
                                                             "authType": "bearer", "token": "s3cret"}).json()
        self.assertEqual(src["tokenMasked"], "••••••••")
        self.assertNotIn("s3cret", str(src))

        seen = {}

        def handler(req: httpx.Request) -> httpx.Response:
            seen["auth"] = req.headers.get("authorization")
            return httpx.Response(200, json={"data": [{"sku": "W1", "qty": 40, "cost": 7000, "price": 12000}]})

        real = httpx.AsyncClient
        with mock.patch("bridge.sources.httpx.AsyncClient", lambda **kw: real(transport=httpx.MockTransport(handler), **kw)):
            out = self.client.post(f"/bridge/sources/{src['id']}/test").json()
        self.assertEqual(seen["auth"], "Bearer s3cret")
        self.assertEqual(out["status"], "connected")
        self.assertEqual(out["rows"], 1)
        self.assertEqual(out["itemCount"], 1)
        self.assertNotIn("s3cret", str(self.client.get("/bridge/snapshot").json()))

    def test_chat_without_hermes_is_503_and_signature_is_stored(self) -> None:
        self.assertEqual(self.client.post("/bridge/agents/strategi/chat", json={"message": "halo"}).status_code, 503)
        self.assertEqual(self.client.post("/bridge/agents/nobody/chat", json={"message": "halo"}).status_code, 404)
        cid = self.client.post("/bridge/campaigns", json={"title": "TTD", "discountPct": 20}).json()["id"]
        for _ in range(200):  # wait for the pipeline to reach the gate
            if self.client.get("/bridge/snapshot").json()["campaigns"][0]["status"] == "PAUSED_FOR_HUMAN_VALIDATION":
                break
        sig = "data:image/png;base64," + b64(b"fake-png")
        r = self.client.post(f"/bridge/campaigns/{cid}/decision",
                             json={"decision": "approve", "decidedBy": "Ibu Rina", "signature": sig})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["signedBy"], "Ibu Rina")
        self.assertEqual(r.json()["signature"], sig)


if __name__ == "__main__":
    unittest.main()
