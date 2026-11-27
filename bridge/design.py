"""M6d — Desain: gaya dipelajari dari desain perusahaan di arsip, lalu banner per kampanye (feed 1:1, story 9:16).

Spec §4 T7: no reference -> Data Request, no banner. With references:
  1. Gaya (style) — learned, not invented:
       palette   dominant colours measured from the reference images (Pillow, deterministic)
       look      Hermes vision (`vision_analyze`) describes typography, layout, motifs, tone (optional)
  2. Banner — composed by the bridge as SVG so the TEXT IS ALWAYS EXACT (name, SKUs, harga promo, harga normal,
     periode, outlet). AI image models render prices badly, so AI is only asked for the hero picture:
       hero      Hermes `image_generate` (needs an image provider configured in Hermes) with a prompt built from
                 the learned style + the campaign's products; no text in the picture
       layout    brand colours + logo + text; without an AI hero the banner is a clearly labelled layout draft
  Runs when a campaign reaches `menunggu_bos` (the Bos reviews strategy + finance + design together, spec §3) and is
  re-composed with the Bos's final price after approval (no new AI call).
"""
from __future__ import annotations

import asyncio
import base64
import colorsys
import html
import io
import logging
import re
import time
from pathlib import Path
from typing import Any, Awaitable, Callable

import httpx

from .db import Store
from .hermes import Hermes, HermesError, extract_json
from .readiness import fmt_date, short

log = logging.getLogger("bridge.design")
Emit = Callable[[dict[str, Any]], Awaitable[None]]

ROLES = {"contoh", "logo"}
FORMATS = {"feed": (1080, 1080, "1:1", "square"), "story": (1080, 1920, "9:16", "portrait")}
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".webp"}
MAX_VISION = 4
DEFAULT_FONT = "Poppins, 'Segoe UI', Arial, sans-serif"

try:  # Pillow measures the palette; without it the palette comes from Hermes only
    from PIL import Image
except ImportError:  # pragma: no cover
    Image = None  # type: ignore[assignment]


def hexc(rgb: tuple[int, int, int]) -> str:
    return "#{:02x}{:02x}{:02x}".format(*rgb)


def luminance(hex_: str) -> float:
    r, g, b = (int(hex_[i:i + 2], 16) / 255 for i in (1, 3, 5))
    f = lambda c: c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4  # noqa: E731
    return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b)


def ink_on(bg: str) -> str:
    return "#111111" if luminance(bg) > 0.4 else "#ffffff"


def palette(paths: list[str], n: int = 6) -> list[dict[str, Any]]:
    """Dominant colours across the reference images, most used first (share in %)."""
    if Image is None:
        return []
    counts: dict[tuple[int, int, int], int] = {}
    for p in paths:
        try:
            with Image.open(p) as im:
                im = im.convert("RGB")
                im.thumbnail((160, 160))
                q = im.quantize(colors=8, method=Image.Quantize.MEDIANCUT)
                pal = q.getpalette() or []
                for cnt, idx in q.getcolors() or []:
                    rgb = tuple(pal[idx * 3: idx * 3 + 3])
                    key = tuple(min(255, round(c / 24) * 24) for c in rgb)   # merge near-identical shades
                    counts[key] = counts.get(key, 0) + cnt
        except (OSError, ValueError) as exc:
            log.warning("palette %s: %s", p, exc)
    total = sum(counts.values()) or 1
    out = []
    for rgb, cnt in sorted(counts.items(), key=lambda kv: -kv[1]):
        h = hexc(rgb)
        if any(abs(luminance(h) - luminance(o["hex"])) < 0.02 and _hue_close(h, o["hex"]) for o in out):
            continue
        out.append({"hex": h, "share": round(cnt / total * 100, 1)})
        if len(out) >= n:
            break
    return out


def _hue_close(a: str, b: str) -> bool:
    ha = colorsys.rgb_to_hsv(*(int(a[i:i + 2], 16) / 255 for i in (1, 3, 5)))
    hb = colorsys.rgb_to_hsv(*(int(b[i:i + 2], 16) / 255 for i in (1, 3, 5)))
    return abs(ha[0] - hb[0]) < 0.05 and abs(ha[1] - hb[1]) < 0.15


