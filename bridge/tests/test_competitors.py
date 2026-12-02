"""M7d: flexible competitor list per region, research on demand (≤ once a day), sourced findings mapped to D'Besto
products, competitor-threat problems, and context in program suggestions."""
from __future__ import annotations

import asyncio
import json
import tempfile
import unittest
from datetime import date
from pathlib import Path

from fastapi.testclient import TestClient

from bridge.analyst import Analyst
from bridge.app import create_app
from bridge.competitors import Competitors
from bridge.config import Settings
from bridge.hermes import Hermes
from bridge.programs import Programs
from bridge.tests.test_analyst import sales_35d
from bridge.tests.test_research import ResearchBase
from bridge.tests.test_shelves import workbook


class FakeHermes:
    enabled = True

    def __init__(self):
        self.prompts: list[str] = []

    async def run(self, prompt, instructions="", on_event=None, session_id=None, agent=None):
        self.prompts.append(prompt)
        return "```json\n" + json.dumps({
            "competitors": [{"name": "Ayam Lokal Padang", "local": True, "cities": ["Padang"]}, {"name": "KFC", "local": False}],
            "findings": [
                {"competitor": "KFC", "item": "Paket Kombo", "price": 25000, "promo": "Diskon 20% via GoFood", "kind": "promo",
                 "our_product": "rani 1 ta", "url": "https://contoh.id/kfc", "date": "2026-10-28"},
                {"competitor": "Ayam Lokal Padang", "item": "Ayam geprek", "price": 12000, "promo": None, "kind": "harga",
                 "our_product": "Produk Fiktif", "url": "https://contoh.id/lokal", "date": "2026-10-20"},
                {"competitor": "Sabana", "item": "Paket lama", "promo": "Promo lama", "url": "https://contoh.id/old", "date": "2026-07-01"},
                {"competitor": "D'Kriuk", "item": "Tanpa sumber", "promo": "x", "url": "", "date": "2026-10-30"},
            ]}) + "\n```"


