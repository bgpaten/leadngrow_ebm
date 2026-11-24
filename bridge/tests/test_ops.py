"""M7b: PnL simulasi / target bulanan / stok -> shelves (file + API records) and the detectors resto sakit,
proyeksi target akhir bulan, stok menumpuk."""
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
from bridge.needs import data_needs
from bridge.opsdata import classify_cols, parse, to_month
from bridge.tests.test_research import OUTLETS, ResearchBase
from bridge.tests.test_shelves import SALES_HDR, workbook

A, B = OUTLETS


def csv(lines: list[str]) -> bytes:
    return ("\n".join(lines) + "\n").encode()


def steady_sales(first: int, last: int, per_day: int = 500000) -> bytes:
    out = io.StringIO()
    out.write(SALES_HDR)
    for d in range(first, last + 1):
        for o in (A, B):
            out.write(f"1\t{o}\tKOTA PADANG\t{46327 + d}\tPoint Of Sales\tRani 1 TA\tAYAM\t1\t{per_day}\t0\t0\t{per_day}\n")
    return out.getvalue().encode()


class OpsDataTest(unittest.TestCase):
    def test_month_and_classify(self):
        self.assertEqual([to_month(x) for x in ("2026-11", "2026-11-01", "Nov 2026", "November 2026", "11/2026", 46327)],
                         ["2026-11"] * 6)
        self.assertEqual(classify_cols(["Outlet", "Bulan", "Omset", "COGS", "Gaji", "Net Profit"]), "pnl")
        self.assertEqual(classify_cols(["Outlet", "Bulan", "Target Omset"]), "target")
        self.assertEqual(classify_cols(["Lokasi", "Item", "Qty", "Tanggal"]), "stock_snapshot")
        self.assertEqual(classify_cols(["Lokasi", "Item", "Jenis Mutasi", "Qty", "Tanggal"]), "stock_move")
        self.assertIsNone(classify_cols(["ID", "Outlet", "Area", "TanggalOperasional", "Produk", "Qty", "Sales", "COGS",
                                         "GrossProfit", "Discount", "Subtotal"]))     # WIT sales stays "sales"

    def test_pnl_with_company_expense_lines(self):
        rows = [{"Outlet": "X", "Bulan": "Okt 2026", "Omset": "20000000", "COGS": 8000000, "Gaji": 9000000, "Listrik": 2000000,
                 "Sewa": 3000000}]
        table, out, w = parse("pnl", rows, list(rows[0]), "S", "PnL")
        self.assertEqual(table, "pnl_outlet")
        o = out[0]
        self.assertEqual((o[1], o[2], o[3]), ("2026-10", "2026-10-01", "2026-10-31"))
        self.assertEqual((o[6], o[7]), (14000000, -2000000))                 # expense summed, net computed
        self.assertIn('"Listrik": 2000000', o[8])


