"""Google Sheets as a read-only data source: rekap -> per-resto PnL simulation files -> shelves -> analyst.

No network: a fake reader serves synthetic sheets laid out like the company template (no company data here)."""
from __future__ import annotations

import asyncio
import base64
import json
import os
import tempfile
import time
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

from fastapi.testclient import TestClient

from bridge import gsresto
from bridge.analyst import Analyst
from bridge.app import create_app
from bridge.config import Settings
from bridge.gsheets import GoogleAuth, GoogleSync, file_id
from bridge.tests.test_research import OUTLETS, ResearchBase
from bridge.tests.test_shelves import workbook

A, B = OUTLETS                  # "PADANG - AIR DINGIN", "PADANG - AEK TAMPANG"
SERIAL = lambda d: (date(2026, 11, d) - date(1899, 12, 30)).days  # noqa: E731
REKAP = "1REKAPxxxxxxxxxxxxxxxxxxxxxxxx"
FILES = {"1FILEAxxxxxxxxxxxxxxxxxxxxxxxx": A, "1FILEBxxxxxxxxxxxxxxxxxxxxxxxx": B}


def rekap_rows(upd: int = 24) -> list[list]:
    """DATA RESTO as the Sheets API returns it unformatted: serial dates, percent cells as fractions."""
    hdr = ["LINK FILE", "NAMA RESTO", "SPV", "ACM", "OMSET", "SO", "DATA ORDER", "PERIODE", "OMSET", "COGS", "EXPEND",
           "% PROFIT", "NOMINAL PROFIT", "OMSET", "COGS", "EXPEND", "PROFIT", "CAPAIAN POIN", "STATUS RESTO",
           "JUMLAH HARI", "OMSET", "COGS BOM"]
    rows = [[""] * 19 + ["INPUT OMSET (RESTO)!A6:C36"], ["", "", "", "", "TANGGAL UPDATE", "", "", "", "SIMULASI CAPAIAN"], hdr]
    for name, short, od, c, e, p in ((A, "AIR DINGIN", 2150000, .712, .30, -.035), (B, "AEK TAMPANG", 7700000, .703, .164, .121)):
        rows.append([f"{short}_2026.11_PNL SIMULASI", short, "SPV X", "ACM X", SERIAL(upd), SERIAL(upd), SERIAL(upd - 1),
                     SERIAL(24), od, c, e, p, od * 24 * p, "Orange Zone", "Orange Zone", "Red Zone", "Red Zone", .34,
                     "TIDAK SEHAT", 24, od * 24, .70])
    return rows