class CompetitorsTest(ResearchBase):
    def setUp(self):
        super().setUp()
        self.hermes = FakeHermes()
        self.cp = Competitors(self.store, self.hermes, self._emit, self.rd)
        self.cp.today = lambda: date(2026, 11, 1)
        self.an = Analyst(self.store, self._emit, self.rd)
        self.an.today = lambda: date(2026, 11, 1)
        self.pg = Programs(self.store, self._emit, self.rd)
        self.pg.today = lambda: date(2026, 11, 1)
        self.an.programs, self.an.competitors, self.pg.competitors = self.pg, self.cp, self.cp

    async def _emit(self, ev):
        self.events.append(ev)

    def seed(self):
        self.ingest("W", "promo.xlsx", workbook())
        self.ingest("S", "okt.tsv", sales_35d())
        self.rd.evaluate()

    def test_list_is_flexible(self):
        self.assertEqual([c["name"] for c in self.cp.for_region("Sumbar")], ["Sabana", "D'Kriuk", "McDonald's", "KFC"])
        self.cp.edit("Sumbar", add=["Ayam Bang Jago"], remove=["McDonald's"])
        names = [c["name"] for c in self.cp.for_region("Sumbar")]
        self.assertIn("Ayam Bang Jago", names)
        self.assertNotIn("McDonald's", names)
        self.assertIn("McDonald's", [c["name"] for c in self.cp.for_region("Kalsel")])   # only hidden in Sumbar
        self.cp.edit("*", remove=["KFC"])
        self.assertNotIn("KFC", [c["name"] for c in self.cp.for_region("Kalsel")])

    def test_research_findings_and_daily_limit(self):
        self.seed()

        async def go():
            run = await self.cp.research("Sumbar", "uji")
            self.assertEqual((run["status"], run["found"], run["dropped"]), ("selesai", 2, 2))  # old + no source dropped
            self.assertEqual(run["newCompetitors"], ["Ayam Lokal Padang"])
            self.assertIn("Padang", run["cities"])
            self.assertFalse(self.cp.start("Sumbar", "lagi"))                  # < 24 h
            self.assertTrue(self.cp.start("Sumbar", "paksa", force=True))
            await self.cp.wait_idle()
        asyncio.run(go())
        p = self.hermes.prompts[0]
        self.assertIn("Rani 1 TA", p)                                           # our best sellers go into the prompt
        self.assertIn("Sabana", p)
        f = {x["competitor"]: x for x in self.cp.findings("Sumbar")}
        self.assertEqual(f["KFC"]["ourProduct"], "Rani 1 TA")                   # mapped to a product we really sell
        self.assertIsNone(f["Ayam Lokal Padang"]["ourProduct"])                 # invented product dropped
        self.assertIn("Ayam Lokal Padang", [c["name"] for c in self.cp.for_region("Sumbar")])
        src = next(c for c in self.cp.lists()["Sumbar"] if c["name"] == "Ayam Lokal Padang")["source"]
        self.assertEqual(src, "ditemukan Scout")

    def test_threat_problem_and_program_context(self):
        self.seed()
        asyncio.run(self.cp.research("Sumbar", "uji"))
        asyncio.run(self.an.run("t"))
        probs = {p["id"]: p for p in self.an.problems()}
        t = probs["ancaman_kompetitor:wilayah:SUMBAR"]
        self.assertEqual(t["severity"], "sedang")                               # hits one of our products
        self.assertIn("KFC", t["summary"])
        progs = [p for p in self.pg.list_programs() if p["problemId"] == t["id"]]
        self.assertTrue(progs)
        self.assertEqual(progs[0]["competitors"][0]["url"], "https://contoh.id/kfc")
        other = next(p for p in self.pg.list_programs() if p["problemId"] == "omset_turun:wilayah:SUMBAR")
        self.assertTrue(any("Bandingkan dengan kompetitor: KFC" in a for a in other["actions"]))

    def test_new_serious_problem_starts_research_once(self):
        self.seed()

        async def go():
            await self.an.run("t")
            await self.cp.wait_idle()
            n = len(self.hermes.prompts)
            await self.an.run("t2")                                             # no new problem, and < 24 h
            await self.cp.wait_idle()
            return n
        n = asyncio.run(go())
        self.assertEqual(n, 1)
        self.assertEqual(len(self.hermes.prompts), 1)
        self.assertEqual(self.cp.runs()["Sumbar"]["status"], "selesai")
        self.assertIn("masalah baru", self.cp.runs()["Sumbar"]["reason"])

    def test_without_hermes(self):
        cp = Competitors(self.store, Hermes("", "", enabled=False), self._emit, self.rd)
        run = asyncio.run(cp.research("Sumbar", "uji"))
        self.assertEqual(run["status"], "tidak tersedia")


class CompetitorsApiTest(unittest.TestCase):
    def test_endpoints(self):
        with tempfile.TemporaryDirectory() as tmp:
            s = Settings(hermes_enabled=False, db_path=Path(tmp) / "t.db", stage_delay=0, scheduler_enabled=False)
            with TestClient(create_app(s)) as client:
                st = client.get("/bridge/snapshot").json()["competitors"]
                self.assertEqual([c["name"] for c in st["lists"]["*"]], ["Sabana", "D'Kriuk", "McDonald's", "KFC"])
                r = client.put("/bridge/competitors", json={"region": "Sumbar", "add": ["Ayam X"]}).json()
                self.assertIn("Ayam X", [c["name"] for c in r["lists"]["Sumbar"]])
                self.assertEqual(client.post("/bridge/competitors/research", json={"region": "Sumbar"}).status_code, 202)
                self.assertEqual(client.post("/bridge/competitors/research", json={"region": "Sumbar"}).status_code, 409)


if __name__ == "__main__":
    unittest.main()
