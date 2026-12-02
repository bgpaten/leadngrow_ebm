"""Membaca gambar langsung lewat model vision (OpenAI-compatible /chat/completions).

Hermes profil leadngrow tidak punya tool vision_analyze dan model obrolannya (DeepSeek) tidak bisa melihat gambar, jadi
OCR foto menu/nota dan pemotongan logo/foto produk dari contoh desain memanggil model vision di router yang sama
secara langsung. Gambar dikecilkan dulu (maks 1600 px) supaya cepat dan hemat.
"""
from __future__ import annotations

import base64
import io
import json
import logging
from pathlib import Path
from typing import Any

import httpx

from .hermes import extract_json

log = logging.getLogger("bridge.vision")


class VisionError(RuntimeError):
    pass


class Vision:
    def __init__(self, url: str, key: str, model: str, timeout: float = 240.0):   # DeepSeek thinks ~1 min on a full menu
        self.url, self.key, self.model, self.timeout = url.rstrip("/"), key, model, timeout

    @property
    def enabled(self) -> bool:
        return bool(self.url and self.model)

    @staticmethod
    def _data_uri(path: Path, max_px: int = 1600) -> str:
        from PIL import Image
        with Image.open(path) as im:
            im = im.convert("RGB")
            im.thumbnail((max_px, max_px))
            buf = io.BytesIO()
            im.save(buf, "JPEG", quality=88)
        return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()

    async def ask(self, path: Path | str, prompt: str, max_tokens: int = 16000) -> str:
        if not self.enabled:
            raise VisionError("model vision belum diatur (VISION_API_URL / VISION_MODEL)")
        body = {"model": self.model, "stream": False, "max_tokens": max_tokens, "messages": [{"role": "user", "content": [
            {"type": "text", "text": prompt}, {"type": "image_url", "image_url": {"url": self._data_uri(Path(path))}}]}]}
        headers = {"Authorization": f"Bearer {self.key}"} if self.key else {}
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(self.timeout, connect=10)) as c:
                r = await c.post(f"{self.url}/chat/completions", json=body, headers=headers)
        except httpx.HTTPError as exc:
            raise VisionError(f"{type(exc).__name__}: {exc}") from exc
        if r.status_code >= 400:
            raise VisionError(f"{r.status_code}: {r.text[:200]}")
        try:
            data, _ = json.JSONDecoder().raw_decode(r.text.lstrip())     # some routers append extra bytes after the JSON
            return str(data["choices"][0]["message"]["content"] or "")
        except (ValueError, KeyError, IndexError) as exc:
            raise VisionError(f"jawaban model tidak terbaca: {r.text[:160]}") from exc

    async def ask_json(self, path: Path | str, prompt: str, max_tokens: int = 16000) -> dict[str, Any]:
        return extract_json(await self.ask(path, prompt, max_tokens)) or {}
