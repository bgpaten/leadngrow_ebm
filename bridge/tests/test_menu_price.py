"""Daftar harga menu (sheet atau gambar yang di-OCR) masuk rak harga, dan Finance menggabungkannya dengan HPP dari file lain.
Synthetic values only."""
from __future__ import annotations

from bridge.finance import Finance
from bridge.shelves import menu_cols
from bridge.tests.test_research import ResearchBase
from bridge.tests.test_shelves import make_xlsx, workbook


class MenuPriceTest(ResearchBase):
    def setUp(self):
        super().setUp()
        self.ingest("W", "promo.xlsx", workbook())          # Sumbar & Kalsel exist as regions; COGS gives HPP

    def prices(self, sid: str) -> list[tuple]:
        with self.store._lock:
            return self.store._conn.execute("SELECT product, region, hpp, price_inc, online_price FROM price_region "
                                            "WHERE source_id=? ORDER BY region, product", (sid,)).fetchall()

    def test_long_wide_and_file_name_region(self):
        self.ingest("L", "harga.xlsx", make_xlsx({"Harga": [(1, ["Nama Menu", "Wilayah", "Harga Jual", "Harga Online"]),
                                                           (2, ["Menu Contoh A", "Sumbar", 20000, 23000]),
                                                           (3, ["Menu Contoh B", "Kalsel", 15000, None])]}))
        self.assertEqual(self.prices("L"), [("Menu Contoh B", "Kalsel", None, 15000.0, None),
                                            ("Menu Contoh A", "Sumbar", None, 20000.0, 23000.0)])
        self.ingest("X", "harga.xlsx", make_xlsx({"Semua": [(1, ["Menu", "Sumbar", "Kalsel"]), (2, ["Menu Contoh C", 18000, 17500])]}))
        self.assertEqual([(p, r, inc) for p, r, _, inc, _ in self.prices("X")],
                         [("Menu Contoh C", "Kalsel", 17500.0), ("Menu Contoh C", "Sumbar", 18000.0)])
        self.ingest("F", "Harga Menu Sumbar.xlsx", make_xlsx({"Sheet1": [(1, ["Produk", "Harga"]), (2, ["Menu Contoh D", 9000])]}))
        self.assertEqual([(p, r) for p, r, *_ in self.prices("F")], [("Menu Contoh D", "Sumbar")])
        src = self.store.get_source("F")
        self.assertEqual(src["classification"][0]["type"], "menu_price")

    def test_ocr_rows_and_finance_joins_hpp_with_newer_price(self):
        cols = ["Menu", "Harga"]
        self.assertTrue(menu_cols(cols))
        from bridge.sources import Sources
        srcs = Sources(self.store, None, self._noop)  # type: ignore[arg-type]
        srcs.shelver = self.bd.shelver
        self.store.save_source({"id": "IMG", "type": "file", "name": "menu kalsel.jpg", "status": "parsed"})
        out = srcs._ocr_prices("IMG", "menu kalsel.jpg", [{"Menu": "Rani 1 TA", "Harga": "Rp 19.000"}], cols, "")
        self.assertEqual(out["shelfSummary"]["price_region"], 1)
        fin = Finance(self.store, self._noop, self.rs, self.rd)
        got = fin._prices("Kalsel")
        p = next(v for k, v in got.items() if v[0] == "Rani 1 TA")
        self.assertEqual((p[1], p[2]), (9007.01, 19000.0))        # HPP from the COGS sheet, price from the menu picture

    async def _noop(self, ev):
        return None


class PosProductMasterTest(MenuPriceTest):
    """POS product master export ('PRODUK - MULTI JUAL (WILAYAH)'): synthetic rows in the same layout."""
    HDR = ["No.", "Kode", "Brand", "Produk", "Varian", "Harga Beli", "Harga Jual Normal", "Harga Jual GoFood",
           "Harga Jual GrabFood", "Harga Jual 4", "Harga Jual 6", "Kategori"]

    def test_pos_layout_channels_variants_and_take_away(self):
        from bridge.shelves import menu_cols
        lay = menu_cols(self.HDR)
        self.assertEqual((lay["price"], lay["online"]), ("Harga Jual Normal", "Harga Jual GoFood"))   # never 'Harga Beli'
        rows = [(1, self.HDR),
                (2, ["1", "", "D'BESTO", "Menu Contoh", "Lv1", 0, 16000, 0, 0, 0, 0, "MAKANAN"]),
                (3, ["2", "", "D'BESTO", "Menu Contoh", "Lv2", 0, 16000, 0, 0, 0, 0, "MAKANAN"]),
                (4, ["3", "", "D'BESTO", "Menu Contoh TA", "Lv1", 0, 16000, 24000, 24500, 25000, 0, "MAKANAN"]),
                (5, ["4", "", "D'BESTO", "Rani 1 TA", "", 0, 15000, 21000, 21000, 0, 0, "MAKANAN"]),
                (6, ["5", "", "D'BESTO", "Tidak Dijual", "", 0, 0, 0, 0, 0, 0, "LAIN"])]
        self.ingest("POS", "PRODUK - MULTI JUAL (KALSEL).xlsx", make_xlsx({"Produk": rows}))
        got = {p: (inc, onl) for p, r, _, inc, onl in self.prices("POS")}
        self.assertEqual(got, {"Menu Contoh": (16000.0, None), "Menu Contoh TA": (16000.0, 24000.0), "Rani 1 TA": (15000.0, 21000.0)})
        with self.store._lock:
            ch = self.store._conn.execute("SELECT product, channel, price FROM price_channel WHERE source_id='POS' "
                                          "ORDER BY product, channel").fetchall()
            cat = self.store._conn.execute("SELECT category FROM master_product WHERE name='Rani 1 TA'").fetchone()
        self.assertIn(("Menu Contoh TA", "shopeefood", 25000.0), ch)                   # POS 'Harga Jual 4' = ShopeeFood
        self.assertIn(("Rani 1 TA", "gofood", 21000.0), ch)
        self.assertNotIn("Harga Jual 6", {c for _, c, _ in ch})                        # empty column -> nothing
        self.assertEqual(cat, ("MAKANAN",))
        warns = self.store.get_source("POS")["classification"][0]["warnings"]
        self.assertFalse(any("Harga Jual 4" in w for w in warns))                     # named now, no warning
        from bridge.shelves import channel_name
        self.assertEqual([channel_name(c) for c in ("Harga Jual 5", "Harga Jual 7", "Harga Jual GrabFood")],
                         ["online lain", "Harga Jual 7", "grabfood"])
        # take-away SKU without its own HPP uses the dine-in item's HPP (COGS Kalsel has 'Rani 1 TA' itself)
        fin = Finance(self.store, self._noop, self.rs, self.rd)
        self.assertEqual(fin._prices("Kalsel")["RANI 1 TA"][1:3], (9007.01, 15000.0))


