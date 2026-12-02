"""Lemari Pengaturan (Ruang Bos): credentials, gateway and per-agent models change live and survive a restart."""
from __future__ import annotations

import asyncio
import tempfile
import unittest
from pathlib import Path

from bridge.config import Settings
from bridge.hermes import Hermes


class HermesModelTest(unittest.TestCase):
    def test_agent_model_goes_into_the_run_body(self) -> None:
        import httpx
        sent: list[dict] = []

        def handler(req: httpx.Request) -> httpx.Response:
            if req.method == "POST":
                import json
                sent.append(json.loads(req.content))
                return httpx.Response(200, json={"run_id": "r1"})
            return httpx.Response(200, text='data: {"event": "run.completed", "output": "ok"}\n\n')

        real = httpx.AsyncClient
        httpx.AsyncClient = lambda **kw: real(transport=httpx.MockTransport(handler), **kw)   # type: ignore[assignment]
        try:
            h = Hermes("http://gw", "k")
            h.models = {"kalkulus": "ds/deepseek-v4.1-pro"}
            self.assertEqual(asyncio.run(h.run("hai", agent="kalkulus")), "ok")
            asyncio.run(h.run("hai", agent="data"))
            asyncio.run(h.run("hai"))
        finally:
            httpx.AsyncClient = real                                                            # type: ignore[assignment]
        self.assertEqual(sent[0]["model"], "ds/deepseek-v4.1-pro")
        self.assertNotIn("model", sent[1])          # no choice = the Hermes profile's own model
        self.assertNotIn("model", sent[2])

    def test_configure_repoints_the_client(self) -> None:
        h = Hermes("http://a", "k1")
        h.configure("http://b/", "k2", True, 60)
        self.assertEqual((h.url, h.timeout, h._headers["Authorization"]), ("http://b", 60, "Bearer k2"))
        h.configure("", "", True)
        self.assertFalse(h.enabled)


class ControlApiTest(unittest.TestCase):
    def test_bos_changes_settings_live_and_they_persist(self) -> None:
        from fastapi.testclient import TestClient
        from bridge.app import create_app
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "t.db"
            s = Settings(hermes_enabled=False, db_path=db, stage_delay=0, scheduler_enabled=False,
                         vision_api_url="http://router/v1", vision_api_key="sk-env-123456789", vision_model="ds/a")
            app = create_app(s)
            with TestClient(app) as c:
                v = c.get("/bridge/control").json()
                self.assertEqual(v["values"]["routerKey"], {"set": True, "hint": "…6789"})   # never the key itself
                self.assertNotIn("sk-env", str(v))
                r = c.put("/bridge/control", json={"values": {"hermesUrl": "http://127.0.0.1:9999/", "hermesKey": "gw-secret-key",
                                                              "hermesEnabled": True, "visionModel": "ds/b", "routerKey": None},
                                                   "agentModels": {"kalkulus": "ds/deepseek-v4.1-pro"}})
                self.assertEqual(r.status_code, 200, r.text)
                st = app.state
                self.assertEqual((st.hermes.url, st.hermes.enabled), ("http://127.0.0.1:9999", True))
                self.assertEqual(st.hermes._headers["Authorization"], "Bearer gw-secret-key")
                self.assertEqual(st.hermes.models, {"kalkulus": "ds/deepseek-v4.1-pro"})
                self.assertEqual((st.vision.model, st.vision.key), ("ds/b", "sk-env-123456789"))   # secret kept
                self.assertNotIn("gw-secret-key", r.text)
                # only ds/ models; unknown fields and agents refused
                self.assertEqual(c.put("/bridge/control", json={"agentModels": {"data": "gpt-4o"}}).status_code, 400)
                self.assertEqual(c.put("/bridge/control", json={"values": {"nope": 1}}).status_code, 400)
                self.assertEqual(c.put("/bridge/control", json={"agentModels": {"bos": "ds/x"}}).status_code, 400)
                self.assertEqual(c.put("/bridge/control", json={"values": {"hermesUrl": "ftp://x"}}).status_code, 400)
                # "" clears an agent's model; null on a plain field = back to .env
                c.put("/bridge/control", json={"values": {"visionModel": None}, "agentModels": {"kalkulus": ""}})
                self.assertEqual((st.vision.model, st.hermes.models), ("ds/a", {}))
                c.put("/bridge/control", json={"agentModels": {"desainer": "ds/v"}, "values": {"routerKey": ""}})
            # restart: the saved choices come back over .env
            s2 = Settings(hermes_enabled=False, db_path=db, stage_delay=0, scheduler_enabled=False,
                          vision_api_url="http://router/v1", vision_api_key="sk-env-123456789", vision_model="ds/a")
            app2 = create_app(s2)
            with TestClient(app2):
                self.assertEqual(app2.state.hermes.url, "http://127.0.0.1:9999")
                self.assertTrue(app2.state.hermes.enabled)
                self.assertEqual(app2.state.hermes.models, {"desainer": "ds/v"})
                self.assertEqual(app2.state.vision.key, "")                # cleared by the Bos
                self.assertEqual(app2.state.web.url, "http://router/v1")


if __name__ == "__main__":
    unittest.main()
