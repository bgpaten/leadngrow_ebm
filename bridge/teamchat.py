"""M10 — Tanya Tim: jalur manual. Bos (atau staf) bertanya ke seluruh tim lewat satu kotak chat.

Strategi menjadi koordinator: pertanyaan dibaca, wilayah dikenali, dan agent yang relevan dilibatkan — Data membuka
arsip (sinyal & angka), Scout memberi temuan kompetitor + profil wilayah, Finance menimbang biaya/margin, Kalender
melihat momen. Avatar mereka bergerak di kantor selama pertanyaan diproses.

Aturan jawaban sama dengan seluruh sistem: angka hanya dari data yang diberikan (disebut sumbernya), data yang belum ada
dikatakan terus terang. Chat TIDAK otomatis menjadi program: bila jawabannya layak dijalankan, Bos bisa menekan
"Jadikan usulan" -> ide itu masuk alur berkas wilayah (Scout -> Strategi + Finance -> Desainer -> Bos).
Tanpa Hermes, tim tetap menjawab dari arsip (sinyal, program, momen) dengan catatan bahwa analisis bebas butuh Hermes.
"""
from __future__ import annotations

import asyncio
import logging
import re
import time
import uuid
from typing import Any, Awaitable, Callable

from .db import Store
from .hermes import HermesError, extract_json
from .readiness import okey

log = logging.getLogger("bridge.teamchat")
Emit = Callable[[dict[str, Any]], Awaitable[None]]

MAX_THREADS = 30
MAX_MESSAGES = 60
AGENT_NAME = {"strategi": "Strategi", "data": "Data", "scout": "Scout", "kalkulus": "Finance", "kalender": "Kalender",
              "desainer": "Desainer", "poster": "Poster", "pemantau": "Pemantau"}
# @mention -> agent ("@semua" / "@tim" = everyone)
MENTION = {"data": "data", "scout": "scout", "strategi": "strategi", "strategy": "strategi", "finance": "kalkulus",
           "keuangan": "kalkulus", "kalkulus": "kalkulus", "kalender": "kalender", "desainer": "desainer", "desain": "desainer",
           "poster": "poster", "siaran": "poster", "pemantau": "pemantau", "radar": "pemantau"}
PERSONA = {
    "strategi": "Strategi — merancang program & mengoordinasi tim",
    "data": "Data — merapikan arsip dan membaca angka penjualan, PnL, stok",
    "scout": "Scout — riset kompetitor dan profil wilayah (penduduk, event lokal, kanal)",
    "kalkulus": "Finance — biaya, harga, margin, kelayakan",
    "kalender": "Kalender — momen dan jadwal program",
    "desainer": "Desainer — materi visual dan gaya desain perusahaan",
    "poster": "Poster — posting ke media sosial dan pesan untuk tim resto",
    "pemantau": "Pemantau — memantau program berjalan dan hasilnya",
}
MEETING_S = 300          # seconds the chat partners stay in the Ruang Rapat after the last message
ROUTES: list[tuple[str, tuple[str, ...], str]] = [   # agent, keywords, what it does (speech bubble)
    ("data", ("omset", "penjualan", "turun", "naik", "resto", "outlet", "data", "transaksi", "stok", "pnl", "sakit", "target",
              "produk", "menu", "kenapa"), "Membuka arsip penjualan & sinyal…"),
    ("scout", ("kompetitor", "pesaing", "saingan", "kfc", "mcd", "sabana", "kriuk", "pasar", "warga", "penduduk", "lokal",
               "budaya", "agama"), "Mengecek temuan kompetitor & profil wilayah…"),
    ("kalkulus", ("biaya", "budget", "anggaran", "margin", "harga", "untung", "rugi", "laba", "modal", "roi", "diskon"),
     "Menghitung biaya & margin dari arsip…"),
    ("kalender", ("momen", "natal", "ramadan", "lebaran", "puasa", "imlek", "tahun baru", "gajian", "libur", "event",
                  "bulan depan", "kalender", "12.12", "11.11"), "Melihat momen yang akan datang…"),
    ("pemantau", ("program berjalan", "progres", "hasil program", "melenceng", "tercapai", "pantau"), "Membaca hasil program berjalan…"),
    ("desainer", ("desain", "gambar", "poster", "banner", "materi", "konten"), "Melihat materi yang sudah ada…"),
]