def roles_of(style: dict[str, Any]) -> dict[str, str]:
    """Pick background / accent / ink from the learned palette: the most used saturated colour is the brand
    colour, the next contrasting one the accent."""
    pal = [p["hex"] for p in style.get("palette") or []] or ["#b91c1c", "#facc15"]

    def sat(h: str) -> float:
        return colorsys.rgb_to_hsv(*(int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)))[1]
    brand = next((h for h in pal if sat(h) > 0.35), pal[0])
    accent = next((h for h in pal if h != brand and sat(h) > 0.35 and abs(luminance(h) - luminance(brand)) > 0.15),
                  next((h for h in pal if h != brand), "#ffffff"))
    return {"bg": brand, "accent": accent, "ink": ink_on(brand), "accentInk": ink_on(accent)}


def wrap(text: str, width: int) -> list[str]:
    words, lines, cur = text.split(), [], ""
    for w in words:
        if len(cur) + len(w) + 1 > width and cur:
            lines.append(cur)
            cur = w
        else:
            cur = f"{cur} {w}".strip()
    if cur:
        lines.append(cur)
    return lines


def rp(v: float | None) -> str:
    return "Rp" + f"{round(v or 0):,}".replace(",", ".")


def compose_svg(fmt: str, c: dict[str, Any], style: dict[str, Any], hero_uri: str | None,
                logo_uri: str | None) -> str:
    """The banner. All text comes from the campaign/finance data — exact prices, never AI-drawn."""
    w, h, _, _ = FORMATS[fmt]
    col = roles_of(style)
    font = html.escape(style.get("font") or DEFAULT_FONT, quote=True)
    pkg = (c.get("finance") or {}).get("package") or {}
    price = pkg.get("finalPrice") or pkg.get("price")
    normal = pkg.get("normalPrice")
    saving = pkg.get("finalSavingPct") if pkg.get("finalPrice") else pkg.get("savingPct")
    e = lambda s: html.escape(str(s), quote=True)  # noqa: E731
    # name = "Konsep: SKU + SKU" (Strategi template) -> the concept is the headline, SKUs get their own line
    title = c.get("name", "").split(":", 1)[0].strip() or c.get("moment", "")
    kicker = f"Promo {c.get('region', '')}".strip()
    skus = " + ".join(short(s["product"]) for s in c.get("skus") or [])
    period = f"{fmt_date(c.get('actionDate'))} – {fmt_date(c.get('endDate'))}"
    where = (f"Berlaku di {c['outlets']['count']} outlet {c['region']}" if c.get("outlets") else c.get("region", ""))
    story = fmt == "story"
    pad = 72
    hero_h = int(h * (0.52 if story else 0.46))
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" '
             f'font-family="{font}">',
             f'<rect width="{w}" height="{h}" fill="{col["bg"]}"/>']
    if hero_uri:
        parts += [f'<image href="{hero_uri}" x="0" y="0" width="{w}" height="{hero_h}" preserveAspectRatio="xMidYMid slice"/>',
                  '<defs><linearGradient id="fade" x1="0" y1="0" x2="0" y2="1">'
                  f'<stop offset="0.55" stop-color="{col["bg"]}" stop-opacity="0"/>'
                  f'<stop offset="1" stop-color="{col["bg"]}" stop-opacity="1"/></linearGradient></defs>',
                  f'<rect x="0" y="0" width="{w}" height="{hero_h}" fill="url(#fade)"/>']
    else:
        parts.append(f'<circle cx="{w - 120}" cy="{int(hero_h * 0.45)}" r="{int(hero_h * 0.42)}" fill="{col["accent"]}" '
                     'fill-opacity="0.18"/>')
    if logo_uri:
        parts.append(f'<image href="{logo_uri}" x="{pad}" y="{pad - 16}" width="200" height="120" '
                     'preserveAspectRatio="xMinYMin meet"/>')
    y = hero_h + (90 if story else 70)
    if not hero_uri:
        y = int(h * (0.30 if story else 0.26))
    parts.append(f'<text x="{pad}" y="{y}" font-size="{40 if story else 34}" font-weight="700" fill="{col["accent"]}" '
                 f'letter-spacing="2">{e(kicker.upper())}</text>')
    y += 30
    for line in wrap(title, 20 if story else 22)[:3]:
        y += 84 if story else 72
        parts.append(f'<text x="{pad}" y="{y}" font-size="{80 if story else 68}" font-weight="800" fill="{col["ink"]}">'
                     f'{e(line)}</text>')
    y += 76 if story else 60
    for line in wrap(skus, 34 if story else 40)[:2]:
        parts.append(f'<text x="{pad}" y="{y}" font-size="{40 if story else 34}" fill="{col["ink"]}" '
                     f'fill-opacity="0.9">{e(line)}</text>')
        y += 50
    if price:
        by = y + 20
        bw, bh = (620 if story else 560), (190 if story else 170)
        parts += [f'<rect x="{pad}" y="{by}" width="{bw}" height="{bh}" rx="28" fill="{col["accent"]}"/>',
                  f'<text x="{pad + 36}" y="{by + (125 if story else 112)}" font-size="{108 if story else 96}" '
                  f'font-weight="900" fill="{col["accentInk"]}">{e(rp(price))}</text>']
        if normal and normal > price:
            parts.append(f'<text x="{pad + bw + 30}" y="{by + 70}" font-size="{40 if story else 36}" fill="{col["ink"]}" '
                         f'fill-opacity="0.8" text-decoration="line-through">{e(rp(normal))}</text>')
            if saving:
                parts.append(f'<text x="{pad + bw + 30}" y="{by + 125}" font-size="{40 if story else 36}" font-weight="700" '
                             f'fill="{col["ink"]}">Hemat {e(round(saving))}%</text>')
        y = by + bh
    parts += [f'<text x="{pad}" y="{h - (170 if story else 120)}" font-size="{38 if story else 32}" font-weight="700" '
              f'fill="{col["ink"]}">{e(period)}</text>',
              f'<text x="{pad}" y="{h - (115 if story else 72)}" font-size="{30 if story else 26}" fill="{col["ink"]}" '
              f'fill-opacity="0.85">{e(where)}</text>']
    if not hero_uri:
        parts.append(f'<text x="{w - pad}" y="{h - 30}" font-size="20" text-anchor="end" fill="{col["ink"]}" '
                     'fill-opacity="0.6">draf layout · tanpa gambar AI</text>')
    parts.append("</svg>")
    return "".join(parts)