def resto_file(loc: str, heavy: bool) -> dict[str, list[list]]:
    """One PNL SIMULASI file: A has 120 kg flour that it barely uses; B uses 10 kg a day and has 20 kg left."""
    flour_qty = 120000 if heavy else 20000
    flour_use = 1000 if heavy else 10000
    so = [["TANGGAL", "BAHAN BAKU", "SATUAN", "STOK FISIK", "", "INPUT STOK AWAL"]]
    bom = [["TANGGAL", "BAHAN BAKU", "JUMLAH", "SATUAN"]]
    for d in range(1, 16):
        so += [[f" {d}/11/2026", "TEPUNG 10 KG", "gr", flour_qty + (15 - d) * flour_use],
               [f" {d}/11/2026", "AYAM PEDAS", "pcs", 140]]
        bom += [[f"{d}-Nov-2026", "TEPUNG 10 KG", flour_use, "gr"], [f"{d}-Nov-2026", "AYAM PEDAS", 100, "pcs"]]
    order = [["Tanggal Kirim", "Kode", "Bahan Baku", "Satuan", "Qty Terima"],
             [SERIAL(2), "Selesai", "AYAM PEDAS", "pcs", 900], [SERIAL(4), "Selesai", "TEPUNG 10 KG", "gr", 10000]]
    stock = [["d'BestO - PT. EVALINDA BERKAH MANDIRI"] + [""] * 38 + ["Update SO"],
             ["DATA STOK DAN DATA ORDER BAHAN BAKU"] + [""] * 38 + [SERIAL(15), "", "COGS BOM :", "75,52%"],
             ["SUMBAR"] + [""] * 40 + ["STATUS  COGS PNL:", "OVER USE"], [],
             ["", "", "", "", "QTY STOK AWAL BULAN"] + [""] * 31 + ["Total BAHAN BAKU KELUAR", "Total Qty ORDER BAHAN BAKU",
                                                                     "NOMINAL ORDER", "Total Qty STOK AKHIR", "NOMINAL STOK AKHIR",
                                                                     "TERPAKAI DI TOKO", "PENJUALAN (WIT)", "SELISIH ", "NOMINAL SELISIH"],
             ["KODE", "BAHAN BAKU", "SATUAN", "HARGA", ""] + [str(i) for i in range(1, 25)],
             ["10001", "AYAM PEDAS", "pcs", "  5.400 ", "  141 "] + ["  - "] * 31 + ["  - ", "  990 ", "  5.346.000 ", "  - ", "  - ",
                                                                                  "  1.131 ", "  1.087 ", "- 44 ", "  (237.600)"],
             ["10003", "TEPUNG 10 KG", "gr", "  15 ", "  12.000 "] + ["  - "] * 31 + ["  - ", "  50.000 ", "  725.000 ", "  - ", "  - ",
                                                                                   "  62.000 ", "  62.941 ", "  941 ", "  13.642 "],
             ["", "", "", "", "  - "]]
    pnl = [["d'BestO - PT. EVALINDA BERKAH MANDIRI", "", "", "", "", "", "", "", "", "RATA - RATA :"],
           [loc, "", "", "", "", "", "", "", "TANGGAL", "NAMA RESTO", "TC TOTAL", "APC TOTAL", "TC ONLINE", "APC ONLINE",
            "TC OFFLINE", "APC OFFLINE", "OMSET WIT", "OMSET EBMSYSTEM", "SELISIH"],
           ["BULAN NOVEMBER 2026", "", "", "", "", "", "", "", "1-Nov-2026", loc, 57, 38228, 7, 55714, 50, 35780, 2178998, 2179000, -2],
           ["KELENGKAPAN DATA BIAYA :", "SUDAH TERISI", "", "", "", "", "", "", "2-Nov-2026", loc, 0, "", 0, 0, 0, 0, 0, 0, 0],
           ["PENDAPATAN", "NOMINAL", "%"],
           ["Penjualan Offline", 17962005, .8543], ["Biaya Gaji Karyawan Resto", 5420857], ["Biaya Sewa Bangunan Resto", 2444444],
           ["Total Biaya", 9909032, .5069]]
    toc = [["", "", "", "", "PNL SIMULASI"], ["", "", "", "", "d'BestO - PT. EVALINDA BERKAH MANDIRI"], ["", "", "", "", loc],
           ["", "", "", "", "BULAN NOVEMBER 2026"], [], ["harap isi biaya lainnya", "", "", "", "SUPERVISOR :", "spv x "],
           ["", "", "", "", "ACM :", "acm x "]]
    omset = [["", "d'BestO - PT. EVALINDA BERKAH MANDIRI"], ["", loc], ["", "BULAN NOVEMBER 2026"], [],
             ["TANGGAL", "TKPH", "OMSET KOTOR", "PAJAK RESTORAN", "OMSET SETELAH PAJAK", "SETORAN OMSET", "SETORAN PAJAK", "",
              "OMSET KOTOR", "DISKON ONLINE", "DISKON OFFLINE", "GOFOOD", "GRABFOOD", "SHOPEEFOOD"]]
    for d in (1, 2):
        omset.append([SERIAL(d), "", 2000000, 0, 0, 0, 0, "", 2000000, 0, 0, 300000, 0, 100000])
    omset += [["TARGET OMSET PER BULAN", "", (100000000 if loc == A else 0), "", "target sales per bulan"]]
    return {"toc": toc, "so": so, "order": order, "bom": bom, "stock": stock, "pnl": pnl, "omset": omset}


