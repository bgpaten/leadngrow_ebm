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
    design.updated    {style}          M6d house style learned from the design references
    pdca.updated      {pdca}           M6e standard, patterns, change proposals, connectors
    problems.updated  {analyst}        M7a problems found by the Analyst (+ rules, last run)
    programs.updated  {programs}       M7c program alternatives per problem (+ params)
    competitors.updated {competitors}  M7d competitor lists, research runs, findings
    program.execution {programId, execution}  persiapan eksekusi of a chosen program (tasks, budget, brief, message)
    agent.handoff     {from, to, programId}   the program folder goes from one agent's desk to the next
"""
from __future__ import annotations

import asyncio
import logging
import os
import time
from contextlib import asynccontextmanager
from typing import Any, Literal

from fastapi import Depends, FastAPI, HTTPException, Request, Response, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse
from pydantic import BaseModel, Field

from .config import Settings
from .db import Store
from .hermes import Hermes
from .pipeline import DecisionError, Pipeline, public
from .skills import SAMPLE_ITEMS
from .gsheets import GoogleAuth, GoogleError, GoogleSync
from .sources import Sources, public_source
from .triggers import Triggers
from .auth import DEV_USER, SESSION_COOKIE, SESSION_TTL, Auth, AuthError, User
from .intel import Intel
from .bigdata import MAX_CHUNK, BigData, UploadError
from .readiness import Readiness
from .research import Research
from .finance import Finance
from .design import Design
from .pdca import Pdca
from .analyst import Analyst
from .needs import data_needs
from .programs import Programs
from .casefile import Casefiles
from .profiles import Profiles
from .roadmap import Roadmap
from .teamchat import TeamChat
from .vision import Vision
from .websearch import WebSearch, alive
from .market import MarketPrices
from . import admin
from .control import Control
from .competitors import Competitors
from .tracking import Tracker
from .execution import Executor
from .materials import CHANNELS, Materials
from .librarian import Librarian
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
        if ev["type"] not in ("agent.message", "source.progress", "research.status", "plan.updated", "pdca.updated",
                              "design.updated"):  # high-frequency, not worth persisting
            if ev["type"] not in ("problems.updated", "programs.updated", "competitors.updated", "google.sync",
                                  "program.execution", "program.materials", "agent.handoff", "archive.fetch"):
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


class MaterialRegenIn(BaseModel):
    newPicture: bool = False


class PostIn(BaseModel):
    action: Literal["post", "manual", "reset"] = "post"
    caption: str | None = Field(default=None, max_length=2200)


class TaskDoneIn(BaseModel):
    done: bool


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
    purpose: Literal["data", "design"] = "data"


class CommitIn(BaseModel):
    title: str | None = Field(None, max_length=120)
    objective: Literal["acquisition", "bonding", "reactivation"] = "reactivation"
    scheduleType: Literal["annual", "incidental"] = "incidental"
    discountPct: float = Field(25, ge=0, le=100)


class ResearchIn(BaseModel):
    region: str = Field(..., min_length=1, max_length=60)


class PlanDecision(BaseModel):
    decision: Literal["approve", "revise", "reject"]
    notes: str = Field("", max_length=2000)
    price: float | None = Field(None, gt=0, le=10_000_000)


class DesignRoleIn(BaseModel):
    role: Literal["contoh", "logo"] | None = None


class StandardIn(BaseModel):
    regionUpliftPct: float | None = None
    outletDropPct: float | None = None
    minAchievementPct: float | None = None
    minCoveragePct: float | None = Field(None, ge=10, le=100)


class AnalystRulesIn(BaseModel):
    rules: dict[str, float] = Field(default_factory=dict)


class CompetitorEdit(BaseModel):
    region: str = Field("*", max_length=60)
    add: list[str] = Field(default_factory=list, max_length=50)
    remove: list[str] = Field(default_factory=list, max_length=50)


class CompetitorRun(BaseModel):
    region: str = Field(..., min_length=1, max_length=60)
    force: bool = False


class ProposalAccept(BaseModel):
    accept: bool


class ProgramParamsIn(BaseModel):
    params: dict[str, float] = Field(default_factory=dict)


class FocusIn(BaseModel):
    focus: Literal["promo", "semua"]


class CasefileDecision(BaseModel):
    decision: str
    notes: str = ""


class ProfileEdit(BaseModel):
    patch: dict[str, Any]


class ResetIn(BaseModel):
    scope: Literal["kerja", "total"]
    restart: bool = True


class TeamAsk(BaseModel):
    message: str
    threadId: str | None = None


class ProfileRun(BaseModel):
    region: str


class ProgramDecision(BaseModel):
    decision: Literal["choose", "reject"]
    notes: str = Field("", max_length=2000)


class GoogleClientIn(BaseModel):
    clientId: str = Field(..., max_length=300)
    clientSecret: str = Field(..., max_length=300)


class GoogleConfigIn(BaseModel):
    rekap: str | None = Field(None, max_length=500)
    intervalMin: int | None = None
    enabled: bool | None = None


class GoogleSyncIn(BaseModel):
    full: bool = False


class SickStandardIn(BaseModel):
    """{"sides": {"cogs": {"bounds": [73, 71, 70, 68], "weight": 30}, …}, "sehatPct": 75, "kurangPct": 50} or {"reset": true}."""
    standard: dict[str, Any] = Field(default_factory=dict)


class ProposalDecision(BaseModel):
    accept: bool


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


class ControlIn(BaseModel):
    """Lemari Pengaturan: changed fields only. A secret omitted / null stays; "" clears it."""
    values: dict[str, Any] = {}
    agentModels: dict[str, str] = {}


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings.from_env()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        store = Store(settings.db_path)
        bus = Bus(store)
        app.state.control = Control(store, settings, app.state)
        app.state.control.apply_saved()            # Lemari Pengaturan (Ruang Bos) overrides .env
        hermes = Hermes(settings.hermes_url, settings.api_key, settings.hermes_enabled, settings.hermes_timeout)
        hermes.models = app.state.control.agent_models
        pipeline = Pipeline(settings, store, hermes, bus.emit)
        app.state.store, app.state.bus, app.state.hermes, app.state.pipeline = store, bus, hermes, pipeline
        app.state.sources = Sources(store, pipeline, bus.emit, settings.db_path.parent / "uploads")
        app.state.vision = Vision(settings.vision_api_url, settings.vision_api_key, settings.vision_model)
        app.state.sources.vision = app.state.vision
        app.state.triggers = Triggers(store, pipeline, bus.emit)
        app.state.sources.triggers = app.state.triggers
        app.state.triggers.sources = app.state.sources
        app.state.intel = Intel(store, hermes, bus.emit)
        app.state.bigdata = BigData(store, bus.emit, settings.db_path.parent / "uploads",
                                    max_bytes=int(os.environ.get("BIG_UPLOAD_MAX_MB", "1024")) * 1024 * 1024)
        app.state.bigdata.triggers = app.state.triggers
        app.state.bigdata.pipeline = pipeline
        app.state.shelver = Shelver(store, app.state.bigdata)
        app.state.bigdata.shelver = app.state.sources.shelver = app.state.shelver
        app.state.bigdata.librarian = Librarian(store, hermes, bus.emit, app.state.bigdata, app.state.shelver, pipeline)
        app.state.readiness = Readiness(store, bus.emit)
        app.state.readiness.triggers = app.state.triggers
        app.state.triggers.readiness = app.state.readiness
        app.state.research = Research(store, hermes, bus.emit, app.state.readiness, settings, pipeline)
        app.state.readiness.research = app.state.research
        app.state.finance = Finance(store, bus.emit, app.state.research, app.state.readiness)
        app.state.research.finance = app.state.readiness.finance = app.state.finance
        app.state.design = Design(store, hermes, bus.emit, app.state.research, settings.db_path.parent / "design",
                                  settings, pipeline)
        app.state.finance.design = app.state.readiness.design = app.state.sources.design = app.state.design
        app.state.design.vision = app.state.vision
        app.state.pdca = Pdca(store, bus.emit, app.state.research, app.state.readiness, app.state.finance)
        app.state.readiness.pdca = app.state.pdca
        app.state.analyst = Analyst(store, bus.emit, app.state.readiness, app.state.research, pipeline)
        app.state.readiness.analyst = app.state.analyst
        app.state.programs = Programs(store, bus.emit, app.state.readiness, app.state.finance)
        app.state.programs.today = app.state.research.today
        app.state.analyst.programs = app.state.programs
        # Scout researches through a Google-grounded model (Hermes' API toolset has no web_search)
        app.state.web = WebSearch(settings.vision_api_url, settings.vision_api_key, settings.search_model)
        # without a search-capable model Scout does NOT research through the chat model (it would invent sources)
        scout_web = app.state.web          # off = it raises "riset web belum diatur" (search model set in the Lemari Pengaturan)
        app.state.competitors = Competitors(store, scout_web, bus.emit, app.state.readiness, pipeline)
        app.state.competitors.verify = alive
        app.state.competitors.today = app.state.research.today
        app.state.analyst.competitors = app.state.programs.competitors = app.state.competitors
        app.state.google_auth = GoogleAuth(store)
        app.state.google = GoogleSync(store, bus.emit, app.state.shelver, app.state.google_auth)
        app.state.google.triggers, app.state.google.pipeline = app.state.triggers, pipeline
        app.state.tracker = Tracker(store, bus.emit, app.state.programs, app.state.readiness)
        app.state.tracker.today = app.state.research.today
        app.state.programs.tracker = app.state.tracker
        app.state.mat_dir = mat_dir = settings.db_path.parent / ("materials" if settings.db_path.stem == "leadngrow" else f"materials-{settings.db_path.stem}")
        app.state.materials = Materials(store, bus.emit, app.state.programs, hermes, mat_dir,
                                        settings, app.state.design)
        app.state.executor = Executor(store, bus.emit, app.state.programs, app.state.materials)
        app.state.programs.executor = app.state.executor
        # M8: Data -> Scout (kompetitor + profil wilayah) -> Strategi + Finance -> Desainer -> Bos, per wilayah
        app.state.profiles = Profiles(store, scout_web, bus.emit, app.state.readiness, pipeline, app.state.competitors)
        app.state.profiles.today = app.state.research.today
        app.state.casefiles = Casefiles(store, bus.emit, app.state.programs, hermes, app.state.competitors,
                                        app.state.profiles, app.state.materials, pipeline)
        app.state.casefiles.analyst = app.state.analyst
        app.state.market = MarketPrices(store, app.state.web, bus.emit, pipeline, alive)
        app.state.casefiles.market = app.state.market
        app.state.analyst.casefiles = app.state.casefiles
        app.state.analyst.profiles = app.state.profiles       # M9: moment signals per region (jalur otomatis)
        app.state.roadmap = Roadmap(app.state.readiness, app.state.profiles, app.state.programs, app.state.analyst)
        app.state.roadmap.today = app.state.research.today
        app.state.casefiles.roadmap = app.state.roadmap
        # M10: Tanya Tim — the manual lane
        app.state.teamchat = TeamChat(store, bus.emit, hermes, app.state.analyst, app.state.programs, app.state.casefiles,
                                      app.state.profiles, app.state.competitors, app.state.roadmap, app.state.readiness)
        app.state.teamchat.web = app.state.web
        retired = app.state.casefiles.retire_old_suggestions() + app.state.casefiles.apply_focus()
        if retired:
            log.info("M8: %d usulan lama dikembalikan ke alur berkas wilayah", retired)
        if settings.scheduler_enabled:
            app.state.analyst.start(float(os.environ.get("ANALYST_INTERVAL_S", "3600")))
            app.state.google.start()
        await asyncio.to_thread(app.state.readiness.evaluate)
        app.state.research.resume()
        app.state.design.startup()             # pictures in Pusat Data → design references; re-learn if behind
        app.state.startup_pdca = asyncio.get_running_loop().create_task(app.state.readiness.refresh("startup"))
        app.state.bigdata.start()
        log.info("bridge up · db=%s · hermes=%s (enabled=%s, stages=%s, key=%s)", settings.db_path,
                 settings.hermes_url, settings.hermes_enabled, sorted(settings.hermes_stages),
                 "set" if settings.api_key else "missing")
        await pipeline.resume_all()
        if settings.scheduler_enabled:
            app.state.triggers.start()
        yield
        await app.state.bigdata.stop()
        await app.state.analyst.stop()
        await app.state.google.stop()
        # Background work runs SQLite in worker threads: let it finish (bounded) before the store closes —
        # cancelling the asyncio task would not stop the thread and it would hit a closed connection.
        pending = [app.state.startup_pdca, *app.state.research.tasks.values(), *app.state.design.tasks,
                   *app.state.competitors.tasks.values(), *app.state.casefiles.tasks.values(),
                   *app.state.profiles.tasks.values(), *app.state.teamchat.tasks.values()]
        pending = [t for t in pending if not t.done()]
        if pending:
            _, late = await asyncio.wait(pending, timeout=30)
            for t in late:
                t.cancel()
            if late:
                await asyncio.wait(late, timeout=5)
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
            "design": app.state.design.state(),
            "pdca": app.state.pdca.state(),
            "analyst": app.state.analyst.state(),
            "programs": app.state.programs.state(),
            "competitors": app.state.competitors.state(),
            "casefiles": app.state.casefiles.state(),
            "profiles": app.state.profiles.state(),
            "teamChat": app.state.teamchat.state(),
            "google": app.state.google.state(),
            "needs": data_needs(app.state.store, app.state.readiness, app.state.design),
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

    # ------------------------------------------------------- Google Sheets (read-only) as a data source
    @app.get("/bridge/google")
    async def google_state() -> dict[str, Any]:
        return app.state.google.state()

    @app.put("/bridge/google/client")
    async def google_client(d: GoogleClientIn, _: User = Depends(require_bos)) -> dict[str, Any]:
        try:
            app.state.google_auth.set_client(d.clientId, d.clientSecret)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        return app.state.google.state()

    @app.post("/bridge/google/auth/start")
    async def google_start(request: Request, _: User = Depends(require_bos)) -> dict[str, Any]:
        origin = request.headers.get("origin") or str(request.base_url).rstrip("/")
        try:
            url = app.state.google_auth.begin(f"{origin}/bridge/google/callback", f"{origin}/")
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc
        return {"url": url}

    @app.get("/bridge/google/callback")
    async def google_callback(state: str = "", code: str = "", error: str = "", _: User = Depends(require_bos)):
        if error or not code:
            return HTMLResponse(f"<p>Login Google dibatalkan ({error or 'tanpa kode'}). Tutup tab ini dan ulangi.</p>", 400)
        try:
            back = await app.state.google_auth.finish(code, state)
        except (ValueError, GoogleError) as exc:
            return HTMLResponse(f"<p>Gagal menghubungkan Google: {exc}</p><p><a href='/'>Kembali</a></p>", 400)
        await app.state.bus.emit({"type": "google.sync", "running": False, "state": app.state.google.state()})
        await app.state.bus.emit({"type": "log", "tone": "ok", "text": "google_sheets  akun Google terhubung (hanya baca)"})
        return RedirectResponse(back + "?google=terhubung", 303)

    @app.delete("/bridge/google/auth")
    async def google_disconnect(_: User = Depends(require_bos)) -> dict[str, Any]:
        await app.state.google_auth.disconnect()
        return app.state.google.state()

    @app.put("/bridge/google/config")
    async def google_config(d: GoogleConfigIn, _: User = Depends(require_bos)) -> dict[str, Any]:
        try:
            app.state.google.set_config(d.model_dump(exclude_none=True))
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        return app.state.google.state()

    @app.post("/bridge/google/sync", status_code=202)
    async def google_sync(d: GoogleSyncIn, _: User = Depends(require_bos)) -> dict[str, Any]:
        st = app.state.google.state()
        if not st["auth"]["connected"]:
            raise HTTPException(409, "akun Google belum terhubung")
        if not st["config"]["rekapId"]:
            raise HTTPException(409, "link file rekap belum diisi")
        if not app.state.google.run_background("manual", d.full):
            raise HTTPException(409, "sinkron sedang berjalan")
        return app.state.google.state()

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
            return await S().upload(d.filename, d.mime, d.contentBase64, user(request).name, d.purpose)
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

    def plan_skus() -> dict[str, set[str]]:
        return {p["region"]: {sk["product"] for c in p["campaigns"] for sk in c["skus"]} for p in app.state.research.plans()}

    @app.get("/bridge/needs/hpp")
    async def hpp_needs(region: str = "") -> dict[str, Any]:
        items = app.state.readiness.hpp_needs(region or None, plan_skus())
        return {"count": len(items), "items": items[:2000]}

    @app.get("/bridge/needs/hpp.csv")
    async def hpp_needs_csv(region: str = "") -> Response:
        """Template to fill in later: same columns come back through the upload (sheet type 'hpp_list')."""
        import csv
        import io
        buf = io.StringIO()
        w = csv.writer(buf, delimiter=";")
        w.writerow(["Wilayah", "Produk", "Kategori", "Porsi", "Omset", "Di Rencana Program", "Kandidat Nama di COGS",
                    "HPP", "Harga Resto Inc PB1"])
        for it in app.state.readiness.hpp_needs(region or None, plan_skus()):
            w.writerow([it["region"], it["product"], it["category"] or "", it["qty"], it["sales"],
                        "ya" if it["inPlan"] else "", it["candidate"] or "", "", ""])
        name = f"kebutuhan-hpp-{region or 'semua'}.csv".replace(" ", "-").lower()
        return Response("\ufeff" + buf.getvalue(), media_type="text/csv; charset=utf-8",
                        headers={"Content-Disposition": f'attachment; filename="{name}"'})

    @app.get("/bridge/design")
    async def design_state() -> dict[str, Any]:
        return app.state.design.state()

    @app.put("/bridge/sources/{sid}/design-role")
    async def design_role(sid: str, d: DesignRoleIn, _: User = Depends(require_bos)) -> dict[str, Any]:
        try:
            src = app.state.design.set_role(sid, d.role)
        except KeyError as exc:
            raise HTTPException(404, f"sumber {sid} tidak ada") from exc
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        await app.state.bus.emit({"type": "source.upsert", "source": public_source(src)})
        app.state.design.request_refresh(delay=0.5)        # vision takes a minute: learn in the background
        return app.state.design.state()

    @app.post("/bridge/design/learn")
    async def design_learn(_: User = Depends(require_bos)) -> dict[str, Any]:
        app.state.design.request_refresh(delay=0.1)
        return app.state.design.state()

    @app.post("/bridge/plan-campaigns/{cid}/design", status_code=202)
    async def design_regen(cid: str, _: User = Depends(require_bos)) -> dict[str, Any]:
        plan = next((p for p in app.state.research.plans() if any(c["id"] == cid for c in p["campaigns"])), None)
        if not plan:
            raise HTTPException(404, f"kampanye {cid} tidak ada di rencana aktif")
        app.state.design.schedule(plan["id"], {cid})
        return {"scheduled": True}

    @app.get("/bridge/design/files/{cid}/{name}")
    async def design_file(cid: str, name: str) -> FileResponse:
        p = app.state.design.file(cid, name)
        if not p:
            raise HTTPException(404, "berkas desain tidak ada")
        return FileResponse(p, media_type="image/svg+xml" if name.endswith(".svg") else "image/png",
                            headers={"Cache-Control": "private, max-age=3600", "Content-Security-Policy": "script-src 'none'"})

    @app.get("/bridge/design/assets/{name}")
    async def design_asset(name: str) -> FileResponse:
        p = app.state.design.asset_file(name)
        if not p:
            raise HTTPException(404, "aset tidak ada")
        return FileResponse(p, media_type="image/png")

    @app.post("/bridge/design/refs/{sid}/extract", status_code=202)
    async def design_extract(sid: str, _: User = Depends(require_bos)) -> dict[str, Any]:
        ref = next((r for r in app.state.design.refs() if r["id"] == sid), None)
        if not ref:
            raise HTTPException(404, "referensi tidak ada")
        made = await app.state.design.extract_assets(ref, force=True)
        return {"made": len(made), **app.state.design.state()}

    @app.put("/bridge/design/assets/{aid}")
    async def design_asset_edit(aid: str, d: dict[str, Any], _: User = Depends(require_bos)) -> dict[str, Any]:
        try:
            app.state.design.edit_asset(aid, d)
        except KeyError as exc:
            raise HTTPException(404, "aset tidak ada") from exc
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        await app.state.bus.emit({"type": "design.updated", "style": app.state.design.style()})
        return app.state.design.state()

    @app.get("/bridge/design/refs/{sid}")
    async def design_ref_image(sid: str) -> FileResponse:
        p = app.state.design.ref_image(sid)
        if not p:
            raise HTTPException(404, "referensi desain tidak ada")
        return FileResponse(p, headers={"Cache-Control": "private, max-age=3600"})

    @app.get("/bridge/problems")
    async def problems() -> dict[str, Any]:
        return await asyncio.to_thread(app.state.analyst.state)

    @app.post("/bridge/problems/run")
    async def problems_run(_: User = Depends(require_bos)) -> dict[str, Any]:
        await app.state.analyst.run("manual")
        return app.state.analyst.state()

    @app.put("/bridge/analyst/rules")
    async def analyst_rules(d: AnalystRulesIn, _: User = Depends(require_bos)) -> dict[str, Any]:
        try:
            app.state.analyst.set_rules(d.rules)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        await app.state.analyst.run("aturan diubah")
        return app.state.analyst.state()

    def _report(model: dict[str, Any], fmt: str) -> Response:
        from .reports import to_pdf, to_xlsx
        if fmt == "pdf":
            return Response(to_pdf(model), media_type="application/pdf",
                            headers={"Content-Disposition": f'attachment; filename="{model["file"]}.pdf"'})
        return Response(to_xlsx(model), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        headers={"Content-Disposition": f'attachment; filename="{model["file"]}.xlsx"'})

    @app.get("/bridge/reports/program/{prog_id}.{fmt}")
    async def report_program(prog_id: str, fmt: Literal["pdf", "xlsx"]) -> Response:
        from .reports import program_model
        prog = app.state.programs.get(prog_id)
        if not prog:
            raise HTTPException(404, f"program {prog_id} tidak ada")
        probs = {p["id"]: p for p in app.state.analyst.problems()}
        problem = probs.get(prog["problemId"])
        cf = app.state.casefiles.get(prog["casefileId"]) if prog.get("casefileId") else None
        if cf:                                     # M8: one report per program of a region report
            sigs = [probs.get(i) or next((x for x in cf.get("signals") or [] if x["id"] == i), None) for i in prog.get("problemIds") or []]
            model = await asyncio.to_thread(program_model, app.state.store, prog, problem, [], cf, [x for x in sigs if x])
        else:
            siblings = [p for p in app.state.programs.list_programs(include_old=True) if p["problemId"] == prog["problemId"]]
            model = await asyncio.to_thread(program_model, app.state.store, prog, problem, siblings)
        model["filesDir"] = str(app.state.materials.dir)
        return await asyncio.to_thread(_report, model, fmt)

    @app.get("/bridge/reports/campaign/{cid}.{fmt}")
    async def report_campaign(cid: str, fmt: Literal["pdf", "xlsx"]) -> Response:
        from .reports import campaign_model
        c = next((c for p in app.state.research.plans() for c in p["campaigns"] if c["id"] == cid), None)
        if not c:
            raise HTTPException(404, f"kampanye {cid} tidak ada di rencana aktif")
        model = await asyncio.to_thread(campaign_model, app.state.store, c)
        return await asyncio.to_thread(_report, model, fmt)

    @app.get("/bridge/competitors")
    async def competitors() -> dict[str, Any]:
        return await asyncio.to_thread(app.state.competitors.state)

    @app.put("/bridge/competitors")
    async def competitors_edit(d: CompetitorEdit, _: User = Depends(require_bos)) -> dict[str, Any]:
        app.state.competitors.edit(d.region, d.add, d.remove)
        st = app.state.competitors.state()
        await app.state.bus.emit({"type": "competitors.updated", "competitors": st})
        return st

    @app.post("/bridge/competitors/research", status_code=202)
    async def competitors_research(d: CompetitorRun, _: User = Depends(require_bos)) -> dict[str, Any]:
        started = app.state.competitors.start(d.region, "diminta Bos", force=d.force)
        if not started and not d.force:
            raise HTTPException(409, f"riset {d.region} sudah dijalankan < 24 jam lalu atau sedang berjalan (pakai force untuk tetap menjalankan)")
        return {"started": started}

    @app.get("/bridge/programs")
    async def programs() -> dict[str, Any]:
        return await asyncio.to_thread(app.state.programs.state)

    @app.post("/bridge/program-proposals/{pid}/decision")
    async def program_proposal(pid: str, d: ProposalAccept, u: User = Depends(require_bos)) -> dict[str, Any]:
        try:
            p = await app.state.tracker.decide(pid, d.accept, by=u.name)
        except KeyError as exc:
            raise HTTPException(404, f"usulan {pid} tidak ada") from exc
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc
        await app.state.analyst.run("usulan pembaruan diputuskan")
        return p

    @app.put("/bridge/programs/params")
    async def program_params(d: ProgramParamsIn, _: User = Depends(require_bos)) -> dict[str, Any]:
        try:
            app.state.programs.set_params(d.params)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        await app.state.analyst.run("asumsi program diubah")
        return app.state.programs.state()

    # ------------------------------------------------------------ M8 berkas wilayah
    @app.get("/bridge/casefiles")
    async def casefiles() -> dict[str, Any]:
        return await asyncio.to_thread(app.state.casefiles.state)

    @app.put("/bridge/casefiles/focus")
    async def casefile_focus(d: FocusIn, _: User = Depends(require_bos)) -> dict[str, Any]:
        out = app.state.casefiles.set_focus(d.focus)
        await app.state.bus.emit({"type": "log", "tone": "info", "text": f"bos  fokus pengajuan: {d.focus}"
                                                                          + (f" — {out['retired']} draf di luar fokus ditarik" if out["retired"] else "")})
        asyncio.get_running_loop().create_task(app.state.analyst.run("fokus pengajuan diubah"))
        return {**out, **app.state.casefiles.state()}

    @app.get("/bridge/casefiles/{cid}")
    async def casefile(cid: str) -> dict[str, Any]:
        cf = app.state.casefiles.get(cid)
        if not cf:
            raise HTTPException(404, f"berkas {cid} tidak ada")
        return app.state.casefiles.view(cf)

    @app.post("/bridge/casefiles/{cid}/programs/{prog_id}/decision")
    async def casefile_decision(cid: str, prog_id: str, d: CasefileDecision, u: User = Depends(require_bos)) -> dict[str, Any]:
        try:
            return await app.state.casefiles.decide(cid, prog_id, d.decision, d.notes, by=u.name)
        except KeyError as exc:
            raise HTTPException(404, f"{exc} tidak ada") from exc
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc

    # ------------------------------------------------------------ Lemari Pengaturan (Bos)
    @app.get("/bridge/control")
    async def control_view(_: User = Depends(require_bos)) -> dict[str, Any]:
        return app.state.control.view()

    @app.put("/bridge/control")
    async def control_update(d: ControlIn, u: User = Depends(require_bos)) -> dict[str, Any]:
        try:
            out = app.state.control.update(d.model_dump(), by=u.name)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        await app.state.bus.emit({"type": "log", "tone": "info", "text": f"pengaturan  {u.name} mengubah pengaturan kantor"})
        return out

    @app.get("/bridge/control/models")
    async def control_models(_: User = Depends(require_bos)) -> dict[str, Any]:
        return await app.state.control.models()

    @app.get("/bridge/control/test")
    async def control_test(_: User = Depends(require_bos)) -> dict[str, Any]:
        return await app.state.control.test()

    # ------------------------------------------------------------ reset untuk demo (Bos)
    @app.get("/bridge/admin/reset")
    async def reset_preview(_: User = Depends(require_bos)) -> dict[str, Any]:
        return {"counts": admin.counts(app.state.store), "kept": list(admin.KEPT)}

    @app.post("/bridge/admin/reset")
    async def reset_now(d: ResetIn, u: User = Depends(require_bos)) -> dict[str, Any]:
        st = app.state
        # stop the team's background work first, so nothing writes into tables while they are emptied
        busy = [*st.casefiles.tasks.values(), *st.teamchat.tasks.values(), *st.competitors.tasks.values(),
                *st.profiles.tasks.values(), *st.research.tasks.values(), *st.executor._tasks.values()]
        for t in busy:
            if not t.done():
                t.cancel()
        await asyncio.gather(*busy, return_exceptions=True)
        await P().shutdown()
        P().tasks.clear()
        st.casefiles._extra.clear()
        st.casefiles._again.clear()
        copy = await asyncio.to_thread(admin.backup, st.store, settings.db_path.parent / "backups")
        out = await asyncio.to_thread(admin.reset, st.store, d.scope, st.mat_dir, settings.db_path.parent / "uploads")
        for a in P().agents:
            P().agents[a].update(state="idle", campaignId=None, tool=None)
        await asyncio.to_thread(st.readiness.evaluate)
        log.warning("reset %s oleh %s; cadangan: %s", d.scope, u.name, copy)
        await st.bus.emit({"type": "office.reset", "scope": d.scope, "by": u.name})
        await st.bus.emit({"type": "log", "tone": "warn", "text": f"reset  {u.name} mereset {'hasil kerja tim' if d.scope == 'kerja' else 'semua data'} — cadangan: {copy.name}"})
        if d.restart and d.scope == "kerja":
            # kept with the casefile tasks so a shutdown waits for it instead of closing the database under it
            st.casefiles.tasks["reset-scan"] = asyncio.get_running_loop().create_task(st.analyst.run("mulai dari nol (reset demo)"))
        return {**out, "backup": copy.name}

    @app.get("/bridge/team-chat")
    async def team_chat() -> dict[str, Any]:
        return app.state.teamchat.state()

    @app.post("/bridge/team-chat", status_code=202)
    async def team_ask(d: TeamAsk, request: Request) -> dict[str, Any]:
        try:
            return await app.state.teamchat.ask(d.message, d.threadId, by=user(request).name)
        except KeyError as exc:
            raise HTTPException(404, f"percakapan {exc} tidak ada") from exc
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @app.post("/bridge/team-chat/{tid}/messages/{mid}/propose")
    async def team_propose(tid: str, mid: str, u: User = Depends(require_bos)) -> dict[str, Any]:
        try:
            return await app.state.teamchat.propose(tid, mid, by=u.name)
        except KeyError as exc:
            raise HTTPException(404, f"{exc} tidak ada") from exc
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc

    @app.get("/bridge/roadmap")
    async def roadmap() -> dict[str, Any]:
        return await asyncio.to_thread(app.state.roadmap.state)

    @app.get("/bridge/profiles")
    async def profiles() -> dict[str, Any]:
        return await asyncio.to_thread(app.state.profiles.state)

    @app.put("/bridge/profiles/{region}")
    async def profile_edit(region: str, d: ProfileEdit, u: User = Depends(require_bos)) -> dict[str, Any]:
        try:
            p = app.state.profiles.edit(region, d.patch, by=u.name)
        except (ValueError, TypeError) as exc:
            raise HTTPException(422, str(exc)) from exc
        await app.state.bus.emit({"type": "profiles.updated", "region": region})
        return p

    @app.post("/bridge/profiles/research", status_code=202)
    async def profile_research(d: ProfileRun, _: User = Depends(require_bos)) -> dict[str, Any]:
        return {"started": app.state.profiles.start(d.region, "diminta Bos", force=True) is not None}

    @app.post("/bridge/programs/{prog_id}/decision")
    async def program_decision(prog_id: str, d: ProgramDecision, u: User = Depends(require_bos)) -> dict[str, Any]:
        try:
            return await app.state.programs.decide(prog_id, d.decision, d.notes, by=u.name)
        except KeyError as exc:
            raise HTTPException(404, f"program {prog_id} tidak ada") from exc
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc

    @app.post("/bridge/programs/{prog_id}/prepare", status_code=202)
    async def program_prepare(prog_id: str, _: User = Depends(require_bos)) -> dict[str, Any]:
        prog = app.state.programs.get(prog_id)
        if not prog:
            raise HTTPException(404, f"program {prog_id} tidak ada")
        if prog["status"] not in ("dipilih", "berjalan", "melenceng"):
            raise HTTPException(409, f"program {prog['status']} — hanya program terpilih yang disiapkan")
        if not app.state.executor.start(prog_id):
            raise HTTPException(409, "persiapan sedang berjalan")
        return {"ok": True}

    @app.put("/bridge/programs/{prog_id}/tasks/{task_id}")
    async def program_task(prog_id: str, task_id: str, d: TaskDoneIn, u: User = Depends(require_bos)) -> dict[str, Any]:
        try:
            await app.state.executor.set_task(prog_id, task_id, d.done, u.name)
        except KeyError as exc:
            raise HTTPException(404, f"tidak ada: {exc}") from exc
        return {"ok": True}

    @app.get("/bridge/materials/{prog_id}/{name}")
    async def material_file(prog_id: str, name: str, dl: int = 0) -> FileResponse:
        p = app.state.materials.file(prog_id, name)
        if not p:
            raise HTTPException(404, "materi tidak ada")
        if dl:                                            # ⬇ buttons: save as file; otherwise shown inline
            return FileResponse(p, media_type="image/png", filename=f"{prog_id}-{name}")
        return FileResponse(p, media_type="image/png")

    @app.post("/bridge/programs/{prog_id}/materials", status_code=202)
    async def material_regen(prog_id: str, d: MaterialRegenIn, _: User = Depends(require_bos)) -> dict[str, Any]:
        if not app.state.programs.get(prog_id):
            raise HTTPException(404, f"program {prog_id} tidak ada")
        asyncio.get_running_loop().create_task(app.state.materials.make(prog_id, fresh_picture=d.newPicture))
        return {"ok": True}

    @app.post("/bridge/programs/{prog_id}/posts/{channel}")
    async def material_post(prog_id: str, channel: str, d: PostIn, u: User = Depends(require_bos)) -> dict[str, Any]:
        if channel not in CHANNELS:
            raise HTTPException(404, "kanal tidak dikenal")
        prog = app.state.programs.get(prog_id)
        post = ((prog or {}).get("materials") or {}).get("posts", {}).get(channel)
        if not post:
            raise HTTPException(404, "belum ada draf posting untuk kanal ini")
        if (prog or {}).get("status") in ("disusun", "diajukan", "ditolak"):
            raise HTTPException(409, "materi baru bisa disiarkan setelah program di-ACC Bos")
        if d.action == "manual":
            res = {"status": "manual", "detail": f"diposting manual oleh {u.name}"}
        elif d.action == "reset":
            res = {"status": "draf", "detail": None}
        else:
            key = CHANNELS[channel]["formats"][0][0]
            img = app.state.materials.file(prog_id, f"{key}.png")
            if not img:
                raise HTTPException(409, "gambar belum dibuat")
            res = await app.state.pipeline.publisher.post_material(channel, d.caption or post["caption"], img.read_bytes())
            if res["status"] == "skipped":
                raise HTTPException(409, res["detail"])
        mat = await app.state.materials.mark_post(prog_id, channel, res)
        await app.state.bus.emit({"type": "log", "tone": "ok" if res["status"] in ("terposting", "manual") else "info",
                                  "text": f"siaran  {prog['title']} · {channel}: {res['status']}"})
        return mat

    @app.put("/bridge/standards/sick")
    async def sick_standard_put(d: SickStandardIn, _: User = Depends(require_bos)) -> dict[str, Any]:
        try:
            app.state.analyst.set_sick_standard(d.standard)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        await app.state.analyst.run("standar resto sakit diubah")
        return app.state.analyst.state()

    @app.get("/bridge/templates/{kind}.csv")
    async def template_csv(kind: str) -> Response:
        from .opsdata import TEMPLATES, template_csv as tpl
        if kind not in TEMPLATES:
            raise HTTPException(404, "template tidak ada")
        return Response("\ufeff" + tpl(kind), media_type="text/csv; charset=utf-8",
                        headers={"Content-Disposition": f'attachment; filename="template-{kind}.csv"'})

    @app.get("/bridge/needs")
    async def needs() -> dict[str, Any]:
        return await asyncio.to_thread(data_needs, app.state.store, app.state.readiness, app.state.design)

    @app.get("/bridge/needs.csv")
    async def needs_csv() -> Response:
        import csv
        import io
        n = await asyncio.to_thread(data_needs, app.state.store, app.state.readiness, app.state.design)
        buf = io.StringIO()
        w = csv.writer(buf, delimiter=";")
        w.writerow(["No", "Data", "Prioritas", "Status", "Kondisi sekarang", "Dipakai untuk", "Bentuk yang diminta"])
        for i in n["items"]:
            w.writerow([i["no"], i["label"], i["priority"], i["status"], i["detail"], i["unlocks"], i["how"]])
        return Response("\ufeff" + buf.getvalue(), media_type="text/csv; charset=utf-8",
                        headers={"Content-Disposition": f'attachment; filename="kebutuhan-data-{n["asOf"]}.csv"'})

    @app.get("/bridge/pdca")
    async def pdca_state() -> dict[str, Any]:
        return await asyncio.to_thread(app.state.pdca.state)

    @app.put("/bridge/pdca/standard")
    async def pdca_standard(d: StandardIn, _: User = Depends(require_bos)) -> dict[str, Any]:
        try:
            app.state.pdca.set_standard(d.model_dump())
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        st = app.state.pdca.state()
        await app.state.bus.emit({"type": "pdca.updated", "pdca": st})
        return st

    @app.post("/bridge/plan-campaigns/{cid}/pdca")
    async def pdca_evaluate(cid: str, _: User = Depends(require_bos)) -> dict[str, Any]:
        try:
            return await app.state.pdca.evaluate(cid)
        except KeyError as exc:
            raise HTTPException(404, f"kampanye {cid} tidak ada di rencana aktif") from exc
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc

    @app.post("/bridge/proposals/{pid}/decision")
    async def proposal_decision(pid: str, d: ProposalDecision, u: User = Depends(require_bos)) -> dict[str, Any]:
        try:
            return await app.state.pdca.decide_proposal(pid, d.accept, by=u.name)
        except KeyError as exc:
            raise HTTPException(404, f"usulan {pid} tidak ada") from exc
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc

    @app.get("/bridge/approvals")
    async def approvals() -> dict[str, Any]:
        return {"items": app.state.finance.queue(), "method": await asyncio.to_thread(app.state.finance.method)}

    @app.post("/bridge/plans/{pid}/finance")
    async def plan_finance(pid: str, _: User = Depends(require_bos)) -> dict[str, Any]:
        p = await app.state.finance.run_plan(pid)
        if not p:
            raise HTTPException(404, f"rencana aktif {pid} tidak ada")
        return p

    @app.post("/bridge/plan-campaigns/{cid}/decision")
    async def plan_decision(cid: str, d: PlanDecision, u: User = Depends(require_bos)) -> dict[str, Any]:
        try:
            return await app.state.finance.decide(cid, d.decision, d.notes, d.price, by=u.name)
        except KeyError as exc:
            raise HTTPException(404, f"kampanye {cid} tidak ada di rencana aktif") from exc
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc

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