def data_uri(path: Path, max_px: int = 1080) -> str | None:
    try:
        raw = path.read_bytes()
    except OSError:
        return None
    mime = "image/png"
    if Image is not None:
        try:
            with Image.open(io.BytesIO(raw)) as im:
                im.thumbnail((max_px, max_px))
                buf = io.BytesIO()
                im.save(buf, format="PNG", optimize=True)
                raw = buf.getvalue()
        except OSError:
            mime = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp"}.get(path.suffix.lower(), mime)
    return f"data:{mime};base64,{base64.b64encode(raw).decode()}"


class Design:
    def __init__(self, store: Store, hermes: Hermes, emit: Emit, research: Any, files_dir: Path, settings: Any = None,
                 pipeline: Any = None):
        self.store = store
        self.hermes = hermes
        self.emit = emit
        self.research = research
        self.dir = Path(files_dir)
        self.s = settings
        self.pipeline = pipeline
        self._lock = asyncio.Lock()
        self.tasks: set[asyncio.Task] = set()

    # ------------------------------------------------------------- references
    def refs(self) -> list[dict[str, Any]]:
        return [s for s in self.store.list_sources()
                if s.get("designRole") in ROLES and s.get("path") and Path(s["path"]).suffix.lower() in IMAGE_EXT
                and Path(s["path"]).exists()]

    def style(self) -> dict[str, Any]:
        return self.store.get_setting("designStyle") or {}

    def needs_refs(self) -> bool:
        if any(r["designRole"] == "contoh" for r in self.refs()):
            return False
        return any(c["status"] in ("menunggu_bos", "disetujui") for p in self.research.plans() for c in p["campaigns"])

    def set_role(self, sid: str, role: str | None) -> dict[str, Any]:
        src = self.store.get_source(sid)
        if not src:
            raise KeyError(sid)
        if role is not None and role not in ROLES:
            raise ValueError(f"peran harus salah satu dari {sorted(ROLES)} atau kosong")
        if role and Path(src.get("path") or "").suffix.lower() not in IMAGE_EXT:
            raise ValueError("referensi desain harus gambar (PNG/JPG/WEBP)")
        src["designRole"] = role
        self.store.save_source(src)
        return src

    async def refs_changed(self) -> None:
        """A reference was added/removed/re-tagged: re-learn the style, then refresh banners of open campaigns."""
        await self.learn("refs changed")
        for p in self.research.plans():
            self.schedule(p["id"])

    # ------------------------------------------------------------------ style
    async def learn(self, reason: str = "") -> dict[str, Any]:
        refs = self.refs()
        examples = [r for r in refs if r["designRole"] == "contoh"]
        if not examples:
            st = {"at": time.time(), "ok": False, "reason": "belum ada contoh desain perusahaan di arsip", "refs": []}
            self.store.set_setting("designStyle", st)
            await self.emit({"type": "design.updated", "style": st})
            return st
        if self.pipeline:
            await self.pipeline._agent("desainer", "thinking", None, "style_learn")
        try:
            pal = await asyncio.to_thread(palette, [r["path"] for r in examples])
            look: dict[str, Any] = {}
            src = "palette"
            if self.hermes.enabled:
                look = await self._vision(examples[:MAX_VISION])
                src = "palette + hermes vision" if look else src
            st = {"at": time.time(), "ok": True, "source": src, "palette": pal,
                  "font": look.get("font_css") or None, "typography": look.get("typography"),
                  "layout": look.get("layout"), "motifs": look.get("motifs"), "tone": look.get("tone"),
                  "imagery": look.get("imagery"), "summary": look.get("summary"),
                  "refs": [{"id": r["id"], "name": r["name"], "role": r["designRole"]} for r in refs]}
        finally:
            if self.pipeline:
                await self.pipeline._agent("desainer", "idle", None, None)
        self.store.set_setting("designStyle", st)
        await self.emit({"type": "design.updated", "style": st})
        await self.emit({"type": "log", "tone": "ok", "text": (
            f"desain  gaya perusahaan dipelajari dari {len(examples)} contoh ({src}): "
            + ", ".join(p["hex"] for p in pal[:4]))})
        return st

    async def _vision(self, refs: list[dict[str, Any]]) -> dict[str, Any]:
        paths = "\n".join(f"- {r['path']}" for r in refs)
        prompt = (f"Ini contoh desain promosi perusahaan F&B kami (gambar lokal):\n{paths}\n"
                  "Pelajari gaya visualnya dengan vision_analyze untuk tiap gambar.")
        instructions = (
            "Kamu desainer grafis senior. Panggil vision_analyze untuk setiap path lokal. Jangan mengarang hal yang tidak "
            'terlihat. Balas HANYA JSON: {"summary": "2 kalimat", "typography": "jenis huruf yang terlihat", '
            '"font_css": "font-family CSS terdekat yang umum, mis. \\"Poppins, sans-serif\\"", "layout": "komposisi", '
            '"motifs": "elemen grafis berulang", "tone": "nada pesan", "imagery": "gaya foto/ilustrasi makanan"}.')
        try:
            out = await self.hermes.run(prompt, instructions)
        except HermesError as exc:
            await self.emit({"type": "log", "tone": "warn", "text": f"desain  vision gagal, gaya dari palet saja ({exc})"})
            return {}
        data = extract_json(out) or {}
        return {k: str(v)[:400] for k, v in data.items() if isinstance(v, (str, int, float)) and str(v).strip()}

    # ---------------------------------------------------------------- banners
    def schedule(self, plan_id: str, force_ids: set[str] | None = None) -> None:
        t = asyncio.get_running_loop().create_task(self.ensure(plan_id, force_ids or set()))
        self.tasks.add(t)
        t.add_done_callback(self.tasks.discard)

    async def wait_idle(self) -> None:
        while self.tasks:
            await asyncio.gather(*list(self.tasks), return_exceptions=True)

    async def ensure(self, plan_id: str, force_ids: set[str]) -> None:
        """Design campaigns waiting for the Bos (or approved) that have no banner for the current style yet."""
        async with self._lock:
            plan = self.research.get(plan_id)
            if not plan or plan["status"] != "active":
                return
            style = self.style()
            if style.get("ok") is None and self.refs():
                style = await self.learn("first campaign")
            made: dict[str, dict[str, Any]] = {}
            for c in plan["campaigns"]:
                if c["status"] not in ("menunggu_bos", "disetujui"):
                    continue
                d = c.get("design") or {}
                fresh = d.get("styleAt") == style.get("at") and d.get("price") == self._price(c)
                if fresh and c["id"] not in force_ids:
                    continue
                if not style.get("ok"):
                    if d.get("status") != "menunggu_referensi":
                        made[c["id"]] = {"status": "menunggu_referensi", "at": time.time(),
                                         "note": "Belum ada contoh desain perusahaan di arsip — unggah di Studio Desain."}
                    continue
                reuse = c["id"] not in force_ids and d.get("styleAt") == style.get("at")
                made[c["id"]] = await self._make(c, style, d.get("hero") if reuse else None)
            if not made:
                return

            def apply(p: dict[str, Any]) -> None:       # only the design field; status/decision stay current
                for c in p["campaigns"]:
                    if c["id"] in made:
                        c["design"] = made[c["id"]]
            plan, _ = await asyncio.to_thread(self.research.patch, plan_id, apply)
            if not plan:
                return
            stale = [c["id"] for c in plan["campaigns"] if c["id"] in made and c.get("design", {}).get("status") == "siap"
                     and c["design"].get("price") != self._price(c)]
        await self.emit({"type": "plan.updated", "plan": plan})
        if stale:                                        # price changed while composing (Bos decided): redo text
            self.schedule(plan_id)

    @staticmethod
    def _price(c: dict[str, Any]) -> float | None:
        pkg = (c.get("finance") or {}).get("package") or {}
        return pkg.get("finalPrice") or pkg.get("price")

    async def _make(self, c: dict[str, Any], style: dict[str, Any], hero: dict[str, Any] | None) -> dict[str, Any]:
        out_dir = self.dir / c["id"]
        out_dir.mkdir(parents=True, exist_ok=True)
        await self.emit({"type": "archive.fetch", "agentId": "desainer", "what": "contoh desain & logo"})
        if self.pipeline:
            await self.pipeline._agent("desainer", "working", None, "generate_asset")
        try:
            if hero is None:
                hero = await self._hero(c, style, out_dir)
            logo = next((r for r in self.refs() if r["designRole"] == "logo"), None)
            logo_uri = await asyncio.to_thread(data_uri, Path(logo["path"]), 400) if logo else None
            assets = []
            for fmt in FORMATS:
                hp = hero.get("files", {}).get(fmt)
                hero_uri = await asyncio.to_thread(data_uri, out_dir / hp) if hp else None
                svg = compose_svg(fmt, c, style, hero_uri, logo_uri)
                name = f"{fmt}.svg"
                (out_dir / name).write_text(svg, encoding="utf-8")
                w, h, ratio, _ = FORMATS[fmt]
                assets.append({"format": fmt, "ratio": ratio, "width": w, "height": h,
                               "url": f"/bridge/design/files/{c['id']}/{name}?v={int(time.time())}"})
        finally:
            if self.pipeline:
                await self.pipeline._agent("desainer", "idle", None, None)
        await self.emit({"type": "log", "tone": "ok" if hero.get("files") else "warn", "text": (
            f"desain  {c['name']}: banner feed & story " + ("dengan gambar AI" if hero.get("files")
                                                           else f"draf layout tanpa gambar AI ({hero.get('error') or 'tidak tersedia'})"))})
        return {"status": "siap", "at": time.time(), "styleAt": style.get("at"), "price": self._price(c),
                "source": "gambar AI + layout" if hero.get("files") else "layout (tanpa gambar AI)",
                "hero": hero, "assets": assets}

    async def _hero(self, c: dict[str, Any], style: dict[str, Any], out_dir: Path) -> dict[str, Any]:
        products = ", ".join(short(s["product"]) for s in c.get("skus") or [])
        colors = ", ".join(p["hex"] for p in (style.get("palette") or [])[:4])
        prompt = (f"Foto makanan promosi untuk restoran ayam goreng Indonesia: {products}. Momen {c.get('moment')}. "
                  f"Gaya foto: {style.get('imagery') or 'foto produk cerah, menggugah selera'}. "
                  f"Warna dominan brand: {colors}. Motif: {style.get('motifs') or '-'}. "
                  "TANPA teks, tanpa angka, tanpa logo, ruang kosong di bagian bawah.")
        hero: dict[str, Any] = {"prompt": prompt, "files": {}}
        if not self.hermes.enabled:
            hero["error"] = "Hermes mati"
            return hero
        for fmt, (_, _, ratio, aspect) in FORMATS.items():
            try:
                out = await self.hermes.run(
                    f"Buat gambar dengan image_generate. aspect_ratio: {aspect}. Prompt: {prompt}",
                    "Panggil tool image_generate tepat sekali dengan prompt dan aspect_ratio yang diberikan. Jangan mengubah "
                    'prompt. Balas HANYA JSON {"image": "url atau path gambar hasil", "error": null} atau '
                    '{"image": null, "error": "alasan"}.')
            except HermesError as exc:
                hero["error"] = str(exc)[:200]
                break
            data = extract_json(out) or {}
            ref = str(data.get("image") or "")
            if not ref:
                hero["error"] = str(data.get("error") or "image_generate tidak menghasilkan gambar")[:200]
                break
            got = await self._fetch(ref, out_dir / f"hero-{fmt}.png")
            if not got:
                hero["error"] = f"gambar AI tidak bisa diambil ({ref[:80]})"
                break
            hero["files"][fmt] = got
        if hero.get("error"):
            hero["files"] = {}
        return hero

    async def _fetch(self, ref: str, dest: Path) -> str | None:
        try:
            if ref.startswith(("http://", "https://")):
                async with httpx.AsyncClient(timeout=60, follow_redirects=True) as cl:
                    r = await cl.get(ref)
                    if r.status_code != 200 or not r.headers.get("content-type", "").startswith("image/"):
                        return None
                    dest.write_bytes(r.content)
            elif ref.startswith("data:image/"):
                dest.write_bytes(base64.b64decode(ref.split(",", 1)[1]))
            else:
                return None        # never read arbitrary local paths named by a model
        except (httpx.HTTPError, ValueError, OSError):
            return None
        return dest.name

    def file(self, cid: str, name: str) -> Path | None:
        if not re.fullmatch(r"[A-Za-z0-9-]+", cid) or not re.fullmatch(r"(feed|story)\.svg|hero-(feed|story)\.png", name):
            return None
        p = self.dir / cid / name
        return p if p.exists() else None

    def state(self) -> dict[str, Any]:
        return {"style": self.style(), "refs": [{"id": r["id"], "name": r["name"], "role": r["designRole"],
                                                  "createdAt": r.get("createdAt")} for r in self.refs()],
                "needsRefs": self.needs_refs()}

    def ref_image(self, sid: str) -> Path | None:
        r = next((x for x in self.refs() if x["id"] == sid), None)
        return Path(r["path"]) if r else None

