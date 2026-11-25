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

    def test_resto_sakit_company_zones(self):
        """Template PnL (Rupiah): zones from omset/day and the % of omset, company weights 40/30/15/15."""
        self.ingest("W", "promo.xlsx", workbook())
        self.ingest("P", "pnl.csv", csv([
            "Outlet;Bulan;Omset;COGS;Gaji;Sewa;Utilitas;Total Expense;Net Profit",
            # A, Sep: 9,5 jt/hari, COGS 67%, biaya 14%, profit 19% -> all White = 100% SEHAT
            f"{A};2026-09;285000000;190950000;20000000;10000000;9900000;39900000;54150000",
            # A, Okt: 6 jt/hari (Green), COGS 71,5% (Orange), biaya 21% (Yellow), profit 7,5% (Yellow)
            #   -> (40×4 + 30×2 + 15×3 + 15×3) / 5 = 62% KURANG SEHAT
            f"{A};2026-10;186000000;132990000;20000000;10000000;9060000;39060000;13950000",
            # B, Okt: 1,5 jt/hari, COGS 75%, biaya 30%, rugi -> 20% TIDAK SEHAT
            f"{B};2026-10;46500000;34875000;9000000;4000000;937500;13950000;-2325000"]))
        self.assertEqual(self.store.get_source("P")["classification"][0]["type"], "pnl")
        p = self.probs()
        a = p[f"resto_sakit:outlet:{A}"]
        e = a["evidence"]
        self.assertEqual((e["score"], e["status"], a["severity"]), (62.0, "KURANG SEHAT", "sedang"))
        self.assertEqual([s["zone"] for s in e["sides"]], ["Green", "Orange", "Yellow", "Yellow"])
        self.assertEqual(a["diagnosis"]["sides"], ["cogs", "expense", "net"])
        self.assertEqual(a["region"], "Sumbar")
        self.assertEqual([(t["period"], t["score"]) for t in e["trend"]], [("2026-09", 100.0), ("2026-10", 62.0)])
        b = p[f"resto_sakit:outlet:{B}"]
        self.assertEqual((b["evidence"]["score"], b["severity"]), (20.0, "tinggi"))
        self.assertTrue(any("efisiensi" in x for x in b["diagnosis"]["programDirection"]))
        self.assertGreater(b["impact"], 0)                                    # loss per day
        h = self.an.state()["health"]
        self.assertEqual((h["total"], h["sehat"], h["kurang"], h["tidak"]), (2, 0, 1, 1))
        # the Bos loosens COGS (Orange starts at 72%) and lowers SEHAT to 60% -> A becomes healthy
        st = self.an.set_sick_standard({"sides": {"cogs": {"bounds": [74, 72, 71, 69]}}, "sehatPct": 60})
        self.assertEqual(st["sides"]["cogs"]["bounds"], [74, 72, 71, 69])
        p = self.probs()
        self.assertNotIn(f"resto_sakit:outlet:{A}", p)
        self.assertIn("standar diubah Bos", p[f"resto_sakit:outlet:{B}"]["summary"])
        with self.assertRaises(ValueError):
            self.an.set_sick_standard({"sides": {"omset": {"weight": 50}}})   # weights must add up to 100
        with self.assertRaises(ValueError):
            self.an.set_sick_standard({"sides": {"cogs": {"bounds": [60, 70, 71, 72]}}})
        self.an.set_sick_standard({"reset": True})
        self.assertFalse(self.an.state()["sickStandardChanged"])

    def test_company_rekap_simulasi_sheet(self):
        """DATA RESTO of 'REKAP SIMULASI ALL RESTO' (export): header under a group-header row, repeated column names,
        percentages as text; SPV/ACM go to the org master; the short resto name maps to the sales outlet's region."""
        self.ingest("W", "promo.xlsx", workbook())
        short = A.split(" - ", 1)[-1]
        rows = [
            ";;;;;;;;;;;;;;;;;;;INPUT OMSET (RESTO)!A6:C36;INPUT OMSET (RESTO)!C6:C36",
            ";;;;TANGGAL UPDATE;;;;SIMULASI CAPAIAN;;;;;STATUS",
            "LINK FILE;NAMA RESTO;SPV;ACM;OMSET;SO;DATA ORDER;PERIODE;OMSET;COGS;EXPEND;% PROFIT;NOMINAL PROFIT;OMSET;COGS;"
            "EXPEND;PROFIT;CAPAIAN POIN;STATUS RESTO;JUMLAH HARI;OMSET;COGS BOM",
            f"X_PNL;{short};SPV SATU;ACM SATU;24-Nov-2026;24-Nov-2026;24-Nov-2026;24-Nov-2026;2.150.000;71,20%;30,00%;-3,50%;"
            "-1.806.000;Orange Zone;Orange Zone;Red Zone;Red Zone;34,00%;TIDAK SEHAT;24;51.600.000;70,10%",
            f"Y_PNL;LAIN SEKALI;SPV DUA;ACM SATU;24-Nov-2026;24-Nov-2026;24-Nov-2026;24-Nov-2026;7.700.000;70,30%;16,40%;"
            "12,10%;18.700.000;Green Zone;Yellow Zone;Green Zone;White Zone;77,00%;SEHAT;24;184.800.000;69,00%",
            # the sheet's own zone disagrees with its numbers (biaya 14,2% marked Red) -> computed from the numbers
            "Z_PNL;CONTOH Z;SPV DUA;ACM DUA;24-Nov-2026;24-Nov-2026;24-Nov-2026;24-Nov-2026;7.400.000;72,40%;14,20%;"
            "12,80%;18.900.000;Green Zone;Orange Zone;Red Zone;White Zone;62,00%;KURANG SEHAT;24;177.600.000;70,00%"]
        self.ingest("R", "2026.11 REKAP SIMULASI ALL RESTO - DATA RESTO.csv", csv(rows))
        cls = self.store.get_source("R")["classification"][0]
        self.assertEqual((cls["type"], cls["shelves"]), ("pnl", {"pnl_outlet": 3, "outlet_org": 3}))
        with self.store._lock:
            r = self.store._conn.execute("SELECT outlet, period, period_start, period_end, omset, omset_day, cogs_pct, "
                                         "expense_pct, net_pct, net_profit, acm, brand, days FROM pnl_outlet "
                                         "WHERE outlet=?", (short,)).fetchone()
            org = self.store._conn.execute("SELECT spv, acm FROM outlet_org WHERE name=?", (short,)).fetchone()
        self.assertEqual(r, (short, "2026-11", "2026-11-01", "2026-11-24", 51600000.0, 2150000.0, 71.2, 30.0, -3.5,
                             -1806000.0, "ACM SATU", "D'Besto", 24))
        self.assertEqual(org, ("SPV SATU", "ACM SATU"))
        self.an.today = lambda: date(2026, 11, 25)
        p = self.probs()
        a = p[f"resto_sakit:outlet:{short}"]
        self.assertEqual((a["evidence"]["score"], a["evidence"]["status"], a["evidence"]["acm"]), (34.0, "TIDAK SEHAT", "ACM SATU"))
        self.assertEqual([s["zone"] for s in a["evidence"]["sides"]], ["Orange", "Orange", "Red", "Red"])
        self.assertEqual(a["region"], "Sumbar")                               # short name matched to the sales outlet
        self.assertNotIn("resto_sakit:outlet:LAIN SEKALI", p)                 # 77% SEHAT
        c = p["resto_sakit:outlet:CONTOH Z"]
        self.assertEqual(c["evidence"]["score"], 74.0)                        # biaya White -> 74%, still KURANG SEHAT
        h = self.an.state()["health"]
        self.assertEqual([(x["acm"], x["total"]) for x in h["byAcm"]], [("ACM SATU", 2), ("ACM DUA", 1)])
        self.assertEqual(h["mismatch"], [])                                   # status same, only the score differs
        rows_ = self.an.state()["healthRows"]
        self.assertEqual(rows_[0]["outlet"], short)                           # worst first

    def test_area_cover_sheet(self):
        self.ingest("C", "area.csv", csv(["RESTO;SPV;ACM;;NAAM RESTO;SPV", "RESTO SATU;SPV A;ACM X", "RESTO DUA;SPV A;ACM X"]))
        cls = self.store.get_source("C")["classification"][0]
        self.assertEqual((cls["type"], cls["shelves"]), ("area_cover", {"outlet_org": 2}))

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
        self.assertEqual(n["sick_standard"]["status"], "ada")                # company standard is built in
        self.assertIn("standar perusahaan", n["sick_standard"]["detail"])
        self.assertEqual(n["area_cover"]["status"], "belum")
        self.an.set_sick_standard({"sehatPct": 80})
        self.assertIn("diubah Bos", {i["key"]: i for i in data_needs(self.store, self.rd)["items"]}["sick_standard"]["detail"])