STATUS_ID, APC_ID, MARGIN_ID, BB_ID = ("1STATUSxxxxxxxxxxxxxxxxxxxxx", "1APCTCxxxxxxxxxxxxxxxxxxxxxx",
                                       "1MARGINxxxxxxxxxxxxxxxxxxxxx", "1BAHANxxxxxxxxxxxxxxxxxxxxxx")
DASH = {STATUS_ID: ("DATA STATUS RESTO 2026 (PNL FINANCE BASED)", ["RESTO SAKIT", "OKTOBER", "REKAP OKTOBER", "NOVEMBER"]),
        APC_ID: ("SEARCHING BAR APC/TC 2026", ["CHART", "APC/TC SEPTEMBER", "APC/TC OKTOBER", "APC/TC NOVEMBER"]),
        MARGIN_ID: ("MARGIN PENJUALAN PRODUK NOVEMBER 2026", ["HPP", "DB PENJUALAN NOVEMBER", "MARGIN PENJUALAN OFFLINE",
                                                               "MARGIN PENJUALAN ONLINE"]),
        BB_ID: ("REKAP PENGGUNAAN BAHAN BAKU PER BULAN 2026", ["SEARCH TOOLS", "NOVEMBER"])}


def dash_rows(fid: str, tab: str) -> list[list]:
    if fid == STATUS_ID:
        return [["OKTOBER!", "A3:O"], [], ["", "RESUME", 4905980, .7036, .1944, .0944],
                ["NAMA RESTO", "LINK", "Omset", "COGS", "Biaya", "Profit", "Omset", "COGS", "Biaya", "Profit", "PERSEN POIN",
                 "STATUS RESTO", "SPV", "AREA"],
                ["AIR DINGIN", "x", 5000000, .69, .18, .10, "", "", "", "", .80, "SEHAT", "SPV X", "SUMBAR"],
                ["AEK TAMPANG KOTA", "x", 7000000, .70, .16, .12, "", "", "", "", .77, "SEHAT", "SPV X", "SUMBAR"]]
    if fid == APC_ID:
        m = {"APC/TC SEPTEMBER": 9, "APC/TC OKTOBER": 10, "APC/TC NOVEMBER": 11}[tab]
        rows = [["DATABASE OMSET - APC TC"], [], [], ["No.", "Tanggal", "AREA", "NAMA RESTO", "Outlet", "OMSET", "TC TOTAL",
                                                       "APC TOTAL", "TC ONLINE", "APC ONLINE", "TC OFFLINE", "APC OFFLINE"]]
        last = {9: 30, 10: 31, 11: 24}[m]
        for d in range(1, last + 1):
            serial = (date(2026, m, d) - date(1899, 12, 30)).days
            rows.append(["", serial, "SUMBAR", "AIR DINGIN", A, 5000000 if m < 11 else 2000000, 150, 33000, 20, 50000, 130, 30000])
            rows.append(["", serial, "SUMBAR", "AEK TAMPANG", B, 7000000, 200, 35000, 30, 50000, 170, 32000])
        return rows
    if fid == MARGIN_ID and tab.startswith("DB"):
        return [["Outlet", "JenisTransaksi", "Produk", "Kategori", "Sum of Qty", "Sum of Sales", "Sum of Discount", "HARGA PRODUK",
                 "HPP PRODUK", "%MARGIN", "HPP TOTAL", "HIT NAME", "AREA", "%MARGIN AFTER DISKON"],
                [A, "Point Of Sales", "Rani 1 TA", "AYAM", 300, 4200000, 0, 14000, 9000, .3571, 2700000, "AIR DINGIN", "SUMBAR", .3571],
                [A, "GO-FOOD", "Rani 1 TA", "AYAM", 40, 680000, 0, 17000, 9000, .4706, 360000, "AIR DINGIN", "SUMBAR", .4706]]
    if fid == MARGIN_ID and "OFFLINE" in tab:
        return [["OUTLET", "Point Of Sales", "Discount Offline", "PENJUALAN NET", "COGS OFFLINE", "%MARGIN", "STATUS MARGIN"],
                ["AIR DINGIN", 60000000, 0, 54000000, 38000000, .296, "SEDANG"]]
    return []


