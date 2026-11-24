"""M7e: downloadable reports (PDF + Excel) in the company's form layout, built without third-party libraries."""
from __future__ import annotations

import re
import tempfile
import unittest
import zipfile
import zlib
from pathlib import Path
import io
import xml.etree.ElementTree as ET

from fastapi.testclient import TestClient

from bridge.app import create_app
from bridge.config import Settings
from bridge.pdfw import Pdf, wrap
from bridge.reports import campaign_model, program_model, rp, to_pdf, to_xlsx
from bridge.tests.test_finance import FinanceTest
from bridge.tests.test_programs import ProgramsTest
from bridge.xlsxw import Workbook

M = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"


def pdf_text(b: bytes) -> str:
    out = []
    for m in re.finditer(rb"stream\n(.*?)\nendstream", b, re.S):
        out.append(zlib.decompress(m.group(1)).decode("cp1252"))
    return "\n".join(out).replace("\\(", "(").replace("\\)", ")")      # PDF string escapes


def check_pdf(t: unittest.TestCase, b: bytes) -> None:
    t.assertTrue(b.startswith(b"%PDF-1.4") and b.rstrip().endswith(b"%%EOF"))
    start = int(re.search(rb"startxref\n(\d+)", b).group(1))
    t.assertTrue(b[start:].startswith(b"xref"))
    offs = [int(x) for x in re.findall(rb"(\d{10}) 00000 n", b)]
    for i, off in enumerate(offs, 1):                       # every xref entry points at its object
        t.assertTrue(b[off:].startswith(b"%d 0 obj" % i))


def xlsx_cells(b: bytes) -> dict[str, list[list[str]]]:
    z = zipfile.ZipFile(io.BytesIO(b))
    names = [s.get("name") for s in ET.fromstring(z.read("xl/workbook.xml")).iter(M + "sheet")]
    out = {}
    for i, n in enumerate(names, 1):
        rows = []
        for r in ET.fromstring(z.read(f"xl/worksheets/sheet{i}.xml")).iter(M + "row"):
            rows.append(["".join(x.text or "" for x in c.iter(M + "t")) or (c.find(M + "v").text if c.find(M + "v") is not None else "")
                         for c in r])
        out[n] = rows
    for n in z.namelist():
        ET.fromstring(z.read(n))
    return out


class WritersTest(unittest.TestCase):
    def test_pdf_basics(self):
        p = Pdf("Uji", footer="kaki")
        p.heading("Judul ≤ → ✓")
        p.para("kalimat " * 2000)                              # forces a second page
        p.table(["A", "B"], [["x" * 300, 1]] * 3, total=["T", 3])
        b = p.render()
        check_pdf(self, b)
        txt = pdf_text(b)
        self.assertIn("Judul <= -> v", txt)
        self.assertIn("Halaman 2 dari", txt)
        self.assertTrue(all(len(x) < 140 for x in wrap("y" * 500, 10, 200)))

    def test_xlsx_basics(self):
        wb = Workbook()
        s = wb.sheet("Data/Uji")
        s.add(("Judul", "t"))
        s.add("teks <&>", 12345, ("Rp", "h"), (1500, "rp"))
        cells = xlsx_cells(wb.render())
        self.assertEqual(list(cells), ["DataUji"])
        self.assertEqual(cells["DataUji"][1], ["teks <&>", "12345", "Rp", "1500"])

    def test_rp_negative(self):
        self.assertEqual((rp(-12967), rp(1675000), rp(None)), ("-Rp12.967", "Rp1.675.000", "-"))


class ProgramReportTest(ProgramsTest):
    def test_program_report(self):
        self.seed(pnl=True)
        prog = next(p for p in self.pg.list_programs() if p["problemId"].startswith("omset_turun:outlet"))
        prob = next(p for p in self.an.problems() if p["id"] == prog["problemId"])
        sib = [p for p in self.pg.list_programs() if p["problemId"] == prog["problemId"]]
        m = program_model(self.store, prog, prob, sib)
        b = to_pdf(m)
        check_pdf(self, b)
        txt = pdf_text(b)
        for s in ("FORMULIR PENGAJUAN PROGRAM", "DIVISI PEMASARAN", "Masalah & bukti", "Alternatif yang dipertimbangkan",
                  "Asumsi & sumber angka", "Pemantauan", prog["kindLabel"], "Mengajukan", "Firmansyah"):
            self.assertIn(s, txt)
        self.assertIn(rp(prog["cost"]["total"]), txt)
        cells = xlsx_cells(to_xlsx(m))
        flat = [c for r in cells["Program"] for c in r]
        self.assertIn("FORMULIR PENGAJUAN PROGRAM", flat)
        self.assertIn(str(prog["cost"]["total"]), flat)        # money as a number, not text


class CampaignReportTest(FinanceTest):
    def test_campaign_report_like_company_form(self):
        self.ready()
        c = next(x for x in self.plan()["campaigns"] if x["status"] == "menunggu_bos")
        m = campaign_model(self.store, c)
        txt = pdf_text(to_pdf(m))
        for s in ("FORMULIR PENGAJUAN", "Harga In", "Slashing", "Pembulatan Harga PROMO (Finance)", "TARGET PER OUTLET",
                  "BUDGET MEDIA", "Rp1.675.000", "Menyetujui", "Purwanto", rp(c["finance"]["package"]["price"])):
            self.assertIn(s, txt)
        cells = xlsx_cells(to_xlsx(m))
        self.assertEqual(list(cells), ["Promo", "Target", "Budget"])  # like the company workbook
        self.assertEqual(cells["Target"][3][:2], ["No", "Resto"])
        self.assertEqual(cells["Budget"][3][:5], ["1", "Poster A4", "38", "25000", "950000"])


class ReportApiTest(unittest.TestCase):
    def test_endpoints(self):
        with tempfile.TemporaryDirectory() as tmp:
            s = Settings(hermes_enabled=False, db_path=Path(tmp) / "t.db", stage_delay=0, scheduler_enabled=False)
            with TestClient(create_app(s)) as client:
                self.assertEqual(client.get("/bridge/reports/program/PRG-X.pdf").status_code, 404)
                self.assertEqual(client.get("/bridge/reports/campaign/X.xlsx").status_code, 404)
                self.assertEqual(client.get("/bridge/reports/program/PRG-X.doc").status_code, 422)


if __name__ == "__main__":
    unittest.main()
