"""Pictures are read by a vision model directly (the Hermes profile has no vision tool): OCR of a menu photo, and the
logo / product photos cut out of an example design for later materials."""
from __future__ import annotations

import asyncio
import base64
import io
import json
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from bridge.db import Store
from bridge.design import Design, _clear_plain_background
from bridge.hermes import Hermes
from bridge.vision import Vision


class FakeVision:
    enabled = True

    def __init__(self, answer: dict):
        self.answer, self.calls = answer, []

    async def ask_json(self, path, prompt, max_tokens=4000):
        self.calls.append((str(path), prompt))
        return self.answer


def example_design(path: Path) -> None:
    """White poster: a red 'logo' square top-left, a brown 'product' block in the middle."""
    im = Image.new("RGB", (400, 400), "white")
    for x in range(20, 100):
        for y in range(20, 100):
            im.putpixel((x, y), (200, 20, 30))
    for x in range(140, 300):
        for y in range(160, 320):
            im.putpixel((x, y), (150, 90, 40))
    im.save(path)


class DesignAssetTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.store = Store(self.tmp / "t.db")
        self.events: list[dict] = []

        async def emit(e):
            self.events.append(e)
        self.d = Design(self.store, Hermes("", "", enabled=False), emit, research=None, files_dir=self.tmp / "design")
        self.ref = {"id": "SRC-AAA111", "name": "promo-natal.png", "designRole": "contoh", "path": str(self.tmp / "promo.png")}
        example_design(Path(self.ref["path"]))

    def tearDown(self):
        self.store.close()

    def test_cut_logo_and_product(self):
        self.d.vision = FakeVision({"elements": [
            {"type": "logo", "label": "D'Besto", "box": [0.04, 0.04, 0.26, 0.26]},
            {"type": "produk", "label": "Ayam Geprek", "box": [0.33, 0.38, 0.77, 0.82]},
            {"type": "teks", "label": "harga", "box": [0, 0.9, 1, 1]},          # text is never kept
            {"type": "produk", "label": "terlalu kecil", "box": [0.5, 0.5, 0.51, 0.51]},
        ]})
        made = asyncio.run(self.d.extract_assets(self.ref))
        self.assertEqual([(a["type"], a["label"]) for a in made], [("logo", "D'Besto"), ("produk", "Ayam Geprek")])
        logo = Image.open(self.d.asset_file(made[0]["file"]))
        self.assertEqual(logo.getpixel((0, 0))[3], 0)                         # white backdrop made transparent
        self.assertEqual(self.d.pick("produk", "Promo Ayam Geprek Natal")["label"], "Ayam Geprek")
        self.assertEqual(asyncio.run(self.d.extract_assets(self.ref)), [])  # already cut: not again
        self.d.edit_asset(made[1]["id"], {"label": "Geprek Level 3", "type": "produk"})
        self.assertEqual(self.d.assets()[1]["label"], "Geprek Level 3")
        self.d.edit_asset(made[1]["id"], {"delete": True})
        self.assertEqual(len(self.d.assets()), 1)

    def test_logo_file_is_the_logo_without_vision(self):
        ref = {**self.ref, "id": "SRC-LOGO01", "designRole": "logo", "name": "logo-dbesto.png"}
        made = asyncio.run(self.d.extract_assets(ref))
        self.assertEqual(made[0]["type"], "logo")

    def test_busy_background_kept(self):
        im = Image.new("RGBA", (50, 50), (255, 255, 255, 255))
        im.putpixel((49, 49), (0, 0, 0, 255))
        self.assertEqual(_clear_plain_background(im).getpixel((0, 0))[3], 255)


