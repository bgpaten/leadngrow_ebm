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
    source.upsert     {source}         data source added / tested / parsed / committed
    source.deleted    {sourceId}
    data.ingested     {source}
    trigger.fired     {trigger, kind, campaignId, detail}
    triggers.updated  {rules}
    intel.updated     {intel}
    source.progress   {sourceId, status, progress}   big-file parsing progress (not persisted)
    readiness.updated {readiness}      M6a-3 gate per region + Data Requests
    research.status   {region, step, running}        M6b research run progress (not persisted)
    plan.updated      {plan}           M6b new Rencana Program for a region
"""
from __future__ import annotations

import asyncio
import logging
import os
import time
from contextlib import asynccontextmanager
from typing import Any, Literal

from fastapi import Depends, FastAPI, HTTPException, Request, Response, WebSocket, WebSocketDisconnect
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from .config import Settings
from .db import Store
from .hermes import Hermes
from .pipeline import DecisionError, Pipeline, public
from .skills import SAMPLE_ITEMS
from .sources import Sources
from .triggers import Triggers
from .auth import DEV_USER, SESSION_COOKIE, SESSION_TTL, Auth, AuthError, User
from .intel import Intel
from .bigdata import MAX_CHUNK, BigData, UploadError
from .readiness import Readiness
from .research import Research
from .shelves import Shelver
from .hermes import HermesError

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("bridge")


class Bus:
    """Fan-out of OfficeEvents to every connected WebSocket (+ persisted log)."""

    def __init__(self, store: Store):
        self.store = store
        self.subs: set[asyncio.Queue] = set()

    async def emit(self, ev: dict[str, Any]) -> None:
        if ev["type"] not in ("agent.message", "source.progress", "research.status", "plan.updated"):  # high-frequency, not worth persisting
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
    notes: str = Field("", max_length=1000)
    decidedBy: str = Field("Bos", min_length=1, max_length=80)
    signature: str | None = Field(None, max_length=300_000)  # PNG data URL


class ApiSourceIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    url: str = Field(min_length=8, max_length=500)
    authType: Literal["bearer", "apikey", "basic", "none"] = "bearer"
    token: str = Field("", max_length=2000)
    polling: Literal["hourly", "daily", "realtime"] = "hourly"


class UploadIn(BaseModel):
    filename: str = Field(min_length=1, max_length=160)
    mime: str = Field("", max_length=120)
    contentBase64: str = Field(min_length=1, max_length=7_200_000)


class CommitIn(BaseModel):
    title: str | None = Field(None, max_length=120)
    objective: Literal["acquisition", "bonding", "reactivation"] = "reactivation"
    scheduleType: Literal["annual", "incidental"] = "incidental"
    discountPct: float = Field(25, ge=0, le=100)


class ResearchIn(BaseModel):
    region: str = Field(..., min_length=1, max_length=60)


class AssignIn(BaseModel):
    region: str = Field("", max_length=60)
    areas: list[str] = Field(default_factory=list, max_length=500)
    outlets: list[str] = Field(default_factory=list, max_length=2000)


class UploadSessionIn(BaseModel):
    filename: str = Field(min_length=1, max_length=160)
    size: int = Field(gt=0)
    mime: str = Field("", max_length=120)


class ChatIn(BaseModel):
    message: str = Field(min_length=1, max_length=1000)


class LoginIn(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    code: str = Field(min_length=1, max_length=200)


class TriggerPatch(BaseModel):
    rules: dict[str, dict[str, Any]]


class IntelScan(BaseModel):
    query: str = Field("", max_length=200)
    force: bool = False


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
        app.state.sources = Sources(store, pipeline, bus.emit, settings.db_path.parent / "uploads")
        app.state.triggers = Triggers(store, pipeline, bus.emit)
        app.state.sources.triggers = app.state.triggers
        app.state.triggers.sources = app.state.sources
        app.state.intel = Intel(store, hermes, bus.emit)
        app.state.bigdata = BigData(store, bus.emit, settings.db_path.parent / "uploads",
                                    max_bytes=int(os.environ.get("BIG_UPLOAD_MAX_MB", "1024")) * 1024 * 1024)
        app.state.bigdata.triggers = app.state.triggers
        app.state.shelver = Shelver(store, app.state.bigdata)
        app.state.bigdata.shelver = app.state.sources.shelver = app.state.shelver
        app.state.readiness = Readiness(store, bus.emit)
        app.state.readiness.triggers = app.state.triggers
        app.state.triggers.readiness = app.state.readiness
        app.state.research = Research(store, hermes, bus.emit, app.state.readiness, settings, pipeline)
        app.state.readiness.research = app.state.research
        await asyncio.to_thread(app.state.readiness.evaluate)
        app.state.research.resume()
        app.state.bigdata.start()
        log.info("bridge up · db=%s · hermes=%s (enabled=%s, stages=%s, key=%s)", settings.db_path,
                 settings.hermes_url, settings.hermes_enabled, sorted(settings.hermes_stages),
                 "set" if settings.api_key else "missing")
        await pipeline.resume_all()
        if settings.scheduler_enabled:
            app.state.triggers.start()
        yield
        await app.state.bigdata.stop()
        for t in app.state.research.tasks.values():
            t.cancel()
        await app.state.triggers.stop()
        await app.state.sources.shutdown()
        await pipeline.shutdown()
        store.close()

    app = FastAPI(title="leadngrow-bridge", version="0.2.0", lifespan=lifespan)
    auth = Auth(settings.bos_code, settings.staff_code)
    if not auth.enabled:
        log.warning("auth OFF: set BOS_ACCESS_CODE / STAFF_ACCESS_CODE in bridge/.env before sharing the office")

    def P() -> Pipeline:
        return app.state.pipeline

    # ------------------------------------------------------------------ auth
    def user(request: Request) -> User:
        return request.state.user

    def require_bos(request: Request) -> User:
        u = user(request)
        if not u.is_bos:
            raise HTTPException(403, "hanya Bos yang boleh melakukan ini")
        return u

    @app.middleware("http")
    async def auth_middleware(request: Request, call_next):
        path = request.url.path
        open_paths = ("/bridge/health", "/bridge/auth/")
        if path.startswith("/bridge/") and not path.startswith(open_paths) and not path.startswith("/bridge/webhooks/"):
            u = auth.user_for(request.cookies.get(SESSION_COOKIE))
            if u is None:
                return JSONResponse({"detail": "belum login"}, status_code=401)
            request.state.user = u
        return await call_next(request)

    @app.get("/bridge/auth/me")
    async def me(request: Request) -> dict[str, Any]:
        u = auth.user_for(request.cookies.get(SESSION_COOKIE))
        return {"authEnabled": auth.enabled, "user": {"name": u.name, "role": u.role} if u else None}

    @app.post("/bridge/auth/login")
    async def login(d: LoginIn, request: Request, response: Response) -> dict[str, Any]:
        if not auth.enabled:
            return {"authEnabled": False, "user": {"name": DEV_USER.name, "role": DEV_USER.role}}
        try:
            token, u = auth.login(d.name, d.code, request.client.host if request.client else "?")
        except AuthError as exc:
            raise HTTPException(exc.status, str(exc)) from exc
        response.set_cookie(SESSION_COOKIE, token, max_age=SESSION_TTL, httponly=True, samesite="strict",
                            secure=settings.cookie_secure, path="/")
        await app.state.bus.emit({"type": "log", "tone": "info", "text": f"login  {u.name} ({u.role})"})
        return {"authEnabled": True, "user": {"name": u.name, "role": u.role}}

    @app.post("/bridge/auth/logout")
    async def logout(request: Request, response: Response) -> dict[str, Any]:
        auth.logout(request.cookies.get(SESSION_COOKIE))
        response.delete_cookie(SESSION_COOKIE, path="/")
        return {"ok": True}

    @app.get("/bridge/health")
    async def health(request: Request) -> dict[str, Any]:
        base = {"bridge": "ok", "authEnabled": auth.enabled,
                "hermes": {"enabled": settings.hermes_enabled, "reachable": await app.state.hermes.health()}}
        # Details (URLs, counts, recent errors) only for a logged-in user.
        if auth.user_for(request.cookies.get(SESSION_COOKIE)) is None:
            return base
        campaigns = app.state.store.list_campaigns()
        by_status: dict[str, int] = {}
        for c in campaigns:
            by_status[c["status"]] = by_status.get(c["status"], 0) + 1
        recent = app.state.store.recent_events(300)
        errors = [e for e in recent if e.get("type") == "run.error" or (e.get("type") == "log" and e.get("tone") == "err")][-10:]
        task = app.state.triggers._task
        return {**base,
                "uptimeSec": round(time.time() - P().started_at),
                "hermes": {**base["hermes"], "url": settings.hermes_url, "stages": sorted(settings.hermes_stages)},
                "scheduler": {"enabled": settings.scheduler_enabled, "running": bool(task and not task.done())},
                "publish": P().publisher.status(),
                "campaigns": by_status, "sources": len(app.state.store.list_sources()),
                "recentErrors": [{"type": e["type"], "text": e.get("message") or e.get("text")} for e in errors]}

    async def snapshot() -> dict[str, Any]:
        return {
            "type": "snapshot",
            "campaigns": [public(c) for c in app.state.store.list_campaigns()],
            "agents": P().snapshot_agents(),
            "sources": app.state.sources.list_public(),
            "triggers": {"rules": app.state.triggers.rules(), "history": app.state.triggers.history()},
            "intel": app.state.intel.cached(),
            "readiness": app.state.readiness.cached(),
            "research": app.state.research.state(),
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
    async def decide(cid: str, d: Decision, u: User = Depends(require_bos)) -> dict[str, Any]:
        signer = u.name if auth.enabled else d.decidedBy  # never trust a client-supplied signer when logged in
        try:
            return await P().decide(cid, d.decision, d.notes, signer, d.signature)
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

    def S() -> Sources:
        return app.state.sources

    @app.post("/bridge/sources/api", status_code=201)
    async def add_api_source(d: ApiSourceIn, u: User = Depends(require_bos)) -> dict[str, Any]:
        try:
            return await S().add_api(d.name, d.url, d.authType, d.token, d.polling, u.name)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @app.post("/bridge/sources/{sid}/test")
    async def test_api_source(sid: str) -> dict[str, Any]:
        try:
            return await S().test_api(sid)
        except KeyError as exc:
            raise HTTPException(404, f"endpoint {sid} tidak ditemukan") from exc

    @app.post("/bridge/sources/upload", status_code=201)
    async def upload_source(d: UploadIn, request: Request) -> dict[str, Any]:
        try:
            return await S().upload(d.filename, d.mime, d.contentBase64, user(request).name)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @app.post("/bridge/sources/{sid}/commit", status_code=201)
    async def commit_source(sid: str, d: CommitIn) -> dict[str, Any]:
        try:
            return await S().commit(sid, d.model_dump())
        except KeyError as exc:
            raise HTTPException(404, f"sumber {sid} tidak ditemukan") from exc
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @app.delete("/bridge/sources/{sid}", status_code=204)
    async def delete_source(sid: str, _: User = Depends(require_bos)) -> None:
        try:
            await S().delete(sid)
        except KeyError as exc:
            raise HTTPException(404, f"sumber {sid} tidak ditemukan") from exc

    @app.post("/bridge/agents/{agent_id}/chat")
    async def chat(agent_id: str, d: ChatIn) -> dict[str, Any]:
        try:
            return {"agentId": agent_id, "reply": await P().chat(agent_id, d.message)}
        except KeyError as exc:
            raise HTTPException(404, f"agent {agent_id} tidak ada") from exc
        except HermesError as exc:
            raise HTTPException(503, f"Hermes tidak tersedia: {exc}") from exc

    def T() -> Triggers:
        return app.state.triggers

    @app.get("/bridge/triggers")
    async def get_triggers() -> dict[str, Any]:
        return {"rules": T().rules(), "history": T().history()}

    @app.put("/bridge/triggers")
    async def put_triggers(p: TriggerPatch, _: User = Depends(require_bos)) -> dict[str, Any]:
        try:
            rules = T().update_rules(p.rules)
        except (ValueError, TypeError) as exc:
            raise HTTPException(422, str(exc)) from exc
        await app.state.bus.emit({"type": "triggers.updated", "rules": rules})
        return {"rules": rules, "history": T().history()}

    @app.post("/bridge/triggers/{kind}/fire")
    async def fire_trigger(kind: Literal["time", "inventory"]) -> dict[str, Any]:
        if kind == "time":
            c = await T().fire_time(force=True)
            return {"campaigns": [c] if c else []}
        cs = await T().fire_inventory_now()
        if not cs:
            raise HTTPException(409, "tidak ada item yang melewati ambang stok mengendap pada sumber data mana pun")
        return {"campaigns": cs}

    @app.post("/bridge/webhooks/{sid}")
    async def webhook(sid: str, request: Request) -> dict[str, Any]:
        try:
            payload = await request.json()
        except ValueError as exc:
            raise HTTPException(400, "body harus JSON") from exc
        try:
            src = await S().webhook(sid, request.headers.get("X-Webhook-Secret", ""), payload)
        except KeyError as exc:
            raise HTTPException(404, "endpoint tidak ditemukan") from exc
        except PermissionError as exc:
            raise HTTPException(401, str(exc)) from exc
        return {"ok": True, "rows": src.get("rows", 0)}

    @app.post("/bridge/sources/{sid}/extract")
    async def extract_source(sid: str) -> dict[str, Any]:
        try:
            src = await S().extract(sid)
        except KeyError as exc:
            raise HTTPException(404, f"berkas {sid} tidak ditemukan") from exc
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        except HermesError as exc:
            raise HTTPException(503, f"OCR gagal: {exc}") from exc
        stored = app.state.store.get_source(sid)
        if stored:
            await T().on_data_changed(stored)
        return src

    @app.get("/bridge/intel")
    async def get_intel() -> dict[str, Any]:
        return app.state.intel.cached() or {}

    @app.post("/bridge/intel/scan")
    async def intel_scan(q: IntelScan) -> dict[str, Any]:
        try:
            return await app.state.intel.scan(q.query, q.force)
        except HermesError as exc:
            raise HTTPException(503, f"Hermes tidak tersedia: {exc}") from exc

    # ------------------------------------------------------- big uploads (M6a-1)
    def B() -> BigData:
        return app.state.bigdata

    @app.post("/bridge/uploads", status_code=201)
    async def create_upload(d: UploadSessionIn, request: Request) -> dict[str, Any]:
        try:
            return B().create_upload(d.filename, d.size, d.mime, user(request).name)
        except UploadError as exc:
            raise HTTPException(422, str(exc)) from exc

    @app.get("/bridge/uploads/{uid}")
    async def get_upload(uid: str) -> dict[str, Any]:
        try:
            return B().get_upload(uid)
        except KeyError as exc:
            raise HTTPException(404, "sesi upload tidak ditemukan") from exc

    @app.put("/bridge/uploads/{uid}/chunks/{n}")
    async def put_chunk(uid: str, n: int, request: Request) -> dict[str, Any]:
        body = await request.body()
        if len(body) > MAX_CHUNK:
            raise HTTPException(413, "potongan terlalu besar")
        try:
            return await asyncio.to_thread(B().put_chunk, uid, n, body, request.headers.get("X-Chunk-Sha256"))
        except KeyError as exc:
            raise HTTPException(404, "sesi upload tidak ditemukan") from exc
        except UploadError as exc:
            raise HTTPException(422, str(exc)) from exc

    @app.post("/bridge/uploads/{uid}/complete", status_code=201)
    async def complete_upload(uid: str) -> dict[str, Any]:
        try:
            return await B().complete_upload(uid)
        except KeyError as exc:
            raise HTTPException(404, "sesi upload tidak ditemukan") from exc
        except UploadError as exc:
            raise HTTPException(422, str(exc)) from exc

    @app.delete("/bridge/uploads/{uid}", status_code=204)
    async def cancel_upload(uid: str) -> None:
        try:
            B().cancel_upload(uid)
        except KeyError as exc:
            raise HTTPException(404, "sesi upload tidak ditemukan") from exc

    @app.post("/bridge/sources/{sid}/ingest/{action}")
    async def ingest_control(sid: str, action: Literal["pause", "resume", "cancel"]) -> dict[str, Any]:
        try:
            return await B().control(sid, action)
        except KeyError as exc:
            raise HTTPException(404, "proses parsing tidak ditemukan") from exc
        except UploadError as exc:
            raise HTTPException(409, str(exc)) from exc

    @app.get("/bridge/sources/{sid}/rows")
    async def source_rows(sid: str, sheet: str | None = None, limit: int = 50, offset: int = 0) -> dict[str, Any]:
        limit = max(1, min(limit, 500))
        return {"total": B().row_count(sid), "rows": B().rows(sid, sheet, limit, max(0, offset))}

    @app.get("/bridge/readiness")
    async def readiness() -> dict[str, Any]:
        return app.state.readiness.cached()

    @app.post("/bridge/readiness/refresh")
    async def readiness_refresh() -> dict[str, Any]:
        return await app.state.readiness.refresh("manual")

    @app.put("/bridge/readiness/assign")
    async def readiness_assign(d: AssignIn, _: User = Depends(require_bos)) -> dict[str, Any]:
        try:
            app.state.readiness.assign(d.region, d.areas, d.outlets)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        return await app.state.readiness.refresh("assign")

    @app.get("/bridge/plans")
    async def plans() -> dict[str, Any]:
        return app.state.research.state()

    @app.get("/bridge/plans/{pid}")
    async def plan(pid: str) -> dict[str, Any]:
        p = app.state.research.get(pid)
        if not p:
            raise HTTPException(404, f"rencana {pid} tidak ada")
        return {**p, "history": app.state.research.history(p["region"])}

    @app.post("/bridge/research/run", status_code=202)
    async def research_run(d: ResearchIn, _: User = Depends(require_bos)) -> dict[str, Any]:
        try:
            started = app.state.research.start(d.region, "manual")
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc
        return {"started": started, "running": list(app.state.research.status.values())}

    @app.get("/bridge/shelves")
    async def shelves() -> dict[str, Any]:
        return {"shelves": await asyncio.to_thread(app.state.shelver.summary)}

    @app.get("/bridge/shelves/{name}")
    async def shelf(name: str, limit: int = 50, offset: int = 0, q: str = "", region: str = "") -> dict[str, Any]:
        try:
            return await asyncio.to_thread(app.state.shelver.browse, name, max(1, min(limit, 500)), max(0, offset), q, region)
        except KeyError as exc:
            raise HTTPException(404, f"rak {name} tidak ada") from exc

    @app.websocket("/bridge/ws")
    async def ws(socket: WebSocket) -> None:
        if auth.user_for(socket.cookies.get(SESSION_COOKIE)) is None:
            await socket.close(code=4401)  # frontend shows the login screen
            return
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
