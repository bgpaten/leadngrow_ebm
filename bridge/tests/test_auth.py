"""M5: role login (Bos vs staf), cookie sessions, WS guard, rate limit, publisher feature flag."""
from __future__ import annotations

import asyncio
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import httpx
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from bridge.app import create_app
from bridge.config import Settings
from bridge.publish import Publisher


def settings(tmp: str, **kw) -> Settings:
    return Settings(hermes_enabled=False, db_path=Path(tmp) / "t.db", stage_delay=0, scheduler_enabled=False,
                    bos_code="bos-rahasia", staff_code="staf-rahasia", **kw)


class AuthTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.cm = TestClient(create_app(settings(self.tmp.name)))
        self.client = self.cm.__enter__()

    def tearDown(self) -> None:
        self.cm.__exit__(None, None, None)
        self.tmp.cleanup()

    def login(self, name: str, code: str) -> httpx.Response:
        return self.client.post("/bridge/auth/login", json={"name": name, "code": code})

    def test_everything_needs_login_except_health(self) -> None:
        self.assertEqual(self.client.get("/bridge/snapshot").status_code, 401)
        self.assertEqual(self.client.post("/bridge/campaigns", json={"title": "x", "discountPct": 5}).status_code, 401)
        h = self.client.get("/bridge/health").json()
        self.assertTrue(h["authEnabled"])
        self.assertNotIn("recentErrors", h)  # details only after login
        self.assertEqual(self.client.get("/bridge/auth/me").json()["user"], None)
        with self.assertRaises(WebSocketDisconnect) as ctx:
            with self.client.websocket_connect("/bridge/ws") as ws:
                ws.receive_json()
        self.assertEqual(ctx.exception.code, 4401)

    def test_wrong_code_and_rate_limit(self) -> None:
        for _ in range(5):
            self.assertEqual(self.login("x", "salah").status_code, 401)
        self.assertEqual(self.login("x", "bos-rahasia").status_code, 429)

    def test_staff_can_work_but_not_decide(self) -> None:
        r = self.login("Andi", "staf-rahasia")
        self.assertEqual(r.json()["user"], {"name": "Andi", "role": "staf"})
        cookie = r.cookies.get("lng_session")
        self.assertTrue(cookie)
        self.assertIn("httponly", r.headers["set-cookie"].lower())
        self.assertIn("samesite=strict", r.headers["set-cookie"].lower())
        cid = self.client.post("/bridge/campaigns", json={"title": "Promo", "discountPct": 20}).json()["id"]
        self.assertEqual(self.client.post(f"/bridge/campaigns/{cid}/decision", json={"decision": "approve"}).status_code, 403)
        self.assertEqual(self.client.put("/bridge/triggers", json={"rules": {"time": {"hour": 8}}}).status_code, 403)
        self.assertEqual(self.client.post("/bridge/sources/api", json={"name": "W", "url": "https://w.test"}).status_code, 403)
        with self.client.websocket_connect("/bridge/ws") as ws:
            self.assertEqual(ws.receive_json()["type"], "snapshot")
        self.assertIn("recentErrors", self.client.get("/bridge/health").json())

    def test_bos_signs_with_own_name_and_logout(self) -> None:
        self.login("Ibu Rina", "bos-rahasia")
        cid = self.client.post("/bridge/campaigns", json={"title": "Promo", "discountPct": 20}).json()["id"]
        for _ in range(300):
            if self.client.get("/bridge/snapshot").json()["campaigns"][0]["status"] == "PAUSED_FOR_HUMAN_VALIDATION":
                break
        r = self.client.post(f"/bridge/campaigns/{cid}/decision", json={"decision": "approve", "decidedBy": "Penyusup"})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["signedBy"], "Ibu Rina")  # client-supplied signer is ignored
        self.client.post("/bridge/auth/logout")
        self.assertEqual(self.client.get("/bridge/snapshot").status_code, 401)


class PublisherTest(unittest.TestCase):
    camp = {"title": "Promo", "strategy": {"headline": "Diskon 25%", "key_message": "Hanya minggu ini", "cta": "Beli"}}

    def run_async(self, coro):
        return asyncio.run(coro)

    def test_mock_mode_posts_nothing(self) -> None:
        res = self.run_async(Publisher("mock").publish(self.camp, ["facebook", "instagram"]))
        self.assertEqual({r["status"] for r in res}, {"mock"})

    def test_live_facebook_and_unsupported_channels(self) -> None:
        seen = {}

        def handler(req: httpx.Request) -> httpx.Response:
            seen["url"] = str(req.url)
            seen["body"] = req.content.decode()
            return httpx.Response(200, json={"id": "123_456"})

        real = httpx.AsyncClient
        with mock.patch("bridge.publish.httpx.AsyncClient", lambda **kw: real(transport=httpx.MockTransport(handler), **kw)):
            res = self.run_async(Publisher("live", "PAGE1", "tok").publish(self.camp, ["facebook", "tiktok"]))
        self.assertEqual(res[0], {"channel": "facebook", "status": "posted", "postId": "123_456", "detail": "terposting ke Page"})
        self.assertEqual(res[1]["status"], "skipped")
        self.assertIn("/PAGE1/feed", seen["url"])
        self.assertIn("Diskon+25%25", seen["body"])
        missing = self.run_async(Publisher("live").publish(self.camp, ["facebook"]))
        self.assertEqual(missing[0]["status"], "skipped")


if __name__ == "__main__":
    unittest.main()