class FakeReader:
    def __init__(self, upd: int = 24):
        self.upd = upd
        self.calls = 0
        self.read_files: list[str] = []

    async def titles(self, fid):
        self.calls += 1
        if fid == REKAP:
            return "2026.11 REKAP SIMULASI ALL RESTO", ["LIVE COUNT", "DATA RESTO", "DATABASE AREA COVER"]
        if fid in DASH:
            return DASH[fid]
        return FILES[fid], list(gsresto.SHEETS.values())

    async def values(self, fid, ranges):
        self.calls += 1
        if fid == REKAP:
            return [rekap_rows(self.upd) if "DATA RESTO" in r else [["RESTO", "SPV", "ACM"], ["AIR DINGIN", "SPV X", "ACM X"]]
                    for r in ranges]
        self.read_files.append(fid)
        if fid in DASH:
            return [dash_rows(fid, r.split("'")[1]) for r in ranges]
        f = resto_file(FILES[fid], heavy=FILES[fid] == A)
        return [f[k] for k in gsresto.RANGES]

    async def chips(self, fid, rng):
        self.calls += 1
        if "LIVE COUNT" in rng:
            return [(t, i) for i, (t, _) in DASH.items()]
        return [(f"{n.split(' - ')[1]}_2026.11_PNL SIMULASI", i) for i, n in FILES.items()]


class GsRestoParseTest(unittest.TestCase):
    def test_template_to_rows(self):
        out = gsresto.parse(resto_file(A, heavy=True), "GS-x", "AIR DINGIN_2026.11_PNL SIMULASI")
        m, t = out["meta"], out["tables"]
        self.assertEqual((m["location"], m["month"], m["spv"], m["acm"]), (A, "2026-11", "SPV X", "ACM X"))
        self.assertEqual(len(t["stock_snapshot"]), 30)
        flour = [r for r in t["stock_snapshot"] if r[2] == "TEPUNG 10 KG" and r[6] == "2026-11-15"][0]
        self.assertEqual((flour[0], flour[1], flour[3], flour[5]), (A, "resto", 120000.0, 120000 * 15.0))  # value = qty × HARGA
        self.assertEqual({r[2] for r in t["stock_move"]}, {"masuk", "pakai"})
        v = {r[3]: r for r in t["item_variance"]}
        self.assertEqual((v["AYAM PEDAS"][5], v["AYAM PEDAS"][12], v["AYAM PEDAS"][13]), (5400.0, -44.0, -237600.0))
        self.assertEqual(t["resto_file"][0][2:5], (75.52, "OVER USE", "2026-11-15"))
        lines = {r[2]: (r[3], r[4]) for r in t["pnl_line"]}
        self.assertEqual(lines["Total Biaya"], (9909032.0, 50.69))
        self.assertEqual([(r[1], r[2], r[3]) for r in t["outlet_daily"]], [("2026-11-01", 57.0, 38228.0)])  # 2 Nov empty
        self.assertEqual(out["warnings"], [])

    def test_file_id(self):
        self.assertEqual(file_id("https://docs.google.com/spreadsheets/d/1j3zrt6-LIM7nIwcWPphlBb1UxcN2ZfqDPHbIHcifd68/edit?gid=0"),
                         "1j3zrt6-LIM7nIwcWPphlBb1UxcN2ZfqDPHbIHcifd68")
        self.assertIsNone(file_id("bukan link"))


