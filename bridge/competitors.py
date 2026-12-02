"""M7d — Riset kompetitor per wilayah, fleksibel (spec M7 §3.2, keputusan #3 & #7).

* Daftar kompetitor per wilayah tidak kaku: daftar awal dari pemilik produk (Sabana, D'Kriuk, McDonald's, KFC), ditambah
  Bos (per wilayah atau semua wilayah), ditambah yang ditemukan Scout sendiri di kota-kota outlet wilayah itu.
* Riset berjalan **saat dibutuhkan**: ketika Analis menemukan masalah tinggi/sedang baru di suatu wilayah, atau Bos
  meminta. Paling sering sekali sehari per wilayah (Bos boleh memaksa). Memakai Hermes `web_search` — tanpa login,
  setiap temuan wajib punya tautan sumber dan tanggal ≤ 60 hari.
* Setiap temuan dipetakan ke produk D'Besto yang disaingi (dari penjualan wilayah itu), lalu dipakai:
  - detektor **ancaman kompetitor** (promo kompetitor baru ≤ 14 hari di wilayah),
  - konteks di usulan program untuk wilayah tersebut.
"""
from __future__ import annotations

import asyncio
import logging
import re
import sqlite3
import time
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Awaitable, Callable

from .db import Store
from .hermes import Hermes, HermesError, extract_json
from .readiness import okey

log = logging.getLogger("bridge.competitors")
Emit = Callable[[dict[str, Any]], Awaitable[None]]

SCHEMA = """
CREATE TABLE IF NOT EXISTS competitor_watch (region TEXT, competitor TEXT, item TEXT, price REAL, promo TEXT, kind TEXT,
  our_product TEXT, url TEXT, published TEXT, found_at REAL, run_id TEXT);
CREATE INDEX IF NOT EXISTS ix_cw ON competitor_watch(region, found_at);
"""
SEED = ["Sabana", "D'Kriuk", "McDonald's", "KFC"]
MIN_INTERVAL = 24 * 3600
MAX_AGE_DAYS = 60
THREAT_DAYS = 14

INSTRUCTIONS = (
    "Kamu Scout riset kompetitor untuk D'Besto (restoran ayam goreng, Indonesia). Gunakan web_search (dan web_extract bila "
    "perlu). Jangan login dan jangan membuka halaman yang butuh akun. Balas HANYA JSON: "
    '{"competitors": [{"name": "brand", "local": true/false, "cities": ["kota"]}], '
    '"findings": [{"competitor": "brand", "item": "menu/paket", "price": angka rupiah atau null, "promo": "promo/program aktif atau null", '
    '"kind": "promo|harga|menu baru|event|kanal online|lainnya", "our_product": "produk D\'Besto yang disaingi (dari daftar) atau null", '
    '"url": "tautan sumber", "date": "YYYY-MM-DD"}]}. '
    "Setiap temuan WAJIB punya url yang benar-benar kamu temukan dan tanggal terbit; buang yang lebih tua dari 60 hari. "
    "Maksimal 15 temuan. Jangan mengarang; bila tidak ada, kembalikan daftar kosong."
)


