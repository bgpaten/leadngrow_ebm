"""M7f: chosen programs are followed to their goal — berjalan → melenceng (update proposal to the Bos) → tercapai
(pattern used by later calculations) / tidak tercapai (new suggestions, old record kept)."""
from __future__ import annotations

import asyncio
import io
import tempfile
import unittest
from datetime import date
from pathlib import Path

from fastapi.testclient import TestClient

from bridge.analyst import Analyst
from bridge.app import create_app
from bridge.config import Settings
from bridge.programs import Programs
from bridge.tests.test_analyst import A, B, HDR, sales_35d
from bridge.tests.test_research import ResearchBase
from bridge.tests.test_shelves import workbook
from bridge.tracking import Tracker


def nov_sales(first: int, last: int, recovered: bool) -> bytes:
    """Outlet A from 1 Nov + first … + last: back to normal (Rp555.000/day) or still low (±Rp327.000/day)."""
    out = io.StringIO()
    out.write(HDR)
    for d in range(first, last + 1):
        for o in (A, B):
            low = (o == A and not recovered)
            rows = [("Point Of Sales", "Rani 1 TA", "AYAM", 14000, 14 if low else 20),
                    ("Point Of Sales", "Milky Apple", "MINUMAN", 8500, 2 if low else 10),
                    ("GO-FOOD", "Combo 1", "COMBO", 19000, 6 if low else 10)]
            k = 0
            for ch, p, cat, price, n in rows:
                for _ in range(n):
                    k += 1
                    ts = 46327 + d + (10 + k % 12) / 24 + k / 100000
                    out.write(f"86\t{o}\tKOTA PADANG\t{46327 + d}\t{ts}\tkasir{k % 3}\t{ch}\t{p}\t{cat}\t1\t{price}\t0\t0\t{price}\n")
    return out.getvalue().encode()


