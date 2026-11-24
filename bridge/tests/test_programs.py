"""M7c: every active problem gets 1–3 program alternatives with goal, actions, cost, projection and feasibility;
numbers say where they come from; the Bos picks one."""
from __future__ import annotations

import asyncio
import tempfile
import unittest
from datetime import date
from pathlib import Path

from fastapi.testclient import TestClient

from bridge.analyst import Analyst
from bridge.app import create_app
from bridge.config import Settings
from bridge.programs import Programs
from bridge.tests.test_analyst import A, B, sales_35d
from bridge.tests.test_ops import csv
from bridge.tests.test_research import ResearchBase
from bridge.tests.test_shelves import workbook


class ProgramsTest(ResearchBase):
    def setUp(self):
        super().setUp()
        self.an = Analyst(self.store, self._emit, self.rd)
        self.an.today = lambda: date(2026, 11, 1)
        self.pg = Programs(self.store, self._emit, self.rd)
        self.pg.today = lambda: date(2026, 11, 1)
        self.an.programs = self.pg

    async def _emit(self, ev):
        self.events.append(ev)

    def seed(self, pnl: bool = False, stock: bool = False):
        self.ingest("W", "promo.xlsx", workbook())
        self.ingest("S", "okt.tsv", sales_35d())
        if pnl:
            self.ingest("P", "pnl.csv", csv(["Outlet;Bulan;Omset;COGS;Gaji;Sewa;Total Expense;Net Profit",
                                             f"{B};2026-10;20000000;9000000;9000000;4000000;13000000;-2000000"]))
        if stock:
            self.ingest("K", "stok.csv", csv(["Lokasi;Jenis Lokasi;Item;Qty;Nilai;Tanggal;Kedaluwarsa",
                                              f"{A};resto;Saus;10;150000;2026-10-31;2026-11-02",
                                              f"{A};resto;Saus;10;150000;2026-10-01;"]))
        self.rd.evaluate()
        asyncio.run(self.an.run("t"))

    def by_problem(self):
        out: dict[str, list] = {}
        for p in self.pg.list_programs():
            out.setdefault(p["problemId"], []).append(p)
        return out

    def test_alternatives_for_outlet_drop(self):
        self.seed()
        progs = self.by_problem()[f"omset_turun:outlet:{A}"]
        kinds = [p["kind"] for p in progs]
        self.assertLessEqual(len(progs), 3)
        self.assertEqual([p["rank"] for p in progs], list(range(1, len(progs) + 1)))
        self.assertTrue({"kampanye_lokal", "event_lokal", "promo_jam_sepi", "aktivasi_online"} & set(kinds))
        nets = [p["projection"]["net"] for p in progs if p["feasible"]]
        self.assertEqual(nets, sorted(nets, reverse=True))                  # best first
        p = progs[0]
        self.assertIn("kembali ke Rp555.429/hari", p["goal"]["text"])
        self.assertEqual(p["start"], "2026-11-04")                         # lead time 3 days
        self.assertTrue(p["actions"])
        poster = next((c for pr in progs for c in pr["cost"]["items"] if c["item"].startswith("Poster")), None)
        self.assertIsNotNone(poster)
        self.assertEqual(poster["unitPrice"], 25000)                        # from the company's budget sheet
        self.assertIn("arsip: Budget Sumbar baris", poster["source"])
        self.assertEqual(sum(c["total"] for c in p["cost"]["items"]), p["cost"]["total"])
        pr = p["projection"]
        self.assertEqual(pr["benefit"], pr["extraGrossProfit"] + pr["saving"])
        self.assertEqual(pr["net"], pr["benefit"] - p["cost"]["total"])
        self.assertTrue(all(a["source"] for a in p["assumptions"]))
        self.assertTrue(any(e["type"] == "programs.updated" for e in self.events))

    def test_promo_uses_archive_saving_and_params(self):
        self.seed()
        promo = next(p for p in self.pg.list_programs() if p["kind"] == "promo_paket" and p["problemId"] == "omset_turun:wilayah:SUMBAR")
        disc = next(a for a in promo["assumptions"] if a["text"].startswith("Potongan"))
        self.assertIn("arsip: median hemat pelanggan 2 paket", disc["source"])
        base = promo["projection"]["baselineDaily"]
        self.assertEqual(promo["projection"]["extraOmset"], round(base * 0.08 * 14))
        self.pg.set_params({"promoUpliftPct": 16})
        asyncio.run(self.an.run("params"))
        promo2 = next(p for p in self.pg.list_programs() if p["id"] == promo["id"])
        self.assertEqual(promo2["projection"]["extraOmset"], round(base * 0.16 * 14))
        self.assertIn("diubah Bos", next(a for a in promo2["assumptions"] if "Kenaikan omset" in a["text"])["source"])
        with self.assertRaises(ValueError):
            self.pg.set_params({"promoUpliftPct": -1})

    def test_resto_sakit_and_stock_programs(self):
        self.seed(pnl=True, stock=True)
        bp = self.by_problem()
        sick = {p["kind"] for p in bp[f"resto_sakit:outlet:{B}"]}
        self.assertIn("efisiensi_operasional", sick)                       # expense side
        eff = next(p for p in bp[f"resto_sakit:outlet:{B}"] if p["kind"] == "efisiensi_operasional")
        self.assertEqual(eff["projection"]["saving"], round(13000000 / (31 / 30) * 0.05))   # per 30 days
        gm = next(a for a in bp[f"resto_sakit:outlet:{B}"][0]["assumptions"] if a["text"].startswith("Margin kotor"))
        self.assertEqual((gm["text"], gm["source"]), ("Margin kotor 55%", "arsip: PnL outlet (1 − COGS/omset)"))
        stock = {p["kind"] for p in bp[f"stok_menumpuk:lokasi:{A}"]}
        self.assertEqual(stock, {"penghabis_stok", "transfer_stok"})

    def test_bos_choice_and_lifecycle(self):
        self.seed()
        key = f"omset_turun:outlet:{B}"
        progs = self.by_problem()[key]
        chosen = progs[-1]

        async def go():
            await self.pg.decide(chosen["id"], "choose", "coba yang ini")
            with self.assertRaises(ValueError):
                await self.pg.decide(chosen["id"], "reject")
            with self.assertRaises(KeyError):
                await self.pg.decide("PRG-NOPE", "choose")
        asyncio.run(go())
        st = {p["id"]: p["status"] for p in self.by_problem()[key]}
        self.assertEqual(st[chosen["id"]], "dipilih")
        self.assertEqual(sorted(v for k, v in st.items() if k != chosen["id"]), ["tidak dipilih"] * (len(progs) - 1))
        asyncio.run(self.an.run("again"))                                  # decided problems are not regenerated
        self.assertEqual({p["id"]: p["status"] for p in self.by_problem()[key]}, st)
        # problem A disappears -> its suggestions expire
        self.an.set_rules({"outletDropPct": 60})
        asyncio.run(self.an.run("x"))
        self.assertNotIn(f"omset_turun:outlet:{A}", self.by_problem())
        old = [p for p in self.pg.list_programs(include_old=True) if p["problemId"] == f"omset_turun:outlet:{A}"]
        self.assertTrue(old and all(p["status"] == "kedaluwarsa" for p in old))


class ProgramsApiTest(unittest.TestCase):
    def test_endpoints(self):
        with tempfile.TemporaryDirectory() as tmp:
            s = Settings(hermes_enabled=False, db_path=Path(tmp) / "t.db", stage_delay=0, scheduler_enabled=False)
            with TestClient(create_app(s)) as client:
                self.assertIn("programs", client.get("/bridge/snapshot").json()["programs"])
                r = client.put("/bridge/programs/params", json={"params": {"promoUpliftPct": 10}}).json()
                self.assertEqual(r["params"]["promoUpliftPct"], 10)
                self.assertEqual(client.put("/bridge/programs/params", json={"params": {"promoUpliftPct": -5}}).status_code, 422)
                self.assertEqual(client.post("/bridge/programs/PRG-X/decision", json={"decision": "choose"}).status_code, 404)
                self.assertEqual(client.post("/bridge/programs/PRG-X/decision", json={"decision": "maybe"}).status_code, 422)


if __name__ == "__main__":
    unittest.main()
