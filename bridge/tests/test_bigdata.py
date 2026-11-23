"""M6a-1: chunked resumable upload + streaming background parse with checkpoints."""
from __future__ import annotations

import asyncio
import hashlib
import io
import json
import tempfile
import time
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from fastapi.testclient import TestClient

from bridge.app import create_app
from bridge.bigdata import BigData, iter_csv, iter_xlsx
from bridge.config import Settings
from bridge.db import Store

HEADER = "ID\tOutlet\tIDKurirKota\tArea\tKasir\tTanggalOperasional\tTanggalTransaksi\tJenisTransaksi\tProduk\tKategori\tQty\tSales\tSalesMinusNETTAX\tCOGS\tGrossProfit\tDiscount\tSubtotal\n"


def sales_tsv(rows: int) -> bytes:
    """Same shape as the company's WIT export (tab separated, leading spaces in Outlet)."""
    out = io.StringIO()
    out.write(HEADER)
    for i in range(rows):
        out.write(f"86\t BANDUNG - Cijerah\t23\tKOTA BANDUNG\tKasir {i % 7}\t46327\t{46327 + i / 100000:.5f}\t"
                  f"{'GO-FOOD' if i % 3 == 0 else 'Point Of Sales'}\tChicken Extra Original {i % 40}\tPRODUK BARU\t1\t"
                  f"100500\t91363.63\t0\t100500\t{27750 if i % 5 == 0 else 0}\t72750\n")
    return out.getvalue().encode()


def xlsx_two_sheets(rows: int) -> bytes:
    ns = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
    shared = ["Produk", "Qty", "Harga", "Outlet", "Target", "Ayam", "PADANG - AIR PACAH"]

    def sheet(rows_xml: str) -> str:
        return f'<?xml version="1.0"?><worksheet {ns}><sheetData>{rows_xml}</sheetData></worksheet>'

    s1 = ['<row r="1"><c r="A1" t="s"><v>0</v></c><c r="B1" t="s"><v>1</v></c><c r="C1" t="s"><v>2</v></c></row>']
    for i in range(rows):
        r = i + 2
        s1.append(f'<row r="{r}"><c r="A{r}" t="s"><v>5</v></c><c r="B{r}"><v>{i}</v></c><c r="C{r}"><v>15000.5</v></c></row>')
    s2 = ['<row r="2"><c r="B2" t="s"><v>3</v></c><c r="C2" t="s"><v>4</v></c></row>',
          '<row r="3"><c r="B3" t="s"><v>6</v></c><c r="C3"><v>221995.83</v></c></row>']
    wb = (f'<?xml version="1.0"?><workbook {ns} xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
          '<sheets><sheet name="COGS SUMBAR" sheetId="1" r:id="rId1"/><sheet name="Target Sumbar" sheetId="2" r:id="rId2"/></sheets></workbook>')
    rels = ('<?xml version="1.0"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Target="worksheets/sheet1.xml" Type="x"/><Relationship Id="rId2" Target="worksheets/sheet2.xml" Type="x"/></Relationships>')
    sst = f'<?xml version="1.0"?><sst {ns}>' + "".join(f"<si><t>{t}</t></si>" for t in shared) + "</sst>"
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("xl/workbook.xml", wb)
        z.writestr("xl/_rels/workbook.xml.rels", rels)
        z.writestr("xl/sharedStrings.xml", sst)
        z.writestr("xl/worksheets/sheet1.xml", sheet("".join(s1)))
        z.writestr("xl/worksheets/sheet2.xml", sheet("".join(s2)))
    return buf.getvalue()


