"""M6a-2: sheets are recognised and filed onto labelled shelves (synthetic fixtures shaped like the company files)."""
from __future__ import annotations

import io
import tempfile
import time
import unittest
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape

from fastapi.testclient import TestClient

from bridge.app import create_app
from bridge.bigdata import BigData
from bridge.config import Settings
from bridge.db import Store
from bridge.shelves import LEGACY_RE, Shelver, classify, round500, to_date

NS = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'


def col_letter(i: int) -> str:
    s = ""
    i += 1
    while i:
        i, r = divmod(i - 1, 26)
        s = chr(65 + r) + s
    return s


def make_xlsx(sheets: dict[str, list[tuple[int, list]]]) -> bytes:
    """sheets: name -> [(row_no, [cells...])] — rows keep their real numbers, cells are positional."""
    names = list(sheets)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("xl/workbook.xml", f'<?xml version="1.0"?><workbook {NS} xmlns:r="http://schemas.openxmlformats.org/'
                   'officeDocument/2006/relationships"><sheets>' + "".join(
                       f'<sheet name="{escape(n)}" sheetId="{i + 1}" r:id="rId{i + 1}"/>' for i, n in enumerate(names))
                   + "</sheets></workbook>")
        z.writestr("xl/_rels/workbook.xml.rels", '<?xml version="1.0"?><Relationships xmlns="http://schemas.openxmlformats.org/'
                   'package/2006/relationships">' + "".join(
                       f'<Relationship Id="rId{i + 1}" Target="worksheets/sheet{i + 1}.xml" Type="x"/>' for i in range(len(names)))
                   + "</Relationships>")
        for i, n in enumerate(names):
            rows = []
            for r, cells in sheets[n]:
                cs = []
                for j, v in enumerate(cells):
                    ref = f"{col_letter(j)}{r}"
                    if v is None:
                        continue
                    if isinstance(v, str):
                        cs.append(f'<c r="{ref}" t="inlineStr"><is><t>{escape(v)}</t></is></c>')
                    else:
                        cs.append(f'<c r="{ref}"><v>{v}</v></c>')
                rows.append(f'<row r="{r}">{"".join(cs)}</row>')
            z.writestr(f"xl/worksheets/sheet{i + 1}.xml",
                       f'<?xml version="1.0"?><worksheet {NS}><sheetData>{"".join(rows)}</sheetData></worksheet>')
    return buf.getvalue()


HDR = ["Harga In Pb1", "Harga ex Pb1", "Hpp", "Margin", "Margin setelah promo", "Provit %", "Slashing value",
       "Harga setelah Pot", "Harga Ex TAX Pb1", "Harga In TAX pb1", "Pembulatan Harga PROMO",
       "Pembulatan 20%  Harga PROMO RESTO"]


def pkg_rows(start: int, no: int, name: str, items: list[tuple[str, float, float]], promo: float) -> list[tuple[int, list]]:
    """One package block as in the company form: header, item rows (first carries totals), TOTAL, CUSTOMER DISCOUNT."""
    out = [(start, [None, no, name, *HDR])]
    after = []
    for nm, price, hpp in items:
        ex = price / 1.1
        after.append(ex - (ex - hpp) * 0.3)
    ex_tax = sum(after)
    for k, (nm, price, hpp) in enumerate(items):
        ex = price / 1.1
        row = [None, None, nm, price, ex, hpp, ex - hpp, (ex - hpp) * 0.7, 0.3, (ex - hpp) * 0.3, after[k]]
        if k == 0:
            row += [ex_tax, ex_tax * 1.1, promo, promo]
        out.append((start + 1 + k, row))
    n = start + 1 + len(items)
    out.append((n, [None, None, "TOTAL", sum(i[1] for i in items)]))
    out.append((n + 1, [None, "CUSTOMER DISCOUNT"] + [None] * 12 + [0.28]))
    return out


