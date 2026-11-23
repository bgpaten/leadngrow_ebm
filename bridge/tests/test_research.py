"""M6b: Scout per produk + Rencana Program per wilayah (starts when the readiness gate passes)."""
from __future__ import annotations

import asyncio
import io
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
from bridge.hermes import Hermes
from bridge.readiness import Readiness
from bridge.research import Research, base_key, moments, parse_period
from bridge.shelves import Shelver
from bridge.tests.test_shelves import SALES_HDR, workbook

OUTLETS = ["PADANG - AIR DINGIN", "PADANG - AEK TAMPANG"]


def rich_sales(days: int = 120) -> bytes:
    """Sales for 2 Sumbar outlets ending 31 Oct 2026: steady top sellers, a declining drink,
    a new product in the last 20 days, and a cheap add-on that must never become a promo SKU."""
    out = io.StringIO()
    out.write(SALES_HDR)
    for d in range(-days, 0):
        serial = 46327 + d
        for o in OUTLETS:
            rows = [("Point Of Sales", "Rani 1 TA", "AYAM", 20, 14000), ("GO-FOOD", "Rani 1 TA", "AYAM", 10, 21000),
                    ("Point Of Sales", "Combo 1", "COMBO", 10, 19000),
                    ("Point Of Sales", "Milky Apple", "MINUMAN", 15 if d < -30 else 4, 8500),
                    ("Point Of Sales", "Saus Extra", "TAMBAHAN", 30, 1000)]
            if d >= -20:
                rows.append(("Point Of Sales", "Teh Tarik Baru", "PRODUK BARU", 6, 9000))
            for ch, prod, cat, qty, price in rows:
                out.write(f"1\t{o}\tKOTA PADANG\t{serial}\t{ch}\t{prod}\t{cat}\t{qty}\t{qty * price}\t0\t0\t{qty * price}\n")
    return out.getvalue().encode()


class HelpersTest(unittest.TestCase):
    def test_parse_period(self):
        self.assertEqual(parse_period("16 Nov -  16 Des 2026"), (date(2026, 11, 16), date(2026, 12, 16)))
        self.assertEqual(parse_period("16 November – 16 Desember 2026"), (date(2026, 11, 16), date(2026, 12, 16)))
        self.assertEqual(parse_period("20 Des 2026 s/d 5 Jan 2027"), (date(2026, 12, 20), date(2027, 1, 5)))
        self.assertEqual(parse_period("28 Des - 3 Jan 2027"), (date(2026, 12, 28), date(2027, 1, 3)))
        self.assertIsNone(parse_period("All Sumatera"))

    def test_variant_key_only_suggests(self):
        self.assertEqual(base_key("Dada Hot TA (Lv3)"), "DADA TA")
        self.assertEqual(base_key("Milky Apple (SUMBAR)"), "MILKY APPLE")
        self.assertEqual(base_key("Hotdog Ayam"), "HOTDOG AYAM")

    def test_moments(self):
        ms = moments(date(2026, 12, 1), date(2027, 3, 1))
        kinds = [m["kind"] for m in ms]
        self.assertIn("tahun-baru", kinds)          # 29 Dec 2026 for New Year 2027
        self.assertIn("ramadan", kinds)
        ram = next(m for m in ms if m["kind"] == "ramadan")
        self.assertTrue(ram["estimate"])
        self.assertEqual(ram["start"], date(2027, 2, 8))


class ResearchBase(unittest.TestCase):
    """Store + shelves + readiness + research wired like the bridge (no tests here, reused by other modules)."""
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.store = Store(self.tmp / "t.db")
        self.events: list[dict] = []

        async def emit(ev):
            self.events.append(ev)
        self.bd = BigData(self.store, emit, self.tmp / "uploads")
        self.bd.shelver = Shelver(self.store, self.bd)
        self.rd = Readiness(self.store, emit)
        self.rs = Research(self.store, Hermes("", "", enabled=False), emit, self.rd)
        self.rs.today = lambda: date(2026, 11, 1)
        self.rd.research = self.rs

    def tearDown(self):
        self.store.close()

    def ingest(self, sid: str, name: str, data: bytes) -> None:
        f = self.tmp / f"{sid}-{name}"
        f.write_bytes(data)
        self.store.save_source({"id": sid, "type": "file", "name": name, "status": "queued", "path": str(f), "progress": {}})
        self.bd._put("ingest_jobs", sid, {"id": sid, "status": "queued", "checkpoint": 0})
        self.bd.run_job(sid)

    def ready_sumbar(self, days: int = 120) -> None:
        self.ingest("W", "promo.xlsx", workbook())
        with self.store._lock, self.store._conn:
            self.store._conn.executemany(
                "INSERT INTO price_region(product, region, hpp, price_inc, source_id) VALUES(?, 'Sumbar', ?, ?, 'X')",
                [("Rani 1 TA", 9007.01, 14000), ("Combo 1", 11000, 19000), ("Milky Apple", 6488.51, 8500)])
        self.ingest("S", "q3.tsv", rich_sales(days))