class ReaderTest(unittest.TestCase):
    """Readers yield every non-empty row positionally (header detection happens in the worker)."""

    def test_tab_separated_sales_export(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "penjualan.txt"
            p.write_bytes(sales_tsv(3))
            total, it = iter_csv(p)
            rows = list(it)
            self.assertEqual(len(rows), 4)                         # header + 3 data lines
            self.assertEqual(rows[0][2][1], "Outlet")
            sheet, line_no, cells, pos = rows[1]
            self.assertEqual(cells[1], "BANDUNG - Cijerah")        # leading space trimmed
            self.assertEqual(cells[7], "GO-FOOD")
            self.assertEqual(len(cells), 17)
            self.assertLessEqual(rows[-1][3], total)

    def test_xlsx_streams_every_sheet_with_shared_strings_and_positions(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "promo.xlsx"
            p.write_bytes(xlsx_two_sheets(250))
            _, it = iter_xlsx(p)
            by_sheet: dict[str, list] = {}
            for sheet, row_no, cells, _ in it:
                by_sheet.setdefault(sheet, []).append((row_no, cells))
            self.assertEqual(len(by_sheet["COGS SUMBAR"]), 251)
            self.assertEqual(by_sheet["COGS SUMBAR"][1], (2, ["Ayam", 0, 15000.5]))
            # form-like sheet: real row numbers and column positions are kept (starts at column B)
            self.assertEqual(by_sheet["Target Sumbar"][1], (3, [None, "PADANG - AIR PACAH", 221995.83]))


class WorkerTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(Path(self.tmp.name) / "t.db")
        self.events: list[dict] = []

        async def emit(ev: dict) -> None:
            self.events.append(ev)
        self.bd = BigData(self.store, emit, Path(self.tmp.name) / "uploads")

    async def asyncTearDown(self) -> None:
        self.store.close()
        self.tmp.cleanup()

    def _job(self, content: bytes, name: str = "penjualan.csv") -> str:
        sid = "SRC-T1"
        path = Path(self.tmp.name) / name
        path.write_bytes(content)
        self.store.save_source({"id": sid, "type": "file", "kind": "table", "name": name, "status": "queued",
                                "path": str(path), "uploadedBy": "Bos", "createdAt": time.time(), "progress": {}})
        self.bd._put("ingest_jobs", sid, {"id": sid, "sourceId": sid, "status": "queued", "checkpoint": 0})
        return sid

    async def test_pause_then_resume_from_checkpoint_without_duplicates(self) -> None:
        sid = self._job(sales_tsv(12_345))
        with mock.patch("bridge.bigdata.BATCH", 1000):
            self.bd._controls[sid] = "pause"           # honoured at the first batch boundary
            await asyncio.to_thread(self.bd.run_job, sid)
            job = self.bd._get("ingest_jobs", sid)
            self.assertEqual(job["status"], "paused")
            self.assertEqual(job["checkpoint"], 1000)          # 1000 lines stored: header + 999 data rows
            self.assertEqual(self.bd.row_count(sid), 999)
            job["status"] = "queued"
            self.bd._put("ingest_jobs", sid, job)
            await asyncio.to_thread(self.bd.run_job, sid)
        src = self.store.get_source(sid)
        self.assertEqual(src["status"], "parsed")
        self.assertEqual(self.bd.row_count(sid), 12_345)     # exact: no gaps, no duplicates
        self.assertEqual(src["rows"], 12_345)
        self.assertEqual(src["items"], [])                    # big table: rows live in source_rows, not on the source
        self.assertIn("baris tersimpan di arsip", src["note"])

    async def test_cancel_drops_rows(self) -> None:
        sid = self._job(sales_tsv(3000))
        with mock.patch("bridge.bigdata.BATCH", 1000):
            self.bd._controls[sid] = "cancel"
            await asyncio.to_thread(self.bd.run_job, sid)
        self.assertEqual(self.store.get_source(sid)["status"], "cancelled")
        self.assertEqual(self.bd.row_count(sid), 0)

    async def test_small_table_keeps_items_for_campaigns(self) -> None:
        sid = self._job(b"SKU,Stok,HPP,Harga\nA,10,1000,2000\nB,5,500,900\n", "kecil.csv")
        await asyncio.to_thread(self.bd.run_job, sid)
        src = self.store.get_source(sid)
        self.assertEqual(len(src["items"]), 2)
        self.assertEqual(src["schemaAccuracy"], 100.0)

    async def test_unfinished_jobs_are_requeued_on_start(self) -> None:
        sid = self._job(sales_tsv(10))
        job = self.bd._get("ingest_jobs", sid)
        job["status"] = "running"                             # bridge died mid-parse
        self.bd._put("ingest_jobs", sid, job)
        self.bd.start()
        for _ in range(200):
            if (self.store.get_source(sid) or {}).get("status") == "parsed":
                break
            await asyncio.sleep(0.02)
        await self.bd.stop()
        self.assertEqual(self.store.get_source(sid)["status"], "parsed")


class UploadApiTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        s = Settings(hermes_enabled=False, db_path=Path(self.tmp.name) / "t.db", stage_delay=0, scheduler_enabled=False)
        self.cm = TestClient(create_app(s))
        self.client = self.cm.__enter__()

    def tearDown(self) -> None:
        self.cm.__exit__(None, None, None)
        self.tmp.cleanup()

    def _wait(self, sid: str, status: str) -> dict:
        for _ in range(500):
            src = next((x for x in self.client.get("/bridge/snapshot").json()["sources"] if x["id"] == sid), None)
            if src and src["status"] == status:
                return src
            time.sleep(0.02)
        raise AssertionError(f"{sid} never reached {status}: {src}")

    def _upload(self, data: bytes, name: str, chunk: int) -> dict:
        up = self.client.post("/bridge/uploads", json={"filename": name, "size": len(data), "mime": "text/csv"}).json()
        self.assertEqual(up["chunkSize"], chunk)
        parts = [data[i:i + chunk] for i in range(0, len(data), chunk)]
        order = list(range(len(parts)))[::-1] + [0]          # out of order + one chunk sent twice (retry)
        for n in order:
            r = self.client.put(f"/bridge/uploads/{up['id']}/chunks/{n}", content=parts[n],
                                headers={"X-Chunk-Sha256": hashlib.sha256(parts[n]).hexdigest()})
            self.assertEqual(r.status_code, 200, r.text)
        return up

    def test_chunked_upload_parse_and_duplicate(self) -> None:
        data = sales_tsv(20_000)
        with mock.patch("bridge.bigdata.CHUNK_SIZE", 256 * 1024):
            up = self.client.post("/bridge/uploads", json={"filename": "jual.txt", "size": len(data)}).json()
            parts = [data[i:i + up["chunkSize"]] for i in range(0, len(data), up["chunkSize"])]
            self.assertGreater(len(parts), 3)
            # complete too early -> refused, resume info tells what is missing
            self.client.put(f"/bridge/uploads/{up['id']}/chunks/0", content=parts[0])
            self.assertEqual(self.client.post(f"/bridge/uploads/{up['id']}/complete").status_code, 422)
            self.assertEqual(self.client.get(f"/bridge/uploads/{up['id']}").json()["received"], [0])
            # bad checksum and wrong length are rejected
            bad = self.client.put(f"/bridge/uploads/{up['id']}/chunks/1", content=parts[1], headers={"X-Chunk-Sha256": "00"})
            self.assertEqual(bad.status_code, 422)
            self.assertEqual(self.client.put(f"/bridge/uploads/{up['id']}/chunks/1", content=b"x").status_code, 422)
            for n in range(len(parts) - 1, 0, -1):
                self.client.put(f"/bridge/uploads/{up['id']}/chunks/{n}", content=parts[n])
            src = self.client.post(f"/bridge/uploads/{up['id']}/complete").json()
            self.assertEqual(src["status"], "queued")
            self.assertNotIn("path", src)
            done = self._wait(src["id"], "parsed")
            self.assertEqual(done["rows"], 20_000)
            self.assertEqual(done["progress"]["rowsDone"], 20_000)
            rows = self.client.get(f"/bridge/sources/{src['id']}/rows?limit=2").json()
            self.assertEqual(rows["total"], 20_000)
            self.assertEqual(rows["rows"][0]["Outlet"], "BANDUNG - Cijerah")
            # same bytes again -> duplicate, not parsed twice
            up2 = self._upload(data, "jual-lagi.txt", 256 * 1024)
            dup = self.client.post(f"/bridge/uploads/{up2['id']}/complete").json()
            self.assertEqual(dup["status"], "duplicate")
            self.assertEqual(dup["duplicateOf"], src["id"])
        # no big-upload campaign was created
        self.assertEqual(self.client.get("/bridge/snapshot").json()["campaigns"], [])

    def test_limits(self) -> None:
        self.assertEqual(self.client.post("/bridge/uploads", json={"filename": "a.pdf", "size": 10}).status_code, 422)
        self.assertEqual(self.client.post("/bridge/uploads", json={"filename": "a.csv", "size": 5 * 1024 ** 4}).status_code, 422)


if __name__ == "__main__":
    unittest.main()
