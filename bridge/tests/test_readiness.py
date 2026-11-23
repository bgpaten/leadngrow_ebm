"""M6a-3: readiness gate per region + Data Requests (no campaign from uploads)."""
from __future__ import annotations

import asyncio
import tempfile
import time
import unittest
from datetime import date
from pathlib import Path

from fastapi.testclient import TestClient

from bridge.app import create_app
from bridge.bigdata import BigData
from bridge.config import Settings
from bridge.db import Store
from bridge.readiness import Readiness, month_span
from bridge.shelves import Shelver
from bridge.tests.test_shelves import sales_tsv, workbook


class MonthSpanTest(unittest.TestCase):
    def test_spans(self):
        self.assertEqual(month_span(date(2026, 8, 3), date(2026, 10, 31)), "Agu–Okt 2026")
        self.assertEqual(month_span(date(2025, 12, 1), date(2026, 2, 1)), "Des 2025–Feb 2026")
        self.assertEqual(month_span(date(2026, 10, 1), date(2026, 10, 9)), "Okt 2026")


class ReadinessTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.store = Store(self.tmp / "t.db")
        self.events: list[dict] = []

        async def emit(ev):
            self.events.append(ev)
        self.bd = BigData(self.store, emit, self.tmp / "uploads")
        self.sh = Shelver(self.store, self.bd)
        self.bd.shelver = self.sh
        self.rd = Readiness(self.store, emit)

    def tearDown(self):
        self.store.close()

    def ingest(self, sid: str, name: str, data: bytes) -> None:
        f = self.tmp / f"{sid}-{name}"
        f.write_bytes(data)
        self.store.save_source({"id": sid, "type": "file", "name": name, "status": "queued", "path": str(f), "progress": {}})
        self.bd._put("ingest_jobs", sid, {"id": sid, "status": "queued", "checkpoint": 0})
        self.bd.run_job(sid)

    def region(self, state: dict, name: str) -> dict:
        return next(r for r in state["regions"] if r["region"] == name)

    def open_ids(self, state: dict) -> set[str]:
        return {x["id"] for x in state["requests"] if x["status"] == "open"}

    def test_gate_and_requests(self):
        self.ingest("W", "promo.xlsx", workbook())
        st = self.rd.evaluate()
        sumbar = self.region(st, "Sumbar")
        self.assertFalse(sumbar["ready"])
        # 'COGS Kalsel' alone (no Target sheet / outlets) does not make a region
        self.assertEqual([r["region"] for r in st["regions"]], ["Sumbar"])
        checks = {c["key"]: c["ok"] for c in sumbar["checks"]}
        self.assertEqual(checks, {"outlets": True, "prices": False, "hpp": False, "sales": False, "promo_calc": True})
        self.assertEqual(self.open_ids(st), {"Sumbar:cogs", "Sumbar:sales"})

        # 30 days of sales for a Target outlet (matched by name, case/spacing ignored) + one unknown outlet
        self.ingest("S1", "okt.tsv", sales_tsv(list(range(-30, 0)), "padang -  aek tampang", 10000))
        self.ingest("S2", "okt2.tsv", sales_tsv([-1], "PADANG - TABING", 10000))
        st = self.rd.evaluate()
        sumbar = self.region(st, "Sumbar")
        self.assertEqual((sumbar["salesDays"], sumbar["salesFrom"], sumbar["salesTo"]), (30, "2026-10-02", "2026-10-31"))
        req = next(x for x in st["requests"] if x["id"] == "Sumbar:sales")
        self.assertIn("Agu–Okt 2026", req["text"])             # 60 more days before 2 Oct = 3 Aug – 1 Oct
        self.assertIn("3 Agu 2026 – 1 Okt 2026", req["text"])
        self.assertEqual(req["missingDays"], 60)
        self.assertEqual(st["unassigned"]["count"], 1)
        self.assertEqual(st["unassigned"]["areas"], ["KOTA PADANG"])
        self.assertIn("*:assign", self.open_ids(st))

        # Bos assigns the area -> outlet counted in Sumbar, request done
        with self.assertRaises(ValueError):
            self.rd.assign("Atlantis", areas=["KOTA PADANG"])
        self.rd.assign("sumbar", areas=["kota padang"])
        st = self.rd.evaluate()
        self.assertEqual(st["unassigned"]["count"], 0)
        self.assertEqual(self.region(st, "Sumbar")["salesOutlets"], 2)
        done = {x["id"] for x in st["requests"] if x["status"] == "done"}
        self.assertIn("*:assign", done)

    def test_region_becomes_ready_once(self):
        self.ingest("W", "promo.xlsx", workbook())
        with self.store._lock, self.store._conn:
            self.store._conn.execute("INSERT INTO price_region(product, region, hpp, price_inc, source_id) "
                                     "VALUES('Rani 1 TA', 'Sumbar', 9007.01, 14000, 'X')")
        self.ingest("S", "q3.tsv", sales_tsv(list(range(-95, 0)), "PADANG - AIR DINGIN", 10000))
        st = asyncio.run(self.rd.refresh("test"))
        sumbar = self.region(st, "Sumbar")
        self.assertTrue(sumbar["ready"])
        self.assertEqual((sumbar["salesDays"], sumbar["horizonMonths"]), (95, 3))
        self.assertNotIn("Sumbar:sales", self.open_ids(st))
        self.assertTrue(any(e["type"] == "log" and "Data Sumbar cukup" in e["text"] for e in self.events))
        since = sumbar["readySince"]
        n_logs = sum(1 for e in self.events if e["type"] == "log" and "cukup" in e["text"])
        time.sleep(0.01)
        st = asyncio.run(self.rd.refresh("again"))
        self.assertEqual(self.region(st, "Sumbar")["readySince"], since)
        self.assertEqual(sum(1 for e in self.events if e["type"] == "log" and "cukup" in e["text"]), n_logs)

    def test_horizon_caps_at_twelve_months(self):
        self.ingest("W", "promo.xlsx", workbook())
        with self.store._lock, self.store._conn:
            self.store._conn.execute("INSERT INTO price_region(product, region, hpp, price_inc, source_id) "
                                     "VALUES('Rani 1 TA', 'Sumbar', 9007.01, 14000, 'X')")
        self.ingest("S", "y.tsv", sales_tsv(list(range(-400, 0)), "PADANG - AIR DINGIN", 10000))
        self.assertEqual(self.region(self.rd.evaluate(), "Sumbar")["horizonMonths"], 12)


