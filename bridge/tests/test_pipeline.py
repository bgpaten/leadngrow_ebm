"""Bridge tests (stdlib unittest; Hermes disabled so runs are deterministic).

    python -m unittest discover -s bridge/tests -t .      (from the repo root)
"""
from __future__ import annotations

import asyncio
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from bridge.app import create_app
from bridge.config import Settings
from bridge.db import Store
from bridge.hermes import Hermes, extract_json
from bridge.pipeline import PAUSED, DecisionError, Pipeline


def settings(tmp: str) -> Settings:
    return Settings(hermes_enabled=False, db_path=Path(tmp) / "t.db", stage_delay=0, scheduler_enabled=False)


class Recorder:
    def __init__(self) -> None:
        self.events: list[dict] = []

    async def __call__(self, ev: dict) -> None:
        self.events.append(ev)

    def types(self) -> list[str]:
        return [e["type"] for e in self.events]


class PipelineTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.s = settings(self.tmp.name)
        self.store = Store(self.s.db_path)
        self.rec = Recorder()
        self.p = Pipeline(self.s, self.store, Hermes("", "", enabled=False), self.rec)

    async def asyncTearDown(self) -> None:
        await self.p.shutdown()
        self.store.close()
        self.tmp.cleanup()

    async def create(self, disc: float, **kw) -> str:
        c = await self.p.create({"title": f"Promo {disc}", "objective": "reactivation", "discountPct": disc, **kw})
        await self.p.wait_idle()
        return c["id"]

    async def test_pass_path_pauses_then_completes_after_approve(self) -> None:
        cid = await self.create(25)
        c = self.store.get_campaign(cid)
        self.assertEqual(c["status"], PAUSED)
        self.assertEqual(c["stage"], 6)
        self.assertGreaterEqual(c["netMarginPct"], 20)
        self.assertIn("campaign.paused", self.rec.types())
        self.assertEqual(c["strategy"]["source"], "template")  # Hermes off -> deterministic fallback

        await self.p.decide(cid, "approve")
        await self.p.wait_idle()
        c = self.store.get_campaign(cid)
        self.assertEqual(c["status"], "DONE")
        self.assertEqual(c["stage"], 9)
        self.assertTrue(c["pdca"]["demo"])
        self.assertEqual(len(c["assets"]), 2)
        self.assertEqual(c["signedBy"], "Bos")

    async def test_discount_over_30_is_rejected_at_stage_5(self) -> None:
        cid = await self.create(35)
        c = self.store.get_campaign(cid)
        self.assertEqual(c["status"], "REJECTED")
        self.assertEqual(c["stage"], 5)
        self.assertNotIn("campaign.paused", self.rec.types())

    async def test_revise_returns_to_stage_3_then_pauses_again(self) -> None:
        cid = await self.create(28)
        with self.assertRaises(DecisionError):
            await self.p.decide(cid, "revise", "")  # notes are mandatory
        await self.p.decide(cid, "revise", "Tambahkan kanal TikTok")
        await self.p.wait_idle()
        c = self.store.get_campaign(cid)
        self.assertEqual(c["status"], PAUSED)
        self.assertEqual(c["revisionNotes"], ["Tambahkan kanal TikTok"])
        stages = [e["stage"] for e in self.rec.events if e["type"] == "tool.result"]
        self.assertEqual(stages, [1, 2, 3, 4, 5, 3, 4, 5])

    async def test_reject_and_invalid_decisions(self) -> None:
        cid = await self.create(20)
        await self.p.decide(cid, "reject")
        self.assertEqual(self.store.get_campaign(cid)["status"], "REJECTED")
        with self.assertRaises(DecisionError):
            await self.p.decide(cid, "approve")  # no longer paused

    async def test_approve_blocked_when_margin_below_target(self) -> None:
        cid = await self.create(25)
        c = self.store.get_campaign(cid)
        c["netMarginPct"] = 12  # simulate a stale/tampered card
        self.store.save_campaign(c)
        with self.assertRaises(DecisionError):
            await self.p.decide(cid, "approve")

    async def test_state_survives_restart(self) -> None:
        cid = await self.create(25)
        await self.p.shutdown()
        p2 = Pipeline(self.s, self.store, Hermes("", "", enabled=False), self.rec)
        await p2.resume_all()
        await p2.decide(cid, "approve")
        await p2.wait_idle()
        self.assertEqual(self.store.get_campaign(cid)["status"], "DONE")

    async def test_agent_events_follow_stage_owners(self) -> None:
        await self.create(25)
        working = [e["agentId"] for e in self.rec.events if e["type"] == "agent.task" and e["state"] == "working"]
        self.assertEqual(working, ["data", "scout", "strategi", "kalender", "kalkulus"])


class ApiTest(unittest.TestCase):
    def test_rest_and_websocket(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            app = create_app(settings(tmp))
            with TestClient(app) as client:
                self.assertEqual(client.get("/bridge/health").json()["bridge"], "ok")
                with client.websocket_connect("/bridge/ws") as ws:
                    self.assertEqual(ws.receive_json()["type"], "snapshot")
                    r = client.post("/bridge/campaigns", json={"title": "Tes", "discountPct": 25})
                    self.assertEqual(r.status_code, 201)
                    cid = r.json()["id"]
                    seen = set()
                    while "campaign.paused" not in seen:
                        seen.add(ws.receive_json()["type"])
                    self.assertIn("agent.task", seen)
                self.assertEqual(client.post(f"/bridge/campaigns/{cid}/decision",
                                             json={"decision": "approve"}).status_code, 200)
                self.assertEqual(client.post("/bridge/campaigns/NOPE/decision",
                                             json={"decision": "approve"}).status_code, 404)
                self.assertEqual(client.post("/bridge/campaigns", json={"title": "", "discountPct": 5}).status_code, 422)
                m = client.post("/bridge/tools/calc_margin", json={"discountPct": 35}).json()
                self.assertFalse(m["valid"])
                m = client.post("/bridge/tools/calc_margin", json={"discountPct": 25}).json()
                self.assertTrue(m["valid"])


class JsonExtractTest(unittest.TestCase):
    def test_extract(self) -> None:
        self.assertEqual(extract_json('Ini dia:\n```json\n{"headline": "A {b}", "x": 1}\n```'),
                         {"headline": "A {b}", "x": 1})
        self.assertIsNone(extract_json("tidak ada json"))


if __name__ == "__main__":
    unittest.main()