class OpsApiTest(unittest.TestCase):
    def test_endpoints(self):
        with tempfile.TemporaryDirectory() as tmp:
            s = Settings(hermes_enabled=False, db_path=Path(tmp) / "t.db", stage_delay=0, scheduler_enabled=False)
            with TestClient(create_app(s)) as client:
                t = client.get("/bridge/templates/pnl.csv")
                self.assertEqual(t.status_code, 200)
                self.assertTrue(t.text.lstrip("﻿").startswith("Outlet;Bulan;Tanggal Mulai"))
                self.assertEqual(client.get("/bridge/templates/nope.csv").status_code, 404)
                r = client.put("/bridge/standards/sick", json={"standard": {"sides": {"omset": {"weight": 35},
                                                                                       "cogs": {"weight": 35}}}}).json()
                self.assertEqual((r["sickStandard"]["sides"]["cogs"]["weight"], r["sickStandardChanged"]), (35, True))
                self.assertEqual(client.put("/bridge/standards/sick", json={"standard": {"sides": {"cogs": {"weight": 90}}}}).status_code, 422)
                r = client.put("/bridge/standards/sick", json={"standard": {"reset": True}}).json()
                self.assertEqual((r["sickStandard"]["sides"]["omset"]["weight"], r["sickStandardChanged"]), (40, False))


if __name__ == "__main__":
    unittest.main()