class OpsDetectTest(ResearchBase):
    def setUp(self):
        super().setUp()
        self.an = Analyst(self.store, self._emit, self.rd)
        self.an.today = lambda: date(2026, 10, 20)

    async def _emit(self, ev):
        self.events.append(ev)

    def probs(self):
        asyncio.run(self.an.run("t"))
        return {p["id"]: p for p in self.an.problems() if p["status"] == "aktif"}

    def test_resto_sakit_four_sides(self):
        self.ingest("W", "promo.xlsx", workbook())
        self.ingest("P", "pnl.csv", csv([
            "Outlet;Bulan;Omset;COGS;Gaji;Sewa;Utilitas;Total Expense;Net Profit",
            f"{A};2026-09;30000000;12000000;6000000;3000000;1000000;10000000;8000000",
            f"{A};2026-10;30000000;13500000;6000000;3000000;1000000;10000000;6500000",
            f"{B};2026-10;20000000;8000000;9000000;4000000;1000000;14000000;-2000000"]))
        self.assertEqual(self.store.get_source("P")["classification"][0]["type"], "pnl")
        p = self.probs()
        a = p[f"resto_sakit:outlet:{A}"]
        self.assertEqual(a["severity"], "rendah")                              # only COGS 45% > 40%
        self.assertEqual(a["diagnosis"]["sides"], ["cogs"])
        self.assertEqual(a["region"], "Sumbar")
        self.assertIn("standar sementara", a["summary"])
        self.assertEqual([t["period"] for t in a["evidence"]["trend"]], ["2026-09", "2026-10"])
        b = p[f"resto_sakit:outlet:{B}"]
        self.assertEqual(b["severity"], "tinggi")                             # net loss
        self.assertEqual(set(b["diagnosis"]["sides"]), {"expense", "net"})
        self.assertTrue(any("efisiensi" in x for x in b["diagnosis"]["programDirection"]))
        # the Bos sets the company standard: COGS up to 50% is fine -> A recovers
        self.an.set_sick_standard({"maxCogsPct": 50})
        p = self.probs()
        self.assertNotIn(f"resto_sakit:outlet:{A}", p)
        self.assertNotIn("standar sementara", p[f"resto_sakit:outlet:{B}"]["summary"])

    def test_target_projection(self):
        self.ingest("W", "promo.xlsx", workbook())
        self.ingest("S", "sales.tsv", steady_sales(-50, -12))                # 12 Sep – 20 Okt, Rp500.000/hari/outlet
        self.ingest("T", "target.csv", csv(["Outlet;Wilayah;Bulan;Target Omset", f"{A};;2026-10;20000000",
                                            f"{B};;2026-10;15000000", ";Sumbar;2026-10;40000000"]))
        self.rd.evaluate()
        p = self.probs()
        a = p[f"target_bulanan:outlet:{A}:2026-10"]
        e = a["evidence"]
        self.assertEqual((e["mtd"], e["daysDone"], e["daysLeft"]), (10000000, 20, 11))
        self.assertEqual(e["projection"], 15500000)                           # 10 jt + 11 × 500 rb
        self.assertEqual(e["reachPct"], 77.5)
        self.assertEqual(a["severity"], "tinggi")
        self.assertEqual(e["neededDaily"], 909091)
        self.assertNotIn(f"target_bulanan:outlet:{B}:2026-10", p)            # 15,5 jt ≥ 15 jt
        self.assertIn("target_bulanan:wilayah:SUMBAR:2026-10", p)

    def test_stock_piling_up(self):
        loc = A
        self.ingest("K", "stok.csv", csv([
            "Lokasi;Jenis Lokasi;Item;Qty;Satuan;Nilai;Tanggal;Kedaluwarsa",
            f"{loc};resto;Ayam;100;kg;3500000;2026-10-31;",
            f"{loc};resto;Saus;10;btl;150000;2026-10-31;2026-11-03",
            f"{loc};resto;Minyak;20;l;400000;2026-10-31;",
            "GUDANG PADANG;gudang;Tepung;600;kg;6000000;2026-10-17;",
            "GUDANG PADANG;gudang;Tepung;500;kg;5000000;2026-10-31;"]))
        moves = ["Lokasi;Item;Jenis Mutasi;Qty;Tanggal"]
        for d in range(4, 32):
            moves += [f"{loc};Ayam;pakai;2;2026-10-{d:02d}", f"{loc};Saus;pakai;1;2026-10-{d:02d}",
                      f"{loc};Minyak;pakai;5;2026-10-{d:02d}"]
        self.ingest("M", "mutasi.csv", csv(moves))
        p = self.probs()
        r = p[f"stok_menumpuk:lokasi:{loc}"]
        self.assertEqual(r["severity"], "tinggi")                             # Saus expires before it is used up
        self.assertEqual([x["item"] for x in r["evidence"]["expiring"]], ["Saus"])
        self.assertEqual([(x["item"], x["daysOfSupply"]) for x in r["evidence"]["items"]], [("Ayam", 50.0)])
        g = p["stok_menumpuk:lokasi:GUDANG PADANG"]
        self.assertEqual(g["evidence"]["locationType"], "gudang")
        self.assertEqual(g["evidence"]["items"][0]["basis"], "selisih stok")
        self.assertEqual(g["evidence"]["items"][0]["daysOfSupply"], 70.0)    # 500 kg ÷ (100 kg / 14 hari)

    def test_api_records_go_to_shelves_and_needs(self):
        self.ingest("W", "promo.xlsx", workbook())
        filed = self.bd.shelver.shelve_records("API1", "PnL API", [
            {"outlet": A, "period": "2026-10", "revenue": 30000000, "cogs": 9000000, "opex": 10000000, "net profit": 11000000}])
        self.assertEqual((filed["type"], filed["shelves"]), ("pnl", {"pnl_outlet": 1}))
        self.assertIsNone(self.bd.shelver.shelve_records("API2", "x", [{"SKU": "A", "Inventory": 3}]))
        n = {i["key"]: i for i in data_needs(self.store, self.rd)["items"]}
        self.assertEqual((n["pnl"]["status"], n["pnl"]["detail"]), ("ada", "1 baris PnL"))
        self.assertEqual(n["target"]["template"], "/bridge/templates/target.csv")
        self.assertIn("Template: Outlet, Wilayah, Bulan, Target Omset", n["target"]["how"])
        self.assertEqual(n["sick_standard"]["status"], "belum")
        self.an.set_sick_standard({"maxCogsPct": 38})
        self.assertEqual({i["key"]: i for i in data_needs(self.store, self.rd)["items"]}["sick_standard"]["status"], "ada")


class OpsApiTest(unittest.TestCase):
    def test_endpoints(self):
        with tempfile.TemporaryDirectory() as tmp:
            s = Settings(hermes_enabled=False, db_path=Path(tmp) / "t.db", stage_delay=0, scheduler_enabled=False)
            with TestClient(create_app(s)) as client:
                t = client.get("/bridge/templates/pnl.csv")
                self.assertEqual(t.status_code, 200)
                self.assertTrue(t.text.lstrip("﻿").startswith("Outlet;Bulan;Tanggal Mulai"))
                self.assertEqual(client.get("/bridge/templates/nope.csv").status_code, 404)
                r = client.put("/bridge/standards/sick", json={"standard": {"maxCogsPct": 38}}).json()
                self.assertEqual((r["sickStandard"]["maxCogsPct"], r["sickStandardOfficial"]), (38, True))
                self.assertEqual(client.put("/bridge/standards/sick", json={"standard": {"maxCogsPct": 5000}}).status_code, 422)


if __name__ == "__main__":
    unittest.main()