class GoogleSyncTest(ResearchBase):
    def setUp(self):
        super().setUp()
        self.ingest("W", "promo.xlsx", workbook())
        self.auth = GoogleAuth(self.store)
        self.store.set_setting("googleAuth", {"refresh": "r", "email": "bos@example.com"})
        self.reader = FakeReader()
        self.gs = GoogleSync(self.store, self._emit, self.bd.shelver, self.auth, self.reader)
        self.gs.set_config({"rekap": f"https://docs.google.com/spreadsheets/d/{REKAP}/edit"})

    async def _emit(self, ev):
        self.events.append(ev)

    def test_rekap_and_resto_files_reach_the_analyst(self):
        strftime = time.strftime
        patcher = mock.patch("bridge.gsheets.time.strftime",
                             side_effect=lambda fmt, *args: "2026-11" if fmt == "%Y-%m" else strftime(fmt, *args))
        patcher.start()
        self.addCleanup(patcher.stop)
        res = asyncio.run(self.gs.run("tes"))
        self.assertNotIn("error", res)
        self.assertEqual((res["read"], res["failed"]), (2, 0))
        self.assertEqual(res["rows"]["stock_snapshot"], 60)
        src = self.store.get_source("GS-REKAP")
        self.assertEqual((src["type"], src["status"], src["shelfSummary"]["pnl_outlet"]), ("gsheet", "connected", 2))
        with self.store._lock:
            upd = self.store._conn.execute("SELECT upd_omset, upd_so, upd_order FROM pnl_outlet WHERE outlet='AIR DINGIN' AND period='2026-11'").fetchone()
        self.assertEqual(upd, ("2026-11-24", "2026-11-24", "2026-11-23"))
        # live progress: every phase is announced, the files phase counts up, and the pass reports archive totals
        prog = [e["progress"] for e in self.events if e.get("type") == "google.sync" and e.get("progress")]
        self.assertEqual([p["phase"] for p in prog][0], "rekap")
        self.assertTrue({"files", "dash"} <= {p["phase"] for p in prog})
        files = [p for p in prog if p["phase"] == "files" and p["item"]]
        self.assertEqual(([p["done"] for p in files], files[0]["total"]), ([0, 1], 2))
        self.assertEqual(res["archive"]["files"], 2)
        self.assertGreater(res["archive"]["rows"]["stock_snapshot"], 0)
        self.assertFalse(self.gs.running)
        self.assertIsNone(self.gs.state()["progress"])
        # a resto missing from the newest month (closed / renamed) is not judged on its months-old figures
        from bridge.analyst_ops import health_rows
        from bridge.health import standard
        std = standard(self.store)[0]
        with self.store._lock:
            self.store._conn.execute("INSERT INTO pnl_outlet (source_id, outlet, period, period_start, period_end, omset) "
                                     "VALUES ('X', 'TUTUP LAMA', '2026-04', '2026-04-01', '2026-04-30', 1000000)")
            hr = health_rows(self.store._conn, std, lambda n: {})
        self.assertNotIn("TUTUP LAMA", [h["name"] for h in hr])
        self.assertTrue(hr)
        # unchanged update dates in the rekap -> the resto files are not read again
        self.reader.read_files.clear()
        res2 = asyncio.run(self.gs.run("lagi"))
        self.assertEqual((res2["read"], res2["skipped"], self.reader.read_files), (0, 2, []))   # dashboards too
        dash = {d["title"]: d for d in res["dashboards"]}
        self.assertEqual(dash["DATA STATUS RESTO 2026 (PNL FINANCE BASED)"]["read"], 1)          # Oktober (Nov = rekap)
        self.assertEqual(dash["SEARCHING BAR APC/TC 2026"]["read"], 3)
        self.assertEqual(dash["MARGIN PENJUALAN PRODUK NOVEMBER 2026"]["read"], 3)
        self.assertIn("skipped", dash["REKAP PENGGUNAAN BAHAN BAKU PER BULAN 2026"])
        with self.store._lock:
            q = lambda sql, *a: self.store._conn.execute(sql, a).fetchall()  # noqa: E731
            self.assertEqual(q("SELECT period FROM pnl_outlet WHERE outlet='AEK TAMPANG' ORDER BY period"),
                             [("2026-10",), ("2026-11",)])                       # 'AEK TAMPANG KOTA' -> rekap name
            self.assertEqual(q("SELECT COUNT(*) FROM outlet_daily WHERE location=? AND sheet LIKE 'APC%'", A), [(85,)])
            self.assertEqual(q("SELECT region FROM master_outlet WHERE name=?", B), [("Sumbar",)])
            self.assertEqual(q("SELECT hpp, price_inc FROM price_region WHERE product='Rani 1 TA' AND sheet LIKE 'DB%'"),
                             [(9000.0, 14000.0)])
            self.assertEqual(q("SELECT channel, margin_pct FROM outlet_margin"), [("offline", 29.6)])
            self.assertEqual(q("SELECT scope, target_omset FROM target_monthly"), [(A, 100000000.0)])
            self.assertEqual(q("SELECT channel, amount FROM outlet_channel_daily WHERE location=? AND date='2026-11-01' "
                               "ORDER BY channel", A), [("gofood", 300000.0), ("shopeefood", 100000.0), ("total", 2000000.0)])
        self.reader.upd = 25                                   # a resto updated its file
        res3 = asyncio.run(self.gs.run("update"))
        self.assertEqual(res3["read"], 2)
        # analyst: resto stock piles up at A, B (same city) is short -> transfer between restos
        self.rd.evaluate()
        an = Analyst(self.store, self._emit, self.rd)
        an.today = lambda: date(2026, 11, 25)
        asyncio.run(an.run("t"))
        st = next(p for p in an.problems() if p["kind"] == "stok_menumpuk" and p["evidence"]["location"] == A)
        rec = st["evidence"]["recipients"]
        self.assertEqual([(r["item"], r["to"]) for r in rec], [("TEPUNG 10 KG", B)])
        self.assertEqual(rec[0]["qty"], 50000.0)                   # B's 7-day need (70 kg) − 20 kg on hand
        self.assertTrue(any("transfer ke resto terdekat" in x for x in st["diagnosis"]["programDirection"]))
        self.assertFalse(any(p["kind"] == "stok_menumpuk" and p["evidence"]["location"] == B for p in an.problems()))
        # a year of daily omset from the sheets, without any WIT upload: omset drop + month-end target projection
        ids = {p["id"] for p in an.problems()}
        self.assertIn(f"omset_turun:outlet:{A}", ids)
        drop = next(p for p in an.problems() if p["id"] == f"omset_turun:outlet:{A}")
        self.assertIn("Laporan penjualan produk WIT", drop["dataGaps"][0]["need"])          # runs, and says what's missing
        sick_gaps = [g["need"] for g in next(p for p in an.problems() if p["kind"] == "resto_sakit")["dataGaps"]]
        self.assertIn("Stok akhir (SO) bulan berjalan di file resto", sick_gaps)
        self.assertNotIn(f"omset_turun:outlet:{B}", ids)
        self.assertIn(f"target_bulanan:outlet:{A}:2026-11", ids)
        trend = next(p for p in an.problems() if p["id"] == "resto_sakit:outlet:AIR DINGIN")["evidence"]["trend"]
        self.assertEqual([t["period"] for t in trend], ["2026-10", "2026-11"])
        sick = next(p for p in an.problems() if p["kind"] == "resto_sakit")
        e = sick["evidence"]
        self.assertEqual(e["acm"], "ACM X")
        self.assertEqual(e["lastInput"], "2026-11-25")
        self.assertEqual([(v["item"], v["value"]) for v in e["variance"]], [("AYAM PEDAS", -237600.0)])
        self.assertEqual(e["cogsStatus"], "OVER USE")
        self.assertIn("Stok akhir belum diisi", sick["summary"])
        self.assertIn("COGS menurut BOM 75,52%", sick["summary"])
        self.assertEqual(e["topExpenses"][0]["line"], "Biaya Gaji Karyawan Resto")

    def test_delete_source_purges_every_file(self):
        asyncio.run(self.gs.run("tes"))
        from bridge.sources import Sources
        s = Sources(self.store, None, self._emit)
        s.shelver = self.bd.shelver
        asyncio.run(s.delete("GS-REKAP"))
        with self.store._lock:
            n = self.store._conn.execute("SELECT COUNT(*) FROM stock_snapshot").fetchone()[0]
        self.assertEqual(n, 0)
        self.assertIsNone(self.store.get_setting("googleFiles"))