class Competitors:
    def __init__(self, store: Store, hermes: Hermes, emit: Emit, readiness: Any = None, pipeline: Any = None):
        self.store = store
        self.hermes = hermes
        self.emit = emit
        self.readiness = readiness
        self.pipeline = pipeline
        self.today: Callable[[], date] = date.today
        self.tasks: dict[str, asyncio.Task] = {}
        self.verify: Any = None          # websearch.alive — drops findings whose page is gone (404 / dead host)
        with store._lock, store._conn:
            store._conn.executescript(SCHEMA)

    # --------------------------------------------------------------- the list
    def lists(self) -> dict[str, list[dict[str, Any]]]:
        """{region or '*': [{name, source}]} — '*' applies to every region."""
        cur = self.store.get_setting("competitors")
        if cur is None:
            cur = {"*": [{"name": n, "source": "daftar awal"} for n in SEED]}
        return cur

    def for_region(self, region: str) -> list[dict[str, Any]]:
        L = self.lists()
        seen, out = set(), []
        for c in L.get("*", []) + L.get(region, []):
            if okey(c["name"]) not in seen and not c.get("removed"):
                seen.add(okey(c["name"]))
                out.append(c)
        removed = {okey(c["name"]) for c in L.get(region, []) if c.get("removed")}
        return [c for c in out if okey(c["name"]) not in removed]

    def edit(self, region: str, add: list[str] | None = None, remove: list[str] | None = None,
             source: str = "Bos") -> dict[str, list[dict[str, Any]]]:
        region = (region or "*").strip() or "*"
        L = self.lists()
        cur = L.setdefault(region, [])
        for n in add or []:
            n = n.strip()[:60]
            if not n:
                continue
            cur[:] = [c for c in cur if okey(c["name"]) != okey(n)]
            cur.append({"name": n, "source": source, "at": time.time()})
        for n in remove or []:
            if region == "*":
                L["*"] = [c for c in L.get("*", []) if okey(c["name"]) != okey(n)]
            else:                        # hide a national competitor in one region, or drop a regional one
                cur[:] = [c for c in cur if okey(c["name"]) != okey(n)]
                cur.append({"name": n.strip(), "source": source, "removed": True, "at": time.time()})
        self.store.set_setting("competitors", L)
        return L

    # ------------------------------------------------------------- findings
    def findings(self, region: str | None = None, days: int = MAX_AGE_DAYS) -> list[dict[str, Any]]:
        since = (self.today() - timedelta(days=days)).isoformat()
        with self.store._lock:
            rows = self.store._conn.execute(
                "SELECT region, competitor, item, price, promo, kind, our_product, url, published, found_at FROM competitor_watch "
                "WHERE (? IS NULL OR region=?) AND (published IS NULL OR published >= ?) ORDER BY published DESC, found_at DESC",
                (region, region, since)).fetchall()
        return [{"region": r, "competitor": c, "item": i, "price": p, "promo": pr, "kind": k, "ourProduct": o, "url": u,
                 "date": d, "foundAt": f} for r, c, i, p, pr, k, o, u, d, f in rows]

    def runs(self) -> dict[str, dict[str, Any]]:
        return self.store.get_setting("competitorRuns") or {}

    def state(self) -> dict[str, Any]:
        regions = sorted({r["region"] for r in (self.readiness.cached().get("regions") or [])}) if self.readiness else []
        return {"lists": self.lists(), "regions": regions,
                "perRegion": {r: self.for_region(r) for r in regions},
                "runs": self.runs(), "running": [r for r, t in self.tasks.items() if not t.done()],
                "findings": self.findings()[:300], "hermes": self.hermes.enabled}

    # ---------------------------------------------------------------- research
    def due(self, region: str) -> bool:
        last = self.runs().get(region) or {}
        return time.time() - float(last.get("at", 0)) >= MIN_INTERVAL

    def start(self, region: str, reason: str, force: bool = False) -> bool:
        t = self.tasks.get(region)
        if t and not t.done():
            return False
        if not force and not self.due(region):
            return False
        self.tasks[region] = asyncio.get_running_loop().create_task(self.research(region, reason))
        return True

    def on_problems(self, problems: list[dict[str, Any]], new_ids: set[str]) -> list[str]:
        """Called by the Analyst after a scan: research regions that just got a serious new problem (spec M7 §5)."""
        started = []
        for p in problems:
            if p["id"] in new_ids and p.get("region") and p["severity"] in ("tinggi", "sedang") and p["kind"] != "ancaman_kompetitor":
                if p["region"] not in started and self.start(p["region"], f"masalah baru: {p['title']}"):
                    started.append(p["region"])
        return started

    def _context(self, region: str) -> tuple[list[str], list[str]]:
        """Cities of the region's outlets + D'Besto's best sellers there (to map competitors to our products)."""
        names = self.readiness.sales_outlets(region) if self.readiness else []
        with self.store._lock:
            master = [r[0] for r in self.store._conn.execute("SELECT name FROM master_outlet WHERE region=?", (region,)).fetchall()]
            areas = [r[0] for r in self.store._conn.execute(
                "SELECT DISTINCT area FROM master_outlet WHERE region=? AND area IS NOT NULL", (region,)).fetchall()]
        cities = {re.sub(r"^(kota|kab\.?|kabupaten)\s+", "", a, flags=re.I).title() for a in areas if a}
        cities |= {n.split(" - ")[0].strip().title() for n in names + master if " - " in n}
        top: list[str] = []
        if names:
            conn = sqlite3.connect(Path(self.store.path).resolve().as_uri() + "?mode=ro", uri=True, check_same_thread=False)
            try:
                ph = ",".join("?" * len(names))
                top = [r[0] for r in conn.execute(
                    f"SELECT product FROM sales_effective WHERE outlet IN ({ph}) AND date >= ? GROUP BY product "
                    "ORDER BY SUM(sales) DESC LIMIT 15", [*names, (self.today() - timedelta(days=60)).isoformat()]).fetchall()]
            finally:
                conn.close()
        return sorted(cities)[:8], top

    async def research(self, region: str, reason: str = "") -> dict[str, Any]:
        runs = self.runs()
        run = {"at": time.time(), "reason": reason, "status": "berjalan"}
        if not self.hermes.enabled:
            run.update(status="tidak tersedia", error="riset web belum tersedia — butuh model yang bisa mencari di internet")
            runs[region] = run
            self.store.set_setting("competitorRuns", runs)
            await self.emit({"type": "competitors.updated", "competitors": self.state()})
            return run
        cities, products = await asyncio.to_thread(self._context, region)
        known = [c["name"] for c in self.for_region(region)]
        if self.pipeline:
            await self.pipeline._agent("scout", "working", None, "hermes:web_search")
        prompt = (f"Hari ini {self.today().isoformat()}. Wilayah {region}, kota: {', '.join(cities) or region}.\n"
                  f"Kompetitor yang dipantau: {', '.join(known) or '-'}. Cari juga kompetitor ayam goreng LOKAL yang kuat di kota-kota itu.\n"
                  f"Produk D'Besto terlaris di wilayah ini: {', '.join(products) or '-'}.\n"
                  "Untuk setiap kompetitor: promo/program/paket/harga/menu baru yang sedang berjalan (≤ 60 hari) di kota tersebut "
                  "atau nasional, dan produk D'Besto mana yang disaingi.")
        try:
            out = await self.hermes.run(prompt, INSTRUCTIONS, agent="scout")
        except HermesError as exc:
            run.update(status="gagal", error=str(exc)[:200])
            runs[region] = run
            self.store.set_setting("competitorRuns", runs)
            await self.emit({"type": "log", "tone": "warn", "text": f"scout  riset kompetitor {region} gagal: {exc}"})
            await self.emit({"type": "competitors.updated", "competitors": self.state()})
            return run
        finally:
            if self.pipeline:
                await self.pipeline._agent("scout", "idle", None, None)
        data = extract_json(out) or {}
        oldest = (self.today() - timedelta(days=MAX_AGE_DAYS)).isoformat()
        run_id = f"{okey(region)}-{int(run['at'])}"
        prod_keys = {okey(p): p for p in products}
        rows, dropped = [], 0
        for f in data.get("findings") or []:
            if not isinstance(f, dict) or not f.get("competitor"):
                continue
            url, d = str(f.get("url") or ""), str(f.get("date") or "")[:10]
            if not url.startswith(("http://", "https://")) or not re.fullmatch(r"20\d\d-\d\d-\d\d", d) or d < oldest:
                dropped += 1
                continue
            ours = f.get("our_product")
            ours = prod_keys.get(okey(ours)) if ours else None          # only products D'Besto really sells there
            price = f.get("price") if isinstance(f.get("price"), (int, float)) else None
            rows.append((region, str(f["competitor"])[:80], str(f.get("item") or "")[:160], price,
                         (str(f["promo"])[:240] if f.get("promo") else None), str(f.get("kind") or "lainnya")[:30],
                         ours, url[:400], d, time.time(), run_id))
        if self.verify and rows:
            ok = await self.verify([r[7] for r in rows])
            gone = [r for r in rows if ok.get(r[7]) is False]
            dropped += len(gone)
            rows = [r for r in rows if ok.get(r[7]) is not False]
        with self.store._lock, self.store._conn:
            self.store._conn.executemany("INSERT INTO competitor_watch VALUES(?,?,?,?,?,?,?,?,?,?,?)", rows[:15])
        new = [str(c.get("name"))[:60] for c in data.get("competitors") or []
               if isinstance(c, dict) and c.get("name") and okey(c["name"]) not in {okey(k) for k in known}]
        if new:
            self.edit(region, add=new, source="ditemukan Scout")
        run.update(status="selesai", found=len(rows[:15]), dropped=dropped, newCompetitors=new, cities=cities)
        runs[region] = run
        self.store.set_setting("competitorRuns", runs)
        await self.emit({"type": "competitors.updated", "competitors": self.state()})
        await self.emit({"type": "log", "tone": "ok", "text": (
            f"scout  kompetitor {region}: {len(rows[:15])} temuan" + (f", kompetitor baru: {', '.join(new)}" if new else "")
            + (f" ({dropped} dibuang: tanpa sumber/tanggal atau > 60 hari)" if dropped else ""))})
        return run

    async def wait_idle(self) -> None:
        while any(not t.done() for t in self.tasks.values()):
            await asyncio.gather(*[t for t in self.tasks.values() if not t.done()], return_exceptions=True)

    # ------------------------------------------------------------------ threats
    def threats(self, make: Callable[..., dict[str, Any]]) -> list[dict[str, Any]]:
        """Detector D6: competitor promotions published in the last 14 days, per region."""
        recent = [f for f in self.findings(days=THREAT_DAYS) if f.get("promo")]
        by: dict[str, list[dict[str, Any]]] = {}
        for f in recent:
            by.setdefault(f["region"], []).append(f)
        out = []
        for region, fs in by.items():
            hits = [f for f in fs if f.get("ourProduct")]
            sev = "sedang" if hits else "rendah"
            names = sorted({f["competitor"] for f in fs})
            out.append(make("ancaman_kompetitor", f"wilayah:{okey(region)}", region, 0, severity=sev,
                            title=f"Promo kompetitor di {region}",
                            summary=(f"{len(fs)} promo baru ≤ {THREAT_DAYS} hari dari {', '.join(names[:4])}"
                                     + (f"; {len(hits)} menyaingi produk kita ({', '.join(sorted({h['ourProduct'] for h in hits})[:3])})" if hits else "")
                                     + "."),
                            impact=0, evidence={"findings": fs[:10], "competitors": names}))
        return out
