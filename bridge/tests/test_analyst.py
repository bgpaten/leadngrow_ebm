"""M7a: the Analyst finds problems in the sales data (with diagnosis) and keeps them up to date; data needs list."""
from __future__ import annotations

import asyncio
import io
import tempfile
import time
import unittest
from datetime import date
from pathlib import Path

from fastapi.testclient import TestClient

from bridge.analyst import Analyst
from bridge.app import create_app
from bridge.config import Settings
from bridge.needs import data_needs
from bridge.shelves import to_hour
from bridge.tests.test_research import OUTLETS, ResearchBase
from bridge.tests.test_shelves import workbook

A, B = OUTLETS
HDR = "ID\tOutlet\tArea\tTanggalOperasional\tTanggalTransaksi\tKasir\tJenisTransaksi\tProduk\tKategori\tQty\tSales\tCOGS\tDiscount\tSubtotal\n"


def sales_35d(with_time: bool = True) -> bytes:
    """2 Sumbar outlets, 26 Sep – 31 Okt 2026. Last 7 days: A loses walk-in receipts, Milky Apple collapses everywhere,
    GoFood Combo drops at A, a new product sells a little at A."""
    out = io.StringIO()
    out.write(HDR if with_time else HDR.replace("TanggalTransaksi	", ""))
    for d in range(-35, 0):
        recent = d >= -7
        for o in (A, B):
            rows = [("Point Of Sales", "Rani 1 TA", "AYAM", 14000, 14 if (recent and o == A) else 20),
                    ("Point Of Sales", "Milky Apple", "MINUMAN", 8500, 2 if recent else 10),
                    ("GO-FOOD", "Combo 1", "COMBO", 19000, 6 if (recent and o == A) else 10)]
            if o == A and d >= -20 and d % 3 == 0:
                rows.append(("Point Of Sales", "Teh Baru", "PRODUK BARU", 3000, 1))
            k = 0
            for ch, p, cat, price, n in rows:
                for _ in range(n):
                    k += 1
                    ts = 46327 + d + (10 + k % 12) / 24 + k / 100000      # one receipt per line, 10:00–21:59
                    out.write(f"86\t{o}\tKOTA PADANG\t{46327 + d}\t{ts}\tkasir{k % 3}\t{ch}\t{p}\t{cat}\t1\t{price}\t0\t0\t{price}\n")
    return out.getvalue().encode()


