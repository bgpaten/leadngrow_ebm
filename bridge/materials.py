"""Materi program — banner per sosmed + bahan cetak untuk resto, made when a chosen program is prepared.

  sosmed   Instagram (feed 1:1, story 9:16) · Facebook (post 1.91:1) · TikTok (cover 9:16) · WhatsApp (status 9:16,
           broadcast 1:1) — each with its own caption. Shown in Studio Siaran with a "Posting" button per channel; the
           button posts only when that channel's API is connected (publish.py), otherwise the Bos downloads + posts
           by hand and marks it "sudah diposting manual".
  cetak    poster A4 and spanduk 1×3 m when the program's actions ask for them — shown in Studio Desain and printed in
           the program report (PDF).

Rendering is Pillow → PNG (what social platforms and printers take). All TEXT comes from the program data or the
copywriter (Hermes, optional; numbers it invents are rejected) — never drawn by an image model. The picture:
  1. IMAGE_API_URL (+ IMAGE_API_KEY, IMAGE_MODEL): any OpenAI-compatible /images/generations endpoint
  2. Hermes `image_generate` (when an image provider is configured in Hermes)
  3. none: a brand-colour graphic layout, labelled as such — the material is still complete and usable
Colours follow the style learned in Studio Desain (design.py); without references the D'Besto red/yellow default is
used and the material says so.
"""
from __future__ import annotations

import asyncio
import base64
import io
import json
import logging
import re
import time
from datetime import date
from pathlib import Path
from typing import Any, Awaitable, Callable

import httpx

from .design import roles_of
from .hermes import HermesError, extract_json
from .opsdata import short_name

log = logging.getLogger("bridge.materials")
Emit = Callable[[dict[str, Any]], Awaitable[None]]

try:
    from PIL import Image, ImageDraw, ImageFont
except ImportError:  # pragma: no cover
    Image = ImageDraw = ImageFont = None  # type: ignore[assignment]

CHANNELS: dict[str, dict[str, Any]] = {
    "instagram": {"label": "Instagram", "formats": [("ig_feed", "Feed 1:1", 1080, 1080), ("ig_story", "Story 9:16", 1080, 1920)]},
    "facebook": {"label": "Facebook", "formats": [("fb_post", "Post 1.91:1", 1200, 630)]},
    "tiktok": {"label": "TikTok", "formats": [("tt_cover", "Cover video 9:16", 1080, 1920)]},
    "whatsapp": {"label": "WhatsApp", "formats": [("wa_status", "Status 9:16", 1080, 1920), ("wa_square", "Broadcast 1:1", 1080, 1080)]},
}
PRINT = {"poster": ("Poster A4 (cetak 150 dpi)", 1240, 1754, ("poster", "brosur")),
         "spanduk": ("Spanduk 1×3 m", 3000, 1000, ("spanduk", "banner"))}
SOCIAL_KEYS = ("instagram", "whatsapp", "media sosial", "iklan", "kol", "vlogger", "online", "gofood", "grabfood",
               "shopeefood", "umumkan", "liputan", "konten", "promo", "paket", "event", "menu")
DEFAULT_STYLE = {"palette": [{"hex": "#c8102e"}, {"hex": "#ffc72c"}, {"hex": "#ffffff"}]}
NAME_RE = re.compile(r"^[a-z_]+\.png$")

# customer-facing copy per program kind — never the internal goal text ("menutup kekurangan target …")
TEMPLATES: dict[str, dict[str, str]] = {
    "promo_paket": {"headline": "Paket Hemat", "tagline": "Paket favorit pilihan, harga lebih ringan", "cta": "Pesan sekarang"},
    "event_lokal": {"headline": "Seru Akhir Pekan", "tagline": "Lomba makan, sampling & hiburan di outlet", "cta": "Ajak teman, datang bareng"},
    "kampanye_lokal": {"headline": "Ayam Goreng Favorit", "tagline": "Renyah, gurih, dekat dari kamu", "cta": "Mampir hari ini"},
    "aktivasi_online": {"headline": "Promo Online", "tagline": "Pesan lewat GoFood, GrabFood & ShopeeFood", "cta": "Order sekarang di aplikasi"},
    "penghabis_stok": {"headline": "Menu Spesial", "tagline": "Tersedia terbatas selama promo", "cta": "Coba sebelum habis"},
    "promo_jam_sepi": {"headline": "Happy Hour", "tagline": "Harga spesial di jam tertentu", "cta": "Datang di jam promo"},
}
GENERIC = {"headline": "Promo Spesial", "tagline": "Nikmati menu favorit D'Besto", "cta": "Kunjungi outlet terdekat"}


