"""M6c: Finance with the company method (§10) + Bos approval queue per campaign."""
from __future__ import annotations

import asyncio
import tempfile
import unittest
from datetime import date
from pathlib import Path

from fastapi.testclient import TestClient

from bridge.app import create_app
from bridge.config import Settings
from bridge.finance import Finance, calc_package, round500
from bridge.tests.test_research import ResearchBase, rich_sales
from bridge.tests.test_shelves import workbook


class MethodTest(unittest.TestCase):
    def test_company_examples(self):
        # spec §10.1: KS1 22.706 -> 22.500, KS2 23.406 -> 23.500 (nearest Rp500, decision #21)
        ks1 = calc_package([{"name": "Prekto Rani 1 TA", "price_inc": 17000, "hpp": 8228.5},
                            {"name": "Milky Apple", "price_inc": 8500, "hpp": 6488.51}], 0.30)
        self.assertAlmostEqual(ks1["inTax"], 22706.61, places=1)
        self.assertEqual(ks1["price"], 22500)
        self.assertAlmostEqual(ks1["profitPct"], 28.1, delta=0.06)                # form: "Customer Discount" 28,1%
        self.assertAlmostEqual(ks1["savingPct"], 11.8, places=1)                # Rp25.500 -> Rp22.500
        ks2 = calc_package([{"name": "Prekto Rani 2 TA", "price_inc": 18000, "hpp": 8228.5},
                            {"name": "Milky Passion Fruit", "price_inc": 8500, "hpp": 6488.51}], 0.30)
        self.assertEqual(ks2["price"], 23500)
        self.assertEqual([round500(x) for x in (21415.93, 41486.0, 21749, 21750)], [21500, 41500, 21500, 22000])


