"""leadngrow-bridge: the only backend the browser talks to.

    Browser (Vite :5173) --/bridge/* REST + /bridge/ws--> bridge (:8090) --> Hermes gateway (:8080)

The browser never sees the Hermes API key. Run:
    python -m uvicorn bridge.app:app --port 8090        (from the repo root)

OfficeEvents pushed on /bridge/ws (JSON, one per message):
    snapshot          {campaigns, agents, events, hermes}
    campaign.upsert   {campaign}
    campaign.paused   {campaignId, title, approval}
    campaign.decided  {campaignId, decision, notes, by}
    agent.task        {agentId, state, campaignId, tool, roomKey}
    agent.message     {agentId, campaignId, text}        streamed Hermes text (batched deltas)
    tool.result       {tool, campaignId, agentId, stage, ok, summary}
    run.error         {campaignId, message}
    log               {text, tone}
"""
from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager
from typing import Any, Literal

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from pydantic import BaseModel, Field

from .config import Settings
from .db import Store
from .hermes import Hermes
from .pipeline import DecisionError, Pipeline, public
from .skills import SAMPLE_ITEMS

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("bridge")


class Bus:
    """Fan-out of OfficeEvents to every connected WebSocket (+ persisted log)."""

    def __init__(self, store: Store):
        self.store = store
        self.subs: set[asyncio.Queue] = set()

    async def emit(self, ev: dict[str, Any]) -> None:
        if ev["type"] not in ("agent.message",):
            self.store.log_event(ev)
        for q in list(self.subs):
            if q.qsize() < 500:
                q.put_nowait(ev)


class CampaignDraft(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    objective: Literal["acquisition", "bonding", "reactivation"] = "acquisition"
    scheduleType: Literal["annual", "incidental"] = "incidental"
    discountPct: float = Field(ge=0, le=100)
    dataSources: list[str] = []


class Decision(BaseModel):
    decision: Literal["approve", "revise", "reject"]
    notes: str = ""
    decidedBy: str = "Bos"


class MarginCheck(BaseModel):
    discountPct: float = Field(ge=0, le=100)
    targetMarginPct: float | None = None


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings.from_env()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        store = Store(settings.db_path)
        bus = Bus(store)
        hermes = Hermes(settings.hermes_url, settings.api_key, settings.hermes_enabled, settings.hermes_timeout)
        pipeline = Pipeline(settings, store, hermes, bus.emit)
        app.state.store, app.state.bus, app.state.hermes, app.state.pipeline = store, bus, hermes, pipeline
        log.info("bridge up · db=%s · hermes=%s (enabled=%s, stages=%s, key=%s)", settings.db_path,
                 settings.hermes_url, settings.hermes_enabled, sorted(settings.hermes_stages),
                 "set" if settings.api_key else "missing")
        await pipeline.resume_all()
        yield
        await pipeline.shutdown()
        store.close()

    app = FastAPI(title="leadngrow-bridge", version="0.1.0", lifespan=lifespan)

    def P() -> Pipeline:
        return app.state.pipeline

    @app.get("/bridge/health")
    async def health() -> dict[str, Any]:
        return {"bridge": "ok", "hermes": {"url": settings.hermes_url, "enabled": settings.hermes_enabled,
                                           "reachable": await app.state.hermes.health(),
                                           "stages": sorted(settings.hermes_stages)}}

    async def snapshot() -> dict[str, Any]:
        return {
            "type": "snapshot",
            "campaigns": [public(c) for c in app.state.store.list_campaigns()],
            "agents": P().snapshot_agents(),
            "events": app.state.store.recent_events(40),
            "hermes": {"enabled": settings.hermes_enabled, "reachable": await app.state.hermes.health()},
        }

    @app.get("/bridge/snapshot")
    async def get_snapshot() -> dict[str, Any]:
        return await snapshot()

    @app.post("/bridge/campaigns", status_code=201)
    async def create_campaign(d: CampaignDraft) -> dict[str, Any]:
        try:
            return await P().create(d.model_dump())
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @app.post("/bridge/campaigns/{cid}/decision")
    async def decide(cid: str, d: Decision) -> dict[str, Any]:
        try:
            return await P().decide(cid, d.decision, d.notes, d.decidedBy)
        except KeyError as exc:
            raise HTTPException(404, f"kampanye {cid} tidak ditemukan") from exc
        except DecisionError as exc:
            raise HTTPException(409, str(exc)) from exc

    @app.post("/bridge/demo", status_code=201)
    async def demo() -> list[dict[str, Any]]:
        """PRD §6.2 scenario: one passes, one breaks the 30% cap, one is for the Bos to revise."""
        drafts = [
            {"title": "Laporan_Penjualan_Oktober.pdf · Reaktivasi", "objective": "reactivation", "discountPct": 25,
             "dataSources": ["Upload PDF Laporan_Penjualan_Oktober.pdf"]},
            {"title": "Bundle Hemat Ramadan · Bonding", "objective": "bonding", "discountPct": 35,
             "dataSources": ["API WMS - Stok Slow Moving"]},
            {"title": "Akuisisi Gajian Awal · Akuisisi", "objective": "acquisition", "scheduleType": "annual",
             "discountPct": 28, "dataSources": ["API WMS - Stok Slow Moving", "POS Sales"]},
        ]
        return [await P().create(d) for d in drafts]

    @app.post("/bridge/tools/calc_margin")
    async def tool_calc_margin(m: MarginCheck) -> dict[str, Any]:
        """Margin gauge in the finance room: real calc_margin over the sample inventory."""
        target = m.targetMarginPct if m.targetMarginPct is not None else settings.target_margin_pct
        if m.discountPct > settings.max_discount_pct:
            return {"valid": False, "discountPct": m.discountPct, "netMarginPct": None,
                    "reason": f"diskon melewati batas {settings.max_discount_pct:g}%"}
        res = P().skills.call("calc_margin", items=SAMPLE_ITEMS, proposed_discount_pct=m.discountPct,
                              target_margin_pct=target)
        margin = res["financial_projection"]["projected_net_margin_pct"]
        return {"valid": bool(res["feasible"]) and margin >= target, "discountPct": m.discountPct,
                "netMarginPct": margin, "targetMarginPct": target, "sampleData": True, "detail": res}

    @app.websocket("/bridge/ws")
    async def ws(socket: WebSocket) -> None:
        await socket.accept()
        q: asyncio.Queue = asyncio.Queue()
        app.state.bus.subs.add(q)
        try:
            await socket.send_json(await snapshot())
            while True:
                try:
                    ev = await asyncio.wait_for(q.get(), timeout=25)
                    await socket.send_json(ev)
                except asyncio.TimeoutError:
                    await socket.send_json({"type": "ping"})
        except (WebSocketDisconnect, RuntimeError):
            pass
        finally:
            app.state.bus.subs.discard(q)

    return app


app = create_app()