INSTRUCTIONS = (
    "Kamu adalah tim kantor Lead n Grow (D'Besto, restoran ayam goreng, Indonesia). Bos mengobrol dengan tim di ruang "
    "rapat: boleh bertanya apa saja — soal perusahaan, ide, atau hal umum. Jawab sebagai agent yang disebut di "
    "PESERTA, masing-masing dengan sudut pandang perannya sendiri, singkat dan natural seperti rekan kerja. Jangan memanggil tool. "
    "ANGKA: hanya pakai angka dari KONTEKS; sebut sumbernya singkat dalam kurung, mis. (arsip penjualan), (riset web), "
    "(asumsi). Bila data tidak ada, katakan terus terang data apa yang dibutuhkan. Bahasa Indonesia, ringkas, jelas, "
    "boleh poin-poin. Bila ada solusi yang layak dijalankan, isi 'proposal' (tim akan menyusunnya lengkap bila Bos setuju). "
    "Program untuk resto sakit, stok menumpuk, atau masalah operasional per resto HANYA dibuat lewat permintaan seperti ini: "
    "bila Bos memintanya, isi proposal.signalIds dengan id sinyal yang bersangkutan dari KONTEKS. "
    'Balas HANYA JSON: {"replies": [{"agent": "id agent dari PESERTA", "text": "jawaban agent itu (markdown sederhana)"}], '
    '"region": "wilayah utama atau null", '
    '"proposal": {"title": "nama program", "idea": "pendekatan 1-3 kalimat", "region": "wilayah", '
    '"signalIds": ["id sinyal dari KONTEKS yang dijawab program ini, mis. resto sakit / stok menumpuk"]} atau null, '
    '"missingData": ["data yang dibutuhkan"], "followUps": ["pertanyaan lanjutan singkat"]}'
)


