"""M8 — Berkas Wilayah: satu laporan per wilayah, disusun tim sebelum sampai ke Bos.

Alur (keputusan Bos, Des 2026):
  Data      merapikan data & menandai SINYAL (masalah yang terdeteksi Analis). Tidak menganalisis, tidak mengusulkan.
  Scout     riset wilayah: kompetitor (competitors.py) + profil wilayah (profiles.py: agama mayoritas, event lokal,
            ritme ekonomi, kanal…). Gagal riset tidak menghentikan berkas — lanjut dengan catatan.
  Strategi  merancang program BEBAS (Hermes) untuk mencapai tujuan: tidak terpatok katalog atau 3 opsi. Katalog lama
  + Finance hanya jadi contoh & cadangan saat Hermes mati. Finance menghitung setiap angka dari arsip; biaya yang
            belum ada datanya TIDAK dikarang — pos itu bertanda "data belum ada" dan masuk Permintaan Data.
  Desainer  membuat gambar sebelum diajukan, supaya Bos tinggal melihat.
  Bos       satu laporan per wilayah; keputusan per program: ACC / Revisi (kembali ke Strategi + Finance dengan
            catatan Bos) / Tolak. Materi baru masuk Studio Siaran setelah ACC.
  Radar     program berjalan dipantau (tracking.py); usulan pembaruan muncul di laporan wilayahnya.

Sinyal baru di wilayah yang laporannya belum diputuskan digabung ke laporan itu.
Program tetap disimpan di tabel `program` (skema M7) supaya eksekusi, pemantauan, materi, dan laporan PDF/Excel
tetap bekerja. Status program di alur ini: disusun -> diajukan -> dipilih (ACC) | ditolak; revisi -> disusun lagi.
"""
from __future__ import annotations

import asyncio
import json
import logging
import time
import uuid
from datetime import date, timedelta
from typing import Any, Awaitable, Callable

from .db import Store
from .hermes import HermesError, extract_json
from .programs import KIND
from .readiness import okey

log = logging.getLogger("bridge.casefile")
Emit = Callable[[dict[str, Any]], Awaitable[None]]

SCHEMA = """
CREATE TABLE IF NOT EXISTS casefile (id TEXT PRIMARY KEY, region TEXT, status TEXT, created_at REAL, body TEXT);
CREATE INDEX IF NOT EXISTS ix_casefile_region ON casefile(region, status);
"""
OPEN_CF = ("riset", "strategi", "desain", "menunggu_bos")
DRAFT = ("disusun", "diajukan")
LIVE = ("dipilih", "berjalan", "melenceng")
STAGE_LABEL = {"riset": "Riset wilayah", "strategi": "Strategi + Finance", "desain": "Desain",
               "menunggu_bos": "Menunggu Bos", "selesai": "Selesai diputuskan"}
MAX_SIGNALS = 6               # per round; the rest is listed as "dipantau" so the report stays readable
REJECT_QUIET_S = 14 * 24 * 3600   # a problem whose program the Bos rejected waits this long before a new proposal
MAX_UPLIFT = 50.0             # a Strategi assumption above this is capped (and said so)
SEV_RANK = {"tinggi": 0, "sedang": 1, "rendah": 2, "info": 3}
# Fokus pengajuan (Bos, Des 2026): while the resto data is still thin (almost every resto looks "sick"), only promo
# programs per region are proposed. Operational signals (resto sakit, stok, target per resto) stay visible as context.
FOCUS = {"promo": "Promo per wilayah", "semua": "Semua jenis program"}
PROMO_SIGNALS = ("omset_turun", "online_turun", "produk_lemah", "produk_baru", "ancaman_kompetitor", "peluang_momen", "usulan_chat")
REGION_SCOPES = ("wilayah:", "momen:", "produk:", "chat:")
PROMO_KINDS = ("promo_paket", "event_lokal", "kampanye_lokal", "aktivasi_online", "promo_jam_sepi")
# M9: signals a running (or not yet started) program can absorb — Strategi proposes a new version instead of a new program
MARKET = ("omset_turun", "online_turun", "produk_lemah", "produk_baru", "ancaman_kompetitor", "target_bulanan", "peluang_momen")

INSTRUCTIONS = (
    "Kamu tim Strategi + Finance D'Besto (restoran ayam goreng, Indonesia). Rancang program untuk satu WILAYAH. "
    "Bebas memilih cara apa pun (promo, event, kolaborasi, menu, kanal online, operasional, momen lokal…) — "
    "yang penting tujuannya tercapai dan masuk akal untuk wilayah itu (pakai profil wilayah & temuan kompetitor). "
    "Satu program boleh untuk seluruh wilayah atau beberapa resto. Jangan memanggil tool. "
    "ANGKA: jangan mengarang harga. Untuk biaya, pakai unitKey dari daftar harga arsip bila ada; bila tidak ada, "
    "isi unitPrice null (Finance akan menandai 'data belum ada'). Balas HANYA JSON: "
    '{"summary": "kondisi wilayah 2-3 kalimat", "programs": [{"title": "nama program", "covers": ["id sinyal"], '
    '"basedOn": "jenis katalog terdekat atau null", "idea": "pendekatan singkat", "why": "alasan memakai data/riset", '
    '"actions": ["langkah kerja"], "startInDays": angka, "durationDays": angka, "upliftPct": angka atau null, '
    '"upliftReason": "dasar perkiraan", "costItems": [{"item": "nama", "qty": angka, "unitKey": "poster|spanduk|xbanner|kol|null", '
    '"unitPrice": null}], "theme": "tema materi visual (mis. nuansa Natal)", "outlets": ["resto bila tidak seluruh wilayah"], '
    '"replaces": "id program berjalan yang diperbarui atau null"}], '
    '"notes": "catatan untuk Bos"}. Maksimal 4 program. Bahasa Indonesia yang ringkas.'
)


def rp(v: float | None) -> str:
    return "-" if v is None else ("-" if v < 0 else "") + "Rp" + f"{abs(round(v)):,}".replace(",", ".")


