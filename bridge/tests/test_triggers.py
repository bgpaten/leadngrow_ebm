"""M4: triggers (data-inflow, inventory, time), webhook, OCR path, IAT clash shift, header-mapping accuracy."""
from __future__ import annotations

import base64
import tempfile
import time
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

import httpx
from fastapi.testclient import TestClient

from bridge.app import create_app
from bridge.config import Settings
from bridge.db import Store
from bridge.hermes import Hermes
from bridge.ingest import map_columns
from bridge.pipeline import Pipeline
from bridge.triggers import WIB, Triggers


def settings(tmp: str) -> Settings:
    return Settings(hermes_enabled=False, db_path=Path(tmp) / "t.db", stage_delay=0, scheduler_enabled=False)


def b64(data: bytes) -> str:
    return base64.b64encode(data).decode()


class Rec:
    def __init__(self) -> None:
        self.events: list[dict] = []

    async def __call__(self, ev: dict) -> None:
        self.events.append(ev)


def wait_for(client: TestClient, pred, tries: int = 300):
    for _ in range(tries):
        snap = client.get("/bridge/snapshot").json()
        if pred(snap):
            return snap
        time.sleep(0.01)
    raise AssertionError("condition not reached")


class ApiTriggerTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.cm = TestClient(create_app(settings(self.tmp.name)))
        self.client = self.cm.__enter__()

    def tearDown(self) -> None:
        self.cm.__exit__(None, None, None)
        self.tmp.cleanup()

    def test_upload_auto_sends_to_stage1(self) -> None:
        csv = b"SKU,Stok,HPP,Harga\nA1,50,8000,15000\n"
        self.client.post("/bridge/sources/upload", json={"filename": "auto.csv", "contentBase64": b64(csv)})
        snap = wait_for(self.client, lambda s: s["campaigns"])
        c = snap["campaigns"][0]
        self.assertEqual(c["dataSources"], ["Upload auto.csv"])
        self.assertFalse(c["itemsAreSample"])
        self.assertEqual(snap["triggers"]["history"][0]["kind"], "data")

    def test_data_inflow_can_be_disabled(self) -> None:
        r = self.client.put("/bridge/triggers", json={"rules": {"dataInflow": {"enabled": False}}})
        self.assertFalse(r.json()["rules"]["dataInflow"]["enabled"])
        self.client.post("/bridge/sources/upload", json={"filename": "x.csv", "contentBase64": b64(b"SKU,Stok,HPP\nA,5,100\n")})
        time.sleep(0.2)
        self.assertEqual(self.client.get("/bridge/snapshot").json()["campaigns"], [])

    def test_rule_validation(self) -> None:
        self.assertEqual(self.client.put("/bridge/triggers", json={"rules": {"time": {"dayOfMonth": 31}}}).status_code, 422)
        self.assertEqual(self.client.put("/bridge/triggers", json={"rules": {"nope": {"x": 1}}}).status_code, 422)

    def _api_source(self, polling: str = "hourly") -> dict:
        return self.client.post("/bridge/sources/api", json={"name": "WMS", "url": "https://wms.test/s", "token": "t",
                                                              "polling": polling}).json()

    def test_inventory_trigger_on_ingest_once_per_day(self) -> None:
        src = self._api_source()
        payload = {"items": [
            {"sku": "OLD", "qty": 300, "cost": 5000, "price": 9000, "aging": 80},   # slow + big stock -> in
            {"sku": "NEW", "qty": 300, "cost": 5000, "price": 9000, "aging": 3},    # fresh -> out
            {"sku": "FEW", "qty": 10, "cost": 5000, "price": 9000, "aging": 90},    # too little stock -> out
        ]}
        real = httpx.AsyncClient
        patch = mock.patch("bridge.sources.httpx.AsyncClient",
                           lambda **kw: real(transport=httpx.MockTransport(lambda r: httpx.Response(200, json=payload)), **kw))
        with patch:
            self.client.post(f"/bridge/sources/{src['id']}/test")
            self.client.post(f"/bridge/sources/{src['id']}/test")  # second ingest same day: no duplicate
        snap = self.client.get("/bridge/snapshot").json()
        clearance = [c for c in snap["campaigns"] if c["title"].startswith("Clearance")]
        self.assertEqual(len(clearance), 1)
        self.assertEqual([h["kind"] for h in snap["triggers"]["history"]], ["inventory"])
        self.assertIn("1 SKU", snap["triggers"]["history"][0]["detail"])
        # manual fire ignores the daily de-dup
        self.assertEqual(len(self.client.post("/bridge/triggers/inventory/fire").json()["campaigns"]), 1)

    def test_webhook_secret_and_ingest(self) -> None:
        src = self._api_source("realtime")
        self.assertTrue(src["webhookSecret"])
        url = f"/bridge/webhooks/{src['id']}"
        self.assertEqual(self.client.post(url, json=[], headers={"X-Webhook-Secret": "salah"}).status_code, 401)
        r = self.client.post(url, json=[{"sku": "W", "stok": 500, "hpp": 1000, "harga": 2000, "umur_stok": 99}],
                             headers={"X-Webhook-Secret": src["webhookSecret"]})
        self.assertEqual(r.json(), {"ok": True, "rows": 1})
        snap = self.client.get("/bridge/snapshot").json()
        self.assertTrue(any(c["title"].startswith("Clearance") for c in snap["campaigns"]))

    def test_pdf_kept_for_ocr_and_extract_needs_hermes(self) -> None:
        src = self.client.post("/bridge/sources/upload", json={"filename": "nota.png", "mime": "image/png",
                                                                "contentBase64": b64(b"\x89PNG fake")}).json()
        self.assertEqual(src["status"], "needs_ocr")  # Hermes disabled -> no background OCR
        self.assertNotIn("path", src)  # local path stays server-side
        self.assertEqual(self.client.post(f"/bridge/sources/{src['id']}/extract").status_code, 503)

    def test_intel_scan_needs_hermes(self) -> None:
        self.assertEqual(self.client.post("/bridge/intel/scan", json={"query": "kopi"}).status_code, 503)


class TimeAndIatTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.s = settings(self.tmp.name)
        self.store = Store(self.s.db_path)
        self.rec = Rec()
        self.p = Pipeline(self.s, self.store, Hermes("", "", enabled=False), self.rec)
        self.clock = datetime(2026, 12, 20, 10, 0, tzinfo=WIB)
        self.t = Triggers(self.store, self.p, self.rec, now=lambda: self.clock)

    async def asyncTearDown(self) -> None:
        await self.p.shutdown()
        self.store.close()
        self.tmp.cleanup()

    async def test_time_trigger_fires_once_per_month(self) -> None:
        await self.t.tick()
        await self.t.tick()
        self.assertEqual(len(self.store.list_campaigns()), 1)
        c = self.store.list_campaigns()[0]
        self.assertEqual(c["scheduleType"], "annual")
        self.assertTrue(c["itemsAreSample"])  # no ingested data yet -> flagged sample
        self.clock = datetime(2027, 1, 19, 23, 0, tzinfo=WIB)
        await self.t.tick()
        self.assertEqual(len(self.store.list_campaigns()), 1)  # not due yet
        self.clock = datetime(2027, 1, 20, 9, 0, tzinfo=WIB)
        await self.t.tick()
        self.assertEqual(len(self.store.list_campaigns()), 2)

    async def test_iat_shifts_clashing_schedule(self) -> None:
        a = await self.p.create({"title": "A", "objective": "reactivation", "discountPct": 20})
        await self.p.wait_idle()
        await self.p.decide(a["id"], "approve")
        await self.p.wait_idle()
        b = await self.p.create({"title": "B", "objective": "reactivation", "discountPct": 20})
        await self.p.wait_idle()
        await self.p.decide(b["id"], "approve")
        await self.p.wait_idle()
        ca, cb = self.store.get_campaign(a["id"]), self.store.get_campaign(b["id"])
        self.assertGreater(cb["schedule"]["start"], ca["schedule"]["end"])
        self.assertIn("digeser", cb["published"]["iat"])


class HeaderAccuracyTest(unittest.TestCase):
    """PRD KPI: schema extraction accuracy > 95% over realistic header variants."""

    CASES = [
        (["SKU", "Stock", "Cost", "Price"], {"sku": "SKU", "stock": "Stock", "unit_cost": "Cost", "current_price": "Price"}),
        (["Kode Barang", "Stok", "HPP", "Harga Jual"], {"sku": "Kode Barang", "stock": "Stok", "unit_cost": "HPP", "current_price": "Harga Jual"}),
        (["kode_produk", "Qty", "Harga Pokok", "Harga"], {"sku": "kode_produk", "stock": "Qty", "unit_cost": "Harga Pokok", "current_price": "Harga"}),
        (["Item Code", "Inventory", "COGS", "Selling Price"], {"sku": "Item Code", "stock": "Inventory", "unit_cost": "COGS", "current_price": "Selling Price"}),
        (["PLU", "Stock_Count", "Modal", "Retail Price"], {"sku": "PLU", "stock": "Stock_Count", "unit_cost": "Modal", "current_price": "Retail Price"}),
        (["Barcode", "Jumlah", "Harga Beli", "Hrg Jual"], {"sku": "Barcode", "stock": "Jumlah", "unit_cost": "Harga Beli", "current_price": "Hrg Jual"}),
        (["Product Code", "On Hand", "Buy Price", "Sell Price"], {"sku": "Product Code", "stock": "On Hand", "unit_cost": "Buy Price", "current_price": "Sell Price"}),
        (["ID Produk", "Persediaan", "Harga Modal", "Harga Jual (Rp)"], {"sku": "ID Produk", "stock": "Persediaan", "unit_cost": "Harga Modal", "current_price": "Harga Jual (Rp)"}),
        (["sku", "sisa stok", "unit cost", "current price"], {"sku": "sku", "stock": "sisa stok", "unit_cost": "unit cost", "current_price": "current price"}),
        (["KODE", "QUANTITY", "HPP/UNIT", "HARGA"], {"sku": "KODE", "stock": "QUANTITY", "unit_cost": "HPP/UNIT", "current_price": "HARGA"}),
    ]

    def test_accuracy_above_95(self) -> None:
        total = correct = 0
        misses = []
        for cols, expected in self.CASES:
            got = map_columns(cols)
            for field, col in expected.items():
                total += 1
                if got.get(field) == col:
                    correct += 1
                else:
                    misses.append((cols, field, got.get(field)))
        accuracy = correct / total * 100
        self.assertGreater(accuracy, 95, f"accuracy {accuracy:.1f}% misses={misses}")


if __name__ == "__main__":
    unittest.main()