def rp(v: float | None) -> str:
    return "Rp" + f"{round(v or 0):,}".replace(",", ".")


def tgl(d: str) -> str:
    b = ["Jan", "Feb", "Mar", "Apr", "Mei", "Jun", "Jul", "Agu", "Sep", "Okt", "Nov", "Des"]
    x = date.fromisoformat(d)
    return f"{x.day} {b[x.month - 1]}"


def needs(prog: dict[str, Any]) -> dict[str, Any]:
    acts = " ".join(prog.get("actions") or []).lower()
    social = any(k in acts for k in SOCIAL_KEYS) or prog.get("kind") in TEMPLATES
    prints = [k for k, (_, _, _, keys) in PRINT.items() if any(x in acts for x in keys)]
    return {"social": social, "print": prints}


def facts(prog: dict[str, Any]) -> dict[str, Any]:
    """What the material may say. Discount only when the program computed one."""
    outlet = None
    parts = prog["problemId"].split(":")
    if len(parts) >= 3 and parts[1] == "outlet":
        outlet = short_name(parts[2]).title()
    disc = None
    for a in prog.get("assumptions") or []:
        m = re.search(r"Potongan untuk pelanggan ±?([\d.,]+)%", a.get("text", ""))
        if m:
            disc = round(float(m.group(1).replace(",", ".")))
    where = f"D'Besto {outlet}" if outlet else f"D'Besto {prog.get('region') or ''}".strip()
    return {"where": where, "outlet": outlet, "region": prog.get("region"), "period": f"{tgl(prog['start'])} – {tgl(prog['end'])}",
            "discount": disc, "kind": prog["kind"], "kindLabel": prog.get("kindLabel")}


def template_copy(prog: dict[str, Any], f: dict[str, Any]) -> dict[str, Any]:
    t = dict(TEMPLATES.get(prog["kind"], GENERIC))
    if f["discount"] and prog["kind"] in ("promo_paket", "promo_jam_sepi", "penghabis_stok"):
        t["offer"] = f"Hemat hingga {f['discount']}%"
    base = f"{t['headline']} di {f['where']}! {t['tagline']}. Berlaku {f['period']}." + (f" {t['offer']}!" if t.get("offer") else "")
    tags = "#DBesto #AyamGoreng" + (f" #Kuliner{re.sub(r'[^A-Za-z]', '', f['region'] or '')}" if f.get("region") else "")
    t["captions"] = {
        "instagram": f"{base}\n\n{t['cta']} 🍗\n\n{tags}",
        "facebook": f"{base}\n\n{t['cta']}.",
        "tiktok": f"{t['headline']} di {f['where']} 🍗 {f['period']} {tags}",
        "whatsapp": f"Halo kak! {base}\n{t['cta']} ya 🙏",
    }
    t["source"] = "template"
    return t


def _numbers_ok(text: str, allowed: str) -> bool:
    """Copy may only use numbers that are in the facts (no invented prices or discounts)."""
    return all(n in allowed for n in re.findall(r"\d+", text or ""))


# ------------------------------------------------------------------------------------------ render
_FONT_CACHE: dict[tuple[bool, int], Any] = {}
FONT_FILES = {True: ["arialbd.ttf", "segoeuib.ttf", "DejaVuSans-Bold.ttf", "LiberationSans-Bold.ttf"],
              False: ["arial.ttf", "segoeui.ttf", "DejaVuSans.ttf", "LiberationSans-Regular.ttf"]}
FONT_DIRS = ["C:/Windows/Fonts", "/usr/share/fonts/truetype/dejavu", "/usr/share/fonts/truetype/liberation",
             "/usr/share/fonts/TTF", "/Library/Fonts"]