def workbook() -> bytes:
    promo = [(2, [None, "", None, "FORMULIR PENGAJUAN"]),
             (11, [None, "Nama Pemohon", None, "Firmansyah", None, None, None, None, None, "Tanggal Pengajuan", None, 45706]),
             (12, [None, "Jabatan", None, "Marketing Manager", None, None, None, None, None, "Tanggal Mulai", None, 46342]),
             (15, [None, "PROMO COMBO KRIUK & SAJUAK (KKS)"])]
    promo += pkg_rows(16, 1, "Combo KS 1", [("Prekto Rani 1 TA", 17000, 8228.5), ("Milky Apple", 8500, 6488.51)], 22500)
    promo += pkg_rows(22, 2, "Combo KS 2", [("Prekto Rani 2 TA", 18000, 8228.5), ("Milky Passion Fruit", 8500, 6488.51)], 23500)
    promo += [(30, [None, "Rata-rata Discount"] + [None] * 11 + [0.29]),
              (32, [None, "JENIS PEKERJAAN", None, "PROMO KKS", None, None, None, None, "PERIODE", None, None, "16 Nov -  16 Des 2026"]),
              (33, [None, "UNTUK KEPERLUAN", None, "Wilayah Sumatera", None, None, None, None, "RESTO", None, None, "All Sumatera"]),
              (35, [None, "MEDIA PROMO"]), (36, [None, "Poster A4"]),
              (39, [None, "Mengajukan,", None, "Menyetujui,", None, None, "Mengetahui,"]),
              (46, [None, "Firmansyah", None, "Purwanto", None, None, "Imam"]),
              (47, [None, "Marketing Manager", None, "Direktur Administrasi", None, None, "Finance Manager"])]
    target = [(2, [None, None, None, "KS 1", "KS 2"]), (3, [None, None, "Harga Promo Produk", 22500, 23500]),
              (8, [None, "NO", "RESTO", "PENJUALAN", "Rata-rata Omset", "Target Pencapaian Promo", None, "Perkiraan Omset dan Profit"]),
              (9, [None, None, None, None, 6, 0.05, "Sales", "Omset", "Profit"]),
              (10, [None, 1, "PADANG - AEK TAMPANG", 26639500, 4439916.67, 221995.83, 8.51, 221995.83, 65003.85]),
              (11, [None, 2, "PADANG - AIR DINGIN", 38245506, 6374251, 318712.55, 12.21, 318712.55, 93324.01]),
              (12, [None, 3, "SUMBAR - TUNGGUL HITAM", 38830504, 6471750.67, 323587.53, 12.4, 323587.53, 94751.48]),
              # stale SUM range in the sheet: the last outlet is not in the grand total
              (14, [None, "GRAND TOTAL", None, 64885006, 10814167.67, 540708.38, 20.72, 540708.38, 252079.34]),
              (17, [None, None, "Target Omset Promo", None, None, None, None, 540708.38]),
              (19, [None, None, "Target Omset Promo 30 Hari", None, None, None, None, 16221251.4])]
    budget = [(3, [None, "NO", "DESKRIPSI", "JML", "HARGA", "TOTAL"]),
              (4, [None, 1, "Media Cetak"]),
              (5, [None, None, "Poster A4", 38, 25000, 950000]),
              (6, [None, None, "X-Banner", 5, 145000, 725000]),
              (8, [None, None, "TOTAL BIAYA", None, None, 1675000])]
    cogs = [(1, ["Produk", "Bahan Baku", "Jumlah", "Satuan", "Harga Satuan", "Harga Total", None, "Produk ",
                 "HPP", "Harga Jual Resto Exc Resto Tax", "Harga Jual Resto Inc Resto Tax", "Margin (Rp)", "Margin (%)"]),
            (2, ["Rani 1 TA", "Ayam", 1, "pcs", 7000, 7000, None, "Rani 1 TA", 9007.01, 12727.27, 14000, 3720.26, 0.29]),
            (3, ["Rani 1 TA", "Nasi", 150, "gr", 13.3, 2007.01, None, "Milky Apple (SUMBAR)", 6488.51, 7727.27, 8500, 1238.76, 0.16])]
    return make_xlsx({"COGS Kalsel": cogs, "Promo Sumbar": promo, "Target Sumbar": target, "Budget Sumbar": budget,
                      "Sultan Adam": [(1, ["Menu", "Harga"]), (2, ["Bakso", 15000])]})


SALES_HDR = "ID\tOutlet\tArea\tTanggalOperasional\tJenisTransaksi\tProduk\tKategori\tQty\tSales\tCOGS\tDiscount\tSubtotal\n"


def sales_tsv(days: list[int], outlet: str, sales: int) -> bytes:
    out = io.StringIO()
    out.write(SALES_HDR)
    for d in days:
        for k in range(3):
            out.write(f"1\t {outlet}\tKOTA PADANG\t{46327 + d}\tPoint Of Sales\tRani 1 TA\tAYAM\t1\t{sales}\t0\t"
                      f"{2000 if k == 0 else 0}\t{sales}\n")
    return out.getvalue().encode()