class ResearchTest(ResearchBase):
    def test_not_ready_is_refused(self):
        self.ingest("W", "promo.xlsx", workbook())
        self.rd.evaluate()

        async def go():
            with self.assertRaises(ValueError):
                self.rs.start("Sumbar")
            with self.assertRaises(ValueError):
                self.rs.start("Atlantis")
        asyncio.run(go())

    def test_analysis_pools(self):
        self.ready_sumbar()
        a = self.rs.analyze("Sumbar")
        self.assertEqual(a["days"], 120)
        self.assertEqual(sorted(o["outlet"] for o in a["outlets"]), sorted(OUTLETS))
        self.assertEqual(a["pools"]["top"][0], "Rani 1 TA")
        self.assertIn("Teh Tarik Baru", a["pools"]["new"])
        self.assertEqual(a["pools"]["declining"], ["Milky Apple"])
        self.assertTrue(next(p for p in a["products"] if p["product"] == "Saus Extra")["addon"])
        self.assertNotIn("Saus Extra", sum(a["pools"].values(), []))
        self.assertLess(a["trend30Pct"], 0)
        go = next(c for c in a["channels"] if c["channel"] == "GO-FOOD")
        self.assertTrue(go["online"])

    def test_plan_auto_on_ready(self):
        self.ready_sumbar()

        async def go():
            st = await self.rd.refresh("test")            # region becomes ready -> research starts
            self.assertTrue(next(r for r in st["regions"] if r["region"] == "Sumbar")["ready"])
            self.assertIn("Sumbar", self.rs.tasks)
            await self.rs.wait_idle()
        asyncio.run(go())
        plans = self.rs.plans()
        self.assertEqual(len(plans), 1)
        p = plans[0]
        self.assertEqual(p["trigger"], "auto")
        self.assertEqual(p["basis"]["horizonMonths"], 4)
        self.assertEqual(p["window"], {"start": "2026-11-08", "end": "2027-03-08"})
        self.assertFalse(p["stale"])
        self.assertEqual(p["runningPromos"][0]["start"], "2026-11-16")
        camps = p["campaigns"]
        self.assertGreaterEqual(len(camps), 3)
        dates = [c["actionDate"] for c in camps]
        self.assertEqual(dates, sorted(dates))
        sales_products = {"Rani 1 TA", "Combo 1", "Milky Apple", "Teh Tarik Baru"}
        for c in camps:
            self.assertTrue(c["skus"], c["name"])                                    # never without SKU
            self.assertLessEqual({s["product"] for s in c["skus"]}, sales_products)  # SKUs only from data
            self.assertTrue(c["rationale"])
            self.assertEqual(c["status"], "menunggu_finance")
            self.assertFalse(c["actionDate"] <= "2026-12-16" and c["endDate"] >= "2026-11-16",
                             f"{c['name']} overlaps the running KKS promo")
        self.assertTrue(any(s["moment"] == "Promo 12.12" and "KKS" in s["reason"] for s in p["skipped"]))
        first = camps[0]
        self.assertEqual(first["objective"], "reactivation")                         # region trend is down
        self.assertIn("Milky Apple", [s["product"] for s in first["skus"]])
        ram = next(c for c in camps if c["momentKind"] == "ramadan")
        self.assertTrue(ram["estimate"])
        self.assertTrue(any("tanpa data kompetitor" in n for n in p["notes"]))      # Hermes off
        self.assertTrue(any(e["type"] == "plan.updated" for e in self.events))
        self.assertTrue(any(e["type"] == "log" and "Rencana Program Sumbar" in e["text"] for e in self.events))

    def test_replan_supersedes_and_stale(self):
        self.ready_sumbar()

        async def go():
            await self.rd.refresh("t")
            await self.rs.wait_idle()
            first = self.rs.plans()[0]["id"]
            self.assertTrue(self.rs.start("Sumbar"))
            self.assertFalse(self.rs.start("Sumbar"))          # already running
            await self.rs.wait_idle()
            return first
        first = asyncio.run(go())
        plans = self.rs.plans()
        self.assertEqual(len(plans), 1)
        self.assertNotEqual(plans[0]["id"], first)
        self.assertEqual([h["status"] for h in self.rs.history("Sumbar")], ["active", "superseded"])
        # newer sales arrive -> plan marked stale until the Bos re-plans
        out = io.StringIO()
        out.write(SALES_HDR)
        out.write(f"1\t{OUTLETS[0]}\tKOTA PADANG\t46327\tPoint Of Sales\tRani 1 TA\tAYAM\t5\t70000\t0\t0\t70000\n")
        self.ingest("S2", "nov.tsv", out.getvalue().encode())
        self.rd.evaluate()
        self.assertTrue(self.rs.plans()[0]["stale"])

    def test_scout_uses_archive_cache(self):
        self.ready_sumbar()
        self.rd.evaluate()
        self.rs._remember("Sumbar", "Rani 1 TA", [{"competitor": "Ayam Kompetitor", "item": "Paha Bawah", "price": 15000,
                                                   "promo": "Diskon 20%", "url": "https://contoh.id/x", "date": "2026-10-20"}])
        a = self.rs.analyze("Sumbar")
        sc = asyncio.run(self.rs.scout("Sumbar", a))
        rani = next(x for x in sc["products"] if x["product"] == "Rani 1 TA")
        self.assertTrue(rani["cached"])
        self.assertEqual(rani["findings"][0]["competitor"], "Ayam Kompetitor")
        self.assertEqual(rani["why"], "top seller")
        self.assertLessEqual(len(sc["products"]), 7)