def font(bold: bool, size: int) -> Any:
    key = (bold, size)
    if key not in _FONT_CACHE:
        f = None
        for d in FONT_DIRS:
            for name in FONT_FILES[bold]:
                p = Path(d) / name
                if p.exists():
                    f = ImageFont.truetype(str(p), size)
                    break
            if f:
                break
        _FONT_CACHE[key] = f or ImageFont.load_default(size)
    return _FONT_CACHE[key]


def _rgb(h: str) -> tuple[int, int, int]:
    return tuple(int(h[i:i + 2], 16) for i in (1, 3, 5))  # type: ignore[return-value]


def _wrap(draw: Any, text: str, f: Any, max_w: int) -> list[str]:
    lines, cur = [], ""
    for w in text.split():
        t = f"{cur} {w}".strip()
        if draw.textlength(t, font=f) <= max_w or not cur:
            cur = t
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def _fit(draw: Any, text: str, bold: bool, size: int, max_w: int, max_lines: int) -> tuple[Any, list[str]]:
    while size > 18:
        f = font(bold, size)
        lines = _wrap(draw, text, f, max_w)
        if len(lines) <= max_lines and all(draw.textlength(x, font=f) <= max_w for x in lines):
            return f, lines
        size = int(size * 0.9)
    f = font(bold, size)
    return f, _wrap(draw, text, f, max_w)[:max_lines]


def _cover(img: Any, w: int, h: int) -> Any:
    sw, sh = img.size
    s = max(w / sw, h / sh)
    img = img.resize((max(1, int(sw * s)), max(1, int(sh * s))))
    x, y = (img.size[0] - w) // 2, (img.size[1] - h) // 2
    return img.crop((x, y, x + w, y + h))