class GoogleAuthTest(unittest.TestCase):
    def test_oauth_is_read_only_and_secrets_stay_server_side(self):
        with tempfile.TemporaryDirectory() as tmp:
            s = Settings(hermes_enabled=False, db_path=Path(tmp) / "t.db", stage_delay=0, scheduler_enabled=False)
            env = {k: v for k, v in os.environ.items() if not k.startswith("GOOGLE_CLIENT")}
            with mock.patch.dict(os.environ, env, clear=True), TestClient(create_app(s)) as client:
                self.assertEqual(client.post("/bridge/google/auth/start").status_code, 409)        # no client yet
                self.assertEqual(client.put("/bridge/google/client", json={"clientId": "x", "clientSecret": "y"}).status_code, 422)
                st = client.put("/bridge/google/client", json={"clientId": "123-abc.apps.googleusercontent.com",
                                                               "clientSecret": "SECRET-123"}).json()
                self.assertTrue(st["auth"]["configured"])
                url = client.post("/bridge/google/auth/start", headers={"origin": "http://localhost:5173"}).json()["url"]
                self.assertIn("spreadsheets.readonly", url)
                self.assertIn("redirect_uri=http%3A%2F%2Flocalhost%3A5173%2Fbridge%2Fgoogle%2Fcallback", url)
                self.assertNotIn("SECRET", url)
                state = url.split("state=")[1].split("&")[0]
                auth = client.app.state.google_auth
                idt = "x." + base64.urlsafe_b64encode(json.dumps({"email": "bos@example.com"}).encode()).decode().rstrip("=") + ".y"

                async def fake_post(u, data, scope="openid email https://www.googleapis.com/auth/spreadsheets.readonly"):
                    return {"access_token": "a", "refresh_token": "REFRESH-1", "expires_in": 3600, "scope": scope, "id_token": idt}
                auth.http = fake_post
                r = client.get(f"/bridge/google/callback?state={state}&code=c", follow_redirects=False)
                self.assertEqual((r.status_code, r.headers["location"]), (303, "http://localhost:5173/?google=terhubung"))
                snap = client.get("/bridge/snapshot").text
                self.assertNotIn("REFRESH-1", snap)
                self.assertNotIn("SECRET-123", snap)
                g = client.get("/bridge/google").json()
                self.assertEqual((g["auth"]["connected"], g["auth"]["email"], g["readOnly"]), (True, "bos@example.com", True))
                # a token with write access is refused
                url = client.post("/bridge/google/auth/start", headers={"origin": "http://localhost:5173"}).json()["url"]
                state = url.split("state=")[1].split("&")[0]

                async def write_scope(u, data):
                    return await fake_post(u, data, "https://www.googleapis.com/auth/spreadsheets")
                auth.http = write_scope
                self.assertEqual(client.get(f"/bridge/google/callback?state={state}&code=c").status_code, 400)
                self.assertEqual(client.get("/bridge/google/callback?state=nope&code=c").status_code, 400)
                self.assertEqual(client.put("/bridge/google/config", json={"rekap": "bukan link"}).status_code, 422)
                cfg = client.put("/bridge/google/config", json={"rekap": f"https://docs.google.com/spreadsheets/d/{REKAP}/edit"}).json()
                self.assertEqual(cfg["config"]["rekapId"], REKAP)


if __name__ == "__main__":
    unittest.main()
