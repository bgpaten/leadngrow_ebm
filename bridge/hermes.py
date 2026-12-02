"""Hermes gateway client: POST /v1/runs, then follow /v1/runs/{id}/events (SSE).

Wire format observed on gateway v0.21.1 (every event has event, run_id, timestamp):
  message.delta        {delta}
  reasoning.available  {text}
  tool.started         {tool, preview}
  tool.completed       {tool, duration, error}
  approval.request     {...}
  run.completed        {output, usage}
  run.failed           {error}
  run.cancelled        {}
"""
from __future__ import annotations

import json
import logging
from typing import Any, Awaitable, Callable

import httpx

log = logging.getLogger("bridge.hermes")

EventCb = Callable[[dict[str, Any]], Awaitable[None]]


class HermesError(RuntimeError):
    pass


class Hermes:
    def __init__(self, url: str, api_key: str, enabled: bool = True, timeout: float = 150.0):
        self.models: dict[str, str] = {}      # agentId -> router model for that agent's runs ("" / missing = profile default)
        self.configure(url, api_key, enabled, timeout)

    def configure(self, url: str, api_key: str, enabled: bool = True, timeout: float = 150.0) -> None:
        """(Re)point the client — the Lemari Pengaturan changes the gateway without a restart."""
        self.url = url.rstrip("/")
        self.enabled = enabled and bool(url)
        self.timeout = timeout
        self._headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}

    async def health(self) -> bool:
        if not self.enabled:
            return False
        try:
            async with httpx.AsyncClient(timeout=3) as c:
                r = await c.get(f"{self.url}/health")
                return r.status_code == 200
        except httpx.HTTPError:
            return False

    async def run(self, prompt: str, instructions: str = "", on_event: EventCb | None = None,
                  session_id: str | None = None, agent: str | None = None) -> str:
        """Start a run and stream its events; returns the final output text. `agent` picks that agent's model."""
        if not self.enabled:
            raise HermesError("Hermes disabled")
        body: dict[str, Any] = {"input": prompt}
        model = self.models.get(agent or "")
        if model:
            body["model"] = model
        if instructions:
            body["instructions"] = instructions
        if session_id:
            body["session_id"] = session_id
        timeout = httpx.Timeout(self.timeout, connect=5)
        try:
            async with httpx.AsyncClient(timeout=timeout, headers=self._headers) as c:
                r = await c.post(f"{self.url}/v1/runs", json=body)
                if r.status_code >= 400:
                    raise HermesError(f"POST /v1/runs {r.status_code}: {r.text[:200]}")
                run_id = r.json()["run_id"]
                async with c.stream("GET", f"{self.url}/v1/runs/{run_id}/events") as s:
                    async for line in s.aiter_lines():
                        if not line.startswith("data:"):
                            continue
                        try:
                            ev = json.loads(line[5:].strip())
                        except json.JSONDecodeError:
                            continue
                        if on_event:
                            await on_event(ev)
                        name = ev.get("event", "")
                        if name == "run.completed":
                            return str(ev.get("output") or "")
                        if name in ("run.failed", "run.cancelled"):
                            raise HermesError(f"{name}: {ev.get('error', '')}")
        except httpx.HTTPError as exc:
            raise HermesError(f"{type(exc).__name__}: {exc}") from exc
        raise HermesError("event stream ended without run.completed")


def extract_json(text: str) -> dict[str, Any] | None:
    """Pull the first JSON object out of an LLM answer (handles ```json fences)."""
    start = text.find("{")
    while start != -1:
        depth = 0
        for i in range(start, len(text)):
            if text[i] == "{":
                depth += 1
            elif text[i] == "}":
                depth -= 1
                if depth == 0:
                    try:
                        val = json.loads(text[start:i + 1])
                        return val if isinstance(val, dict) else None
                    except json.JSONDecodeError:
                        break
        start = text.find("{", start + 1)
    return None
