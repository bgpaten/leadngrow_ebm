"""Tahap 8 publishers behind a feature flag (PUBLISH_MODE).

- mock (default): nothing leaves the machine; each channel is recorded as "mock".
- live: real posting for channels that have credentials. Only the Facebook Page feed is
  implemented (Graph API `POST /{page-id}/feed`). Instagram needs a hosted image + container
  flow, TikTok needs an approved Content Posting app, WhatsApp needs approved message
  templates — those channels are reported as "skipped" until their adapters exist.

Publishing only ever runs after the Bos approved the campaign at Stage 6 (pipeline order).
NOTE: the live Facebook path has not been exercised against a real Page from this project.
"""
from __future__ import annotations

from typing import Any

import httpx

GRAPH = "https://graph.facebook.com/v21.0"


class Publisher:
    def __init__(self, mode: str = "mock", meta_page_id: str = "", meta_page_token: str = ""):
        self.mode = "live" if mode == "live" else "mock"
        self.meta_page_id = meta_page_id.strip()
        self.meta_page_token = meta_page_token.strip()

    def status(self) -> dict[str, Any]:
        return {"mode": self.mode, "channels": {
            "facebook": "siap" if self.meta_page_id and self.meta_page_token else "belum dikonfigurasi",
            "instagram": "adapter belum ada", "tiktok": "adapter belum ada", "whatsapp": "adapter belum ada"},
            "posting": {ch: {"ready": ok, "why": why} for ch in ("instagram", "facebook", "tiktok", "whatsapp")
                        for ok, why in [self.can_post(ch)]}}

    @staticmethod
    def message(c: dict[str, Any]) -> str:
        s = c.get("strategy") or {}
        parts = [s.get("headline") or c["title"], s.get("key_message") or "", s.get("cta") or ""]
        return "\n\n".join(p for p in parts if p).strip()[:2000]

    async def publish(self, c: dict[str, Any], channels: list[str]) -> list[dict[str, Any]]:
        if self.mode != "live":
            return [{"channel": ch, "status": "mock", "detail": "PUBLISH_MODE=mock — tidak diposting"} for ch in channels]
        out = []
        for ch in channels:
            if ch == "facebook" and self.meta_page_id and self.meta_page_token:
                out.append(await self._facebook(c))
            elif ch == "facebook":
                out.append({"channel": ch, "status": "skipped", "detail": "META_PAGE_ID / META_PAGE_TOKEN belum diisi"})
            else:
                out.append({"channel": ch, "status": "skipped", "detail": "adapter kanal ini belum tersedia"})
        return out

    def can_post(self, channel: str) -> tuple[bool, str]:
        """Program materials: is a one-click post possible for this channel right now?"""
        if self.mode != "live":
            return False, "API posting belum terhubung (PUBLISH_MODE=mock)"
        if channel == "facebook":
            return (True, "Page Facebook") if self.meta_page_id and self.meta_page_token else (False, "META_PAGE_ID / META_PAGE_TOKEN belum diisi")
        return False, "API kanal ini belum tersedia"

    async def post_material(self, channel: str, caption: str, image: bytes) -> dict[str, Any]:
        ok, why = self.can_post(channel)
        if not ok:
            return {"status": "skipped", "detail": why}
        try:                                  # Facebook Page photo post: POST /{page-id}/photos (image + caption)
            async with httpx.AsyncClient(timeout=60) as client:
                r = await client.post(f"{GRAPH}/{self.meta_page_id}/photos", data={"caption": caption, "access_token": self.meta_page_token},
                                      files={"source": ("materi.png", image, "image/png")})
            body = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
            if r.status_code >= 400:
                return {"status": "error", "detail": str((body.get("error") or {}).get("message") or f"HTTP {r.status_code}")[:200]}
            return {"status": "terposting", "postId": body.get("post_id") or body.get("id"), "detail": "terposting ke Page"}
        except httpx.HTTPError as exc:
            return {"status": "error", "detail": f"{type(exc).__name__}: {exc}"[:200]}

    async def _facebook(self, c: dict[str, Any]) -> dict[str, Any]:
        try:
            async with httpx.AsyncClient(timeout=15) as client:
                r = await client.post(f"{GRAPH}/{self.meta_page_id}/feed",
                                      data={"message": self.message(c), "access_token": self.meta_page_token})
            body = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
            if r.status_code >= 400:
                err = (body.get("error") or {}).get("message") or f"HTTP {r.status_code}"
                return {"channel": "facebook", "status": "error", "detail": str(err)[:200]}
            return {"channel": "facebook", "status": "posted", "postId": body.get("id"), "detail": "terposting ke Page"}
        except httpx.HTTPError as exc:
            return {"channel": "facebook", "status": "error", "detail": f"{type(exc).__name__}: {exc}"[:200]}
