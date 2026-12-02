"""Persiapan eksekusi program — what happens right after the Bos picks a program.

Before this, a chosen program was only *measured* (tracking.py); nobody prepared the work. Now the office agents
prepare it in turn, the folder travelling desk to desk in the 3D office:

  Strategi  → rencana kerja: every action becomes a task with a person in charge (SPV / ACM from the rekap) and a date
  Kalender  → jadwal: preparation from H-3, launch, daily input, evaluation day
  Kalkulus  → anggaran: cost lines to request, projected benefit, break-even
  Desainer  → brief materi (only when the program needs posters / banners / social posts / menu photos)
  Poster    → pesan instruksi siap kirim ke ACM/SPV (copy to WhatsApp — the system does not send it by itself)
  Pemantau  → pengawalan: what is measured, from which data, when the first check happens

Result lives in program["execution"]; the Bos (or staff) ticks tasks off as they are done in the field.
Everything is derived from the program and the archive — no external calls, nothing is sent anywhere.
"""
from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from datetime import date, timedelta
from typing import Any, Awaitable, Callable

from .db import Store
from .materials import needs as mneeds
from .opsdata import short_name
from .readiness import okey

log = logging.getLogger("bridge.execution")
Emit = Callable[[dict[str, Any]], Awaitable[None]]

FETCH = {  # what each agent takes from the archive for its step (the avatar fetches it / Data delivers it)
    "strategi": "struktur ACM/SPV resto", "kalkulus": "harga, HPP & biaya", "desainer": "contoh desain & logo",
    "pemantau": "omset harian resto",
}
STEPS = [  # agent, label, what it is doing (speech bubble)
    ("strategi", "Rencana kerja", "Memecah program jadi tugas per orang…"),
    ("kalender", "Jadwal", "Menyusun jadwal H-3 sampai evaluasi…"),
    ("kalkulus", "Anggaran", "Mengunci anggaran & titik balik modal…"),
    ("desainer", "Materi desain", "Membuat banner sosmed & bahan cetak…"),
    ("poster", "Siaran & pesan", "Menyiapkan draf posting & pesan tim…"),
    ("pemantau", "Pengawalan", "Menyiapkan pemantauan harian…"),
]
NEEDS_DESIGN = ("poster", "spanduk", "banner", "instagram", "media sosial", "foto", "konten", "iklan", "brosur", "kol")

# (keywords in the action) -> (who does it, days before start it must be ready; 0 = during the program)
ROLE_RULES: list[tuple[tuple[str, ...], str, int]] = [
    (("harga", "paket", "finance", "potongan", "diskon"), "acm", 3),
    (("poster", "spanduk", "banner", "brosur", "foto", "deskripsi menu"), "spv", 2),
    (("instagram", "whatsapp", "media sosial", "iklan", "kol", "vlogger", "gofood", "grabfood", "shopeefood", "online"), "marketing", 1),
    (("transfer", "kirim"), "spv", 1),
    (("audit", "opname", "takaran", "waste", "selisih", "pemakaian", "listrik", "shift", "jam operasional"), "spv", 0),
    (("pemasok", "renegosiasi", "biaya terbesar"), "acm", 0),
    (("komunitas", "sekolah", "kantor", "event", "sampling", "lomba"), "spv", 3),
]


def rp(v: float | None) -> str:
    return "-" if v is None else ("-" if v < 0 else "") + "Rp" + f"{abs(round(v)):,}".replace(",", ".")


def _d(s: str) -> date:
    return date.fromisoformat(s)