class ReadinessApiTest(unittest.TestCase):
    def test_endpoints(self):
        with tempfile.TemporaryDirectory() as tmp:
            s = Settings(hermes_enabled=False, db_path=Path(tmp) / "t.db", stage_delay=0, scheduler_enabled=False)
            with TestClient(create_app(s)) as client:
                snap = client.get("/bridge/snapshot").json()
                self.assertEqual(snap["readiness"]["regions"], [])      # evaluated on startup
                # empty archive: the base data is requested, not "everything is enough"
                self.assertEqual({x["id"] for x in snap["readiness"]["requests"] if x["status"] == "open"},
                                 {"*:master", "*:sales"})
                data = workbook()
                up = client.post("/bridge/uploads", json={"filename": "promo.xlsx", "size": len(data)}).json()
                client.put(f"/bridge/uploads/{up['id']}/chunks/0", content=data)
                client.post(f"/bridge/uploads/{up['id']}/complete")
                st = {}
                for _ in range(500):
                    st = client.get("/bridge/readiness").json()
                    if st.get("regions"):
                        break
                    time.sleep(0.02)
                self.assertEqual([r["region"] for r in st["regions"]], ["Sumbar"])
                self.assertEqual(client.get("/bridge/snapshot").json()["campaigns"], [])   # upload != campaign
                self.assertEqual(client.put("/bridge/readiness/assign", json={"region": "Atlantis", "areas": ["X"]}).status_code, 422)
                r = client.put("/bridge/readiness/assign", json={"region": "Sumbar", "areas": ["KOTA PADANG"]})
                self.assertEqual(r.status_code, 200)
                self.assertEqual(r.json()["assignments"]["areas"], {"KOTA PADANG": "Sumbar"})
                self.assertIn("regions", client.post("/bridge/readiness/refresh").json())


class UploadQueueTest(unittest.TestCase):
    """Regression: a parsed big table used to crash the ingest worker (None schema score in the log line),
    leaving every later upload 'queued' forever."""

    def test_sequential_uploads_all_parsed(self):
        from bridge.tests.test_shelves import sales_tsv
        with tempfile.TemporaryDirectory() as tmp:
            s = Settings(hermes_enabled=False, db_path=Path(tmp) / "t.db", stage_delay=0, scheduler_enabled=False)
            with TestClient(create_app(s)) as client:
                ids = []
                for k in range(3):
                    data = sales_tsv(list(range(-30 * (k + 1), -30 * k)), f"PADANG - OUTLET {k}", 10000)
                    up = client.post("/bridge/uploads", json={"filename": f"s{k}.tsv", "size": len(data)}).json()
                    client.put(f"/bridge/uploads/{up['id']}/chunks/0", content=data)
                    ids.append(client.post(f"/bridge/uploads/{up['id']}/complete").json()["id"])
                st, agent = {}, None
                for _ in range(300):
                    snap = client.get("/bridge/snapshot").json()
                    st = {x["id"]: x["status"] for x in snap["sources"]}
                    agent = snap["agents"]["data"]["state"]
                    if all(st.get(i) == "parsed" for i in ids) and agent == "idle":
                        break
                    time.sleep(0.05)
                self.assertEqual([st.get(i) for i in ids], ["parsed"] * 3)
                self.assertFalse(client.app.state.bigdata._task.done())       # worker still alive
                self.assertEqual(agent, "idle")                                # Data agent back to idle afterwards


if __name__ == "__main__":
    unittest.main()
