"""M6d: house style learned from company designs in the archive + banners per campaign (exact text, AI hero optional)."""
from __future__ import annotations

import asyncio
import base64
import io
import json
import re
import unittest

from PIL import Image

from bridge.design import Design, compose_svg, palette, roles_of
from bridge.finance import Finance
from bridge.tests.test_finance import FinanceTest


def png(colors: list[tuple[tuple[int, int, int], float]], size=(200, 200)) -> bytes:
    """Vertical bands of colours with the given shares."""
    im = Image.new("RGB", size, colors[0][0])
    x = 0
    for rgb, share in colors:
        w = int(size[0] * share)
        im.paste(rgb, (x, 0, x + w, size[1]))
        x += w
    buf = io.BytesIO()
    im.save(buf, format="PNG")
    return buf.getvalue()


RED, YELLOW, WHITE = (200, 20, 30), (250, 200, 20), (255, 255, 255)


class FakeHermes:
    enabled = True

    def __init__(self, image_ok: bool = True):
        self.image_ok = image_ok
        self.calls: list[str] = []

    async def run(self, prompt, instructions="", on_event=None, session_id=None, agent=None):
        self.calls.append(prompt)
        if "image_generate" in prompt:
            if not self.image_ok:
                return json.dumps({"image": None, "error": "image provider not configured"})
            uri = "data:image/png;base64," + base64.b64encode(png([((120, 80, 40), 1.0)], (64, 64))).decode()
            return json.dumps({"image": uri})
        return json.dumps({"summary": "Merah-kuning cerah", "typography": "sans tebal", "font_css": "Poppins, sans-serif",
                           "layout": "foto besar di atas, harga di kiri bawah", "motifs": "garis diagonal",
                           "tone": "ceria", "imagery": "foto ayam close-up"})


class HelpersTest(unittest.TestCase):
    def test_palette_and_roles(self):
        import tempfile
        from pathlib import Path
        d = Path(tempfile.mkdtemp())
        (d / "a.png").write_bytes(png([(RED, 0.6), (YELLOW, 0.3), (WHITE, 0.1)]))
        pal = palette([str(d / "a.png")])
        self.assertGreaterEqual(len(pal), 3)
        self.assertGreater(pal[0]["share"], 50)
        roles = roles_of({"palette": pal})
        r, g, b = (int(roles["bg"][i:i + 2], 16) for i in (1, 3, 5))
        self.assertTrue(r > 150 and g < 80, roles)                        # brand = the red
        r, g, b = (int(roles["accent"][i:i + 2], 16) for i in (1, 3, 5))
        self.assertTrue(r > 200 and g > 150, roles)                       # accent = the yellow

    def test_svg_text_is_exact(self):
        c = {"name": "Balik Lagi Gajian: Dada TA + Paha <Atas>", "moment": "Gajian", "region": "Sumbar",
             "actionDate": "2027-01-25", "endDate": "2027-01-31", "outlets": {"count": 38},
             "skus": [{"product": "Dada TA"}, {"product": "Paha <Atas> TA"}],
             "finance": {"package": {"price": 19000, "normalPrice": 26000, "savingPct": 26.9, "finalPrice": 18500,
                                     "finalSavingPct": 28.8}}}
        svg = compose_svg("feed", c, {"palette": [{"hex": "#c8141e"}, {"hex": "#fac814"}]}, None, None)
        self.assertIn("Rp18.500", svg)                                    # Bos final price wins
        self.assertIn("Rp26.000", svg)
        self.assertIn("Hemat 29%", svg)
        self.assertIn("25 Jan 2027 – 31 Jan 2027", svg)
        self.assertIn("Berlaku di 38 outlet Sumbar", svg)
        self.assertIn("&lt;Atas&gt;", svg)                                # escaped
        self.assertIn("tanpa gambar AI", svg)
        self.assertNotIn("<script", svg)
        story = compose_svg("story", c, {"palette": []}, "data:image/png;base64,AAAA", None)
        self.assertIn('height="1920"', story)
        self.assertNotIn("tanpa gambar AI", story)


