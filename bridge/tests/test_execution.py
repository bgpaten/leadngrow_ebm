"""Persiapan eksekusi: picking a program makes the agents prepare it (tasks with PIC & dates, budget, design brief,
team message, monitoring) — and the tracker never overwrites that checklist."""
from __future__ import annotations

import asyncio
from pathlib import Path

from bridge.execution import Executor
from bridge.materials import CHANNELS, Materials
from bridge.publish import Publisher
from bridge.tests.test_tracking import TrackingTest


class ExecutionTest(TrackingTest):
    def setUp(self):
        super().setUp()
        off = type("H", (), {"enabled": False})()
        self.mat = Materials(self.store, self._emit, self.pg, off, Path(self.store.path).parent / "materials")
        self.ex = Executor(self.store, self._emit, self.pg, self.mat)
        self.ex.delay = 0
        self.pg.executor = self.ex

    def test_pick_prepares_work_and_ticks_survive_tracking(self):
        async def go():
            cands = [p for p in self.progs() if p["status"] == "usulan" and p["kind"] == "kampanye_lokal"] or \
                [p for p in self.progs() if p["status"] == "usulan"]
            pick = cands[0]
            await self.pg.decide(pick["id"], "choose")
            await self.ex._tasks[pick["id"]]                  # the kickoff started by the decision
            return pick
        pick = asyncio.run(go())
        ex = self.get(pick["id"])["execution"]
        self.assertEqual(ex["status"], "siap")
        self.assertEqual([s["agent"] for s in ex["steps"]], ["strategi", "kalender", "kalkulus", "desainer", "poster", "pemantau"])
        tasks = ex["tasks"]
        self.assertEqual(len(tasks), len(pick["actions"]) + 2)               # + daily input + evaluation
        self.assertTrue(all(t["pic"] and t["due"] for t in tasks))
        self.assertEqual(tasks, sorted(tasks, key=lambda t: t["due"]))
        self.assertLessEqual(tasks[0]["due"], pick["start"])                # preparation before the start date
        self.assertIn(pick["title"], ex["message"])
        self.assertIn("Tugas:", ex["message"])
        self.assertEqual(ex["budget"]["total"], pick["cost"]["total"])
        if pick["kind"] == "kampanye_lokal":                                 # posters / Instagram -> design brief
            self.assertTrue(ex["brief"]["formats"])
        # avatars: each agent works, the folder is handed over desk to desk, only small events are sent
        kinds = [e["type"] for e in self.events]
        self.assertIn("agent.handoff", kinds)
        fetched = [e["agentId"] for e in self.events if e["type"] == "archive.fetch"]
        self.assertEqual(fetched[:2], ["strategi", "kalkulus"])              # data comes from the archive room
        self.assertIn("program.execution", kinds)
        working = [e["agentId"] for e in self.events if e["type"] == "agent.task" and e["state"] == "working"]
        self.assertEqual(working[0], "strategi")
        # ticking a task, then a tracking scan: the tick is kept
        asyncio.run(self.ex.set_task(pick["id"], "T1", True, "Bos"))
        stale = self.get(pick["id"])
        stale.pop("execution")                                               # the tracker's older copy
        self.tr._put(stale)
        t1 = self.get(pick["id"])["execution"]["tasks"][0]
        self.assertEqual((t1["done"], t1["doneBy"]), (True, "Bos"))

    def test_plan_without_design_needs(self):
        prog = dict(self.progs()[0], actions=["Audit waste & stok opname harian (INPUT DATA SO)"], cost={"total": 0, "items": []})
        out = self.ex.plan(prog)
        self.assertIsNone(out["brief"])
        self.assertIn("Tanpa biaya", out["budget"]["note"])
        self.assertEqual(out["tasks"][0]["step"], "pelaksanaan")


class MaterialsTest(ExecutionTest):
    def test_materials_per_channel_print_and_report(self):
        async def go():
            from bridge.materials import needs
            pick = next(p for p in self.progs() if p["status"] == "usulan" and needs(p)["social"])
            pick_actions = pick["actions"]
            await self.pg.decide(pick["id"], "choose")
            await self.ex._tasks[pick["id"]]
            return pick, pick_actions
        pick, actions = asyncio.run(go())
        prog = self.get(pick["id"])
        m = prog["materials"]
        self.assertEqual(m["status"], "siap")
        social = [a for a in m["assets"] if a["group"] == "sosmed"]
        self.assertEqual({a["channel"] for a in social}, set(CHANNELS))
        for a in m["assets"]:                                   # real PNG files at the advertised size
            f = self.mat.file(pick["id"], a["id"] + ".png")
            from PIL import Image
            with Image.open(f) as im:
                self.assertEqual(im.size, (a["width"], a["height"]))
        if any("poster" in x.lower() for x in actions):
            self.assertIn("poster", [a["id"] for a in m["assets"] if a["group"] == "cetak"])
        self.assertTrue(all(m["posts"][ch]["caption"] and m["posts"][ch]["status"] == "draf" for ch in CHANNELS))
        self.assertIn("layout tanpa foto", m["picture"])                        # no image provider / product photo in tests
        self.assertNotIn("menutup kekurangan", m["copy"]["headline"] + m["copy"]["tagline"])   # customer-facing copy
        step = next(s for s in prog["execution"]["steps"] if s["agent"] == "desainer")
        self.assertIn("gambar sosmed", step["text"])
        # posting: no API in mock mode -> the button cannot post; manual mark is recorded
        ok, why = Publisher("mock").can_post("instagram")
        self.assertFalse(ok)
        self.assertIn("belum", why)
        asyncio.run(self.mat.mark_post(pick["id"], "instagram", {"status": "manual", "detail": "x"}))
        self.assertEqual(self.get(pick["id"])["materials"]["posts"]["instagram"]["status"], "manual")
        # the program report carries the materials as pictures
        from bridge.reports import program_model, to_pdf
        model = program_model(self.store, self.get(pick["id"]), None, [])
        model["filesDir"] = str(self.mat.dir)
        pdf = to_pdf(model)
        self.assertIn(b"/DCTDecode", pdf)
        heads = [x["heading"] for x in model["sections"]]
        self.assertIn("Rencana kerja (disiapkan agent)", heads)
        self.assertTrue(any(h.startswith("Materi") for h in heads))

    def test_no_visuals_for_internal_programs(self):
        prog = dict(self.progs()[0], kind="kontrol_bahan", actions=["Audit waste & stok opname harian"])
        from bridge.materials import needs
        self.assertEqual(needs(prog), {"social": False, "print": []})