class Executor:
    def __init__(self, store: Store, emit: Emit, programs: Any, materials: Any = None):
        self.store, self.emit, self.programs = store, emit, programs
        self.materials = materials          # banner per sosmed + bahan cetak (materials.py)
        self.delay = 1.6                    # seconds per agent step (the walk between desks); tests set 0
        self.today: Callable[[], date] = date.today
        self._tasks: dict[str, asyncio.Task] = {}

    # ------------------------------------------------------------ who
    def _outlet(self, prog: dict[str, Any]) -> str | None:
        parts = prog["problemId"].split(":")
        if len(parts) >= 3 and parts[1] == "outlet":
            return parts[2]
        ev = prog.get("problemEvidence") or {}
        return ev.get("outlet") or ev.get("location")

    def _org(self, outlet: str | None) -> dict[str, str | None]:
        if not outlet:
            return {}
        with self.store._lock:
            try:
                rows = self.store._conn.execute("SELECT name, spv, acm FROM outlet_org").fetchall()
            except Exception:  # noqa: BLE001 — table made by the ops shelves
                rows = []
        want = {okey(outlet), okey(short_name(outlet))}
        for name, spv, acm in rows:
            if okey(name) in want or okey(short_name(name)) in want:
                return {"spv": spv, "acm": acm}
        return {}

    def _who(self, role: str, outlet: str | None, org: dict[str, Any], region: str | None) -> str:
        place = short_name(outlet).title() if outlet else (region or "wilayah")
        name = lambda r: re.sub(rf"^{r}\s+", "", str(org.get(r.lower()) or ""), flags=re.I)  # noqa: E731 — 'SPV X' -> 'X'
        if role == "spv":
            return f"SPV {name('SPV')} ({place})" if org.get("spv") else f"SPV resto {place}"
        if role == "acm":
            return f"ACM {name('ACM')}" if org.get("acm") else f"ACM {region or place}"
        return f"Tim marketing{' ' + region if region else ''}"

    # ------------------------------------------------------------ plan
    def plan(self, prog: dict[str, Any]) -> dict[str, Any]:
        outlet = self._outlet(prog)
        org = self._org(outlet)
        region = prog.get("region")
        start, end = _d(prog["start"]), _d(prog["end"])
        tasks = []

        def add(text: str, who: str, due: date, step: str) -> None:
            tasks.append({"id": f"T{len(tasks) + 1}", "text": text, "pic": who, "due": due.isoformat(), "step": step,
                          "done": False})
        for a in prog.get("actions") or []:
            low = a.lower()
            role, lead = next(((r, d) for keys, r, d in ROLE_RULES if any(k in low for k in keys)), ("spv", 0))
            add(a, self._who(role, outlet, org, region), start - timedelta(days=lead) if lead else start,
                "persiapan" if lead else "pelaksanaan")
        tasks.sort(key=lambda t: t["due"])
        add("Pastikan input omset harian di sheet INPUT OMSET (RESTO) terisi setiap hari selama program",
            self._who("spv", outlet, org, region), end, "pelaksanaan")
        add("Evaluasi hasil bersama Bos (hasil otomatis dari Pemantau)", self._who("acm", outlet, org, region),
            end + timedelta(days=1), "evaluasi")
        for i, t in enumerate(tasks):
            t["id"] = f"T{i + 1}"

        cost, pr = prog.get("cost") or {}, prog.get("projection") or {}
        budget = {"total": cost.get("total", 0), "items": cost.get("items", []),
                  "requestBy": (start - timedelta(days=3)).isoformat(),
                  "benefit": pr.get("benefit"), "net": pr.get("net"), "breakEvenDays": pr.get("breakEvenDays"),
                  "note": ("Tanpa biaya tambahan — cukup dikerjakan tim resto." if not cost.get("total")
                           else f"Ajukan dana {rp(cost.get('total'))} paling lambat {(start - timedelta(days=3)).isoformat()}.")}

        acts = " ".join(prog.get("actions") or []).lower()
        brief = None
        if any(k in acts for k in NEEDS_DESIGN):
            fmts = [f for f, keys in (("Poster A4 (outlet)", ("poster",)), ("Spanduk 1×3 m", ("spanduk", "banner")),
                                       ("Feed & story Instagram 1080×1080 / 1080×1920", ("instagram", "media sosial", "iklan", "kol")),
                                       ("Foto menu untuk aplikasi online", ("foto", "deskripsi menu")))
                    if any(k in acts for k in keys)]
            brief = {"headline": prog["title"].split(" · ")[0],
                     "message": prog["goal"]["text"],
                     "where": short_name(outlet).title() if outlet else region,
                     "period": f"{prog['start']} – {prog['end']}",
                     "formats": fmts or ["Materi promosi outlet"],
                     "deadline": (start - timedelta(days=2)).isoformat(),
                     "note": "Pakai identitas brand D'Besto; cantumkan periode promo & syarat."}

        place = short_name(outlet).title() if outlet else (region or "")
        lines = [f"*Program: {prog['title']}*" + (f" — {place}" if place and place not in prog["title"] else ""),
                 f"Periode: {prog['start']} s.d. {prog['end']} ({prog.get('durationDays')} hari)",
                 f"Tujuan: {prog['goal']['text']}", "", "Tugas:"]
        lines += [f"{i + 1}. {t['text']} — {t['pic']}, paling lambat {t['due']}" for i, t in enumerate(tasks)]
        if cost.get("total"):
            lines += ["", f"Anggaran: {rp(cost['total'])} (" + ", ".join(f"{c['item']} {rp(c['total'])}" for c in cost['items'][:4]) + ")"]
        lines += ["", "Mohon konfirmasi bila ada kendala. Terima kasih."]

        goal = prog.get("goal") or {}
        monitor = {"metric": goal.get("metric"), "target": goal.get("target"), "baseline": goal.get("baseline"),
                   "firstCheck": (start + timedelta(days=3)).isoformat(),
                   "text": f"Pemantau membaca {goal.get('metric') or 'data'} setiap tarikan data (Google Sheets / unggahan). "
                           f"Bila setelah 3 hari data progres < 50%, Bos mendapat usulan pembaruan."}
        return {"tasks": tasks, "budget": budget, "brief": brief, "message": "\n".join(lines), "monitor": monitor,
                "pic": {"outlet": outlet, **org}}

    # ------------------------------------------------------------ run
    def start(self, prog_id: str) -> bool:
        t = self._tasks.get(prog_id)
        if t and not t.done():
            return False
        self._tasks[prog_id] = asyncio.get_running_loop().create_task(self.kickoff(prog_id))
        return True

    async def kickoff(self, prog_id: str) -> dict[str, Any] | None:
        prog = self.programs.get(prog_id)
        if not prog or prog["status"] not in ("dipilih", "berjalan", "melenceng"):
            return None
        try:
            out = await asyncio.to_thread(self.plan, prog)
        except Exception:  # noqa: BLE001
            log.exception("execution plan failed")
            return None
        ex: dict[str, Any] = {"status": "menyiapkan", "startedAt": time.time(), "steps": []}
        await self._push(prog_id, ex)
        await self.emit({"type": "log", "tone": "info", "text": f"eksekusi  menyiapkan program {prog['title']}"})
        prev = None
        mat: dict[str, Any] | None = None
        need = mneeds(prog)
        visual = need["social"] or bool(need["print"]) or bool(out["brief"])
        for agent, label, speech in STEPS:
            if agent == "desainer" and not visual:
                ex["steps"].append({"agent": agent, "label": label, "text": "tidak perlu materi desain", "at": time.time(), "skipped": True})
                continue
            if prev:
                await self.emit({"type": "agent.handoff", "from": prev, "to": agent, "programId": prog_id})
            if agent in FETCH:
                await self.emit({"type": "archive.fetch", "agentId": agent, "what": FETCH[agent]})
            await self.emit({"type": "agent.task", "agentId": agent, "state": "idle", "campaignId": None, "tool": None})
            await self.emit({"type": "agent.task", "agentId": agent, "state": "working", "campaignId": prog_id, "tool": "siapkan_program"})
            await self.emit({"type": "agent.message", "agentId": agent, "text": speech})
            await asyncio.sleep(self.delay)
            if agent == "desainer" and (prog.get("materials") or {}).get("status") == "siap":
                mat = prog["materials"]          # M8: made before the Bos saw the report — reuse, do not redraw
            elif agent == "desainer" and self.materials:
                try:
                    mat = await self.materials.make(prog_id)
                except Exception:  # noqa: BLE001 — a failed picture must not stop the preparation
                    log.exception("materials failed")
            assets = (mat or {}).get("assets") or []
            n_soc = sum(1 for a in assets if a["group"] == "sosmed")
            n_prt = [a["label"] for a in assets if a["group"] == "cetak"]
            text = {"strategi": f"{len(out['tasks'])} tugas untuk " + ", ".join(sorted({t['pic'] for t in out['tasks']}))[:160],
                    "kalender": f"persiapan mulai {min(t['due'] for t in out['tasks'])}, program {prog['start']} – {prog['end']}",
                    "kalkulus": out["budget"]["note"],
                    "desainer": (f"{n_soc} gambar sosmed" + (f" + {', '.join(n_prt)}" if n_prt else "")
                                 + f" · {(mat or {}).get('picture', '')}") if assets
                                else (f"brief {', '.join(out['brief']['formats'])}" if out["brief"] else "materi tidak dibuat"),
                    "poster": ("draf posting Instagram, Facebook, TikTok & WhatsApp di Studio Siaran · " if n_soc else "")
                              + "pesan instruksi untuk ACM/SPV",
                    "pemantau": f"cek pertama {out['monitor']['firstCheck']}"}[agent]
            ex["steps"].append({"agent": agent, "label": label, "text": text, "at": time.time()})
            if agent == "strategi":
                ex["tasks"] = out["tasks"]
                ex["pic"] = out["pic"]
            elif agent == "kalkulus":
                ex["budget"] = out["budget"]
            elif agent == "desainer":
                ex["brief"] = out["brief"]
            elif agent == "poster":
                ex["message"] = out["message"]
            elif agent == "pemantau":
                ex["monitor"] = out["monitor"]
            await self._push(prog_id, ex)
            await self.emit({"type": "agent.task", "agentId": agent, "state": "idle", "campaignId": None, "tool": None})
            prev = agent
        ex.update(status="siap", readyAt=time.time())
        await self._push(prog_id, ex)
        await self.emit({"type": "log", "tone": "ok",
                         "text": f"eksekusi  {prog['title']} siap dijalankan — {len(out['tasks'])} tugas, kirim pesan ke tim"})
        return ex

    async def _push(self, prog_id: str, ex: dict[str, Any]) -> None:
        """Save and send only this program's execution (the full programs state is megabytes)."""
        saved = await asyncio.to_thread(self._save, prog_id, ex)
        await self.emit({"type": "program.execution", "programId": prog_id, "execution": saved})

    def _save(self, prog_id: str, ex: dict[str, Any]) -> dict[str, Any]:
        with self.store._lock, self.store._conn:
            r = self.store._conn.execute("SELECT body FROM program WHERE id=?", (prog_id,)).fetchone()
            if not r:
                return ex
            body = json.loads(r[0])
            keep = {t["id"]: t for t in (body.get("execution") or {}).get("tasks") or []}
            for t in ex.get("tasks") or []:                       # ticks made meanwhile are kept
                if keep.get(t["id"], {}).get("done"):
                    t.update(done=True, doneAt=keep[t["id"]].get("doneAt"), doneBy=keep[t["id"]].get("doneBy"))
            body["execution"] = ex
            self.store._conn.execute("UPDATE program SET body=? WHERE id=?", (json.dumps(body, ensure_ascii=False), prog_id))
        return ex

    async def set_task(self, prog_id: str, task_id: str, done: bool, by: str) -> dict[str, Any]:
        prog = self.programs.get(prog_id)
        if not prog:
            raise KeyError(prog_id)
        ex = prog.get("execution") or {}
        task = next((t for t in ex.get("tasks") or [] if t["id"] == task_id), None)
        if not task:
            raise KeyError(task_id)
        task.update(done=done, doneAt=time.time() if done else None, doneBy=by if done else None)
        with self.store._lock, self.store._conn:
            self.store._conn.execute("UPDATE program SET body=json_set(body, '$.execution', json(?)) WHERE id=?",
                                     (json.dumps(ex, ensure_ascii=False), prog_id))
        await self.emit({"type": "program.execution", "programId": prog_id, "execution": ex})
        left = sum(1 for t in ex["tasks"] if not t["done"])
        await self.emit({"type": "log", "tone": "ok" if done else "info",
                         "text": f"eksekusi  {prog['title']}: '{task['text'][:60]}' {'selesai' if done else 'dibuka lagi'} ({left} tugas tersisa)"})
        return prog