class DesignFromDataCenterTest(DesignAssetTest):
    """Every picture comes in through Pusat Data: untagged pictures become design references, the style and the asset
    library catch up by themselves, and the Bos' own choice is never overwritten."""

    def test_pictures_in_data_center_teach_the_desainer(self):
        self.store.save_source({"id": "SRC-AAA111", "type": "file", "name": "promo-natal.png", "kind": "table",
                                "path": self.ref["path"], "note": "Flyer promo natal"})
        self.store.save_source({"id": "SRC-XLS001", "type": "file", "name": "penjualan.xlsx", "path": str(self.tmp / "x.xlsx")})
        self.assertEqual(self.d.auto_tag(), 1)                                   # only the picture
        self.assertEqual(self.store.get_source("SRC-AAA111")["designRole"], "contoh")
        self.assertTrue(self.d.stale())
        self.d.vision = FakeVision({"summary": "Poster merah putih", "elements": [
            {"type": "logo", "label": "D'Besto", "box": [0.04, 0.04, 0.26, 0.26]}]})
        asyncio.run(self.d.refs_changed())
        self.assertTrue(self.d.style()["ok"])
        self.assertEqual(self.d.style()["summary"], "Poster merah putih")
        self.assertEqual([a["type"] for a in self.d.assets()], ["logo"])
        self.assertFalse(self.d.stale())
        # the Bos says "not a design": stays off, and its cut-outs go with it
        self.d.set_role("SRC-AAA111", None)
        self.assertEqual(self.d.auto_tag(), 0)
        asyncio.run(self.d.refs_changed())
        self.assertEqual(self.d.assets(), [])
        self.assertFalse(self.d.style()["ok"])


class OcrVisionTest(unittest.TestCase):
    def test_menu_photo_read_by_vision_model(self):
        from fastapi.testclient import TestClient
        from bridge.app import create_app
        from bridge.config import Settings
        with tempfile.TemporaryDirectory() as tmp:
            s = Settings(hermes_enabled=False, db_path=Path(tmp) / "t.db", stage_delay=0, scheduler_enabled=False)
            app = create_app(s)
            with TestClient(app) as c:
                fake = FakeVision({"columns": ["Produk", "Harga"], "rows": [{"Produk": "Ayam Geprek", "Harga": "15000"},
                                                                            {"Produk": "Es Teh", "Harga": "5000"}],
                                   "summary": "Daftar menu"})
                app.state.vision = app.state.sources.vision = fake
                buf = io.BytesIO()
                Image.new("RGB", (60, 60), "white").save(buf, "PNG")
                src = c.post("/bridge/sources/upload", json={"filename": "menu.png", "mime": "image/png",
                                                             "contentBase64": base64.b64encode(buf.getvalue()).decode()}).json()
                for _ in range(200):
                    cur = c.get("/bridge/snapshot").json()["sources"]
                    got = next(x for x in cur if x["id"] == src["id"])
                    if got["status"] != "extracting":
                        break
                    asyncio.run(asyncio.sleep(0.02))
                self.assertEqual(got["status"], "parsed")
                self.assertEqual(got["rows"], 2)
                self.assertEqual(got.get("ocrBy"), "vision")
                self.assertEqual(got.get("designRole"), "contoh")              # a picture also teaches the Desainer
                self.assertTrue(fake.calls)
                # the Bos changes the role by hand in Pusat Data: saved, answered OK, marked as the Bos' choice
                r = c.put(f"/bridge/sources/{src['id']}/design-role", json={"role": "logo"})
                self.assertEqual(r.status_code, 200, r.text)
                got = next(x for x in c.get("/bridge/snapshot").json()["sources"] if x["id"] == src["id"])
                self.assertEqual((got["designRole"], got["designRoleBy"]), ("logo", "bos"))
                # a receipt photo: the vision model says it is no design, so the Desainer leaves it alone
                fake.answer = {**fake.answer, "design": "bukan"}
                src = c.post("/bridge/sources/upload", json={"filename": "nota.png", "mime": "image/png",
                                                             "contentBase64": base64.b64encode(buf.getvalue()).decode()}).json()
                for _ in range(200):
                    got = next(x for x in c.get("/bridge/snapshot").json()["sources"] if x["id"] == src["id"])
                    if got["status"] != "extracting":
                        break
                    asyncio.run(asyncio.sleep(0.02))
                self.assertIsNone(got.get("designRole"))


class VisionClientTest(unittest.TestCase):
    def test_disabled_without_config(self):
        v = Vision("", "", "")
        self.assertFalse(v.enabled)
        from bridge.vision import VisionError
        with self.assertRaises(VisionError):
            asyncio.run(v.ask("x.png", "hi"))