class HppNeedsTest(ResearchBase):
    """Sold menu items without HPP under the same name become a downloadable list; the filled list comes back."""

    def test_needs_list_and_round_trip(self):
        self.ingest("W", "promo.xlsx", workbook())
        self.ingest("S", "q3.tsv", rich_sales(40))
        st = self.rd.evaluate()
        sumbar = next(r for r in st["regions"] if r["region"] == "Sumbar")
        self.assertEqual((sumbar["menuSold"], sumbar["menuMissingHpp"]), (4, 4))     # Saus Extra = add-on, not listed
        hpp = next(c for c in sumbar["checks"] if c["key"] == "hpp_menu")
        self.assertFalse(hpp["ok"] or hpp["blocking"])
        req = next(x for x in st["requests"] if x["id"] == "Sumbar:hpp")
        self.assertIn("4 dari 4 menu", req["text"])
        items = self.rd.hpp_needs("Sumbar", {"Sumbar": {"Milky Apple"}})
        self.assertEqual(items[0]["product"], "Milky Apple")                       # in the plan first
        self.assertTrue(items[0]["inPlan"])
        self.assertEqual([i["product"] for i in items[1:]], ["Rani 1 TA", "Combo 1", "Teh Tarik Baru"])

        filled = ("Wilayah;Produk;Kategori;Porsi;Omset;Di Rencana Program;Kandidat Nama di COGS;HPP;Harga Resto Inc PB1\n"
                  "Sumbar;Rani 1 TA;AYAM;1;1;;;9007;14000\n"
                  "Sumbar;Combo 1;COMBO;1;1;;;11000;19000\n"
                  "Sumbar;Milky Apple;MINUMAN;1;1;ya;;;\n")
        self.ingest("H", "hpp.csv", filled.encode())
        src = self.store.get_source("H")
        self.assertEqual(src["classification"][0]["type"], "hpp_list")
        self.assertTrue(any("1 baris" in w and "kosong" in w for w in src["warnings"]))
        st = self.rd.evaluate()
        sumbar = next(r for r in st["regions"] if r["region"] == "Sumbar")
        self.assertEqual(sumbar["menuMissingHpp"], 2)
        self.assertTrue(next(c for c in sumbar["checks"] if c["key"] == "prices")["ok"])
        rows = self.store._conn.execute("SELECT price_ex, margin_rp FROM price_region WHERE product='Rani 1 TA' "
                                           "AND region='Sumbar'").fetchall()
        self.assertEqual(rows, [(12727.27, 3720.27)])

    def test_candidate_is_only_a_suggestion(self):
        self.ingest("W", "promo.xlsx", workbook())
        with self.store._lock, self.store._conn:
            self.store._conn.execute("INSERT INTO price_region(product, region, hpp, price_inc, source_id) "
                                     "VALUES('Rani 1 TA', 'Sumbar', 9007, 14000, 'X')")
        out = io.StringIO()
        out.write(SALES_HDR)
        out.write(f"1\t{OUTLETS[0]}\tKOTA PADANG\t46300\tPoint Of Sales\tRani 1 Hot TA (Lv3)\tAYAM\t5\t70000\t0\t0\t70000\n")
        self.ingest("S", "x.tsv", out.getvalue().encode())
        self.rd.evaluate()
        it = self.rd.hpp_needs("Sumbar")
        self.assertEqual([(i["product"], i["candidate"]) for i in it], [("Rani 1 Hot TA (Lv3)", "Rani 1 TA")])


class ResearchApiTest(unittest.TestCase):
    def test_endpoints(self):
        with tempfile.TemporaryDirectory() as tmp:
            s = Settings(hermes_enabled=False, db_path=Path(tmp) / "t.db", stage_delay=0, scheduler_enabled=False)
            with TestClient(create_app(s)) as client:
                self.assertEqual(client.get("/bridge/snapshot").json()["research"], {"plans": [], "running": []})
                self.assertEqual(client.get("/bridge/plans/PLN-X").status_code, 404)
                r = client.post("/bridge/research/run", json={"region": "Sumbar"})
                self.assertEqual(r.status_code, 409)
                self.assertIn("tidak dikenal", r.json()["detail"])
                self.assertEqual(client.get("/bridge/plans").json(), {"plans": [], "running": []})
                self.assertEqual(client.get("/bridge/needs/hpp").json(), {"count": 0, "items": []})
                csv = client.get("/bridge/needs/hpp.csv?region=Sumbar")
                self.assertEqual(csv.status_code, 200)
                self.assertIn("kebutuhan-hpp-sumbar.csv", csv.headers["content-disposition"])
                self.assertTrue(csv.text.lstrip("﻿").startswith("Wilayah;Produk;"))


if __name__ == "__main__":
    unittest.main()