class Helpers(unittest.TestCase):
    def test_dates_and_rounding(self):
        self.assertEqual(to_date(46327), "2026-11-01")
        self.assertEqual(to_date("46327.0971"), "2026-11-01")
        self.assertEqual(to_date("2026-11-03"), "2026-11-03")
        self.assertEqual(round500(22706.61), 22500)
        self.assertEqual(round500(23406.61), 23500)

    def test_classify_unknown_is_not_guessed(self):
        self.assertEqual(classify({"columns": ["Catatan", "Nilai"], "rawHead": [["Catatan", "Nilai"]]}), "unknown")
        self.assertEqual(classify({"columns": ["Menu", "Harga"], "rawHead": [["Menu", "Harga"]]}), "menu_price")

    def test_legacy_company_sheets(self):
        # SBA & Sultan Adam = former companies (now Evalinda Berkah Mandiri): flagged as history
        self.assertEqual([bool(LEGACY_RE.search(n)) for n in ("COGS SBA", "Sultan Adam", "COGS SUMBAR", "Target Kalsel")],
                         [True, True, False, False])


class ShelveTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.store = Store(self.tmp / "t.db")

        async def emit(ev):
            pass
        self.bd = BigData(self.store, emit, self.tmp / "uploads")
        self.sh = Shelver(self.store, self.bd)
        self.bd.shelver = self.sh

    def tearDown(self):
        self.store.close()

    def ingest(self, sid: str, name: str, data: bytes) -> dict:
        f = self.tmp / f"{sid}-{name}"
        f.write_bytes(data)
        self.store.save_source({"id": sid, "type": "file", "name": name, "status": "queued", "path": str(f), "progress": {}})
        self.bd._put("ingest_jobs", sid, {"id": sid, "status": "queued", "checkpoint": 0})
        self.bd.run_job(sid)
        return self.store.get_source(sid)

    def q(self, sql, *args):
        return self.store._conn.execute(sql, args).fetchall()

    def test_workbook_shelves(self):
        src = self.ingest("W1", "promo.xlsx", workbook())
        kinds = {c["sheet"]: c["type"] for c in src["classification"]}
        self.assertEqual(kinds, {"COGS Kalsel": "cogs", "Promo Sumbar": "promo_form", "Target Sumbar": "promo_target",
                                 "Budget Sumbar": "promo_budget", "Sultan Adam": "unknown"})
        # promo packages: price read from the form, company method re-computed and matching the form's In-TAX price
        pk = self.q("SELECT pkg_no, package, promo_price, method_ok, rounding_delta, items FROM promo_package ORDER BY pkg_no")
        self.assertEqual([(p[0], p[1], p[2], p[3]) for p in pk], [(1, "Combo KS 1", 22500, 1), (2, "Combo KS 2", 23500, 1)])
        self.assertAlmostEqual(pk[0][4], -206.61, places=1)
        self.assertIn("Milky Apple", pk[0][5])
        form = self.q("SELECT region, title, period, requested_by, media, start_on FROM promo_form")[0]
        self.assertEqual(form[:4], ("Sumbar", "PROMO COMBO KRIUK & SAJUAK (KKS)", "16 Nov -  16 Des 2026", "Firmansyah"))
        self.assertIn("Poster A4", form[4])
        self.assertEqual(form[5], "2026-11-16")
        # target: outlets, divisor and % from the header row; region master filled
        t = self.q("SELECT COUNT(*), MAX(days_divisor), MAX(target_pct) FROM promo_target")[0]
        self.assertEqual(t, (3, 6, 0.05))
        self.assertEqual(self.q("SELECT target_pct, days_divisor FROM master_region WHERE name='Sumbar'")[0], (5.0, 6.0))
        warns = " ".join(src["warnings"])
        self.assertIn("SUMBAR - TUNGGUL HITAM", warns)            # stale GRAND TOTAL range detected
        self.assertIn("Target Omset Promo", warns)
        # budget
        self.assertEqual(self.q("SELECT SUM(total), MAX(category) FROM promo_budget")[0], (1675000, "Media Cetak"))
        # cogs: recipe + price list, with the (SUMBAR) label flagged in another region
        self.assertEqual(self.q("SELECT COUNT(*) FROM recipe WHERE region='Kalsel'")[0][0], 2)
        self.assertEqual(self.q("SELECT price_inc FROM price_region WHERE product='Rani 1 TA'")[0][0], 14000)
        self.assertIn("(SUMBAR)", warns)
        self.assertIn("Sultan Adam", warns)                       # unknown sheet reported, not guessed
        # API helpers
        names = {s["name"]: s["rows"] for s in self.sh.summary()}
        self.assertEqual(names["promo_package"], 2)
        page = self.sh.browse("promo_target", limit=2, q="PADANG")
        self.assertEqual((page["total"], len(page["rows"])), (2, 2))
        with self.assertRaises(KeyError):
            self.sh.browse("nope")

    def test_sales_daily_latest_upload_wins(self):
        a = self.ingest("A", "nov-a.tsv", sales_tsv([0, 1, 2], "PADANG - TABING", 10000))
        cov = a["classification"][0]["coverage"]
        self.assertEqual((cov["dateFrom"], cov["dateTo"], cov["days"], cov["outlets"]), ("2026-11-01", "2026-11-03", 3, 1))
        row = self.q("SELECT qty, sales, discount, lines, promo_lines FROM sales_daily WHERE date='2026-11-01'")[0]
        self.assertEqual(row, (3, 30000, 2000, 3, 1))
        self.assertEqual(self.q("SELECT name, area FROM master_outlet")[0], ("PADANG - TABING", "KOTA PADANG"))
        time.sleep(0.01)
        # second export overlaps day 2-3 with corrected numbers and adds day 4
        b = self.ingest("B", "nov-b.tsv", sales_tsv([2, 3], "PADANG - TABING", 12000))
        self.assertIn("berkas terbaru", " ".join(b["warnings"]))
        eff = dict(self.q("SELECT date, SUM(sales) FROM sales_effective GROUP BY date"))
        self.assertEqual(eff, {"2026-11-01": 30000, "2026-11-02": 30000, "2026-11-03": 36000, "2026-11-04": 36000})
        # deleting the newer file brings the older figures back (nothing was overwritten)
        self.sh.purge("B")
        eff = dict(self.q("SELECT date, SUM(sales) FROM sales_effective GROUP BY date"))
        self.assertEqual(eff, {"2026-11-01": 30000, "2026-11-02": 30000, "2026-11-03": 30000})

    def test_reshelve_is_idempotent(self):
        self.ingest("W1", "promo.xlsx", workbook())
        self.sh.shelve("W1")
        self.assertEqual(self.q("SELECT COUNT(*) FROM promo_package")[0][0], 2)
        self.assertEqual(self.q("SELECT COUNT(*) FROM promo_form")[0][0], 1)