class FinanceTest(ResearchBase):
    def setUp(self):
        super().setUp()
        self.fin = Finance(self.store, self.events_emit, self.rs, self.rd)
        self.rs.finance = self.rd.finance = self.fin

    async def events_emit(self, ev):
        self.events.append(ev)

    def ready(self):
        self.ingest("W", "promo.xlsx", workbook())
        with self.store._lock, self.store._conn:
            self.store._conn.executemany(
                "INSERT INTO price_region(product, region, hpp, price_inc, source_id, sheet, row_no) "
                "VALUES(?, 'Sumbar', ?, ?, 'X', 'COGS SUMBAR', ?)",
                [("Rani 1 TA", 6000, 14000, 10), ("Combo 1", 8000, 19000, 11), ("Milky Apple", 3500, 8500, 12)])
        self.ingest("S", "q3.tsv", rich_sales(120))

    def plan(self):
        async def go():
            await self.rd.refresh("t")
            await self.rs.wait_idle()
        asyncio.run(go())
        return self.rs.plans()[0]

    def test_method_learned_from_archive(self):
        self.ingest("W", "promo.xlsx", workbook())
        m = self.fin.method()
        self.assertTrue(m["ok"])
        self.assertEqual(m["cutPct"], 30.0)
        self.assertEqual((m["packagesChecked"], m["packagesMatched"]), (2, 2))
        self.assertEqual(m["minProfitPct"], 28.0)

    def test_no_promo_form_means_no_formula(self):
        self.assertFalse(self.fin.method()["ok"])
        fin = self.fin.calc_campaign({"region": "Sumbar", "skus": [], "outlets": {"list": [], "count": 0}})
        self.assertEqual(fin["status"], "menunggu_data")
        self.assertEqual(fin["missing"][0]["kind"], "promo_calc")

    def test_plan_gets_finance_and_queue(self):
        self.ready()
        p = self.plan()
        by = {c["moment"]: c for c in p["campaigns"]}
        first = p["campaigns"][0]                                  # reactivation: Milky Apple + Rani 1 TA
        self.assertEqual(first["status"], "menunggu_bos")
        f = first["finance"]
        pkg = f["package"]
        self.assertEqual([i["name"] for i in pkg["items"]], ["Milky Apple", "Rani 1 TA"])
        # Milky: ex 7727.27, margin 4227.27, slash 1268.18 -> 6459.09 ; Rani: ex 12727.27, margin 6727.27, slash 2018.18 -> 10709.09
        self.assertAlmostEqual(pkg["inTax"], 18885.0, places=0)
        self.assertEqual(pkg["price"], 19000)
        self.assertEqual(pkg["sources"][0]["source"], "COGS SUMBAR baris 12")
        t = f["targets"]
        self.assertEqual(len(t["outlets"]), 2)
        o = t["outlets"][0]
        self.assertEqual((o["days"], o["avgDaily"]), (30, 780000))           # (744k×30 + 54k×20) / 30
        self.assertEqual(o["targetOmset"], 39000)                           # × 5% target Sumbar
        self.assertEqual(t["omset30"], 39000 * 2 * 30)
        self.assertEqual(f["budget"]["total"], 1675000)
        self.assertEqual(f["method"]["cutPct"], 30.0)
        new = by["Tahun Baru 2027"]                                          # acquisition: Teh Tarik Baru has no HPP
        self.assertEqual(new["status"], "menunggu_data")
        self.assertEqual(new["finance"]["missing"][0]["product"], "Teh Tarik Baru")
        q = self.fin.queue()
        self.assertEqual(q[0]["status"], "menunggu_bos")
        dates = [c["actionDate"] for c in q if c["status"] == "menunggu_bos"]
        self.assertEqual(dates, sorted(dates))

    def test_low_profit_goes_back_to_strategy(self):
        self.ready()
        with self.store._lock, self.store._conn:
            self.store._conn.execute("UPDATE price_region SET hpp = 11000 WHERE product='Rani 1 TA' AND region='Sumbar'")
        p = self.plan()
        first = p["campaigns"][0]
        self.assertEqual(first["status"], "kembali_ke_strategi")
        self.assertIn("di bawah profit terendah", first["finance"]["warnings"][0])

    def test_bos_decisions(self):
        self.ready()
        p = self.plan()
        c = p["campaigns"][0]
        waiting = next(x for x in p["campaigns"] if x["status"] == "menunggu_data")

        async def go():
            with self.assertRaises(ValueError):
                await self.fin.decide(waiting["id"], "approve")              # Finance not complete
            with self.assertRaises(ValueError):
                await self.fin.decide(c["id"], "revise", "")                 # notes required
            got = await self.fin.decide(c["id"], "approve", "ok", price=18500)
            self.assertEqual(got["status"], "disetujui")
            self.assertEqual((got["decision"]["financePrice"], got["decision"]["finalPrice"]), (19000, 18500))
            self.assertLess(got["finance"]["package"]["finalProfitPct"], got["finance"]["package"]["profitPct"])
            with self.assertRaises(ValueError):
                await self.fin.decide(c["id"], "reject")                     # already decided
            await self.fin.decide(waiting["id"], "reject", "tidak relevan")
            with self.assertRaises(KeyError):
                await self.fin.decide("NOPE", "reject")
        asyncio.run(go())
        stored = {x["id"]: x for x in self.rs.plans()[0]["campaigns"]}
        self.assertEqual(stored[c["id"]]["finance"]["package"]["finalPrice"], 18500)
        self.assertEqual(stored[waiting["id"]]["status"], "ditolak")
        self.assertTrue(any(e["type"] == "log" and "disesuaikan Bos" in e["text"] for e in self.events))
        # decided campaigns are not recomputed
        asyncio.run(self.fin.run_plan(self.rs.plans()[0]["id"]))
        self.assertEqual({x["id"]: x["status"] for x in self.rs.plans()[0]["campaigns"]}[c["id"]], "disetujui")

    def test_hpp_upload_unblocks_finance(self):
        self.ready()
        p = self.plan()
        new = next(c for c in p["campaigns"] if c["moment"] == "Tahun Baru 2027")
        self.assertEqual(new["status"], "menunggu_data")
        filled = ("Wilayah;Produk;Kategori;Porsi;Omset;Di Rencana Program;Kandidat Nama di COGS;HPP;Harga Resto Inc PB1\n"
                  "Sumbar;Teh Tarik Baru;PRODUK BARU;1;1;ya;;3000;9000\n")
        self.ingest("H", "hpp.csv", filled.encode())
        asyncio.run(self.rd.refresh("hpp"))
        new = next(c for c in self.rs.plans()[0]["campaigns"] if c["id"] == new["id"])
        self.assertIn(new["status"], ("menunggu_bos", "kembali_ke_strategi"))
        self.assertIn("Teh Tarik Baru", [i["name"] for i in new["finance"]["package"]["items"]])


class FinanceApiTest(unittest.TestCase):
    def test_endpoints(self):
        with tempfile.TemporaryDirectory() as tmp:
            s = Settings(hermes_enabled=False, db_path=Path(tmp) / "t.db", stage_delay=0, scheduler_enabled=False)
            with TestClient(create_app(s)) as client:
                r = client.get("/bridge/approvals").json()
                self.assertEqual(r["items"], [])
                self.assertFalse(r["method"]["ok"])
                self.assertEqual(client.post("/bridge/plan-campaigns/X/decision", json={"decision": "approve"}).status_code, 404)
                self.assertEqual(client.post("/bridge/plan-campaigns/X/decision", json={"decision": "maybe"}).status_code, 422)
                self.assertEqual(client.post("/bridge/plans/PLN-X/finance").status_code, 404)


if __name__ == "__main__":
    unittest.main()
