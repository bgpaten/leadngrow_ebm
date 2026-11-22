"""Trigger engine (PRD §6.1) + API polling scheduler.

Three triggers start campaigns without anyone touching the board:
  - data-inflow : a tabular upload (or an OCR'd document) with usable items is sent to Stage 1 automatically
  - inventory   : after every API ingest (polling/webhook/manual test), slow-moving items past the
                  threshold (days idle AND stock) open a clearance campaign for exactly those items
  - time        : on day N of the month at HH:MM WIB (default: the 20th = 5 days before payday)

The bridge owns the clock instead of Hermes `/api/jobs`: a Hermes cron job would run an
agent prompt inside Hermes, but what has to happen is a bridge pipeline run.
Each automatic firing is de-duplicated (per source per day / per month) and logged.
"""
from __future__ import annotations

import asyncio
import copy
import logging
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Awaitable, Callable

from .db import Store
from .pipeline import Pipeline
from .skills import SAMPLE_ITEMS

log = logging.getLogger("bridge.triggers")
Emit = Callable[[dict[str, Any]], Awaitable[None]]
WIB = timezone(timedelta(hours=7))  # Indonesia has no DST; avoids needing tzdata on Windows
POLL_SECONDS = {"hourly": 3600, "daily": 86400}

DEFAULT_RULES: dict[str, Any] = {
    "dataInflow": {"enabled": True, "discountPct": 25, "objective": "reactivation"},
    "inventory": {"enabled": True, "minDaysIdle": 45, "minStock": 100, "discountPct": 20, "objective": "reactivation"},
    "time": {"enabled": True, "dayOfMonth": 20, "hour": 9, "minute": 0, "discountPct": 15,
             "objective": "acquisition", "label": "Kampanye gajian (H-5)"},
    "polling": {"enabled": True},
}