class DesignFlowTest(FinanceTest):
    """Plan -> Finance -> campaigns waiting for the Bos -> Design."""

    def setUp(self):
        super().setUp()
        self.hermes = FakeHermes()
        self.design = Design(self.store, self.hermes, self.events_emit, self.rs, self.tmp / "design")
        self.fin.design = self.rd.design = self.design

    # the inherited FinanceTest tests also run here, now with Design attached — they must still pass

    def add_ref(self, sid: str, role: str, data: bytes) -> None:
        p = self.tmp / f"{sid}.png"
        p.write_bytes(data)
        self.store.save_source({"id": sid, "type": "file", "name": f"{sid}.png", "kind": "design", "status": "design_ref",
                                "designRole": role, "path": str(p)})

    def go(self, coro_fn):
        async def run():
            await coro_fn()
            await self.design.wait_idle()
        asyncio.run(run())

    def test_no_reference_means_request_not_banner(self):
        self.ready()
        self.plan()
        p = self.rs.plans()[0]
        self.go(lambda: self.design.ensure(p["id"], set()))
        c = next(x for x in self.rs.plans()[0]["campaigns"] if x["status"] == "menunggu_bos")
        self.assertEqual(c["design"]["status"], "menunggu_referensi")
        st = self.rd.evaluate()
        self.assertIn("*:design", {x["id"] for x in st["requests"] if x["status"] == "open"})

    def test_banners_from_learned_style(self):
        self.ready()
        self.plan()
        self.add_ref("REF1", "contoh", png([(RED, 0.6), (YELLOW, 0.3), (WHITE, 0.1)]))
        self.add_ref("LOGO", "logo", png([(WHITE, 1.0)], (80, 40)))
        self.go(self.design.refs_changed)
        style = self.design.style()
        self.assertTrue(style["ok"])
        self.assertEqual(style["source"], "palette + hermes vision")
        self.assertEqual(style["font"], "Poppins, sans-serif")
        c = next(x for x in self.rs.plans()[0]["campaigns"] if x["status"] == "menunggu_bos")
        d = c["design"]
        self.assertEqual(d["status"], "siap")
        self.assertEqual(d["source"], "gambar AI + layout")
        self.assertEqual(sorted(a["format"] for a in d["assets"]), ["feed", "story"])
        svg = self.design.file(c["id"], "feed.svg").read_text(encoding="utf-8")
        self.assertIn("Rp19.000", svg)
        self.assertIn('href="data:image/png;base64,', svg)               # hero + logo embedded
        self.assertNotIn("tanpa gambar AI", svg)
        self.assertTrue(any("image_generate" in p and "TANPA teks" in p for p in self.hermes.calls))
        n_img = sum("image_generate" in p for p in self.hermes.calls)
        # Bos approves with his own price: banner re-composed, no new AI image
        self.go(lambda: self.fin.decide(c["id"], "approve", "", price=18500))
        svg = self.design.file(c["id"], "feed.svg").read_text(encoding="utf-8")
        self.assertIn("Rp18.500", svg)
        self.assertEqual(sum("image_generate" in p for p in self.hermes.calls), n_img)
        st = self.rd.evaluate()
        self.assertNotIn("*:design", {x["id"] for x in st["requests"] if x["status"] == "open"})

    def test_without_image_provider_layout_draft(self):
        self.design.hermes = FakeHermes(image_ok=False)
        self.ready()
        self.plan()
        self.add_ref("REF1", "contoh", png([(RED, 0.7), (YELLOW, 0.3)]))
        self.go(self.design.refs_changed)
        c = next(x for x in self.rs.plans()[0]["campaigns"] if x["status"] == "menunggu_bos")
        self.assertEqual(c["design"]["source"], "layout (tanpa gambar AI)")
        self.assertIn("image provider not configured", c["design"]["hero"]["error"])
        self.assertIn("tanpa gambar AI", self.design.file(c["id"], "story.svg").read_text(encoding="utf-8"))

    def test_file_names_are_sanitised(self):
        self.assertIsNone(self.design.file("../x", "feed.svg"))
        self.assertIsNone(self.design.file("ABC", "../../t.db"))
        with self.assertRaises(KeyError):
            self.design.set_role("NOPE", "contoh")
        self.add_ref("R", "contoh", png([(RED, 1.0)]))
        with self.assertRaises(ValueError):
            self.design.set_role("R", "bos")


if __name__ == "__main__":
    unittest.main()