def render(w: int, h: int, copy: dict[str, Any], f: dict[str, Any], style: dict[str, Any], hero: Any = None,
           logo: Any = None, printed: bool = False) -> bytes:
    col = roles_of(style)
    bg, accent, ink, accent_ink = (_rgb(col[k]) for k in ("bg", "accent", "ink", "accentInk"))
    img = Image.new("RGB", (w, h), bg)
    d = ImageDraw.Draw(img)
    landscape = w / h > 1.4
    u = min(w, h) / (720 if landscape else 1080)          # unit: 1 at 1080 px (wide formats get larger text)
    pad = int(64 * u * (1.4 if printed else 1))
    # picture area: right half (landscape) or top part (square / portrait)
    if landscape:
        box = (int(w * 0.55), 0, w, h)
    else:
        box = (0, 0, w, int(h * (0.50 if h / w > 1.3 else 0.44)))
    bw, bh = box[2] - box[0], box[3] - box[1]
    if hero is not None:
        img.paste(_cover(hero.convert("RGB"), bw, bh), box[:2])
        fade = Image.new("L", (bw, bh), 0)
        fd = ImageDraw.Draw(fade)
        steps = 40
        for i in range(steps):                            # blend the picture into the brand colour
            a = int(255 * (i / steps) ** 2)
            if landscape:
                fd.rectangle((0, 0, int(bw * (1 - i / steps) * 0.35), bh), fill=a)
            else:
                y0 = int(bh * (0.6 + 0.4 * i / steps))
                fd.rectangle((0, y0, bw, bh), fill=a)
        img.paste(Image.new("RGB", (bw, bh), bg), box[:2], fade)
    else:                                                 # graphic layout: brand circles
        cx, cy = box[0] + bw * 0.62, box[1] + bh * 0.5
        for r, a in ((0.62, 40), (0.44, 70), (0.28, 110)):
            rr = int(min(bw, bh) * r)
            layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
            ImageDraw.Draw(layer).ellipse((cx - rr, cy - rr, cx + rr, cy + rr), fill=accent + (a,))
            img.paste(layer, (0, 0), layer)
        d = ImageDraw.Draw(img)
        icon = font(True, int(min(bw, bh) * 0.22))
        d.text((cx, cy), "D'B", font=icon, fill=accent_ink, anchor="mm")
    d = ImageDraw.Draw(img)
    if logo is not None:
        lg = logo.convert("RGBA")
        lg.thumbnail((int(260 * u), int(140 * u)))
        img.paste(lg, (pad, pad), lg)
    # text block
    if landscape:
        x0, y, tw = pad, pad + int(20 * u), int(w * 0.55) - 2 * pad
    else:
        x0, y, tw = pad, box[3] + int(30 * u), w - 2 * pad
    k = font(True, int(30 * u))
    d.text((x0, y), f["where"].upper(), font=k, fill=accent)
    y += int(52 * u)
    hf, lines = _fit(d, copy["headline"], True, int((96 if not landscape else 84) * u), tw, 2)
    for ln in lines:
        d.text((x0, y), ln, font=hf, fill=ink)
        y += int(hf.size * 1.08)
    y += int(10 * u)
    tf, tl = _fit(d, copy["tagline"], False, int(40 * u), tw, 2)
    for ln in tl:
        d.text((x0, y), ln, font=tf, fill=ink)
        y += int(tf.size * 1.25)
    if copy.get("offer"):
        y += int(22 * u)
        of = font(True, int(56 * u))
        ow = int(d.textlength(copy["offer"], font=of)) + int(60 * u)
        oh = int(of.size * 1.6)
        d.rounded_rectangle((x0, y, x0 + ow, y + oh), radius=int(24 * u), fill=accent)
        d.text((x0 + int(30 * u), y + oh // 2), copy["offer"], font=of, fill=accent_ink, anchor="lm")
        y += oh
    # footer: period + CTA
    pf = font(True, int(36 * u))
    cf = font(False, int(30 * u))
    fy = h - pad - int(80 * u)
    d.text((x0, fy), f["period"], font=pf, fill=ink)
    d.text((x0, fy + int(48 * u)), copy.get("cta") or "", font=cf, fill=ink)
    if hero is None:
        d.text((w - pad, h - int(24 * u)), "layout tanpa foto AI", font=font(False, int(18 * u)), fill=ink, anchor="rs")
    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=True)
    return buf.getvalue()


# ------------------------------------------------------------------------------------------ service
class Materials:
    def __init__(self, store: Any, emit: Emit, programs: Any, hermes: Any, files_dir: Path, settings: Any = None,
                 design: Any = None):
        self.store, self.emit, self.programs, self.hermes = store, emit, programs, hermes
        self.dir = Path(files_dir)
        self.s = settings
        self.design = design
        self._lock = asyncio.Lock()

    def provider(self) -> str:
        if self.s and self.s.image_api_url and self.s.image_model:
            return "image_api"
        return "hermes" if getattr(self.hermes, "enabled", False) else "none"

    def _style(self) -> tuple[dict[str, Any], bool]:
        st = self.design.style() if self.design else {}
        return (st, True) if st.get("ok") else (DEFAULT_STYLE, False)

    async def make(self, prog_id: str, fresh_picture: bool = False) -> dict[str, Any] | None:
        async with self._lock:
            prog = self.programs.get(prog_id)
            if not prog or Image is None:
                return None
            need = needs(prog)
            if not need["social"] and not need["print"]:
                mat = {"status": "tidak_perlu", "at": time.time(), "note": "Program ini tidak membutuhkan materi visual."}
                await self._save(prog_id, mat)
                return mat
            f = facts(prog)
            copy = await self._copy(prog, f)
            style, learned = self._style()
            out = self.dir / prog_id
            out.mkdir(parents=True, exist_ok=True)
            old = prog.get("materials") or {}
            hero_img, hero = None, dict(old.get("hero") or {})
            if fresh_picture or not (hero.get("file") and (out / hero["file"]).exists()):
                hero = await self._hero(prog, f, style, out)
            if hero.get("file") and (out / hero["file"]).exists():
                hero_img = Image.open(out / hero["file"])
            words = " ".join([prog.get("title") or "", prog.get("idea") or "", *(prog.get("actions") or [])])
            if hero_img is None and self.design:                 # no AI picture: the company's own product photo
                pa = self.design.pick("produk", words)
                p = self.design.asset_file(pa["file"]) if pa else None
                if p:
                    hero_img = Image.open(p)
                    hero = {**hero, "asset": pa["id"], "assetLabel": pa["label"]}
            logo = None
            if self.design:
                lr = next((r for r in self.design.refs() if r["designRole"] == "logo"), None)
                la = self.design.asset_file(self.design.pick("logo")["file"]) if not lr and self.design.pick("logo") else None
                try:
                    logo = Image.open(lr["path"]) if lr else Image.open(la) if la else None
                except OSError:
                    logo = None
            v = int(time.time())
            assets: list[dict[str, Any]] = []

            def draw() -> None:
                if need["social"]:
                    for ch, spec in CHANNELS.items():
                        for key, label, w, h in spec["formats"]:
                            (out / f"{key}.png").write_bytes(render(w, h, copy, f, style, hero_img, logo))
                            assets.append({"id": key, "channel": ch, "group": "sosmed", "label": f"{spec['label']} · {label}",
                                           "width": w, "height": h, "url": f"/bridge/materials/{prog_id}/{key}.png?v={v}"})
                for key in need["print"]:
                    label, w, h, _ = PRINT[key]
                    (out / f"{key}.png").write_bytes(render(w, h, copy, f, style, hero_img, logo, printed=True))
                    assets.append({"id": key, "channel": None, "group": "cetak", "label": label, "width": w, "height": h,
                                   "url": f"/bridge/materials/{prog_id}/{key}.png?v={v}"})
            await asyncio.to_thread(draw)
            posts = old.get("posts") or {}
            if need["social"]:
                for ch in CHANNELS:
                    p = posts.get(ch) or {"status": "draf"}
                    p["caption"] = copy["captions"][ch]
                    posts[ch] = p
            mat = {"status": "siap", "at": time.time(), "copy": {k: copy.get(k) for k in ("headline", "tagline", "offer", "cta", "source")},
                   "style": "gaya perusahaan (Studio Desain)" if learned else "warna default D'Besto — unggah contoh desain di Studio Desain",
                   "picture": (f"foto produk dari contoh desain ({hero['assetLabel']})" if hero.get("asset") else "foto AI")
                   if hero_img is not None else f"layout tanpa foto ({hero.get('error') or 'penyedia gambar belum diatur'})",
                   "hero": hero, "assets": assets, "posts": posts}
            await self._save(prog_id, mat)
            return mat

    async def _copy(self, prog: dict[str, Any], f: dict[str, Any]) -> dict[str, Any]:
        base = template_copy(prog, f)
        if not (self.s is None or self.s.copy_ai) or not getattr(self.hermes, "enabled", False):
            return base
        allowed = json.dumps(f, ensure_ascii=False) + prog["start"] + prog["end"]
        prompt = (f"Program pemasaran restoran ayam goreng D'Besto. Jenis: {prog.get('kindLabel')}. Aksi: {'; '.join(prog.get('actions') or [])}. "
                  f"Fakta yang boleh dipakai: lokasi {f['where']}, periode {f['period']}"
                  + (f", potongan hingga {f['discount']}%" if f['discount'] else "") + ".")
        instr = ("Kamu copywriter F&B Indonesia. Tulis teks promosi untuk pelanggan (bukan untuk internal). Jangan menulis harga atau "
                 "angka selain yang ada di fakta. Balas HANYA JSON: {\"headline\": \"≤ 4 kata\", \"tagline\": \"≤ 9 kata\", "
                 "\"cta\": \"≤ 5 kata\", \"captions\": {\"instagram\": \"…dengan 3-5 hashtag\", \"facebook\": \"…\", "
                 "\"tiktok\": \"≤ 150 karakter + hashtag\", \"whatsapp\": \"pesan siaran singkat & ramah\"}}.")
        try:
            data = extract_json(await self.hermes.run(prompt, instr, agent="poster")) or {}
        except HermesError as exc:
            log.info("copy fallback: %s", exc)
            return base
        out = dict(base)
        for k, lim in (("headline", 40), ("tagline", 80), ("cta", 40)):
            v = str(data.get(k) or "").strip()
            if v and len(v) <= lim and _numbers_ok(v, allowed):
                out[k] = v
        caps = data.get("captions") if isinstance(data.get("captions"), dict) else {}
        out["captions"] = {ch: (str(caps.get(ch)).strip() if caps.get(ch) and _numbers_ok(str(caps.get(ch)), allowed)
                                and len(str(caps.get(ch))) <= 2000 else base["captions"][ch]) for ch in CHANNELS}
        out["source"] = "Hermes (angka dicek)"
        return out

    async def _hero(self, prog: dict[str, Any], f: dict[str, Any], style: dict[str, Any], out: Path) -> dict[str, Any]:
        colors = ", ".join(p["hex"] for p in (style.get("palette") or [])[:3])
        prompt = (f"Foto makanan promosi restoran ayam goreng Indonesia untuk program '{prog.get('kindLabel')}'. "
                  f"Ayam goreng renyah, nasi, minuman, tampilan menggugah selera, pencahayaan cerah. "
                  f"Gaya: {style.get('imagery') or 'foto produk profesional'}. Nuansa warna {colors}. "
                  "TANPA teks, tanpa angka, tanpa logo.")
        hero: dict[str, Any] = {"prompt": prompt, "provider": self.provider()}
        try:
            if hero["provider"] == "image_api":
                raw = await self._image_api(prompt)
            elif hero["provider"] == "hermes":
                raw = await self._hermes_image(prompt)
            else:
                hero["error"] = "penyedia gambar belum diatur"
                return hero
        except (HermesError, httpx.HTTPError, ValueError, KeyError) as exc:
            hero["error"] = str(exc)[:160]
            return hero
        if not raw:
            hero["error"] = hero.get("error") or "penyedia gambar tidak menghasilkan gambar"
            return hero
        try:
            Image.open(io.BytesIO(raw)).verify()
        except Exception:  # noqa: BLE001
            hero["error"] = "hasil bukan gambar"
            return hero
        (out / "hero.png").write_bytes(raw)
        hero["file"] = "hero.png"
        return hero

    async def _image_api(self, prompt: str) -> bytes | None:
        async with httpx.AsyncClient(timeout=120) as c:
            r = await c.post(f"{self.s.image_api_url}/images/generations",
                             headers={"Authorization": f"Bearer {self.s.image_api_key}"} if self.s.image_api_key else {},
                             json={"model": self.s.image_model, "prompt": prompt, "n": 1, "size": "1024x1024",
                                   "response_format": "b64_json"})
            if r.status_code >= 400:
                raise ValueError(f"image API HTTP {r.status_code}")
            item = (r.json().get("data") or [{}])[0]
            if item.get("b64_json"):
                return base64.b64decode(item["b64_json"])
            if item.get("url", "").startswith("https://"):
                g = await c.get(item["url"])
                return g.content if g.status_code == 200 else None
        return None

    async def _hermes_image(self, prompt: str) -> bytes | None:
        out = await self.hermes.run(f"Buat gambar dengan image_generate. aspect_ratio: square. Prompt: {prompt}",
                                    "Panggil tool image_generate tepat sekali. Balas HANYA JSON {\"image\": \"url\", \"error\": null} "
                                    "atau {\"image\": null, \"error\": \"alasan\"}.", agent="desainer")
        data = extract_json(out) or {}
        ref = str(data.get("image") or "")
        if ref.startswith("data:image/"):
            return base64.b64decode(ref.split(",", 1)[1])
        if ref.startswith("https://"):
            async with httpx.AsyncClient(timeout=60, follow_redirects=True) as c:
                g = await c.get(ref)
                if g.status_code == 200 and g.headers.get("content-type", "").startswith("image/"):
                    return g.content
        raise ValueError(str(data.get("error") or "image_generate tidak tersedia di Hermes")[:160])

    async def _save(self, prog_id: str, mat: dict[str, Any]) -> None:
        def put() -> None:
            with self.store._lock, self.store._conn:
                self.store._conn.execute("UPDATE program SET body=json_set(body, '$.materials', json(?)) WHERE id=?",
                                         (json.dumps(mat, ensure_ascii=False), prog_id))
        await asyncio.to_thread(put)
        await self.emit({"type": "program.materials", "programId": prog_id, "materials": mat})

    def file(self, prog_id: str, name: str) -> Path | None:
        if not re.fullmatch(r"PRG-[A-Z0-9]+", prog_id) or not NAME_RE.fullmatch(name):
            return None
        p = self.dir / prog_id / name
        return p if p.exists() else None

    async def mark_post(self, prog_id: str, channel: str, result: dict[str, Any]) -> dict[str, Any]:
        prog = self.programs.get(prog_id)
        if not prog or not (prog.get("materials") or {}).get("posts", {}).get(channel):
            raise KeyError(f"{prog_id}/{channel}")
        mat = prog["materials"]
        mat["posts"][channel].update(result, at=time.time())
        await self._save(prog_id, mat)
        return mat
