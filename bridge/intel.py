"""Tahap 2 "Cek Ombak Eksternal": market & competitor scan via Hermes web tools.

Uses Hermes `web_search` / `web_extract` (public search results) instead of scraping
GoFood/Instagram pages directly, which their terms forbid and bot-detection blocks.
Results are cached (store key "intel") and rate-limited so one office does not
burn a web-search run on every campaign: Stage 2 reuses the cache for 24 h.
"""
from __future__ import annotations

import time
from datetime import datetime, timedelta, timezone
from typing import Any, Awaitable, Callable

from .db import Store
from .hermes import Hermes, HermesError, extract_json

Emit = Callable[[dict[str, Any]], Awaitable[None]]
MIN_INTERVAL = 600      # seconds between forced scans
CACHE_TTL = 24 * 3600   # Stage 2 reuses a scan this long

INSTRUCTIONS = (
    "Kamu adalah analis intel pasar untuk retail F&B di Indonesia. Gunakan tool web_search (dan web_extract bila "
    "perlu) untuk mencari promo kompetitor, harga/menu di platform pesan-antar, dan tren media sosial terbaru yang "
    "relevan. Jangan login atau mengakses halaman yang butuh akun. Balas HANYA satu objek JSON: "
    '{"summary": "1-2 kalimat", "findings": [{"source": "nama situs/platform", "title": "judul singkat", '
    '"detail": "temuan konkret", "url": "tautan sumber", "date": "YYYY-MM-DD tanggal terbit"}]} dengan maksimal 5 '
    "temuan. Setiap temuan wajib punya url sumber yang benar-benar kamu buka/temukan dan tanggal terbitnya; buang "
    "temuan yang lebih tua dari 60 hari dari tanggal hari ini. Jika tidak ada yang cukup baru, kembalikan findings "
    "kosong dan katakan di summary. Jangan mengarang."
)


class Intel:
    def __init__(self, store: Store, hermes: Hermes, emit: Emit):
        self.store = store
        self.hermes = hermes
        self.emit = emit

    def cached(self) -> dict[str, Any] | None:
        return self.store.get_setting("intel")

    def fresh(self) -> dict[str, Any] | None:
        c = self.cached()
        return c if c and time.time() - float(c.get("at", 0)) < CACHE_TTL else None

    async def scan(self, query: str, force: bool = False) -> dict[str, Any]:
        query = (query or "promo minuman dan makanan kemasan").strip()[:200]
        cur = self.cached()
        if cur and not force and time.time() - float(cur.get("at", 0)) < MIN_INTERVAL:
            return {**cur, "fromCache": True}
        if not self.hermes.enabled:
            raise HermesError("Hermes dimatikan — scan web butuh Hermes")
        await self.emit({"type": "agent.task", "agentId": "scout", "state": "thinking", "campaignId": None,
                         "tool": "hermes:web_search", "roomKey": "intel"})

        async def on_event(ev: dict[str, Any]) -> None:
            if ev.get("event") == "tool.started":
                await self.emit({"type": "agent.task", "agentId": "scout", "state": "working", "campaignId": None,
                                 "tool": f"hermes:{ev.get('tool')}", "roomKey": "intel"})

        try:
            today = datetime.now(timezone(timedelta(hours=7))).date().isoformat()
            out = await self.hermes.run(f"Hari ini {today}. Cari situasi pasar & promo kompetitor untuk: {query}. "
                                        "Hanya 30–60 hari terakhir.",
                                        INSTRUCTIONS, on_event, agent="scout")
        finally:
            await self.emit({"type": "agent.task", "agentId": "scout", "state": "idle", "campaignId": None,
                             "tool": None, "roomKey": "intel"})
        data = extract_json(out) or {}
        findings = [f for f in data.get("findings") or [] if isinstance(f, dict) and f.get("title")][:5]
        result = {"at": time.time(), "query": query, "summary": str(data.get("summary") or out[:300]),
                  "findings": findings, "source": "hermes-web"}
        self.store.set_setting("intel", result)
        await self.emit({"type": "intel.updated", "intel": result})
        await self.emit({"type": "log", "tone": "ok", "text": f"intel  scan '{query}' · {len(findings)} temuan"})
        return result