class Triggers:
    def __init__(self, store: Store, pipeline: Pipeline, emit: Emit, now: Callable[[], datetime] | None = None):
        self.store = store
        self.pipeline = pipeline
        self.emit = emit
        self.now = now or (lambda: datetime.now(WIB))
        self.sources: Any = None  # set by app (circular: Sources needs Triggers for auto-commit)
        self._task: asyncio.Task | None = None

    # ------------------------------------------------------------ rules
    def rules(self) -> dict[str, Any]:
        saved = self.store.get_setting("triggerRules") or {}
        merged = copy.deepcopy(DEFAULT_RULES)
        for k, v in saved.items():
            if k in merged and isinstance(v, dict):
                merged[k].update(v)
        return merged

    def update_rules(self, patch: dict[str, Any]) -> dict[str, Any]:
        cur = self.rules()
        for k, v in patch.items():
            if k not in cur or not isinstance(v, dict):
                raise ValueError(f"aturan tidak dikenal: {k}")
            for kk, vv in v.items():
                if kk not in cur[k]:
                    raise ValueError(f"field tidak dikenal: {k}.{kk}")
                cur[k][kk] = vv
        t = cur["time"]
        if not (1 <= int(t["dayOfMonth"]) <= 28 and 0 <= int(t["hour"]) <= 23 and 0 <= int(t["minute"]) <= 59):
            raise ValueError("jadwal waktu tidak valid (tanggal 1–28, jam 0–23, menit 0–59)")
        for k in ("dataInflow", "inventory", "time"):
            if not 0 <= float(cur[k]["discountPct"]) <= 100:
                raise ValueError(f"{k}.discountPct harus 0–100")
        self.store.set_setting("triggerRules", cur)
        return cur

    def history(self) -> list[dict[str, Any]]:
        return self.store.get_setting("triggerLog") or []

    async def _record(self, kind: str, label: str, campaign_id: str | None = None, detail: str = "") -> dict[str, Any]:
        entry = {"kind": kind, "label": label, "campaignId": campaign_id, "detail": detail, "at": time.time()}
        hist = ([entry] + self.history())[:50]
        self.store.set_setting("triggerLog", hist)
        await self.emit({"type": "trigger.fired", "trigger": label, "kind": kind, "campaignId": campaign_id, "detail": detail})
        return entry

    def _once(self, key: str) -> bool:
        """True the first time `key` is seen (de-duplication of automatic firings)."""
        seen = self.store.get_setting("triggerSeen") or []
        if key in seen:
            return False
        self.store.set_setting("triggerSeen", (seen + [key])[-500:])
        return True

    # --------------------------------------------------------- triggers
    async def on_upload_ready(self, src: dict[str, Any]) -> dict[str, Any] | None:
        """data-inflow: called after a file becomes tabular (direct parse or OCR)."""
        rule = self.rules()["dataInflow"]
        if not rule["enabled"] or not src.get("items") or src.get("status") == "committed":
            return None
        campaign = await self.sources.commit(src["id"], {
            "title": src["name"].rsplit(".", 1)[0], "objective": rule["objective"],
            "scheduleType": "incidental", "discountPct": rule["discountPct"],
        })
        await self._record("data", f"data-inflow · {src['name']}", campaign["id"], f"{len(src['items'])} item")
        return campaign

    async def on_api_ingest(self, src: dict[str, Any], force: bool = False) -> dict[str, Any] | None:
        """inventory: slow-moving items past the threshold -> clearance campaign for just those items."""
        rule = self.rules()["inventory"]
        if not rule["enabled"] and not force:
            return None
        slow = [i for i in src.get("items") or []
                if float(i.get("days_idle") or 0) >= float(rule["minDaysIdle"]) and float(i["stock"]) >= float(rule["minStock"])]
        if not slow:
            return None
        if not force and not self._once(f"inv:{src['id']}:{self.now().date().isoformat()}"):
            return None
        campaign = await self.pipeline.create({
            "title": f"Clearance stok mengendap · {src['name']}", "objective": rule["objective"],
            "scheduleType": "incidental", "discountPct": rule["discountPct"],
            "dataSources": [f"API {src['name']} - Stok Slow Moving"], "items": slow,
        })
        await self._record("inventory", f"stok mengendap · {src['name']}", campaign["id"],
                           f"{len(slow)} SKU ≥ {rule['minDaysIdle']:g} hari & ≥ {rule['minStock']:g} unit")
        return campaign

    async def fire_time(self, force: bool = False) -> dict[str, Any] | None:
        rule = self.rules()["time"]
        now = self.now()
        if not force:
            due = (rule["enabled"] and now.day == int(rule["dayOfMonth"])
                   and (now.hour, now.minute) >= (int(rule["hour"]), int(rule["minute"])))
            if not due or not self._once(f"time:{now:%Y-%m}"):
                return None
        latest = next((s for s in reversed(self.store.list_sources()) if s.get("items")), None)
        campaign = await self.pipeline.create({
            "title": f"{rule['label']} · {now:%B %Y}", "objective": rule["objective"],
            "scheduleType": "annual", "discountPct": rule["discountPct"],
            "dataSources": [latest["name"]] if latest else ["WMS Inventory (sampel)"],
            "items": latest["items"] if latest else None,
        })
        await self._record("time", f"{rule['label']} (tgl {rule['dayOfMonth']} {int(rule['hour']):02d}:{int(rule['minute']):02d} WIB)",
                           campaign["id"], "dipicu manual" if force else "terjadwal")
        return campaign

    async def fire_inventory_now(self) -> list[dict[str, Any]]:
        out = []
        for src in self.store.list_sources():
            if src.get("items"):
                c = await self.on_api_ingest(src, force=True)
                if c:
                    out.append(c)
        return out

    # -------------------------------------------------------- scheduler
    async def tick(self) -> None:
        """One scheduler pass: time trigger + due API polls. Called every 30 s."""
        try:
            await self.fire_time()
        except Exception:  # noqa: BLE001
            log.exception("time trigger failed")
        if not self.rules()["polling"]["enabled"] or self.sources is None:
            return
        now = time.time()
        for src in self.store.list_sources():
            interval = POLL_SECONDS.get(src.get("polling", ""))
            if src.get("type") != "api" or not interval or src.get("status") == "untested":
                continue
            if now - float(src.get("lastSync") or 0) >= interval:
                try:
                    await self.sources.test_api(src["id"], reason="polling")
                except Exception:  # noqa: BLE001
                    log.exception("polling %s failed", src["id"])

    def start(self) -> None:
        async def loop() -> None:
            while True:
                await self.tick()
                await asyncio.sleep(30)
        self._task = asyncio.create_task(loop(), name="trigger-scheduler")

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)


__all__ = ["Triggers", "DEFAULT_RULES", "WIB", "SAMPLE_ITEMS"]