class AnalystTest(ResearchBase):
    def setUp(self):
        super().setUp()
        self.an = Analyst(self.store, self._emit, self.rd)
        self.an.today = lambda: date(2026, 11, 1)

    async def _emit(self, ev):
        self.events.append(ev)

    def seed(self):
        self.ingest("W", "promo.xlsx", workbook())
        self.ingest("S", "okt.tsv", sales_35d())
        self.rd.evaluate()

    def by_id(self):
        return {p["id"]: p for p in self.an.problems()}

    def test_hour_parsing(self):
        self.assertEqual((to_hour("46327.0969925926"), to_hour("2026-11-01 19:05:00"), to_hour("")), (2, 19, None))

    def test_detects_problems_with_diagnosis(self):
        self.seed()
        res = asyncio.run(self.an.run("test"))
        self.assertGreater(len(res["new"]), 0)
        p = self.by_id()
        a = p[f"omset_turun:outlet:{A}"]
        self.assertEqual(a["severity"], "tinggi")
        self.assertEqual(a["region"], "Sumbar")
        self.assertLess(a["evidence"]["changePct"], -30)
        self.assertEqual((a["evidence"]["recentFrom"], a["evidence"]["to"]), ("2026-10-25", "2026-10-31"))
        dg = a["diagnosis"]
        self.assertEqual(dg["mainCause"], "jumlah transaksi")
        self.assertLess(dg["receipts"]["changePct"], -35)
        self.assertGreater(dg["ticket"]["changePct"], 0)
        self.assertEqual(dg["products"][0]["product"], "Rani 1 TA")              # biggest loss first
        self.assertEqual(p[f"omset_turun:outlet:{B}"]["severity"], "rendah")     # -12%
        self.assertIn("omset_turun:wilayah:SUMBAR", p)
        self.assertIn("online_turun:wilayah:SUMBAR", p)
        self.assertIn("produk_lemah:produk:SUMBAR:MILKY APPLE", p)
        self.assertNotIn("produk_lemah:produk:SUMBAR:RANI 1 TA", p)              # falls with its region, not faster
        self.assertIn("produk_baru:produk:SUMBAR:TEH BARU", p)
        self.assertTrue(any(k.startswith("peluang_momen:momen:12.12") for k in p))
        self.assertTrue(any(e["type"] == "problems.updated" for e in self.events))
        self.assertTrue(any(e["type"] == "log" and "Omset turun" in e["text"] for e in self.events))

    def test_problem_lifecycle(self):
        self.seed()
        asyncio.run(self.an.run("1"))
        key = f"omset_turun:outlet:{B}"
        first = self.by_id()[key]["firstSeen"]
        time.sleep(0.01)
        asyncio.run(self.an.run("2"))                                 # same problem: updated, not duplicated
        self.assertEqual(self.by_id()[key]["firstSeen"], first)
        self.assertEqual(len(self.by_id()[key]["history"]), 2)
        self.an.set_rules({"outletDropPct": 20})                      # B (-12%) no longer counts
        res = asyncio.run(self.an.run("3"))
        self.assertIn(key, [x["id"] for x in res["closed"]])
        self.assertEqual(self.by_id()[key]["status"], "selesai")
        self.an.set_rules({"outletDropPct": 10})
        res = asyncio.run(self.an.run("4"))
        self.assertIn(key, [x["id"] for x in res["relapsed"]])
        self.assertEqual((self.by_id()[key]["status"], self.by_id()[key]["relapses"]), ("aktif", 1))
        with self.assertRaises(ValueError):
            self.an.set_rules({"outletDropPct": -5})

    def test_old_upload_without_time_column(self):
        self.ingest("W", "promo.xlsx", workbook())
        self.ingest("S", "q.tsv", sales_35d(with_time=False))           # no TanggalTransaksi column
        self.rd.evaluate()
        asyncio.run(self.an.run("x"))
        p = next(x for x in self.an.problems() if x["kind"] == "omset_turun" and x["scope"].startswith("outlet"))
        self.assertIn("unggah ulang", p["diagnosis"]["note"])

    def test_data_needs(self):
        self.seed()
        n = data_needs(self.store, self.rd)
        by = {i["key"]: i for i in n["items"]}
        self.assertEqual(len(n["items"]), 18)
        self.assertEqual(by["sales"]["status"], "sebagian")
        self.assertIn("35 hari", by["sales"]["detail"])
        self.assertEqual(by["pnl"]["status"], "belum")
        self.assertEqual(by["promo_history"]["status"], "sebagian")
        self.assertIn("1 formulir promo", by["promo_history"]["detail"])
        self.assertEqual(n["openA"], 7)


class AnalystApiTest(unittest.TestCase):
    def test_endpoints(self):
        with tempfile.TemporaryDirectory() as tmp:
            s = Settings(hermes_enabled=False, db_path=Path(tmp) / "t.db", stage_delay=0, scheduler_enabled=False)
            with TestClient(create_app(s)) as client:
                snap = client.get("/bridge/snapshot").json()
                self.assertIn("problems", snap["analyst"])
                self.assertEqual(len(snap["needs"]["items"]), 18)
                self.assertEqual(client.get("/bridge/needs").json()["items"][5]["key"], "sales")
                csv = client.get("/bridge/needs.csv")
                self.assertIn("kebutuhan-data-", csv.headers["content-disposition"])
                self.assertEqual(len(csv.text.strip().splitlines()), 19)              # header + 18 items
                r = client.post("/bridge/problems/run").json()
                self.assertIn("rules", r)
                self.assertEqual(client.put("/bridge/analyst/rules", json={"rules": {"outletDropPct": 5000}}).status_code, 422)
                self.assertEqual(client.put("/bridge/analyst/rules", json={"rules": {"outletDropPct": 12}}).json()["rules"]["outletDropPct"], 12)


if __name__ == "__main__":
    unittest.main()


class CoalesceTest(unittest.TestCase):
    def test_many_data_triggers_one_rescan(self):
        import asyncio
        import time as _t
        from bridge.tests.test_research import ResearchBase
        base = ResearchBase()
        base.setUp()
        try:
            async def emit(ev):
                return None
            an = Analyst(base.store, emit, base.rd)
            calls = []

            def slow():
                calls.append(1)
                _t.sleep(0.2)
                return []
            an.detect = slow

            async def go():
                return await asyncio.gather(*(an.run(f"data {i}") for i in range(6)))
            res = asyncio.run(go())
            self.assertEqual(len(calls), 2)                       # the first scan + one covering the 5 queued uploads
            self.assertEqual(sum(1 for r in res if r.get("coalesced")), 4)
        finally:
            base.tearDown()