class TrackingTest(ResearchBase):
    def setUp(self):
        super().setUp()
        self.day = date(2026, 11, 1)
        today = lambda: self.day  # noqa: E731
        self.an = Analyst(self.store, self._emit, self.rd)
        self.pg = Programs(self.store, self._emit, self.rd)
        self.tr = Tracker(self.store, self._emit, self.pg, self.rd)
        self.an.today = self.pg.today = self.tr.today = today
        self.an.programs, self.pg.tracker = self.pg, self.tr
        self.ingest("W", "promo.xlsx", workbook())
        self.ingest("S", "okt.tsv", sales_35d())
        self.rd.evaluate()
        asyncio.run(self.an.run("awal"))
        self.key = f"omset_turun:outlet:{A}"

    async def _emit(self, ev):
        self.events.append(ev)

    def progs(self):
        return [p for p in self.pg.list_programs(include_old=True) if p["problemId"] == self.key]

    def choose(self, kind: str | None = None):
        cands = [p for p in self.progs() if p["status"] == "usulan"]
        pick = next((p for p in cands if p["kind"] == kind), cands[0]) if kind else cands[0]
        asyncio.run(self.pg.decide(pick["id"], "choose"))
        return pick

    def upload(self, sid: str, first: int, last: int, recovered: bool):
        self.ingest(sid, f"{sid}.tsv", nov_sales(first, last, recovered))
        self.rd.evaluate()
        asyncio.run(self.an.run(sid))

    def get(self, pid: str):
        return self.pg.get(pid)

    def test_reaches_goal_and_becomes_pattern(self):
        prog = self.choose("kampanye_lokal")
        self.assertEqual(prog["start"], "2026-11-04")
        asyncio.run(self.an.run("before start"))
        self.assertEqual(self.get(prog["id"])["status"], "dipilih")          # not started yet
        self.day = date(2026, 11, 20)
        end = int(self.get(prog["id"])["end"][-2:])
        self.upload("N1", 0, end, recovered=True)
        p = self.get(prog["id"])
        self.assertEqual(p["status"], "tercapai")
        self.assertGreaterEqual(p["tracking"]["progressPct"], 98)
        self.assertEqual(p["tracking"]["target"], 555429)
        pat = self.tr.patterns()[0]
        self.assertEqual((pat["programId"], pat["kind"]), (prog["id"], prog["kind"]))
        self.assertGreater(pat["upliftPct"], 50)                             # 327k -> 555k a day
        self.assertTrue(any(e["type"] == "log" and "TERCAPAI" in e["text"] for e in self.events))
        # the next calculation of the same kind uses the realised result instead of the assumption
        prob = {"id": "x:outlet:Y", "kind": "omset_turun", "scope": "outlet:Y", "region": "Sumbar", "title": "t",
                "evidence": {"avgDaily": 100000, "avgDailyBefore": 120000, "outlet": "Y"}, "diagnosis": {}}
        built = self.pg.build(prob, prog["kind"])
        a = next(x for x in built["assumptions"] if x["text"].startswith("Kenaikan"))
        self.assertEqual(a["source"], "pola: 1 program tercapai")

    def test_off_track_proposal_and_bos_accepts(self):
        prog = self.choose("kampanye_lokal")
        self.day = date(2026, 11, 9)
        self.upload("N1", 3, 8, recovered=False)                             # 4–9 Nov still low
        p = self.get(prog["id"])
        self.assertEqual(p["status"], "melenceng")
        self.assertLess(p["tracking"]["progressPct"], 50)
        prop = self.tr.proposals()[0]
        self.assertEqual((prop["programId"], prop["status"]), (prog["id"], "open"))
        self.assertNotIn("()", prop["text"])
        # the alternatives of this problem all lose money -> the proposal is to extend, not to add one of them
        self.assertTrue(all(x["projection"]["net"] <= 0 for x in self.progs() if x["status"] == "tidak dipilih"))
        self.assertEqual(prop["action"], "perpanjang")
        end_before = self.get(prog["id"])["end"]
        asyncio.run(self.tr.decide(prop["id"], True))
        p2 = self.get(prog["id"])
        self.assertGreater(p2["end"], end_before)
        self.assertIn("diperpanjang", p2["updates"][0]["text"])
        with self.assertRaises(ValueError):
            asyncio.run(self.tr.decide(prop["id"], False))
        self.assertEqual(len([x for x in self.tr.proposals() if x["programId"] == prog["id"]]), 1)   # no duplicates
        asyncio.run(self.an.run("again"))
        self.assertEqual(len([x for x in self.tr.proposals() if x["programId"] == prog["id"]]), 1)

    def test_failed_program_keeps_record_and_new_suggestions_come(self):
        prog = self.choose("kampanye_lokal")
        self.an.set_rules({"baseDays": 56})          # compare with the healthy weeks before the drop
        self.day = date(2026, 11, 25)
        end = int(self.get(prog["id"])["end"][-2:])
        self.upload("N1", 0, end, recovered=False)
        p = self.get(prog["id"])
        self.assertEqual(p["status"], "tidak tercapai")
        news = [x for x in self.progs() if x["status"] == "usulan"]
        self.assertTrue(news)                                                 # problem still active → new round
        self.assertTrue(all(x["id"] != prog["id"] for x in news))             # old record not overwritten
        self.assertEqual(self.get(prog["id"])["status"], "tidak tercapai")


class AlternativeProposalTest(TrackingTest):
    def test_profitable_alternative_is_proposed(self):
        prog = self.choose()
        for x in self.progs():                           # make a sibling clearly profitable
            if x["status"] == "tidak dipilih":
                x["projection"]["net"] = 500000
                self.tr._put(x)
                break
        self.day = date(2026, 11, 9)
        self.upload("N1", 3, 8, recovered=False)
        prop = self.tr.proposals()[0]
        self.assertEqual(prop["action"], "tambah_alternatif")
        asyncio.run(self.tr.decide(prop["id"], True))
        alt = self.get(prop["altId"])
        self.assertEqual((alt["status"], alt["start"]), ("dipilih", "2026-11-12"))


class TrackingApiTest(unittest.TestCase):
    def test_endpoint(self):
        with tempfile.TemporaryDirectory() as tmp:
            s = Settings(hermes_enabled=False, db_path=Path(tmp) / "t.db", stage_delay=0, scheduler_enabled=False)
            with TestClient(create_app(s)) as client:
                st = client.get("/bridge/snapshot").json()["programs"]
                self.assertEqual((st["proposals"], st["patterns"]), ([], []))
                self.assertEqual(client.post("/bridge/program-proposals/UPD-X/decision", json={"accept": True}).status_code, 404)


if __name__ == "__main__":
    unittest.main()
