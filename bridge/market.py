"""Scout · riset harga pasar untuk biaya yang tidak ada di data perusahaan.

Contoh: "Poster A3 paket 12.12", "Hadiah lomba", "Iklan KOL lokal". Arsip perusahaan belum punya harganya, jadi
sebelum laporan sampai ke Bos, Scout mencari penawaran yang sedang berlaku di internet (percetakan online,
marketplace, rate card), lalu menyimpulkan perkiraan harga: median penawaran, dengan rentang dan tautan sumber.
Angka ini selalu ditandai "perkiraan pasar" di laporan & PDF — bukan harga dari arsip — dan Bos tetap diminta
mengonfirmasinya ke pemasok. Hasil disimpan 30 hari supaya barang yang sama tidak dicari berulang.
"""
from __future__ import annotations

import logging
import re
import statistics
import time
from typing import Any, Awaitable, Callable

from .hermes import HermesError, extract_json
from .readiness import okey

log = logging.getLogger("bridge.market")
Emit = Callable[[dict[str, Any]], Awaitable[None]]
TTL_S = 30 * 24 * 3600
MAX_ITEMS = 8

INSTRUCTIONS = (
    "Kamu Scout, peneliti harga untuk D'Besto (restoran ayam goreng, Indonesia). Cari di internet harga yang SEDANG "
    "BERLAKU untuk tiap barang/jasa: percetakan online, marketplace (Tokopedia, Shopee), situs vendor, rate card. "
    "Utamakan penjual di kota/wilayah yang disebut, lalu nasional. Untuk tiap barang beri 2-5 penawaran nyata. "
    'Balas HANYA JSON: {"items": [{"item": "nama persis seperti diminta", "unit": "satuan harga, mis. per lembar", '
    '"offers": [{"price": angka rupiah per satuan, "seller": "nama toko/vendor", "url": "tautan halaman", '
    '"note": "spesifikasi singkat"}], "reasoning": "1 kalimat cara menyimpulkan"}]}. '
    "Harga per SATU satuan (bukan per paket isi banyak, kecuali satuannya paket). Jangan mengarang URL atau harga."
)


def key(item: str, region: str | None) -> str:
    return f"{okey(region or 'nasional')}|{re.sub(r'[^a-z0-9]+', ' ', item.lower()).strip()}"


class MarketPrices:
    def __init__(self, store: Any, web: Any, emit: Emit, pipeline: Any = None, verify: Any = None):
        self.store, self.web, self.emit, self.pipeline = store, web, emit, pipeline
        self.verify = verify            # websearch.alive — drops dead links (None in tests)

    @property
    def enabled(self) -> bool:
        return bool(self.web is not None and getattr(self.web, "enabled", False))

    def cache(self) -> dict[str, Any]:
        return self.store.get_setting("marketPrices") or {}

    def cached(self, item: str, region: str | None) -> dict[str, Any] | None:
        hit = self.cache().get(key(item, region))
        return hit if hit and time.time() - hit.get("at", 0) < TTL_S else None

    async def estimate(self, items: list[str], region: str | None) -> dict[str, dict[str, Any]]:
        """-> {item: {"price", "low", "high", "unit", "offers": [...], "reasoning", "at"}} for the items found."""
        items = list(dict.fromkeys(i.strip() for i in items if i and i.strip()))[:MAX_ITEMS]
        out = {i: c for i in items if (c := self.cached(i, region))}
        todo = [i for i in items if i not in out]
        if not todo or not self.enabled:
            return out
        if self.pipeline:
            await self.pipeline._agent("scout", "working", None, "riset_harga")
        prompt = (f"Wilayah: {region or 'Indonesia'}. Cari harga pasar untuk:\n" + "\n".join(f"- {i}" for i in todo))
        try:
            data = extract_json(await self.web.run(prompt, INSTRUCTIONS)) or {}
        except HermesError as exc:
            await self.emit({"type": "log", "tone": "warn", "text": f"scout  riset harga gagal: {exc}"})
            return out
        finally:
            if self.pipeline:
                await self.pipeline._agent("scout", "idle", None, None)
        found = [x for x in data.get("items") or [] if isinstance(x, dict) and x.get("item")]
        urls = [o.get("url") for x in found for o in x.get("offers") or [] if isinstance(o, dict)]
        ok = await self.verify([u for u in urls if u]) if self.verify else {}
        cache = self.cache()
        for x in found:
            name = next((i for i in todo if okey(i) == okey(x["item"])), None) or \
                next((i for i in todo if okey(x["item"]) in okey(i) or okey(i) in okey(x["item"])), None)
            if not name:
                continue
            offers = []
            for o in x.get("offers") or []:
                try:
                    price = float(o.get("price"))
                except (TypeError, ValueError):
                    continue
                url = str(o.get("url") or "")
                if price <= 0 or not url.startswith(("http://", "https://")) or ok.get(url) is False:
                    continue
                offers.append({"price": round(price), "seller": str(o.get("seller") or "")[:80], "url": url[:400],
                               "note": str(o.get("note") or "")[:160]})
            if not offers:
                continue
            prices = sorted(o["price"] for o in offers)
            est = {"item": name, "price": round(statistics.median(prices)), "low": prices[0], "high": prices[-1],
                   "unit": str(x.get("unit") or "per satuan")[:40], "offers": offers[:5], "n": len(offers),
                   "reasoning": str(x.get("reasoning") or "")[:240], "region": region, "at": time.time()}
            out[name] = est
            cache[key(name, region)] = est
        self.store.set_setting("marketPrices", cache)
        if found:
            await self.emit({"type": "log", "tone": "ok", "text": f"scout  harga pasar: " + "; ".join(
                f"{k} ±Rp{v['price']:,}".replace(",", ".") for k, v in out.items() if k in todo)})
        return out
