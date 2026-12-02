"""Riset web Scout: model dengan Google Search (grounding) lewat router OpenAI-compatible.

Toolset API Hermes leadngrow tidak punya web_search, jadi riset kompetitor / profil wilayah / harga pasar dulu tidak
pernah benar-benar mencari di internet. Kelas ini meniru antarmuka Hermes (`enabled`, `run(prompt, instructions)`)
supaya modul Scout yang sudah ada cukup diberi objek ini — jawabannya berasal dari pencarian Google sungguhan, dan
tautan sumbernya diperiksa (halaman yang 404 / domain mati dibuang).
"""
from __future__ import annotations

import asyncio
import json
import logging
import re
from typing import Any

import httpx

from .hermes import HermesError

log = logging.getLogger("bridge.websearch")
DEAD = {404, 410}


class WebSearch:
    def __init__(self, url: str, key: str, model: str, timeout: float = 150.0):
        self.url, self.key, self.model, self.timeout = url.rstrip("/"), key, model, timeout
        self.last_sources: list[dict[str, str]] = []

    @property
    def enabled(self) -> bool:
        return bool(self.url and self.model)

    async def run(self, prompt: str, instructions: str = "", on_event: Any = None, session_id: str | None = None,
                  agent: str | None = None) -> str:
        """Same shape as Hermes.run: returns the model's text; raises HermesError on failure."""
        if not self.enabled:
            raise HermesError("riset web belum diatur (SEARCH_MODEL / VISION_API_URL)")
        msgs = ([{"role": "system", "content": instructions.replace("Gunakan web_search (dan web_extract bila perlu). ", "")}]
                if instructions else []) + [{"role": "user", "content": prompt}]
        body = {"model": self.model, "stream": False, "max_tokens": 16000, "messages": msgs, "reasoning_effort": "low",
                "web_search_options": {"search_context_size": "high"}}
        headers = {"Authorization": f"Bearer {self.key}"} if self.key else {}
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(self.timeout, connect=10)) as c:
                r = await c.post(f"{self.url}/chat/completions", json=body, headers=headers)
        except httpx.HTTPError as exc:
            raise HermesError(f"riset web: {type(exc).__name__}: {exc}") from exc
        if r.status_code >= 400:
            raise HermesError(f"riset web {r.status_code}: {r.text[:200]}")
        try:
            data, _ = json.JSONDecoder().raw_decode(r.text.lstrip())
            text = str(data["choices"][0]["message"]["content"] or "")
        except (ValueError, KeyError, IndexError) as exc:
            raise HermesError(f"riset web: jawaban tidak terbaca ({r.text[:120]})") from exc
        self.last_sources = _grounding(data)
        return await resolve_redirects(text)


REDIRECT = re.compile(r"https://vertexaisearch\.cloud\.google\.com/grounding-api-redirect/[A-Za-z0-9_\-=]+")


async def resolve_redirects(text: str) -> str:
    """Google grounding cites pages through long redirect links; swap each for the real page address (the redirect's
    Location), so findings keep a readable source URL and the answer stays short."""
    links = list(dict.fromkeys(REDIRECT.findall(text)))
    if not links:
        return text
    real: dict[str, str] = {}
    async with httpx.AsyncClient(timeout=10, follow_redirects=False) as c:
        async def one(u: str) -> None:
            try:
                r = await c.get(u)
                loc = r.headers.get("location")
                if loc and loc.startswith("http"):
                    real[u] = loc
            except httpx.HTTPError:
                pass
        await asyncio.gather(*(one(u) for u in links[:30]))
    for u, loc in real.items():
        text = text.replace(u, loc)
    return text


def _grounding(data: dict[str, Any]) -> list[dict[str, str]]:
    """Pages Google returned for the answer (vertex grounding metadata), when the router passes them on."""
    out = []
    for gm in data.get("vertex_ai_grounding_metadata") or []:
        for ch in (gm or {}).get("groundingChunks") or []:
            web = ch.get("web") or {}
            if web.get("uri"):
                out.append({"url": web["uri"], "title": web.get("title") or ""})
    return out[:20]


async def alive(urls: list[str], timeout: float = 8.0) -> dict[str, bool]:
    """Is the page there? 404/410 or an unreachable host = dead. 401/403/429 (bot walls of marketplaces) count as
    alive — the page exists, it just refuses scripts."""
    uniq = list(dict.fromkeys(u for u in urls if re.match(r"^https?://", u or "")))
    res: dict[str, bool] = {}
    if not uniq:
        return res
    async with httpx.AsyncClient(timeout=timeout, follow_redirects=True,
                                 headers={"User-Agent": "Mozilla/5.0 (compatible; leadngrow-scout)"}) as c:
        async def one(u: str) -> None:
            try:
                r = await c.head(u)
                if r.status_code in (405, 501):
                    r = await c.get(u)
                res[u] = r.status_code not in DEAD
            except httpx.HTTPError:
                res[u] = False
        await asyncio.gather(*(one(u) for u in uniq[:40]))
    return res