class ShelvesApiTest(unittest.TestCase):
    def test_upload_shelve_browse_delete(self):
        with tempfile.TemporaryDirectory() as tmp:
            s = Settings(hermes_enabled=False, db_path=Path(tmp) / "t.db", stage_delay=0, scheduler_enabled=False)
            with TestClient(create_app(s)) as client:
                data = workbook()
                up = client.post("/bridge/uploads", json={"filename": "promo.xlsx", "size": len(data)}).json()
                client.put(f"/bridge/uploads/{up['id']}/chunks/0", content=data)
                sid = client.post(f"/bridge/uploads/{up['id']}/complete").json()["id"]
                src = None
                for _ in range(500):
                    src = next((x for x in client.get("/bridge/snapshot").json()["sources"] if x["id"] == sid), None)
                    if src and src["status"] == "parsed" and src.get("shelvedAt"):
                        break
                    time.sleep(0.02)
                self.assertEqual(src["shelfSummary"]["promo_package"], 2)
                self.assertTrue(any(c["type"] == "unknown" for c in src["classification"]))
                shelves = {x["name"]: x["rows"] for x in client.get("/bridge/shelves").json()["shelves"]}
                self.assertEqual(shelves["promo_target"], 3)
                page = client.get("/bridge/shelves/promo_package", params={"limit": 1}).json()
                self.assertEqual((page["total"], len(page["rows"])), (2, 1))
                self.assertEqual(client.get("/bridge/shelves/nope").status_code, 404)
                self.assertEqual(client.delete(f"/bridge/sources/{sid}").status_code, 204)
                shelves = {x["name"]: x["rows"] for x in client.get("/bridge/shelves").json()["shelves"]}
                self.assertEqual((shelves["promo_package"], shelves["promo_target"]), (0, 0))


if __name__ == "__main__":
    unittest.main()