class XlsReaderTest(MenuPriceTest):
    def test_rk_and_sst_continue(self):
        import struct
        from bridge.xlsread import _rk, _sst
        self.assertEqual(_rk((12345 << 2) | 2), 12345.0)
        self.assertEqual(_rk((1950 << 2) | 3), 19.5)                     # integer / 100
        # one SST string whose characters continue in a CONTINUE record (with a fresh option byte)
        head = struct.pack("<II", 1, 1) + struct.pack("<HB", 10, 0) + b"Harga"
        self.assertEqual(_sst([head, b"\x00" + b" Jual"]), ["Harga Jual"])


class FakeHermes:
    enabled = True

    def __init__(self, answers):
        self.answers, self.prompts = answers, []

    async def run(self, prompt, instructions="", agent=None):
        import json as _j
        self.prompts.append(prompt)
        sheet = prompt.split("Sheet: ", 1)[1].split("\n", 1)[0]
        return _j.dumps(self.answers[sheet])


class LibrarianTest(MenuPriceTest):
    def test_model_files_unfamiliar_sheet_rules_check_it(self):
        import asyncio
        from bridge.librarian import Librarian
        odd = [(1, ["DAFTAR HARGA RESTO"]), (2, ["update nov"]),
               (3, ["Nama Barang", "Hrg Dine In", "Hrg Ojol", "Ket"]),
               (4, ["Menu Contoh E", 21000, 26000, ""]), (5, ["Menu Contoh F", 0, 18000, "online saja"])]
        pnlish = [(1, ["Bulan", "Pendapatan"]), (2, ["2026-11", 100])]
        scratch = [(3, [None, None, 0]), (4, [None, None, 14500])]
        self.ingest("ODD", "harga (SUMBAR KALSEL).xlsx", make_xlsx({"Harga": odd, "Laba": pnlish, "Sheet1": scratch}))
        cls = {c["sheet"]: c["type"] for c in self.store.get_source("ODD")["classification"]}
        self.assertEqual(cls["Harga"], "unknown")                                  # the rules alone do not know it
        fake = FakeHermes({
            "Harga": {"type": "menu_price", "headerRow": 3, "regions": ["Sumbar", "Kalsel", "Atlantis"],
                      "columns": {"Nama Barang": "Produk", "Hrg Dine In": "Harga Jual Normal", "Hrg Ojol": "Harga Online",
                                  "Kolom Fiktif": "Kategori"}, "reason": "daftar harga menu"},
            "Laba": {"type": "pnl", "headerRow": 1, "columns": {"Pendapatan": "Omset"}, "reason": "laba rugi"}})
        lib = Librarian(self.store, fake, self._noop, self.bd, self.bd.shelver)
        self.bd.librarian = lib
        asyncio.run(self.bd._after_job("ODD"))
        src = self.store.get_source("ODD")
        res = {c["sheet"]: c for c in src["classification"]}
        self.assertEqual(res["Harga"]["type"], "menu_price")
        self.assertEqual(res["Harga"]["ai"]["regions"], ["Sumbar", "Kalsel"])      # 'Atlantis' is not in the file name
        self.assertNotIn("Kolom Fiktif", res["Harga"]["ai"]["aliases"])            # columns that do not exist are ignored
        got = sorted((p, r, inc, onl) for p, r, _, inc, onl in self.prices("ODD"))
        self.assertEqual(got, [("Menu Contoh E", "Kalsel", 21000.0, 26000.0), ("Menu Contoh E", "Sumbar", 21000.0, 26000.0)])
        self.assertEqual(res["Laba"]["type"], "unknown")                           # model's pnl claim fails the rules check
        self.assertTrue(res["Laba"]["ai"]["rejected"])
        self.assertEqual(res["Sheet1"]["type"], "skip")                            # scratch sheet: no model call needed
        self.assertEqual(len(fake.prompts), 2)

    def test_multi_region_file_name_without_model(self):
        self.ingest("MR", "PRODUK - MULTI JUAL (SUMBAR KALSEL ).xlsx",
                    make_xlsx({"Produk": [(1, ["Produk", "Harga Jual Normal"]), (2, ["Menu Contoh G", 12000])]}))
        self.assertEqual(sorted(r for _, r, *_ in self.prices("MR")), ["Kalsel", "Sumbar"])
