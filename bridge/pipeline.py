"""9-stage campaign state machine (PRD §3) that drives the virtual office.

Each stage is owned by one agent in one room. The pipeline emits OfficeEvents
(see app.py docstring) and persists every change, so a bridge restart resumes
running campaigns and keeps paused ones waiting at the Approval Gate.

Stage 6 never blocks a coroutine: the run ends with status
PAUSED_FOR_HUMAN_VALIDATION, and `decide()` starts a new run from stage 7
(approve) or stage 3 (revise).
"""
from __future__ import annotations

import asyncio
import hashlib
import logging
import time
import uuid
from datetime import date, timedelta
from typing import Any, Awaitable, Callable

from .config import Settings
from .db import Store
from .hermes import Hermes, HermesError, extract_json
from .skills import SAMPLE_ITEMS, Skills

log = logging.getLogger("bridge.pipeline")

Emit = Callable[[dict[str, Any]], Awaitable[None]]

AGENT_FOR_STAGE = {1: "data", 2: "scout", 3: "strategi", 4: "kalender", 5: "kalkulus",
                   7: "desainer", 8: "poster", 9: "pemantau"}
ROOM_FOR_STAGE = {1: "archive", 2: "intel", 3: "strategy", 4: "strategy", 5: "finance",
                  6: "boss", 7: "design", 8: "broadcast", 9: "warroom"}
TOOL_FOR_STAGE = {1: "ingest_api", 2: "scraper", 3: "generate_campaign", 4: "calendar",
                  5: "calc_margin", 7: "generate_asset", 8: "publish_post", 9: "pdca_metrics"}
STAGE_NAME = {1: "Pengumpulan Data", 2: "Cek Ombak Eksternal", 3: "Analisis & Tujuan", 4: "Kalender Program",
              5: "Kelayakan Promo", 6: "Approval Gate", 7: "Desain Materi", 8: "Publikasi", 9: "Monitoring PDCA"}

PAUSED = "PAUSED_FOR_HUMAN_VALIDATION"
TERMINAL = {"REJECTED", "DONE"}
OBJECTIVES = {"acquisition", "bonding", "reactivation"}

STRATEGY_INSTRUCTIONS = (
    "Kamu adalah Lead Marketing untuk retail F&B di Indonesia. Jangan memanggil tool apa pun. "
    "Balas HANYA dengan satu objek JSON valid berbahasa Indonesia, tanpa teks lain, dengan kunci: "
    '"headline" (string), "key_message" (string, maks 25 kata), "channels" (array dari '
    '"instagram","facebook","tiktok","whatsapp"), "cta" (string pendek), "audience" (string).'
)


class DecisionError(ValueError):
    """Raised when a human decision is not allowed (HTTP 409)."""


