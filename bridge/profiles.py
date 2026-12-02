"""M8b — Profil Wilayah: riset konteks lokal per wilayah, bukan hanya kompetitor.

Scout meriset setiap wilayah: penduduk (agama mayoritas, usia, pendapatan), kalender lokal (hari besar setempat,
festival, HUT kota), ritme ekonomi (tanggal gajian dominan, ekonomi utama, musim wisata), cuaca, kebiasaan &
lokasi resto, kanal yang dipakai warga. Hasilnya satu kartu per wilayah; setiap fakta wajib punya tautan sumber.

Kegunaan utama: kekuatan momen kalender per wilayah. Contoh: Manado (mayoritas Kristen) -> Natal kuat, Ramadan
lemah; wilayah mayoritas muslim -> Ramadan kuat. Bobot dasar momen (research.moments) dikalikan faktor wilayah.

Urutan kebenaran (spec M8):
  1. koreksi Bos            (Bos paling kenal wilayahnya)
  2. penjualan perusahaan   (lonjakan omset saat momen yang sama tahun lalu)
  3. riset web              (Hermes web_search, bersumber)
  4. umum                   (faktor 1.0, ditandai "profil belum diriset")
Data agama/suku hanya statistik umum wilayah — dipakai untuk waktu & tema promo, tidak untuk menyasar orang.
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
from .research import moments

log = logging.getLogger("bridge.profiles")
Emit = Callable[[dict[str, Any]], Awaitable[None]]

REFRESH_S = 180 * 24 * 3600          # a profile is re-researched about every 6 months
FACTOR_MIN, FACTOR_MAX = 0.2, 2.0
MOMENT_KINDS = {
    "tahun-baru": "Tahun Baru", "valentine": "Valentine", "imlek": "Imlek", "ramadan": "Ramadan",
    "pasca-lebaran": "Pasca-Lebaran", "iduladha": "Idul Adha", "back-to-school": "Kembali Sekolah",
    "hari-anak": "Hari Anak", "hut-ri": "HUT RI", "natal": "Natal", "gajian": "Gajian",
    "9.9": "Promo 9.9", "10.10": "Promo 10.10", "11.11": "Promo 11.11", "12.12": "Promo 12.12",
}
SECTIONS = {"population": "Penduduk", "economy": "Ritme ekonomi", "weather": "Cuaca & musim",
            "locations": "Lokasi & kebiasaan", "channels": "Kanal", "trends": "Tren makanan & promo"}

INSTRUCTIONS = (
    "Kamu Scout riset wilayah untuk D'Besto (restoran ayam goreng, Indonesia). Gunakan web_search (dan web_extract bila "
    "perlu). Jangan login. Cari STATISTIK UMUM wilayah, bukan data orang per orang. Balas HANYA JSON: "
    '{"religion": {"majority": "Islam|Kristen|Katolik|Hindu|Buddha|campuran", "note": "ringkas, mis. ±70% Kristen", "url": "sumber"}, '
    '"population": [{"fact": "usia/pendapatan/UMR/mahasiswa…", "url": "sumber"}], '
    '"economy": [{"fact": "ekonomi utama, musim panen/wisata…", "url": "sumber"}], '
    '"payday": {"day": tanggal gajian dominan 1-31 atau null, "note": "PNS/swasta…", "url": "sumber atau null"}, '
    '"weather": [{"fact": "musim hujan bulan…", "url": "sumber"}], '
    '"locations": [{"fact": "kampus/kantor/perumahan/mal di sekitar outlet, jam ramai…", "url": "sumber"}], '
    '"channels": [{"fact": "GoFood vs GrabFood, sosmed populer…", "url": "sumber"}], '
    '"trends": [{"fact": "menu/minuman/promo yang sedang viral di wilayah ini", "url": "sumber"}], '
    '"localEvents": [{"name": "festival/hari besar/HUT kota", "month": 1-12, "day": 1-31 atau null, "days": lama hari, '
    '"strength": 1-10, "note": "kenapa penting untuk promo", "url": "sumber"}], '
    '"momentFactors": {"<kunci momen>": angka 0.2-2.0}, "momentReasons": {"<kunci momen>": "alasan singkat"}}. '
    "Kunci momen yang boleh: " + ", ".join(MOMENT_KINDS) + ". Faktor 1.0 = sama dengan rata-rata nasional; >1 lebih kuat; "
    "<1 lebih lemah (mis. Ramadan di wilayah mayoritas non-muslim ±0.5, Natal di sana ±1.8). "
    "Setiap fakta WAJIB punya url yang benar-benar kamu temukan. Jangan mengarang; bila tidak ketemu, kosongkan."
)


def clamp(v: Any) -> float | None:
    try:
        return max(FACTOR_MIN, min(FACTOR_MAX, float(v)))
    except (TypeError, ValueError):
        return None


def _url(u: Any) -> str | None:
    u = str(u or "")
    return u[:400] if u.startswith(("http://", "https://")) else None


def _facts(xs: Any) -> list[dict[str, str]]:
    out = []
    for x in xs or []:
        if isinstance(x, dict) and x.get("fact") and _url(x.get("url")):
            out.append({"fact": str(x["fact"])[:240], "url": _url(x["url"])})
    return out[:6]


class Profiles:
    def __init__(self, store: Store, hermes: Hermes, emit: Emit, readiness: Any = None, pipeline: Any = None,
                 competitors: Any = None):
        self.store, self.hermes, self.emit = store, hermes, emit
        self.readiness, self.pipeline, self.competitors = readiness, pipeline, competitors
        self.today: Callable[[], date] = date.today
        self.tasks: dict[str, asyncio.Task] = {}
        self._sales_cache: dict[str, tuple[float, dict[str, Any]]] = {}

    # ---------------------------------------------------------------- storage
    def all(self) -> dict[str, dict[str, Any]]:
        return self.store.get_setting("regionProfiles") or {}

    def get(self, region: str) -> dict[str, Any]:
        p = dict(self.all().get(region) or {"region": region, "status": "belum diriset"})
        p["sales"] = self.sales_evidence(region)
        p["factors"] = {k: self.factor(region, k, p) for k in MOMENT_KINDS}
        return p

    def _save(self, region: str, p: dict[str, Any]) -> None:
        cur = self.all()
        p = {k: v for k, v in p.items() if k not in ("sales", "factors")}
        cur[region] = p
        self.store.set_setting("regionProfiles", cur)

    def state(self) -> dict[str, Any]:
        regions = sorted({r["region"] for r in (self.readiness.cached().get("regions") or [])}) if self.readiness else []
        regions = sorted(set(regions) | set(self.all()))
        return {"profiles": {r: self.get(r) for r in regions}, "moments": MOMENT_KINDS, "sections": SECTIONS,
                "running": [r for r, t in self.tasks.items() if not t.done()], "hermes": self.hermes.enabled}

    def edit(self, region: str, patch: dict[str, Any], by: str = "Bos") -> dict[str, Any]:
        """Bos correction: {"religion": "Kristen", "factors": {"natal": 1.8}, "note": "…", "localEvents": [...]}.
        A factor of null removes the Bos value for that moment."""
        p = dict(self.all().get(region) or {"region": region, "status": "belum diriset"})
        ov = dict(p.get("override") or {})
        if "religion" in patch:
            ov["religion"] = str(patch["religion"] or "")[:40] or None
        if "note" in patch:
            ov["note"] = str(patch["note"] or "")[:400] or None
        f = dict(ov.get("factors") or {})
        for k, v in (patch.get("factors") or {}).items():
            if k not in MOMENT_KINDS:
                raise ValueError(f"momen {k} tidak dikenal")
            if v is None:
                f.pop(k, None)
                continue
            c = clamp(v)
            if c is None:
                raise ValueError(f"faktor {k} harus angka {FACTOR_MIN}–{FACTOR_MAX}")
            f[k] = c
        ov["factors"] = f
        if "localEvents" in patch:
            evs = []
            for e in patch["localEvents"] or []:
                if isinstance(e, dict) and e.get("name") and 1 <= int(e.get("month") or 0) <= 12:
                    evs.append({"name": str(e["name"])[:80], "month": int(e["month"]), "day": int(e.get("day") or 1),
                                "days": max(1, min(31, int(e.get("days") or 3))),
                                "strength": max(1, min(10, int(e.get("strength") or 5))), "note": str(e.get("note") or "")[:200],
                                "source": f"diisi {by}"})
            ov["localEvents"] = evs
        ov.update(by=by, at=time.time())
        p["override"] = ov
        self._save(region, p)
        return self.get(region)

    # ------------------------------------------------------------ the factors
    def factor(self, region: str | None, kind: str, p: dict[str, Any] | None = None) -> dict[str, Any]:
        """{"value": 1.8, "source": "koreksi Bos" | "penjualan …" | "riset web: …" | "umum", "reason": str}"""
        if not region:
            return {"value": 1.0, "source": "umum", "reason": ""}
        p = p if p is not None else (self.all().get(region) or {})
        ov = (p.get("override") or {}).get("factors") or {}
        if kind in ov:
            return {"value": ov[kind], "source": "koreksi Bos", "reason": (p.get("override") or {}).get("note") or ""}
        sales = (p.get("sales") if "sales" in p else self.sales_evidence(region)).get(kind)
        if sales and sales.get("factor") is not None:
            return {"value": sales["factor"], "source": f"penjualan {sales['label']} {sales['year']}",
                    "reason": f"omset {sales['changePct']:+g}% saat momen vs 28 hari sebelumnya"}
        web = (p.get("momentFactors") or {}).get(kind)
        if web is not None:
            return {"value": web, "source": "riset web", "reason": (p.get("momentReasons") or {}).get(kind, "")}
        return {"value": 1.0, "source": "umum", "reason": "profil wilayah belum diriset" if not p.get("researchedAt") else ""}

    def weighted_moments(self, region: str | None, start: date, end: date, p: dict[str, Any] | None = None
                         ) -> list[dict[str, Any]]:
        """National moments with the region's factor applied + the region's own local events."""
        p = p if p is not None else (self.get(region) if region else {})
        out = []
        for m in moments(start, end):
            f = self.factor(region, m["kind"], p) if region else {"value": 1.0, "source": "umum", "reason": ""}
            out.append({**m, "baseWeight": m["weight"], "weight": round(m["weight"] * f["value"], 1), "factor": f})
        evs = ((p.get("override") or {}).get("localEvents") or []) + (p.get("localEvents") or [])
        seen = set()
        for e in evs:
            if e["name"].lower() in seen:
                continue
            seen.add(e["name"].lower())
            for y in range(start.year, end.year + 1):
                try:
                    s = date(y, e["month"], min(28, e.get("day") or 1))
                except ValueError:
                    continue
                if start <= s < end:
                    out.append({"key": f"lokal-{re.sub(r'[^a-z0-9]+', '-', e['name'].lower())}-{s.isoformat()}",
                                "kind": "lokal", "label": e["name"], "start": s, "end": s + timedelta(days=e.get("days", 3) - 1),
                                "weight": e.get("strength", 5), "baseWeight": e.get("strength", 5), "objective": "acquisition",
                                "estimate": e.get("day") is None, "online": False, "local": True,
                                "factor": {"value": 1.0, "source": e.get("source") or "riset web", "reason": e.get("note", "")},
                                "url": e.get("url")})
        return sorted(out, key=lambda m: (m["start"], -m["weight"]))

    # ------------------------------------------------- company sales evidence
    def sales_evidence(self, region: str) -> dict[str, dict[str, Any]]:
        """Per moment kind: omset during last year's moment vs the 28 days before it (company data beats web).
        Cached 10 minutes: the archive changes by sync/upload, not per request."""
        hit = self._sales_cache.get(region)
        if hit and time.time() - hit[0] < 600:
            return hit[1]
        out = self._sales_evidence(region)
        self._sales_cache[region] = (time.time(), out)
        return out

    def _sales_evidence(self, region: str) -> dict[str, dict[str, Any]]:
        if not self.readiness:
            return {}
        names = self.readiness.sales_outlets(region)
        if not names:
            return {}
        conn = sqlite3.connect(Path(self.store.path).resolve().as_uri() + "?mode=ro", uri=True, check_same_thread=False)
        try:
            ph = ",".join("?" * len(names))
            try:
                lo, hi = conn.execute(f"SELECT MIN(date), MAX(date) FROM omset_daily WHERE outlet IN ({ph})", names).fetchone()
            except sqlite3.OperationalError:
                return {}
            if not lo:
                return {}
            d0, d1 = date.fromisoformat(lo), date.fromisoformat(hi)
            out: dict[str, dict[str, Any]] = {}
            for m in moments(d0 + timedelta(days=28), d1 - timedelta(days=1)):
                if m["kind"] == "gajian" or m["end"] > d1:
                    continue
                b0, b1 = m["start"] - timedelta(days=28), m["start"] - timedelta(days=1)

                def avg(a: date, b: date) -> float | None:
                    s, n = conn.execute(f"SELECT SUM(sales), COUNT(DISTINCT date) FROM omset_daily WHERE outlet IN ({ph}) "
                                        "AND date BETWEEN ? AND ?", [*names, a.isoformat(), b.isoformat()]).fetchone()
                    return (s or 0) / n if n and n >= max(2, (b - a).days * 0.6) else None
                during, before = avg(m["start"], m["end"]), avg(b0, b1)
                if not during or not before:
                    continue
                chg = round((during - before) / before * 100, 1)
                # +40% omset during the moment ≈ factor 1.4; never below the clamp
                out[m["kind"]] = {"label": m["label"], "year": m["start"].year, "changePct": chg,
                                  "factor": clamp(1 + chg / 100), "from": m["start"].isoformat(), "to": m["end"].isoformat()}
            return out
        finally:
            conn.close()

    # --------------------------------------------------------------- research
    def due(self, region: str) -> bool:
        p = self.all().get(region) or {}
        return time.time() - float(p.get("researchedAt") or 0) >= REFRESH_S

    def start(self, region: str, reason: str, force: bool = False) -> asyncio.Task | None:
        t = self.tasks.get(region)
        if t and not t.done():
            return t
        if not force and not self.due(region):
            return None
        self.tasks[region] = asyncio.get_running_loop().create_task(self.research(region, reason))
        return self.tasks[region]

    async def research(self, region: str, reason: str = "") -> dict[str, Any]:
        p = dict(self.all().get(region) or {"region": region})
        if not self.hermes.enabled:
            p.update(status="tidak tersedia", error="riset web belum tersedia — butuh model yang bisa mencari di internet", triedAt=time.time())
            self._save(region, p)
            await self.emit({"type": "profiles.updated", "region": region})
            return p
        cities: list[str] = []
        if self.competitors:
            cities, _ = await asyncio.to_thread(self.competitors._context, region)
        if self.pipeline:
            await self.pipeline._agent("scout", "working", None, "hermes:riset_wilayah")
        prompt = (f"Hari ini {self.today().isoformat()}. Riset profil wilayah {region}"
                  f"{' (kota: ' + ', '.join(cities) + ')' if cities else ''} untuk merencanakan promo restoran setahun ke depan.\n"
                  "Yang dicari: agama mayoritas & komposisi penduduk, usia & pendapatan/UMR, hari besar & festival lokal, "
                  "HUT kota/kabupaten, tanggal gajian dominan, ekonomi utama & musim wisata/panen, musim hujan, "
                  "kampus/kantor/perumahan di sekitar, aplikasi pesan-antar & sosmed yang dominan. "
                  "Lalu beri faktor kekuatan tiap momen promo nasional untuk wilayah ini.")
        try:
            out = await self.hermes.run(prompt, INSTRUCTIONS, agent="scout")
        except HermesError as exc:
            p.update(status="gagal", error=str(exc)[:200], triedAt=time.time())
            self._save(region, p)
            await self.emit({"type": "log", "tone": "warn", "text": f"scout  riset wilayah {region} gagal: {exc}"})
            await self.emit({"type": "profiles.updated", "region": region})
            return p
        finally:
            if self.pipeline:
                await self.pipeline._agent("scout", "idle", None, None)
        data = extract_json(out) or {}
        rel = data.get("religion") if isinstance(data.get("religion"), dict) else {}
        pay = data.get("payday") if isinstance(data.get("payday"), dict) else {}
        evs = []
        for e in data.get("localEvents") or []:
            try:
                if isinstance(e, dict) and e.get("name") and _url(e.get("url")) and 1 <= int(e.get("month") or 0) <= 12:
                    evs.append({"name": str(e["name"])[:80], "month": int(e["month"]),
                                "day": int(e["day"]) if e.get("day") else None, "days": max(1, min(31, int(e.get("days") or 3))),
                                "strength": max(1, min(10, int(e.get("strength") or 5))), "note": str(e.get("note") or "")[:200],
                                "url": _url(e["url"]), "source": "riset web"})
            except (TypeError, ValueError):
                continue
        factors = {k: c for k, v in (data.get("momentFactors") or {}).items() if k in MOMENT_KINDS and (c := clamp(v)) is not None}
        reasons = {k: str(v)[:200] for k, v in (data.get("momentReasons") or {}).items() if k in factors}
        p.update(
            status="selesai", researchedAt=time.time(), reason=reason, cities=cities, error=None,
            religion=({"majority": str(rel.get("majority") or "")[:40], "note": str(rel.get("note") or "")[:200],
                       "url": _url(rel.get("url"))} if rel.get("majority") and _url(rel.get("url")) else None),
            payday=({"day": int(pay["day"]), "note": str(pay.get("note") or "")[:200], "url": _url(pay.get("url"))}
                    if str(pay.get("day") or "").isdigit() and 1 <= int(pay["day"]) <= 31 else None),
            localEvents=evs[:12], momentFactors=factors, momentReasons=reasons,
            **{k: _facts(data.get(k)) for k in SECTIONS})
        self._save(region, p)
        n = sum(len(p.get(k) or []) for k in SECTIONS) + len(evs)
        await self.emit({"type": "profiles.updated", "region": region})
        await self.emit({"type": "log", "tone": "ok", "text": (
            f"scout  profil wilayah {region}: {n} fakta bersumber"
            + (f", mayoritas {p['religion']['majority']}" if p.get("religion") else "")
            + (f", {len(evs)} event lokal" if evs else ""))})
        return p

    async def wait_idle(self) -> None:
        while any(not t.done() for t in self.tasks.values()):
            await asyncio.gather(*[t for t in self.tasks.values() if not t.done()], return_exceptions=True)

    # ---------------------------------------------------------- for Strategi
    def brief(self, region: str, horizon_days: int = 365) -> dict[str, Any]:
        """Compact profile for the Strategi prompt and the region report."""
        p = self.get(region)
        t = self.today()
        top = sorted(self.weighted_moments(region, t, t + timedelta(days=horizon_days), p),
                     key=lambda m: -m["weight"])[:8]
        ov = p.get("override") or {}
        return {
            "status": p.get("status"), "researched": bool(p.get("researchedAt")),
            "religion": ov.get("religion") or (p.get("religion") or {}).get("majority"),
            "religionNote": (p.get("religion") or {}).get("note"), "bosNote": ov.get("note"),
            "payday": p.get("payday"),
            "facts": {SECTIONS[k]: [f["fact"] for f in p.get(k) or []][:3] for k in SECTIONS if p.get(k)},
            "topMoments": [{"label": m["label"], "start": m["start"].isoformat(), "weight": m["weight"],
                            "factor": m["factor"]["value"], "source": m["factor"]["source"], "reason": m["factor"]["reason"]}
                           for m in sorted(top, key=lambda m: m["start"])],
            "sources": sorted({f["url"] for k in SECTIONS for f in p.get(k) or []}
                              | {e["url"] for e in p.get("localEvents") or [] if e.get("url")}
                              | ({p["religion"]["url"]} if p.get("religion") else set()))[:12],
        }