class TeamChat:
    def __init__(self, store: Store, emit: Emit, hermes: Any = None, analyst: Any = None, programs: Any = None,
                 casefiles: Any = None, profiles: Any = None, competitors: Any = None, roadmap: Any = None,
                 readiness: Any = None):
        self.store, self.emit, self.hermes = store, emit, hermes
        self.analyst, self.programs, self.casefiles = analyst, programs, casefiles
        self.profiles, self.competitors, self.roadmap, self.readiness = profiles, competitors, roadmap, readiness
        self.delay = 0.8                    # seconds an avatar spends at its desk/archive; tests set 0
        self.web: Any = None                # websearch.WebSearch — Scout looks things up live when asked
        self.tasks: dict[str, asyncio.Task] = {}

    # ---------------------------------------------------------------- storage
    def threads(self) -> list[dict[str, Any]]:
        return self.store.get_setting("teamChat") or []

    def _save(self, threads: list[dict[str, Any]]) -> None:
        self.store.set_setting("teamChat", threads[-MAX_THREADS:])

    def thread(self, tid: str) -> dict[str, Any] | None:
        return next((t for t in self.threads() if t["id"] == tid), None)

    def _put(self, th: dict[str, Any]) -> None:
        ts = [t for t in self.threads() if t["id"] != th["id"]]
        th["messages"] = th["messages"][-MAX_MESSAGES:]
        th["updatedAt"] = time.time()
        self._save(ts + [th])

    def state(self) -> dict[str, Any]:
        ts = sorted(self.threads(), key=lambda t: -t.get("updatedAt", 0))
        return {"threads": ts, "hermes": bool(getattr(self.hermes, "enabled", False))}

    # ---------------------------------------------------------------- ask
    async def ask(self, message: str, tid: str | None, by: str) -> dict[str, Any]:
        message = message.strip()[:2000]
        if not message:
            raise ValueError("pertanyaan kosong")
        th = self.thread(tid) if tid else None
        if tid and not th:
            raise KeyError(tid)
        now = time.time()
        if not th:
            th = {"id": f"TT-{uuid.uuid4().hex[:6].upper()}", "title": message[:60], "createdAt": now, "messages": []}
        q = {"id": f"M-{uuid.uuid4().hex[:6]}", "role": "user", "by": by, "text": message, "at": now}
        a = {"id": f"M-{uuid.uuid4().hex[:6]}", "role": "team", "status": "berpikir", "text": "", "at": now, "agents": [],
             "replyTo": q["id"]}
        th["messages"] += [q, a]
        self._put(th)
        await self.emit({"type": "teamchat.updated", "thread": th})
        self.tasks[a["id"]] = asyncio.get_running_loop().create_task(self._answer(th["id"], a["id"], message))
        return th

    async def wait_idle(self) -> None:
        while any(not t.done() for t in self.tasks.values()):
            await asyncio.gather(*[t for t in self.tasks.values() if not t.done()], return_exceptions=True)

    def _regions(self) -> list[str]:
        if not self.readiness:
            return []
        return sorted({r["region"] for r in (self.readiness.cached().get("regions") or [])})

    @staticmethod
    def mentions(message: str) -> list[str]:
        """@data @finance … -> agent ids, in the order written; @semua / @tim = the whole team."""
        tags = [t.lower() for t in re.findall(r"@([A-Za-z]+)", message)]
        if any(t in ("semua", "tim", "all") for t in tags):
            return list(AGENT_NAME)
        return list(dict.fromkeys(MENTION[t] for t in tags if t in MENTION))

    def route(self, message: str, history: list[dict[str, Any]] | None = None) -> tuple[list[str], list[str]]:
        """(agents involved, regions mentioned) — the last questions in the thread count too ('dan Medan?').
        @mentions decide who answers; without one, Strategi answers and pulls in whoever the question needs."""
        low = message.lower()
        tagged = self.mentions(message)
        agents = tagged or (["strategi"] + [a for a, keys, _ in ROUTES if any(k in low for k in keys)])
        text = " ".join([low] + [m["text"].lower() for m in (history or [])[-4:] if m["role"] == "user"])
        regions = [r for r in self._regions() if re.search(rf"\b{re.escape(r.lower())}\b", low)]
        if not regions:                                    # follow-up without a region: keep the thread's region
            regions = [r for r in self._regions() if re.search(rf"\b{re.escape(r.lower())}\b", text)][-1:]
        return list(dict.fromkeys(agents)), regions

    async def _answer(self, tid: str, mid: str, message: str) -> None:
        th = self.thread(tid) or {}
        agents, regions = self.route(message, th.get("messages"))
        # the people the Bos talks to walk to the meeting table in the Bos room and sit there while the chat goes on
        await self.emit({"type": "meeting.update", "agents": agents, "chatId": tid, "seconds": MEETING_S})
        self._patch(tid, mid, agents=[AGENT_NAME.get(x, x) for x in agents], agentIds=agents)
        try:
            if self.delay:
                await asyncio.sleep(self.delay)
            ctx = await asyncio.to_thread(self.context, regions, message)
            if "scout" in agents and self.web is not None and getattr(self.web, "enabled", False):
                await self.emit({"type": "meeting.say", "agentId": "scout", "text": "Sebentar, saya cek di internet…"})
                try:
                    found = await self.web.run(f"Konteks: D'Besto, restoran ayam goreng di Indonesia"
                                               + (f", wilayah {', '.join(regions)}" if regions else "") + f". Pertanyaan: {message}",
                                               "Kamu Scout. Cari jawaban terbaru di internet, ringkas dalam poin, sertakan URL sumber "
                                               "di tiap poin. Jangan mengarang.")
                    ctx["text"] += "\n\nTEMUAN WEB SCOUT (barusan, bersumber):\n" + found[:3000]
                    urls = re.findall(r"https?://[^\s)\]>\"']+", found) + [s["url"] for s in self.web.last_sources]
                    ctx["sources"] = list(dict.fromkeys(ctx["sources"] + urls))[:12]
                except HermesError as exc:
                    log.warning("scout web in chat: %s", exc)
            out = await self._think(message, ctx, th.get("messages") or [], agents)
            replies = out["replies"]
            self._patch(tid, mid, status="selesai", text="\n\n".join(f"**{r['name']}:** {r['text']}" for r in replies), replies=replies,
                        region=out.get("region") or (regions[0] if regions else None),
                        proposal=out.get("proposal"), missingData=out.get("missingData") or [], followUps=out.get("followUps") or [],
                        by=out["by"], sources=ctx["sources"], at=time.time())
            for r in replies:                              # a line over each speaker's head at the table
                await self.emit({"type": "meeting.say", "agentId": r["agent"], "text": re.sub(r"[*_#`]", "", r["text"])[:140]})
        except Exception as exc:  # noqa: BLE001
            log.exception("team chat failed")
            self._patch(tid, mid, status="gagal", text=f"Maaf, tim gagal menjawab: {str(exc)[:200]}")
        await self.emit({"type": "teamchat.updated", "thread": self.thread(tid)})

    def _patch(self, tid: str, mid: str, **kw: Any) -> None:
        th = self.thread(tid)
        if not th:
            return
        for m in th["messages"]:
            if m["id"] == mid:
                m.update(kw)
        self._put(th)

    # -------------------------------------------------------------- context
    def context(self, regions: list[str], message: str = "") -> dict[str, Any]:
        """What the team knows, as compact text for the prompt + a list of sources shown under the answer.
        Restos / products named in the question come first, so a request like "program untuk resto Botania" can point
        at the real signal (resto sakit, stok…) — those are only programmed when the Bos asks."""
        probs = [p for p in (self.analyst.problems("aktif") if self.analyst else [])
                 if not regions or p.get("region") in regions]
        sev = {"tinggi": 0, "sedang": 1, "rendah": 2, "info": 3}
        words = {w for w in re.findall(r"[a-z0-9]{4,}", message.lower())} - {"resto", "program", "tolong", "untuk", "masalah",
                                                                           "bagaimana", "kenapa", "susun", "buatkan", "wilayah"}
        named = lambda p: any(w in p["title"].lower() for w in words)  # noqa: E731
        probs.sort(key=lambda p: (not named(p), sev.get(p["severity"], 9), -(p.get("impact") or 0)))
        progs = [p for p in (self.programs.list_programs() if self.programs else [])
                 if p["status"] in ("diajukan", "dipilih", "berjalan", "melenceng", "tercapai", "tidak tercapai")
                 and (not regions or p.get("region") in regions)]
        lines = [f"Wilayah yang ditanya: {', '.join(regions) or 'semua wilayah'}.",
                 f"Semua wilayah: {', '.join(self._regions()) or '-'}."]
        lines.append("SINYAL AKTIF (arsip, dari Analis):")
        lines += [f"- id={p['id']} [{p['severity']}] {p['region'] or '-'} · {p['title']}: {p['summary']}" for p in probs[:12]] or ["- tidak ada"]
        if len(probs) > 12:
            lines.append(f"- … {len(probs) - 12} sinyal lain")
        lines.append("PROGRAM (diajukan/berjalan/selesai):")
        for p in progs[:10]:
            tr = p.get("tracking") or {}
            lines.append(f"- {p['region']} · {p['title']} [{p['status']}] {p['start']}–{p['end']}; tujuan: {p['goal'].get('text')}; "
                         f"biaya Rp{p['cost']['total']:,}; manfaat bersih Rp{p['projection']['net']:,}"
                         + (f"; progres {tr.get('progressPct')}%" if tr.get("progressPct") is not None else ""))
        if not progs:
            lines.append("- belum ada")
        sources = ["arsip penjualan & sinyal Analis"] if probs else []
        for r in regions[:2]:
            if self.profiles:
                b = self.profiles.brief(r, 180)
                lines.append(f"PROFIL {r}: mayoritas {b.get('religion') or 'belum diriset'}; momen 6 bulan: "
                             + "; ".join(f"{m['label']} {m['start']} (bobot {m['weight']:g}, {m['source']})" for m in b["topMoments"][:5])
                             + ("; " + "; ".join(f"{k}: {', '.join(v)}" for k, v in b["facts"].items()) if b["facts"] else ""))
                sources += b.get("sources") or []
            if self.competitors:
                fs = self.competitors.findings(r)[:5]
                if fs:
                    lines.append(f"KOMPETITOR {r} (riset web): " + "; ".join(
                        f"{f['competitor']} {f['item']}" + (f" Rp{f['price']:,.0f}" if f.get('price') else "")
                        + (f" ({f['promo']})" if f.get('promo') else "") + f" [{f['date']}]" for f in fs))
                    sources += [f["url"] for f in fs if f.get("url")]
            if self.roadmap:
                need = self.roadmap.horizon(r)[1]
                if need:
                    lines.append(f"DATA KURANG {r}: {need['what']}")
        return {"text": "\n".join(lines), "problems": probs, "programs": progs, "sources": list(dict.fromkeys(sources))[:10],
                "regions": regions, "named": [p for p in probs if named(p)][:5]}

    # ---------------------------------------------------------------- think
    async def _think(self, message: str, ctx: dict[str, Any], history: list[dict[str, Any]],
                     agents: list[str] | None = None) -> dict[str, Any]:
        agents = agents or ["strategi"]
        if self.hermes is not None and getattr(self.hermes, "enabled", False):
            prev = "\n".join(f"{'Bos' if m['role'] == 'user' else 'Tim'}: {m['text'][:400]}" for m in history[-7:-2] if m.get("text"))
            who = "\n".join(f"- {a}: {PERSONA.get(a, a)}" for a in agents)
            prompt = (f"PESERTA (jawab sebagai mereka, urut sesuai daftar; boleh singkat):\n{who}\n\n"
                      f"KONTEKS (data perusahaan hari ini):\n{ctx['text']}\n\n"
                      + (f"PERCAKAPAN SEBELUMNYA:\n{prev}\n\n" if prev else "") + f"PESAN BOS: {message}")
            try:
                out = await self.hermes.run(prompt, INSTRUCTIONS, agent=agents[0])
                data = extract_json(out) or {"replies": [{"agent": agents[0], "text": out.strip()}]}
                if data.get("answer") and not data.get("replies"):
                    data["replies"] = [{"agent": agents[0], "text": data["answer"]}]
                replies = [{"agent": r["agent"], "name": AGENT_NAME.get(r["agent"], r["agent"]), "text": str(r.get("text") or "")[:3000]}
                           for r in data.get("replies") or [] if isinstance(r, dict) and r.get("agent") in AGENT_NAME and r.get("text")]
                if replies:
                    data["answer"] = "\n\n".join(r["text"] for r in replies)
                    prop = data.get("proposal") if isinstance(data.get("proposal"), dict) and data["proposal"].get("title") else None
                    if prop:
                        known = {p["id"]: p for p in ctx["problems"]}
                        prop["signalIds"] = [i for i in prop.get("signalIds") or [] if i in known][:6]
                        if prop["signalIds"] and prop.get("region") not in self._regions():
                            prop["region"] = known[prop["signalIds"][0]].get("region")
                    if prop and prop.get("region") not in self._regions():
                        prop["region"] = ctx["regions"][0] if ctx["regions"] else None
                    return {"replies": replies, "answer": str(data["answer"])[:4000],
                            "region": data.get("region") if data.get("region") in self._regions() else None,
                            "proposal": prop, "missingData": [str(x)[:200] for x in data.get("missingData") or []][:6],
                            "followUps": [str(x)[:120] for x in data.get("followUps") or []][:3], "by": "hermes"}
            except HermesError as exc:
                log.warning("team chat hermes: %s", exc)
        return self._fallback(message, ctx, agents)

    def _fallback(self, message: str, ctx: dict[str, Any], agents: list[str] | None = None) -> dict[str, Any]:
        """No Hermes: an honest answer straight from the archive."""
        where = ", ".join(ctx["regions"]) or "semua wilayah"
        parts = [f"**Yang ada di arsip untuk {where}:**"]
        if ctx["problems"]:
            parts += [f"- {p['title']} — {p['summary']}" for p in ctx["problems"][:6]]
            if len(ctx["problems"]) > 6:
                parts.append(f"- … dan {len(ctx['problems']) - 6} sinyal lain")
        else:
            parts.append("- Tidak ada sinyal aktif.")
        if ctx["programs"]:
            parts.append("\n**Program terkait:**")
            parts += [f"- {p['title']} ({p['status']}, {p['start']} – {p['end']})" for p in ctx["programs"][:5]]
        parts.append("\n_Mesin AI (Hermes) sedang mati, jadi tim hanya bisa menunjukkan data — analisis & ide solusi "
                     "bebas muncul lagi setelah Hermes menyala._")
        prop = None
        if ctx.get("named"):                       # "program untuk resto X": point at X's real signals
            top = ctx["named"][0]
            prop = {"title": f"Program untuk {top['title']}", "region": top.get("region"), "idea": f"Permintaan Bos: {message[:200]}",
                    "signalIds": [p["id"] for p in ctx["named"] if p.get("region") == top.get("region")][:4]}
        elif ctx["regions"] and ctx["problems"]:
            top = ctx["problems"][0]
            prop = {"title": f"{top.get('kindLabel') or 'Masalah utama'} di {ctx['regions'][0]}", "region": ctx["regions"][0],
                    "idea": f"Tim menyusun program untuk: {message[:200]}"}
        who = next((a for a in agents or [] if a == "data"), (agents or ["data"])[0])
        return {"replies": [{"agent": who, "name": AGENT_NAME.get(who, who), "text": "\n".join(parts)}], "answer": "\n".join(parts),
                "region": ctx["regions"][0] if ctx["regions"] else None, "proposal": prop, "missingData": [], "followUps": [], "by": "arsip"}

    # -------------------------------------------------------------- propose
    async def propose(self, tid: str, mid: str, by: str) -> dict[str, Any]:
        """Bos: 'Jadikan usulan' — the idea enters the region casefile flow as a signal from the Bos."""
        th = self.thread(tid)
        if not th:
            raise KeyError(tid)
        m = next((x for x in th["messages"] if x["id"] == mid), None)
        if not m or m.get("role") != "team":
            raise KeyError(mid)
        prop = m.get("proposal")
        if not prop or not prop.get("region"):
            raise ValueError("jawaban ini tidak berisi usulan untuk satu wilayah")
        if m.get("proposed"):
            raise ValueError("usulan ini sudah dikirim ke tim")
        if not self.casefiles:
            raise ValueError("alur berkas wilayah belum aktif")
        q = next((x for x in th["messages"] if x["id"] == m.get("replyTo")), {})
        probs = {p["id"]: p for p in (self.analyst.problems("aktif") if self.analyst else [])}
        real = [dict(probs[i], requested={"by": by, "at": time.time(), "chat": tid, "idea": prop.get("idea")})
                for i in prop.get("signalIds") or [] if i in probs]
        if real:                                   # resto sakit / stok / … — only ever programmed on the Bos's request
            self.casefiles.start(prop["region"], "permintaan Bos dari Tanya Tim", extra=real)
            self._patch(tid, mid, proposed={"at": time.time(), "by": by, "region": prop["region"], "signals": [p["title"] for p in real]})
            await self.emit({"type": "teamchat.updated", "thread": self.thread(tid)})
            await self.emit({"type": "log", "tone": "info", "text": f"tanya-tim  {by} meminta program untuk: "
                                                                  + "; ".join(p["title"] for p in real)})
            return self.thread(tid)
        sig = {"id": f"usulan_chat:chat:{okey(prop['region'])}:{mid}", "kind": "usulan_chat", "kindLabel": "Permintaan Bos",
               "scope": f"chat:{okey(prop['region'])}:{mid}", "region": prop["region"], "severity": "sedang", "status": "aktif",
               "title": f"Permintaan Bos · {prop['title']}", "impact": 0,
               "summary": f"{prop.get('idea') or ''} (dari Tanya Tim: \"{(q.get('text') or '')[:160]}\")",
               "evidence": {"idea": prop.get("idea"), "question": q.get("text"), "by": by}, "diagnosis": {}}
        self.casefiles.start(prop["region"], "permintaan Bos dari Tanya Tim", extra=[sig])
        self._patch(tid, mid, proposed={"at": time.time(), "by": by, "region": prop["region"]})
        th = self.thread(tid)
        await self.emit({"type": "teamchat.updated", "thread": th})
        await self.emit({"type": "log", "tone": "info", "text": f"tanya-tim  {by} menjadikan usulan: {prop['title']} ({prop['region']})"})
        return th