class Pipeline:
    def __init__(self, settings: Settings, store: Store, hermes: Hermes, emit: Emit):
        self.s = settings
        self.store = store
        self.hermes = hermes
        self.emit = emit
        self.skills = Skills(settings.skills_dir)
        self.tasks: dict[str, asyncio.Task] = {}
        self.agents: dict[str, dict[str, Any]] = {
            a: {"state": "idle", "campaignId": None, "tool": None, "roomKey": ROOM_FOR_STAGE[st]}
            for st, a in AGENT_FOR_STAGE.items()
        }

    # ------------------------------------------------------------------ API
    async def create(self, draft: dict[str, Any]) -> dict[str, Any]:
        title = str(draft.get("title") or "").strip()
        if not title:
            raise ValueError("title wajib diisi")
        objective = draft.get("objective", "acquisition")
        if objective not in OBJECTIVES:
            raise ValueError(f"objective harus salah satu dari {sorted(OBJECTIVES)}")
        discount = float(draft.get("discountPct", 0))
        if not 0 <= discount <= 100:
            raise ValueError("discountPct harus 0–100")
        now = time.time()
        c: dict[str, Any] = {
            "id": f"CMP-{uuid.uuid4().hex[:6].upper()}",
            "title": title,
            "objective": objective,
            "scheduleType": draft.get("scheduleType", "incidental"),
            "stage": 1,
            "status": "RUNNING",
            "discountPct": discount,
            "netMarginPct": 0,
            "dataSources": list(draft.get("dataSources") or ["WMS Inventory (sampel)"]),
            "assets": [],
            "revisionNotes": [],
            "path": "pass",
            "items": draft.get("items") or SAMPLE_ITEMS,
            "itemsAreSample": not draft.get("items"),
            "createdAt": now,
            "history": [],
        }
        self.store.save_campaign(c)
        await self.emit({"type": "campaign.upsert", "campaign": public(c)})
        await self._log(f"campaign.created  {c['id']} · {title} · diskon {discount:g}%", "ok")
        self._start(c["id"], 1)
        return public(c)

    async def decide(self, cid: str, decision: str, notes: str = "", by: str = "Bos") -> dict[str, Any]:
        c = self.store.get_campaign(cid)
        if not c:
            raise KeyError(cid)
        if c["status"] != PAUSED:
            raise DecisionError(f"kampanye {cid} tidak sedang menunggu approval (status {c['status']})")
        decision = decision.lower()
        notes = (notes or "").strip()
        if decision == "approve":
            if c["discountPct"] > self.s.max_discount_pct:
                raise DecisionError(f"diskon {c['discountPct']:g}% melewati batas {self.s.max_discount_pct:g}%")
            if c["netMarginPct"] < self.s.target_margin_pct:
                raise DecisionError(f"net margin {c['netMarginPct']:g}% di bawah target {self.s.target_margin_pct:g}%")
        elif decision == "revise":
            if not notes:
                raise DecisionError("catatan revisi wajib diisi")
            c["revisionNotes"].append(notes)
        elif decision != "reject":
            raise DecisionError("decision harus approve | revise | reject")

        c["history"].append({"stage": 6, "decision": decision, "notes": notes, "by": by, "at": time.time()})
        c["status"] = {"approve": "APPROVED", "revise": "REVISION", "reject": "REJECTED"}[decision]
        if decision == "approve":
            c["signedBy"] = by
            c["signedAt"] = time.time()
        self.store.save_campaign(c)
        await self.emit({"type": "campaign.decided", "campaignId": cid, "decision": decision, "notes": notes, "by": by})
        await self.emit({"type": "campaign.upsert", "campaign": public(c)})
        await self._log(f"approval_gate  {cid} → {decision.upper()}" + (f" · {notes}" if notes else ""),
                        "ok" if decision == "approve" else "warn")
        if decision == "approve":
            self._start(cid, 7)
        elif decision == "revise":
            self._start(cid, 3)
        return public(c)

    async def resume_all(self) -> None:
        """On startup: continue campaigns that were mid-flight when the bridge stopped."""
        for c in self.store.list_campaigns():
            if c["status"] in ("RUNNING", "APPROVED", "REVISION"):
                stage = 7 if c["status"] == "APPROVED" and c["stage"] <= 6 else c["stage"]
                if c["status"] == "REVISION" and stage > 3:
                    stage = 3
                await self._log(f"resume  {c['id']} dari tahap {stage}", "info")
                self._start(c["id"], stage)

    def snapshot_agents(self) -> dict[str, dict[str, Any]]:
        return {k: dict(v) for k, v in self.agents.items()}

    async def wait_idle(self) -> None:
        while any(not t.done() for t in self.tasks.values()):
            await asyncio.gather(*[t for t in self.tasks.values() if not t.done()], return_exceptions=True)

    async def shutdown(self) -> None:
        for t in self.tasks.values():
            t.cancel()
        await asyncio.gather(*self.tasks.values(), return_exceptions=True)

    # ------------------------------------------------------------- internals
    def _start(self, cid: str, stage: int) -> None:
        old = self.tasks.get(cid)
        if old and not old.done():
            old.cancel()
        self.tasks[cid] = asyncio.create_task(self._run(cid, stage), name=f"campaign-{cid}")

    async def _run(self, cid: str, start: int) -> None:
        try:
            for stage in range(start, 10):
                c = self.store.get_campaign(cid)
                if not c or c["status"] in TERMINAL:
                    return
                c["stage"] = stage
                if stage == 6:
                    await self._pause(c)
                    return
                c["status"] = "RUNNING"
                self.store.save_campaign(c)
                await self.emit({"type": "campaign.upsert", "campaign": public(c)})

                agent = AGENT_FOR_STAGE[stage]
                await self._agent(agent, "working", cid, TOOL_FOR_STAGE[stage])
                ok, summary = await getattr(self, f"_stage{stage}")(c)
                self.store.save_campaign(c)
                await self.emit({"type": "tool.result", "tool": TOOL_FOR_STAGE[stage], "campaignId": cid,
                                 "agentId": agent, "stage": stage, "ok": ok, "summary": summary})
                await self.emit({"type": "campaign.upsert", "campaign": public(c)})
                await self._agent(agent, "idle", None, None)
                if not ok:
                    c["status"] = "REJECTED"
                    c["history"].append({"stage": stage, "decision": "auto-reject", "notes": summary, "at": time.time()})
                    self.store.save_campaign(c)
                    await self.emit({"type": "campaign.upsert", "campaign": public(c)})
                    await self._log(f"DITOLAK tahap {stage} · {cid} · {summary}", "err")
                    return
                if self.s.stage_delay:
                    await asyncio.sleep(self.s.stage_delay)
            c = self.store.get_campaign(cid)
            if c:
                c["status"] = "DONE"
                self.store.save_campaign(c)
                await self.emit({"type": "campaign.upsert", "campaign": public(c)})
                await self._log(f"campaign.done  {cid} · laporan PDCA kembali ke Arsip (Tahap 9 → 1)", "ok")
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # keep one bad campaign from killing the bridge
            log.exception("campaign %s crashed", cid)
            await self.emit({"type": "run.error", "campaignId": cid, "message": str(exc)})
            await self._log(f"ERROR {cid}: {exc}", "err")

    async def _pause(self, c: dict[str, Any]) -> None:
        c["status"] = PAUSED
        self.store.save_campaign(c)
        card = {
            "objective": c["objective"], "scheduleType": c["scheduleType"], "schedule": c.get("schedule"),
            "dataSources": c["dataSources"], "discountPct": c["discountPct"], "netMarginPct": c["netMarginPct"],
            "targetMarginPct": self.s.target_margin_pct, "maxDiscountPct": self.s.max_discount_pct,
            "strategy": c.get("strategy"), "assetsPreview": c.get("assets", []),
            "canApprove": c["discountPct"] <= self.s.max_discount_pct and c["netMarginPct"] >= self.s.target_margin_pct,
        }
        await self.emit({"type": "campaign.upsert", "campaign": public(c)})
        await self.emit({"type": "campaign.paused", "campaignId": c["id"], "title": c["title"], "approval": card})
        await self._log(f"campaign.paused  {c['id']} PAUSED_FOR_HUMAN_VALIDATION → Ruang Bos", "warn")

    async def _agent(self, agent: str, state: str, cid: str | None, tool: str | None) -> None:
        a = self.agents[agent]
        a.update(state=state, campaignId=cid, tool=tool)
        await self.emit({"type": "agent.task", "agentId": agent, **a})

    async def _log(self, text: str, tone: str = "info") -> None:
        await self.emit({"type": "log", "text": text, "tone": tone})

    # --------------------------------------------------------------- stages
    async def _stage1(self, c: dict[str, Any]) -> tuple[bool, str]:
        items = c["items"]
        stock = sum(int(i["stock"]) for i in items)
        tag = " (data sampel)" if c.get("itemsAreSample") else ""
        return True, f"{len(items)} SKU slow-moving, total stok {stock} dari {', '.join(c['dataSources'])}{tag}"

    async def _stage2(self, c: dict[str, Any]) -> tuple[bool, str]:
        if self._use_hermes(2):
            text = await self._ask_hermes(c, "scout",
                f"Ringkas dalam 2 kalimat situasi promo kompetitor F&B untuk kampanye '{c['title']}'.",
                "Jangan memanggil tool apa pun. Jawab singkat dalam bahasa Indonesia.")
            if text:
                c["intel"] = {"summary": text, "source": "hermes"}
                return True, text[:160]
        res = self.skills.call("scraper", source="gofood", config={}, action="run")
        c["intel"] = {"source": "scraper-mock", "count": res.get("count", 0)}
        return True, f"scraper gofood: {res.get('count', 0)} temuan (mock)"

    async def _stage3(self, c: dict[str, Any]) -> tuple[bool, str]:
        strategy = None
        if self._use_hermes(3):
            notes = "; ".join(c["revisionNotes"]) or "-"
            prompt = (
                f"Buat strategi kampanye '{c['title']}'. Tujuan: {c['objective']}. "
                f"Jenis jadwal: {c['scheduleType']}. Diskon diajukan: {c['discountPct']:g}%. "
                f"Produk: {', '.join(i['name'] for i in c['items'])}. Catatan revisi Bos: {notes}."
            )
            text = await self._ask_hermes(c, "strategi", prompt, STRATEGY_INSTRUCTIONS)
            parsed = extract_json(text) if text else None
            if parsed and parsed.get("headline"):
                strategy = {**parsed, "source": "hermes"}
        if strategy is None:
            res = self.skills.call(
                "generate_campaign", trigger_type="data_inflow", trigger_detail={"campaign": c["id"]},
                data_summary={"items": len(c["items"])}, business_goal=c["objective"], schedule_type=c["scheduleType"])
            tpl = res.get("strategy") or {}
            strategy = {"headline": tpl.get("headline", c["title"]), "key_message": tpl.get("key_message", ""),
                        "channels": tpl.get("channels", []), "cta": tpl.get("cta", ""), "source": "template"}
        c["strategy"] = strategy
        return True, f"{strategy['headline']} · {strategy.get('cta', '')} ({strategy['source']})"

    async def _stage4(self, c: dict[str, Any]) -> tuple[bool, str]:
        today = date.today()
        payday = date(today.year, today.month, 25)
        if payday - timedelta(days=5) < today:
            nxt = (payday.replace(day=1) + timedelta(days=32)).replace(day=25)
            payday = nxt
        start = payday - timedelta(days=5) if c["scheduleType"] == "annual" else today + timedelta(days=2)
        c["schedule"] = {"start": start.isoformat(), "end": (start + timedelta(days=7)).isoformat(),
                         "anchor": "5 hari sebelum gajian" if c["scheduleType"] == "annual" else "insidental"}
        return True, f"jadwal {c['schedule']['start']} s/d {c['schedule']['end']} ({c['schedule']['anchor']})"

    async def _stage5(self, c: dict[str, Any]) -> tuple[bool, str]:
        disc = float(c["discountPct"])
        if disc > self.s.max_discount_pct:
            c["netMarginPct"] = 0
            c["finance"] = {"rejected": True, "reason": "max discount"}
            return False, f"diskon {disc:g}% > batas {self.s.max_discount_pct:g}%"
        res = self.skills.call("calc_margin", items=c["items"], proposed_discount_pct=disc,
                               target_margin_pct=self.s.target_margin_pct)
        fp = res.get("financial_projection", {})
        margin = float(fp.get("projected_net_margin_pct", 0))
        c["netMarginPct"] = round(margin, 1)
        c["finance"] = {"projection": fp, "itemsApproved": res.get("items_approved"),
                        "itemsRejected": res.get("items_rejected"), "rejections": res.get("rejections", [])}
        if not res.get("feasible") or margin < self.s.target_margin_pct:
            return False, f"net margin {margin:.1f}% < target {self.s.target_margin_pct:g}%"
        return True, f"lolos · net margin {margin:.1f}% (target {self.s.target_margin_pct:g}%)"

    async def _stage7(self, c: dict[str, Any]) -> tuple[bool, str]:
        slug = c["id"].lower()
        c["assets"] = [f"{slug}-feed-1080x1080.png (draft)", f"{slug}-story-1080x1920.png (draft)"]
        return True, f"{len(c['assets'])} aset draft dibuat (placeholder M1)"

    async def _stage8(self, c: dict[str, Any]) -> tuple[bool, str]:
        channels = (c.get("strategy") or {}).get("channels") or ["instagram", "whatsapp"]
        c["published"] = {"channels": channels, "mode": "mock"}
        return True, f"dijadwalkan ke {', '.join(channels)} (mock, tanpa posting sungguhan)"

    async def _stage9(self, c: dict[str, Any]) -> tuple[bool, str]:
        # Deterministic DEMO actuals until real social/POS APIs exist (Phase 4).
        h = int(hashlib.sha1(c["id"].encode()).hexdigest()[:6], 16)
        plan = {"views": 15000, "engagement": 600, "conversions": 250, "revenue": 5_000_000}
        actuals = {"views": 12000 + h % 8000, "engagement": 450 + h % 300,
                   "conversions": 200 + h % 120, "revenue": 4_000_000 + (h % 2_000_000)}
        res = self.skills.call("pdca_metrics", campaign_id=c["id"], actuals=actuals, plan=plan)
        c["pdca"] = {**res, "demo": True}
        return True, f"PDCA {res.get('overall_achievement_pct')}% ({res.get('status')}) · angka demo"

    def _use_hermes(self, stage: int) -> bool:
        return self.hermes.enabled and stage in self.s.hermes_stages

    async def _ask_hermes(self, c: dict[str, Any], agent: str, prompt: str, instructions: str) -> str:
        """Run Hermes and mirror its activity onto the agent; '' on failure (caller falls back)."""
        buf: list[str] = []
        last = [time.monotonic()]

        async def flush() -> None:
            if buf:
                await self.emit({"type": "agent.message", "agentId": agent, "campaignId": c["id"], "text": "".join(buf)})
                buf.clear()

        async def on_event(ev: dict[str, Any]) -> None:
            name = ev.get("event")
            if name == "message.delta":
                buf.append(str(ev.get("delta", "")))
                if time.monotonic() - last[0] > 0.4:
                    last[0] = time.monotonic()
                    await flush()
            elif name == "tool.started":
                await self._agent(agent, "working", c["id"], f"hermes:{ev.get('tool')}")
            elif name == "reasoning.available":
                await self._agent(agent, "thinking", c["id"], "hermes")

        await self._agent(agent, "thinking", c["id"], "hermes")
        try:
            out = await self.hermes.run(prompt, instructions, on_event)
            await flush()
            await self._log(f"hermes  {agent} · run selesai ({len(out)} karakter)", "ok")
            return out
        except HermesError as exc:
            await flush()
            await self.emit({"type": "run.error", "campaignId": c["id"], "message": str(exc)})
            await self._log(f"hermes  {agent} gagal → pakai fallback deterministik ({exc})", "warn")
            return ""
        finally:
            await self._agent(agent, "working", c["id"], TOOL_FOR_STAGE.get(c["stage"]))


def public(c: dict[str, Any]) -> dict[str, Any]:
    """Campaign as sent to the browser (drop the bulky item list)."""
    return {k: v for k, v in c.items() if k != "items"}