class Casefiles:
    def __init__(self, store: Store, emit: Emit, programs: Any, hermes: Any = None, competitors: Any = None,
                 profiles: Any = None, materials: Any = None, pipeline: Any = None):
        self.store, self.emit, self.programs, self.hermes = store, emit, programs, hermes
        self.competitors, self.profiles, self.materials, self.pipeline = competitors, profiles, materials, pipeline
        self.delay = 1.2                    # seconds per desk-to-desk walk in the 3D office; tests set 0
        self.tasks: dict[str, asyncio.Task] = {}
        self._again: set[str] = set()       # regions that got new signals while their task ran
        self._extra: dict[str, list[dict[str, Any]]] = {}   # M10: Bos requests from Tanya Tim, waiting for their round
        with store._lock, store._conn:
            store._conn.executescript(SCHEMA)

    # ------------------------------------------------------------ storage
    def list(self, include_done: bool = True) -> list[dict[str, Any]]:
        with self.store._lock:
            rows = self.store._conn.execute("SELECT body FROM casefile" + ("" if include_done else
                                            " WHERE status != 'selesai'") + " ORDER BY created_at DESC").fetchall()
        return [json.loads(r[0]) for r in rows]

    def get(self, cid: str) -> dict[str, Any] | None:
        with self.store._lock:
            r = self.store._conn.execute("SELECT body FROM casefile WHERE id=?", (cid,)).fetchone()
        return json.loads(r[0]) if r else None

    def _put(self, cf: dict[str, Any]) -> None:
        cf["updatedAt"] = time.time()
        with self.store._lock, self.store._conn:
            self.store._conn.execute("INSERT OR REPLACE INTO casefile VALUES(?,?,?,?,?)",
                                     (cf["id"], cf["region"], cf["status"], cf["createdAt"], json.dumps(cf, ensure_ascii=False)))

    def open_for(self, region: str) -> dict[str, Any] | None:
        with self.store._lock:
            r = self.store._conn.execute("SELECT body FROM casefile WHERE region=? AND status != 'selesai' "
                                         "ORDER BY created_at DESC LIMIT 1", (region,)).fetchone()
        return json.loads(r[0]) if r else None

    def view(self, cf: dict[str, Any]) -> dict[str, Any]:
        """The report: casefile + its programs (with materials) + open update proposals for the region."""
        progs = [p for pid in cf.get("programIds") or [] if (p := self.programs.get(pid))]
        tr = getattr(self.programs, "tracker", None)
        ups = [u for u in (tr.proposals() if tr else []) if u["status"] == "open"
               and (self.programs.get(u["programId"]) or {}).get("region") == cf["region"]]
        return {**cf, "programs": progs, "updates": ups, "stageLabel": STAGE_LABEL.get(cf["status"], cf["status"]),
                "waiting": sum(1 for p in progs if p["status"] == "diajukan")}

    def state(self) -> dict[str, Any]:
        cfs = self.list()
        return {"casefiles": [self.view(c) for c in cfs if c["status"] != "selesai"] + [self.view(c) for c in cfs
                                                                                       if c["status"] == "selesai"][:20],
                "running": [r for r, t in self.tasks.items() if not t.done() and ":" not in r and r != "reset-scan"],
                "stages": STAGE_LABEL,
                "focus": self.focus(), "focuses": FOCUS}

    def waiting_count(self) -> int:
        return sum(1 for c in self.list(include_done=False) if c["status"] == "menunggu_bos")

    # ------------------------------------------------------------ signals
    def _covered(self) -> set[str]:
        """Problem ids already handled: taken into an open casefile, or by a draft / live program. Signals the casefile
        only *watches* (beyond MAX_SIGNALS) stay open and get their turn once the Bos has decided the report."""
        out: set[str] = set()
        for c in self.list(include_done=False):
            out |= set(c.get("signalIds") or [])
        recent = time.time() - REJECT_QUIET_S
        for p in self.programs.list_programs(include_old=True):
            if p["status"] in DRAFT + LIVE or (p["status"] == "ditolak" and (p.get("decision") or {}).get("at", 0) > recent):
                out |= set(p.get("problemIds") or [p["problemId"]])     # a rejection is not re-proposed for 14 days
        return out

    def focus(self) -> str:
        f = self.store.get_setting("casefileFocus")
        return f if f in FOCUS else "promo"

    def proposable(self, p: dict[str, Any]) -> bool:
        """In 'promo' focus only region-level market signals become programs."""
        if self.focus() == "semua":
            return True
        return p["kind"] in PROMO_SIGNALS and str(p.get("scope") or "").startswith(REGION_SCOPES)

    def pending(self, problems: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
        covered = self._covered()
        by: dict[str, list[dict[str, Any]]] = {}
        for p in problems:
            if p["status"] == "aktif" and p.get("region") and p["severity"] != "info" and p["id"] not in covered \
                    and self.proposable(p):
                by.setdefault(p["region"], []).append(p)
        return by

    def context(self, region: str, problems: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Resto-level signals of the region that are not programmed in 'promo' focus — shown to Strategi and the Bos
        as context (which restos to aim the promo at), never proposed on their own."""
        if self.focus() == "semua":
            return []
        out = [p for p in problems if p["status"] == "aktif" and p.get("region") == region and not self.proposable(p)
               and p["severity"] != "info"]
        rank = {"tinggi": 0, "sedang": 1, "rendah": 2}
        out.sort(key=lambda p: (rank.get(p["severity"], 9), -(p.get("impact") or 0)))
        return [self._sig(p) for p in out[:12]]

    def set_focus(self, focus: str) -> dict[str, Any]:
        if focus not in FOCUS:
            raise ValueError("fokus harus 'promo' atau 'semua'")
        self.store.set_setting("casefileFocus", focus)
        return {"focus": focus, "retired": self.apply_focus()}

    def apply_focus(self) -> int:
        """Drafts that no longer fit the focus leave the Baki Bos (never decided programs only); a report left empty
        is closed. Chosen / running programs are untouched."""
        if self.focus() == "semua":
            return 0
        n = 0
        for cf in self.list(include_done=False):
            keep = []
            for pid in cf.get("programIds") or []:
                prog = self.programs.get(pid)
                if prog and prog["status"] in DRAFT and prog["kind"] not in PROMO_KINDS and not prog.get("requested"):
                    self._set_status(pid, "kedaluwarsa", note="di luar fokus pengajuan (promo per wilayah)")
                    n += 1
                else:
                    keep.append(pid)
            if keep != (cf.get("programIds") or []):
                cf["programIds"] = keep
                live = [self.programs.get(x) for x in keep]
                if not any(x and x["status"] in DRAFT for x in live) and cf["status"] == "menunggu_bos":
                    cf.update(status="selesai", decidedAt=time.time(), note="ditutup: tidak ada program promo")
                self._put(cf)
        return n

    def on_signals(self, problems: list[dict[str, Any]], reason: str = "sinyal baru") -> list[str]:
        """Called by the Analyst after each scan. Starts (or queues) a casefile round for every region with new signals."""
        started = []
        for region, sigs in self.pending(problems).items():
            cf = self.open_for(region)
            if cf and not ({p["id"] for p in sigs} - {w["id"] for w in cf.get("watch") or []}):
                continue                          # nothing new: the watched rest waits for the next report
            if self.start(region, reason):
                started.append(region)
        return started

    def start(self, region: str, reason: str, extra: list[dict[str, Any]] | None = None) -> bool:
        if extra:
            self._extra.setdefault(region, []).extend(extra)
        t = self.tasks.get(region)
        if t and not t.done():
            self._again.add(region)
            return False
        self.tasks[region] = asyncio.get_running_loop().create_task(self._run(region, reason))
        return True

    async def wait_idle(self) -> None:
        while any(not t.done() for t in self.tasks.values()):
            await asyncio.gather(*[t for t in self.tasks.values() if not t.done()], return_exceptions=True)

    async def _run(self, region: str, reason: str) -> None:
        try:
            while True:
                self._again.discard(region)
                await self.process(region, reason)
                if region not in self._again:
                    return
                reason = "sinyal baru masuk saat berkas disusun"
        except Exception:  # noqa: BLE001
            log.exception("casefile %s failed", region)

    # ------------------------------------------------------------ the flow
    async def _step(self, cf: dict[str, Any], agent: str, label: str, text: str, prev: str | None = None,
                    fetch: str | None = None) -> None:
        if prev and prev != agent:
            await self.emit({"type": "agent.handoff", "from": prev, "to": agent, "casefileId": cf["id"]})
        if fetch:
            await self.emit({"type": "archive.fetch", "agentId": agent, "what": fetch})
        await self._agent(agent, "working", cf["id"], "berkas_wilayah")
        await self.emit({"type": "agent.message", "agentId": agent, "text": text})
        if self.delay:
            await asyncio.sleep(self.delay)
        cf.setdefault("steps", []).append({"agent": agent, "label": label, "text": text, "at": time.time()})
        cf["steps"] = cf["steps"][-40:]
        self._put(cf)
        await self.emit({"type": "casefile.updated", "casefile": self.view(cf)})

    async def _agent(self, agent: str, state: str, cid: str | None, tool: str | None) -> None:
        """Through the pipeline when there is one, so a long job holding the agent (a Google pull) is respected."""
        if self.pipeline is not None and agent in getattr(self.pipeline, "agents", {}):
            await self.pipeline._agent(agent, state, cid, tool)
        else:
            await self.emit({"type": "agent.task", "agentId": agent, "state": state, "campaignId": cid, "tool": tool})

    async def _idle(self, agent: str) -> None:
        await self._agent(agent, "idle", None, None)

    async def process(self, region: str, reason: str = "") -> dict[str, Any] | None:
        analyst_problems = self._problems()
        extra = self._extra.pop(region, [])          # Bos requests go first and are never "already covered"
        signals = self.pending(analyst_problems).get(region) or []
        signals = extra + [p for p in signals if p["id"] not in {x["id"] for x in extra}]
        if not signals:
            return None
        signals.sort(key=lambda p: (p["kind"] != "usulan_chat" and not p.get("requested"), SEV_RANK.get(p["severity"], 9),
                                    -(p.get("impact") or 0)))
        cf = self.open_for(region)
        now = time.time()
        if not cf:
            cf = {"id": f"BW-{okey(region)[:12]}-{int(now)}", "region": region, "createdAt": now, "status": "riset",
                  "signalIds": [], "signals": [], "watch": [], "programIds": [], "steps": [], "rounds": 0, "reason": reason}
        cf["rounds"] = cf.get("rounds", 0) + 1
        if cf.get("signals"):                     # a report already exists: merge only what is really new
            seen = {w["id"] for w in cf.get("watch") or []}
            signals = [p for p in signals if p["id"] not in seen] or signals
        room = MAX_SIGNALS if not cf.get("signals") else max(1, MAX_SIGNALS - len(cf["signals"]) // 2)
        take, rest = signals[:room], signals[room:]
        cf["signalIds"] = list(dict.fromkeys((cf.get("signalIds") or []) + [p["id"] for p in take]))
        cf["signals"] = (cf.get("signals") or []) + [self._sig(p) for p in take]
        watch = {w["id"]: w for w in cf.get("watch") or []}
        for p in take:
            watch.pop(p["id"], None)
        for p in rest:                            # seen, not programmed this round; they come back in the next report
            watch[p["id"]] = self._sig(p)
        cf["watch"] = list(watch.values())
        cf["context"] = self.context(region, analyst_problems)
        cf["status"] = "riset"
        self._put(cf)
        await self.emit({"type": "log", "tone": "info", "text": f"berkas  {region}: {len(signals)} sinyal dari Data → Scout"})

        # 1. Data hands the signals over (it only tidied & flagged them); calendar moments come from Kalender
        moments_only = all(p["kind"] == "peluang_momen" for p in take)
        first = "kalender" if moments_only else "data"
        await self._step(cf, first, "Momen" if moments_only else "Sinyal",
                         f"{len(signals)} {'momen' if moments_only else 'sinyal'} di {region}: "
                         + "; ".join(p["title"] for p in take[:3]))
        await self._idle(first)
        ups = self._upgrades(take)
        if ups:
            today = self.programs.today().isoformat()
            cf["upgrades"] = {sid: {"programId": o["id"], "title": o["title"], "running": o["start"] <= today}
                              for sid, o in ups.items()}

        # 2. Scout: competitors + region profile
        cf["research"] = await self._research(cf)
        await self._step(cf, "scout", "Riset wilayah", self._research_text(cf["research"]), prev=first)
        await self._idle("scout")

        # 3. Strategi + Finance
        cf["status"] = "strategi"
        self._put(cf)
        await self._step(cf, "strategi", "Rancangan program", "Merancang program untuk wilayah ini…", prev="scout",
                         fetch="data penjualan & PnL wilayah")
        progs, notes, how = await self._design(cf, take)
        await self._step(cf, "kalkulus", "Perhitungan", f"{len(progs)} program dihitung dari arsip"
                         + (f"; {sum(len(p.get('missingData') or []) for p in progs)} pos biaya belum ada datanya"
                            if any(p.get("missingData") for p in progs) else ""), prev="strategi", fetch="harga, HPP & biaya")
        await self._idle("strategi")
        await self._idle("kalkulus")
        await self._price_research(cf, progs, prev="kalkulus")
        cf["summary"] = notes.get("summary") or cf.get("summary")
        cf["notes"] = notes.get("notes") or cf.get("notes")
        cf["designedBy"] = how
        self._save_programs(cf, progs)

        # 4. Desainer: pictures before the Bos sees the report
        cf["status"] = "desain"
        self._put(cf)
        await self._materials(cf, progs, prev="kalkulus")

        # 5. To the Bos
        for p in progs:
            self._set_status(p["id"], "diajukan")
        cf["status"] = "menunggu_bos"
        cf["submittedAt"] = time.time()
        cf["dataRequests"] = self._data_requests(cf)
        self._put(cf)
        await self.emit({"type": "agent.handoff", "from": "desainer", "to": "bos", "casefileId": cf["id"]})
        await self.emit({"type": "casefile.updated", "casefile": self.view(cf)})
        await self.emit({"type": "programs.updated", "programs": self.programs.state()})
        await self.emit({"type": "log", "tone": "warn", "text": f"berkas  laporan wilayah {region} siap untuk Bos — "
                                                               f"{len(progs)} program menunggu keputusan"})
        return self.view(cf)

    def _upgrades(self, signals: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
        """M9: new data that fits a program that is running (or ACC'd but not started yet) -> an update of that program.
        A region-wide program absorbs any market signal of its region; an outlet program only signals of that outlet."""
        live = [p for p in self.programs.list_programs() if p["status"] in LIVE]
        out: dict[str, dict[str, Any]] = {}
        for sig in signals:
            if sig["kind"] not in MARKET:
                continue
            for p in live:
                if p.get("region") != sig.get("region") or sig["id"] in (p.get("problemIds") or [p["problemId"]]):
                    continue
                scope = p["problemId"].split(":", 1)[1] if ":" in p["problemId"] else ""
                if scope.startswith(("wilayah:", "momen:")) or scope == sig.get("scope"):
                    out[sig["id"]] = p
                    break
        return out

    def _problems(self) -> list[dict[str, Any]]:
        an = getattr(self, "analyst", None)
        return an.problems() if an else []

    @staticmethod
    def _sig(p: dict[str, Any]) -> dict[str, Any]:
        return {"id": p["id"], "kind": p["kind"], "kindLabel": p.get("kindLabel"), "title": p["title"],
                "summary": p["summary"], "severity": p["severity"], "impact": p.get("impact"),
                **({"requested": True} if p.get("requested") else {})}

    # ------------------------------------------------------------ research
    async def _research(self, cf: dict[str, Any]) -> dict[str, Any]:
        region = cf["region"]
        out: dict[str, Any] = {"at": time.time()}
        await self.emit({"type": "agent.task", "agentId": "scout", "state": "working", "campaignId": cf["id"], "tool": "riset_wilayah"})
        jobs = []
        if self.competitors and self.competitors.due(region):
            jobs.append(self.competitors.research(region, f"berkas wilayah {cf['id']}"))
        if self.profiles:
            t = self.profiles.start(region, f"berkas wilayah {cf['id']}")
            if t:
                jobs.append(t)
        if jobs:
            try:
                await asyncio.wait_for(asyncio.gather(*jobs, return_exceptions=True), timeout=600)
            except asyncio.TimeoutError:
                out["note"] = "riset belum selesai dalam 10 menit — strategi memakai data yang ada"
        if self.competitors:
            run = self.competitors.runs().get(region) or {}
            out["competitors"] = self.competitors.findings(region)[:8]
            out["competitorStatus"] = run.get("status") or "belum diriset"
            if run.get("error"):
                out["competitorError"] = run["error"]
        if self.profiles:
            out["profile"] = await asyncio.to_thread(self.profiles.brief, region)
        return out

    @staticmethod
    def _research_text(r: dict[str, Any]) -> str:
        parts = [f"{len(r.get('competitors') or [])} temuan kompetitor"]
        pf = r.get("profile") or {}
        if pf.get("religion"):
            parts.append(f"mayoritas {pf['religion']}")
        top = sorted(pf.get("topMoments") or [], key=lambda m: -m["weight"])[:2]
        if top:
            parts.append("momen terkuat: " + ", ".join(m["label"] for m in top))
        if not pf.get("researched"):
            parts.append("profil wilayah belum diriset")
        return "; ".join(parts)

    # ------------------------------------------------------------ strategi + finance
    async def _design(self, cf: dict[str, Any], signals: list[dict[str, Any]], revise: dict[str, Any] | None = None,
                      exclude: set[str] | None = None) -> tuple[list[dict[str, Any]], dict[str, Any], str]:
        """-> (programs, {"summary", "notes"}, "hermes" | "katalog")."""
        catalog = {p["id"]: await asyncio.to_thread(self._catalog, p) for p in signals}
        if self.hermes is not None and getattr(self.hermes, "enabled", False):
            try:
                return (*await self._design_hermes(cf, signals, catalog, revise), "hermes")
            except (HermesError, ValueError) as exc:
                log.warning("strategi hermes failed: %s", exc)
                cf["strategiNote"] = f"Hermes gagal ({str(exc)[:120]}) — program diambil dari katalog"
        progs: list[dict[str, Any]] = []
        by_title: dict[str, dict[str, Any]] = {}
        taken = set(exclude or ())                # titles already in the report (a revision must not copy them)
        if revise:                                # Hermes is off: take the next catalog option for the same signals
            for p in signals:
                alt = next((o for o in catalog[p["id"]] if o["title"] not in taken and o["title"] != revise["title"]), None)
                if alt:
                    alt = dict(alt, revision=revise,
                               why=f"Revisi tanpa Hermes: alternatif katalog berikutnya. Catatan Bos dicatat: {revise['notes']}")
                    return [self._finish(alt, cf, [p])], {"summary": None, "notes": None}, "katalog"
            return [], {"summary": None, "notes": None}, "katalog"
        for p in signals:
            opts = catalog[p["id"]]
            if not opts:
                continue
            # the same region-wide program for several signals (omset wilayah, online, kompetitor…) is ONE program
            best = next((o for o in opts if o["title"] not in by_title), None)
            if best is None:
                same = by_title[opts[0]["title"]]
                same["problemIds"].append(p["id"])
                same.setdefault("alsoFor", []).append(p["title"])
                continue
            best = dict(best)
            best["alternatives"] = [{"title": o["title"], "net": o["projection"]["net"]} for o in opts if o["title"] != best["title"]][:2]
            old = (cf.get("upgrades") or {}).get(p["id"])
            if old:
                best = self._as_upgrade(best, old, [p])
                if best["title"] in by_title:
                    by_title[best["title"]]["problemIds"].append(p["id"])
                    continue
            if revise:
                best["revision"] = revise
            prog = self._finish(best, cf, [p])
            by_title[prog["title"]] = prog
            progs.append(prog)
        for prog in progs:
            if prog.get("alsoFor"):
                prog["why"] = "Sekaligus menjawab: " + "; ".join(prog["alsoFor"])
        summary = (f"{len(signals)} sinyal di {cf['region']} dijawab dengan {len(progs)} program "
                   "(katalog cadangan — Hermes tidak tersedia, jadi program belum dirancang bebas).")
        return progs, {"summary": summary, "notes": cf.get("strategiNote")}, "katalog"

    @staticmethod
    def _as_upgrade(prog: dict[str, Any], old: dict[str, Any], sigs: list[dict[str, Any]]) -> dict[str, Any]:
        state = "sedang berjalan" if old.get("running") else "sudah di-ACC tapi belum mulai"
        return {**prog, "title": f"Pembaruan · {old['title']}", "replaces": old["programId"],
                "why": f"Program '{old['title']}' {state}; data baru: " + "; ".join(s["title"] for s in sigs)
                       + ". Versi baru menggantikan yang lama mulai tanggal programnya."}

    def _catalog(self, p: dict[str, Any]) -> list[dict[str, Any]]:
        out = []
        kinds = self.programs.candidates(p)
        if self.focus() == "promo" and not p.get("requested"):     # the Bos asked for this one: every kind allowed
            kinds = [k for k in kinds if k in PROMO_KINDS] or ["promo_paket"]
        for k in kinds:
            try:
                out.append(self.programs.build(p, k))
            except Exception:  # noqa: BLE001 — one odd kind must not stop the others
                log.exception("catalog build %s/%s", p["id"], k)
        useful = [x for x in out if x["projection"]["benefit"] > 0] or out
        return sorted(useful, key=lambda x: (not x["feasible"], -x["projection"]["net"]))

    async def _design_hermes(self, cf: dict[str, Any], signals: list[dict[str, Any]], catalog: dict[str, list],
                             revise: dict[str, Any] | None) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        units = self.programs._facts(cf["region"], None)["unit"]
        r = cf.get("research") or {}
        tr = getattr(self.programs, "tracker", None)
        pats = [p for p in (tr.patterns() if tr else []) if not p.get("region") or p.get("region") == cf["region"]][-8:]
        sig_txt = "\n".join(
            f"- {p['id']} [{p['severity']}] {p['title']}: {p['summary']}"
            + (f" Diagnosis: penyebab utama {p['diagnosis'].get('mainCause')}" if (p.get("diagnosis") or {}).get("mainCause") else "")
            + (f" | contoh katalog: " + "; ".join(f"{o['kindLabel']} (manfaat bersih {rp(o['projection']['net'])})"
                                                  for o in catalog.get(p["id"], [])[:3]) if catalog.get(p["id"]) else "")
            for p in signals)
        prompt = (
            f"Hari ini {self.programs.today().isoformat()}. WILAYAH: {cf['region']}.\n\nSINYAL dari Data:\n{sig_txt}\n\n"
            f"PROFIL WILAYAH: {json.dumps(r.get('profile') or {}, ensure_ascii=False)[:2500]}\n\n"
            f"KOMPETITOR (bersumber): {json.dumps([{k: f.get(k) for k in ('competitor', 'item', 'price', 'promo', 'date')} for f in r.get('competitors') or []], ensure_ascii=False)[:1500]}\n\n"
            f"HARGA ARSIP (unitKey -> harga): {json.dumps({k: v[0] for k, v in units.items()}, ensure_ascii=False)}\n"
            f"POLA program yang pernah tercapai: {json.dumps([{k: p.get(k) for k in ('kindLabel', 'upliftPct', 'cost', 'relapses')} for p in pats], ensure_ascii=False)}\n"
            f"Jenis katalog (boleh dipakai sebagai basedOn): {json.dumps(KIND, ensure_ascii=False)}\n"
        )
        if self.focus() == "promo":
            prompt += ("\nFOKUS SAAT INI: hanya program PROMO / PEMASARAN tingkat WILAYAH (promo paket, event, kampanye lokal/KOL, "
                       "aktivasi online, promo jam sepi, promo momen). JANGAN usulkan program operasional (efisiensi biaya, "
                       "kontrol bahan/COGS, stok, transfer). basedOn hanya salah satu dari: " + ", ".join(PROMO_KINDS) + ".\n")
            asked = [p for p in signals if p.get("requested")]
            if asked:
                prompt += ("Sinyal yang DIMINTA BOS (boleh program operasional: efisiensi, kontrol bahan, stok, transfer): "
                           + ", ".join(p["id"] for p in asked) + "\n")
            if cf.get("context"):
                prompt += ("RESTO YANG PERLU DIBANTU (konteks, bukan untuk diprogramkan sendiri-sendiri; boleh jadi sasaran promo):\n"
                           + "\n".join(f"- {c['title']}: {c['summary'][:160]}" for c in cf["context"][:8]) + "\n")
        if cf.get("upgrades"):
            prompt += ("\nPROGRAM BERJALAN/SUDAH ACC yang terkait sinyal baru (boleh diperbarui; isi \"replaces\" dengan id-nya):\n"
                       + "\n".join(f"- {o['programId']} '{o['title']}' ({'berjalan' if o['running'] else 'belum mulai'}) <- sinyal {sid}"
                                   for sid, o in cf["upgrades"].items()) + "\n")
        if revise:
            prompt += (f"\nREVISI DARI BOS untuk program '{revise.get('title')}': {revise.get('notes')}\n"
                       "Rancang ulang HANYA program itu (1 program) sesuai catatan Bos.\n")
        out = await self.hermes.run(prompt, INSTRUCTIONS, agent="strategi")
        data = extract_json(out) or {}
        specs = [s for s in data.get("programs") or [] if isinstance(s, dict) and s.get("title")]
        if not specs:
            raise ValueError("Hermes tidak mengembalikan program")
        by_id = {p["id"]: p for p in signals}
        progs = []
        for s in specs[: (1 if revise else 4)]:
            covers = [by_id[i] for i in s.get("covers") or [] if i in by_id] or [signals[0]]
            prog = self._finance(s, covers, catalog, cf)
            olds = {o["programId"]: o for o in (cf.get("upgrades") or {}).values()}
            if s.get("replaces") in olds:
                o = olds[s["replaces"]]
                prog.update(replaces=o["programId"], why=(prog.get("why") or "") + f" (memperbarui '{o['title']}')")
            if revise:
                prog["revision"] = revise
            progs.append(self._finish(prog, cf, covers))
        return progs, {"summary": str(data.get("summary") or "")[:600], "notes": str(data.get("notes") or "")[:600]}

    def _finance(self, s: dict[str, Any], covers: list[dict[str, Any]], catalog: dict[str, list], cf: dict[str, Any]
                 ) -> dict[str, Any]:
        """Finance: the Strategi idea gets numbers from the archive. Skeleton = the closest catalog program of the main
        signal (baseline, goal, margin all come from data); Strategi's actions, duration, uplift and cost items replace
        the catalog's, each number labelled with its source."""
        main = covers[0]
        opts = catalog.get(main["id"]) or []
        allowed = PROMO_KINDS if self.focus() == "promo" and not any(c.get("requested") for c in covers) else tuple(KIND)
        based = s.get("basedOn") if s.get("basedOn") in allowed else None
        skel = next((o for o in opts if o["kind"] == based), None)
        if skel is None and based:                 # Strategi chose a kind the catalog did not list for this signal
            try:
                skel = self.programs.build(main, based)
            except Exception:  # noqa: BLE001
                skel = None
        skel = skel or (opts[0] if opts else None)
        if skel is None:
            skel = self.programs.build(main, based or "promo_paket")
        prog = json.loads(json.dumps(skel))
        P = self.programs.params()
        F = self.programs._facts(cf["region"], None)
        start = self.programs.today() + timedelta(days=max(int(P["leadDays"]), int(s.get("startInDays") or 0)))
        if main["kind"] == "peluang_momen" and not s.get("startInDays"):
            start = max(start, date.fromisoformat(prog["start"]))      # on the moment itself
        days = max(1, min(120, int(s.get("durationDays") or prog["durationDays"])))
        proj = prog["projection"]
        base, margin = proj["baselineDaily"], proj["marginPct"]
        assumptions = [a for a in prog["assumptions"] if not a["text"].startswith("Kenaikan")]
        pola = self.programs._pola(prog["kind"], cf["region"])
        if pola:
            up, src = pola
        elif isinstance(s.get("upliftPct"), (int, float)) and s["upliftPct"] > 0:
            up = min(MAX_UPLIFT, float(s["upliftPct"]))
            src = "asumsi Strategi" + (f" (dibatasi {MAX_UPLIFT:g}%)" if s["upliftPct"] > MAX_UPLIFT else "") \
                  + (f": {str(s.get('upliftReason'))[:140]}" if s.get("upliftReason") else "")
        else:
            up = next((float(a["text"].split("%")[0].split()[-1]) for a in prog["assumptions"]
                       if a["text"].startswith("Kenaikan") and "%" in a["text"]), 0.0)
            src = "asumsi katalog"
        extra = base * up / 100 * days if prog["kind"] not in ("efisiensi_operasional", "kontrol_bahan", "penghabis_stok", "transfer_stok") \
            else proj["extraOmset"]
        assumptions.append({"text": f"Kenaikan omset {up:g}% selama {days} hari", "source": src})
        items, missing = [], []
        for c in s.get("costItems") or []:
            if not isinstance(c, dict) or not c.get("item"):
                continue
            qty = float(c.get("qty") or 1)
            key = c.get("unitKey") if c.get("unitKey") in F["unit"] else None
            if key:
                price, srcp = F["unit"][key]
                items.append({"item": str(c["item"])[:80], "qty": qty, "unitPrice": round(price), "total": round(qty * price), "source": srcp})
            else:            # never invented: listed without a price and requested from the Bos
                items.append({"item": str(c["item"])[:80], "qty": qty, "unitPrice": None, "total": 0, "source": "data belum ada",
                              "missing": True})
                missing.append(str(c["item"])[:80])
        if not s.get("costItems"):
            items = prog["cost"]["items"]
        total = sum(c["total"] for c in items)
        gp = extra * max(0.0, margin) / 100
        benefit = gp + proj.get("saving", 0)
        net = benefit - total
        per_day = benefit / days if days else 0
        flags = [f for f in prog.get("flags") or [] if not f.startswith("biaya")]
        if total > P["maxCostSharePct"] / 100 * benefit:
            flags.append(f"biaya {rp(total)} > {P['maxCostSharePct']:g}% dari manfaat {rp(benefit)}")
        if missing:
            flags.append(f"{len(missing)} pos biaya belum ada harganya di arsip")
        prog.update(
            title=str(s["title"])[:120], idea=str(s.get("idea") or "")[:400], why=str(s.get("why") or "")[:600],
            theme=str(s.get("theme") or "")[:160], outlets=[str(o)[:80] for o in s.get("outlets") or []][:20],
            actions=[str(a)[:240] for a in s.get("actions") or []][:10] or prog["actions"],
            start=start.isoformat(), end=(start + timedelta(days=days - 1)).isoformat(), durationDays=days,
            cost={"items": items, "total": round(total)}, assumptions=assumptions, flags=flags, feasible=not flags,
            missingData=missing, freeform=True,
            projection={**proj, "extraOmset": round(extra), "extraGrossProfit": round(gp), "benefit": round(benefit),
                        "net": round(net), "roiPct": round(net / total * 100) if total else None,
                        "breakEvenDays": round(total / per_day, 1) if per_day > 0 and total else None})
        prog["alternatives"] = [{"title": o["title"], "net": o["projection"]["net"]} for o in opts if o["kind"] != prog["kind"]][:2]
        return prog

    def _finish(self, prog: dict[str, Any], cf: dict[str, Any], covers: list[dict[str, Any]]) -> dict[str, Any]:
        n = len(cf.get("programIds") or []) + 1
        prog["id"] = f"PRG-{uuid.uuid4().hex[:8].upper()}"
        ids = [p["id"] for p in covers]
        if prog.get("replaces"):                  # a new version also carries the problems of the program it replaces
            old = self.programs.get(prog["replaces"]) or {}
            ids += [i for i in (old.get("problemIds") or [old.get("problemId")]) if i and i not in ids]
        prog.update(status="disusun", casefileId=cf["id"], problemIds=ids, rank=n, createdAt=time.time())
        req = next((p.get("requested") for p in covers if p.get("requested")), None)
        if req:
            prog["requested"] = req                # survives the promo focus: the Bos asked for it in Tanya Tim
        prog.setdefault("problemTitle", covers[0]["title"])
        return prog

    def _save_programs(self, cf: dict[str, Any], progs: list[dict[str, Any]]) -> None:
        with self.store._lock, self.store._conn:
            for p in progs:
                self.store._conn.execute("INSERT OR REPLACE INTO program VALUES(?,?,?,?,?,?)",
                                         (p["id"], p["problemId"], p["kind"], p["status"], p["createdAt"],
                                          json.dumps(p, ensure_ascii=False)))
        cf["programIds"] = list(dict.fromkeys((cf.get("programIds") or []) + [p["id"] for p in progs]))
        self._put(cf)

    def _set_status(self, pid: str, status: str, **extra: Any) -> dict[str, Any] | None:
        with self.store._lock, self.store._conn:
            r = self.store._conn.execute("SELECT body FROM program WHERE id=?", (pid,)).fetchone()
            if not r:
                return None
            body = json.loads(r[0])
            body.update(status=status, **extra)
            self.store._conn.execute("UPDATE program SET status=?, body=? WHERE id=?",
                                     (status, json.dumps(body, ensure_ascii=False), pid))
        return body

    # ------------------------------------------------------------ scout: market prices
    async def _price_research(self, cf: dict[str, Any], progs: list[dict[str, Any]], prev: str) -> None:
        """Costs the archive has no price for (or only a starting assumption) are looked up on the internet by Scout
        and filled in as a clearly labelled market estimate — instead of an empty "data belum ada"."""
        mk = getattr(self, "market", None)
        if mk is None or not mk.enabled:
            return
        need = sorted({c["item"] for p in progs for c in p["cost"]["items"] if c.get("missing") or c.get("source") == "asumsi"})
        if not need:
            return
        await self._step(cf, "scout", "Riset harga pasar", "Mencari harga pasar: " + ", ".join(need[:4])
                         + ("…" if len(need) > 4 else ""), prev=prev)
        est = await mk.estimate(need, cf["region"])
        for p in progs:
            self._apply_prices(p, est)
        cf["steps"][-1]["text"] = (f"{len(est)} dari {len(need)} harga ditemukan di internet: "
                                   + "; ".join(f"{k} ±{rp(v['price'])} {v['unit']}" for k, v in list(est.items())[:3])
                                   if est else "harga tidak ditemukan di internet — pos tetap bertanda data belum ada")
        self._put(cf)
        await self._idle("scout")

    def _apply_prices(self, p: dict[str, Any], est: dict[str, dict[str, Any]]) -> None:
        used = []
        for c in p["cost"]["items"]:
            e = est.get(c["item"])
            if not e or not (c.get("missing") or c.get("source") == "asumsi"):
                continue
            c.update(unitPrice=e["price"], total=round(float(c["qty"]) * e["price"]), missing=False, estimate=True,
                     source=f"perkiraan pasar (Scout): median {e['n']} penawaran, {rp(e['low'])}–{rp(e['high'])} {e['unit']}")
            used.append(e)
        if not used:
            return
        p["missingData"] = [m for m in p.get("missingData") or [] if m not in est]
        p["priceEstimates"] = (p.get("priceEstimates") or []) + used
        total = sum(c["total"] for c in p["cost"]["items"])
        pr = p["projection"]
        benefit, days = pr["benefit"], max(1, p.get("durationDays") or 1)
        per_day = benefit / days
        pr.update(net=round(benefit - total), roiPct=round((benefit - total) / total * 100) if total else None,
                  breakEvenDays=round(total / per_day, 1) if per_day > 0 and total else None)
        p["cost"]["total"] = round(total)
        P = self.programs.params()
        flags = [f for f in p.get("flags") or [] if not f.startswith("biaya ") and "belum ada harganya" not in f]
        if total > P["maxCostSharePct"] / 100 * benefit:
            flags.append(f"biaya {rp(total)} > {P['maxCostSharePct']:g}% dari manfaat {rp(benefit)}")
        if p["missingData"]:
            flags.append(f"{len(p['missingData'])} pos biaya belum ada harganya")
        p.update(flags=flags, feasible=not flags)
        p["assumptions"] = (p.get("assumptions") or []) + [
            {"text": f"Harga {e['item']} {rp(e['price'])} {e['unit']} = perkiraan pasar; konfirmasi ke pemasok", "source": "riset Scout (internet)"}
            for e in used]

    # ------------------------------------------------------------ desainer
    async def _materials(self, cf: dict[str, Any], progs: list[dict[str, Any]], prev: str) -> None:
        made = 0
        await self._step(cf, "desainer", "Materi", f"Membuat gambar untuk {len(progs)} program…", prev=prev,
                         fetch="contoh desain & logo")
        for p in progs:
            if not self.materials:
                break
            try:
                mat = await self.materials.make(p["id"])
                if mat and mat.get("status") == "siap":
                    made += 1
            except Exception:  # noqa: BLE001 — a failed picture must not block the report
                log.exception("materials for %s", p["id"])
        cf["steps"][-1]["text"] = (f"{made} program bergambar" if made else
                                  "materi tidak dibuat (tidak perlu / penyedia gambar belum ada)")
        self._put(cf)
        await self._idle("desainer")

    def _data_requests(self, cf: dict[str, Any]) -> list[dict[str, Any]]:
        out = []
        for pid in cf.get("programIds") or []:
            p = self.programs.get(pid) or {}
            if p.get("status") not in DRAFT:
                continue
            for item in p.get("missingData") or []:
                out.append({"what": f"Harga/biaya: {item}", "why": f"untuk menghitung program '{p['title']}'", "programId": pid})
            for e in p.get("priceEstimates") or []:
                out.append({"what": f"Konfirmasi harga {e['item']} (perkiraan pasar {rp(e['price'])} {e['unit']})",
                            "why": f"dipakai di '{p['title']}' — angka dari riset internet Scout, bukan arsip", "programId": pid})
            for g in p.get("dataGaps") or []:
                if isinstance(g, dict) and g.get("text"):
                    out.append({"what": g["text"], "why": g.get("why") or f"memperkuat '{p['title']}'", "programId": pid})
        rm = getattr(self, "roadmap", None)
        if rm:                                    # M9: too little history for a full-year plan -> ask the Bos
            need = rm.horizon(cf["region"])[1]
            if need:
                out.append({**need, "programId": None})
        pf = (cf.get("research") or {}).get("profile") or {}
        if pf and not pf.get("researched"):
            out.append({"what": f"Profil wilayah {cf['region']} (agama mayoritas, event lokal, tanggal gajian)",
                        "why": "riset web belum berhasil — kekuatan momen memakai rata-rata nasional", "programId": None})
        seen, uniq = set(), []
        for d in out:
            if d["what"] not in seen:
                seen.add(d["what"])
                uniq.append(d)
        return uniq[:12]

    # ------------------------------------------------------------ the Bos
    async def decide(self, cid: str, pid: str, decision: str, notes: str = "", by: str = "Bos") -> dict[str, Any]:
        if decision not in ("acc", "revisi", "tolak"):
            raise ValueError("keputusan harus acc / revisi / tolak")
        cf = self.get(cid)
        if not cf:
            raise KeyError(cid)
        if pid not in (cf.get("programIds") or []):
            raise KeyError(pid)
        prog = self.programs.get(pid)
        if not prog or prog["status"] != "diajukan":
            raise ValueError(f"program sudah {prog['status'] if prog else 'hilang'}")
        if decision == "revisi" and not notes.strip():
            raise ValueError("tulis catatan revisi untuk Strategi + Finance")
        now = time.time()
        dec = {"decision": decision, "notes": notes, "by": by, "at": now}
        if decision == "acc":
            self._set_status(pid, "dipilih", decision={**dec, "decision": "choose"})
            if prog.get("replaces"):
                self._replace(prog["replaces"], prog)
        elif decision == "tolak":
            self._set_status(pid, "ditolak", decision={**dec, "decision": "reject"})
        else:
            hist = (prog.get("revisions") or []) + [dec]
            self._set_status(pid, "disusun", revisions=hist)
        await self.emit({"type": "log", "tone": "ok" if decision == "acc" else "info",
                         "text": f"bos  {prog['title']} ({cf['region']}): {decision.upper()}" + (f" — {notes}" if notes else "")})
        if decision == "acc" and getattr(self.programs, "executor", None):
            self.programs.executor.start(pid)
        self._close_if_done(cf)
        await self.emit({"type": "casefile.updated", "casefile": self.view(self.get(cid) or cf)})
        await self.emit({"type": "programs.updated", "programs": self.programs.state()})
        if decision == "revisi":
            key = f"rev:{pid}"
            self.tasks[key] = asyncio.get_running_loop().create_task(self.revise(cid, pid, notes))
        return self.programs.get(pid) or prog

    def _replace(self, old_id: str, new: dict[str, Any]) -> None:
        """The new version takes over: a program not started yet is replaced; a running one ends the day before."""
        old = self.programs.get(old_id)
        if not old or old["status"] not in LIVE:
            return
        ups = (old.get("updates") or []) + [{"at": time.time(), "text": f"diganti versi baru '{new['title']}' ({new['id']})"}]
        if old["start"] >= new["start"]:
            self._set_status(old_id, "diganti", updates=ups, replacedBy=new["id"])
            return
        end = (date.fromisoformat(new["start"]) - timedelta(days=1)).isoformat()
        days = (date.fromisoformat(end) - date.fromisoformat(old["start"])).days + 1
        self._set_status(old_id, old["status"], end=min(old["end"], end), durationDays=min(old["durationDays"], days),
                         updates=ups, replacedBy=new["id"])

    def _close_if_done(self, cf: dict[str, Any]) -> None:
        cf = self.get(cf["id"]) or cf
        sts = [(self.programs.get(p) or {}).get("status") for p in cf.get("programIds") or []]
        if cf["status"] == "menunggu_bos" and sts and not any(s in DRAFT for s in sts):
            cf.update(status="selesai", decidedAt=time.time())
            self._put(cf)
        elif cf["status"] == "menunggu_bos" and any(s == "disusun" for s in sts):
            self._put(cf)

    async def revise(self, cid: str, pid: str, notes: str) -> dict[str, Any] | None:
        """Revisi: back to Strategi + Finance with the Bos note, then Desainer, then the Bos again. Other programs in
        the same report wait where they are — one revision never holds the rest."""
        cf = self.get(cid)
        old = self.programs.get(pid)
        if not cf or not old:
            return None
        signals = [p for p in self._problems() if p["id"] in (old.get("problemIds") or [old["problemId"]])]
        if not signals:                                     # the problem cleared meanwhile: keep the old evidence
            signals = [{"id": old["problemId"], "kind": old.get("problemKind") or old["problemId"].split(":", 1)[0],
                        "scope": old["problemId"].split(":", 1)[1], "region": cf["region"], "severity": "sedang",
                        "status": "aktif", "title": old.get("problemTitle") or old["title"], "summary": "",
                        "evidence": old.get("problemEvidence") or {}, "diagnosis": {}}]
        if old.get("requested"):                  # a Bos request stays a Bos request through revisions
            signals = [dict(x, requested=old["requested"]) for x in signals]
        rev = {"title": old["title"], "notes": notes, "programId": pid}
        await self._step(cf, "strategi", "Revisi", f"Revisi '{old['title']}': {notes[:120]}", prev="bos")
        others = {(self.programs.get(x) or {}).get("title") for x in cf.get("programIds") or [] if x != pid}
        progs, _, how = await self._design(cf, signals, revise=rev, exclude={t for t in others if t})
        if not progs:                                       # nothing else to offer without Hermes: back as it was
            self._set_status(pid, "diajukan", revisionNote="Strategi belum bisa merancang ulang (Hermes mati dan tidak ada "
                                                           "alternatif katalog lain) — catatan Bos disimpan untuk putaran berikutnya")
            await self._idle("strategi")
            await self.emit({"type": "casefile.updated", "casefile": self.view(self.get(cid) or cf)})
            await self.emit({"type": "programs.updated", "programs": self.programs.state()})
            return None
        new = progs[0]
        new.update(id=pid, revisions=old.get("revisions") or [], casefileId=cid, rank=old.get("rank", 1))
        await self._step(cf, "kalkulus", "Perhitungan ulang", f"dihitung ulang: manfaat bersih {rp(new['projection']['net'])}",
                         prev="strategi")
        await self._price_research(cf, [new], prev="kalkulus")
        with self.store._lock, self.store._conn:
            self.store._conn.execute("UPDATE program SET status=?, kind=?, body=? WHERE id=?",
                                     ("disusun", new["kind"], json.dumps(new, ensure_ascii=False), pid))
        await self._materials(cf, [new], prev="kalkulus")
        self._set_status(pid, "diajukan")
        cf = self.get(cid) or cf
        cf["dataRequests"] = self._data_requests(cf)
        self._put(cf)
        await self.emit({"type": "agent.handoff", "from": "desainer", "to": "bos", "casefileId": cid})
        await self.emit({"type": "casefile.updated", "casefile": self.view(cf)})
        await self.emit({"type": "programs.updated", "programs": self.programs.state()})
        await self.emit({"type": "log", "tone": "warn", "text": f"berkas  revisi '{new['title']}' ({cf['region']}) kembali ke Bos"
                                                               + (" (katalog)" if how == "katalog" else "")})
        return new

    # ------------------------------------------------------------ migration
    def retire_old_suggestions(self) -> int:
        """M8g: M7 suggestions the Bos never decided go back through the new flow (their problems become signals
        again); programs already chosen / running are left alone."""
        with self.store._lock, self.store._conn:
            n = self.store._conn.execute(
                "UPDATE program SET status='kedaluwarsa', body=json_set(body, '$.status', 'kedaluwarsa', "
                "'$.note', 'diganti alur berkas wilayah (M8)') WHERE status='usulan'").rowcount
        return n
