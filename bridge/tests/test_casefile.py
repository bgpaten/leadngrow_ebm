"""M8: Data only flags signals; Scout (competitors + region profile) -> Strategi + Finance -> Desainer -> Bos, one
report per region; ACC / Revisi / Tolak per program; region profile changes moment strength per region."""
from __future__ import annotations

import asyncio
import unittest
import json
from datetime import date

from bridge.analyst import Analyst
from bridge.casefile import Casefiles
from bridge.competitors import Competitors
from bridge.hermes import Hermes
from bridge.profiles import Profiles
from bridge.programs import Programs
from bridge.tests.test_analyst import A, sales_35d
from bridge.tests.test_research import ResearchBase
from bridge.tests.test_shelves import workbook

STRATEGI = {
    "summary": "Omset Sumbar turun, terutama walk-in di Air Dingin.",
    "programs": [{
        "title": "Pekan Keluarga Air Dingin", "covers": [f"omset_turun:outlet:{A}"], "basedOn": "event_lokal",
        "idea": "Event akhir pekan untuk keluarga sekitar outlet", "why": "transaksi walk-in turun, kompetitor promo GoFood",
        "actions": ["Lomba makan anak setiap Sabtu", "Pasang poster di perumahan sekitar", "Umumkan di Instagram"],
        "startInDays": 5, "durationDays": 10, "upliftPct": 80, "upliftReason": "event serupa ramai",
        "costItems": [{"item": "Poster A4", "qty": 20, "unitKey": "poster"},
                      {"item": "Hadiah lomba", "qty": 4, "unitKey": None, "unitPrice": 300000}],
        "theme": "keluarga ceria"}],
    "notes": "Program lain menyusul setelah data PnL masuk.",
}
PROFILE = {
    "religion": {"majority": "Kristen", "note": "±70% Kristen", "url": "https://bps.example/sulut"},
    "population": [{"fact": "Banyak mahasiswa di sekitar kampus", "url": "https://contoh.id/kampus"},
                   {"fact": "tanpa sumber"}],
    "localEvents": [{"name": "Pengucapan Syukur", "month": 7, "day": 14, "days": 3, "strength": 8,
                     "note": "tradisi Minahasa", "url": "https://contoh.id/syukur"}],
    "payday": {"day": 1, "note": "banyak PNS", "url": "https://contoh.id/pns"},
    "momentFactors": {"ramadan": 0.4, "natal": 1.9, "bukan-momen": 2, "imlek": "x"},
    "momentReasons": {"ramadan": "mayoritas non-muslim", "natal": "mayoritas Kristen"},
}


class FakeHermes:
    enabled = True

    def __init__(self):
        self.prompts: list[str] = []

    async def run(self, prompt, instructions="", on_event=None, session_id=None, agent=None):
        self.prompts.append(prompt)
        if "Riset profil wilayah" in prompt:
            return json.dumps(PROFILE)
        if "WILAYAH:" in prompt:
            if "REVISI DARI BOS" in prompt:
                return json.dumps({"programs": [{**STRATEGI["programs"][0], "title": "Pekan Keluarga (revisi)",
                                                 "durationDays": 7, "costItems": [{"item": "Poster A4", "qty": 10, "unitKey": "poster"}]}]})
            return json.dumps(STRATEGI)
        return json.dumps({"competitors": [], "findings": []})


class Base(ResearchBase):
    hermes_on = False

    def setUp(self):
        super().setUp()
        self.hermes = FakeHermes() if self.hermes_on else Hermes("", "", enabled=False)
        today = lambda: date(2026, 11, 1)  # noqa: E731
        self.an = Analyst(self.store, self._emit, self.rd)
        self.an.today = today
        self.pg = Programs(self.store, self._emit, self.rd)
        self.pg.today = today
        self.cp = Competitors(self.store, self.hermes, self._emit, self.rd)
        self.cp.today = today
        self.pf = Profiles(self.store, self.hermes, self._emit, self.rd, None, self.cp)
        self.pf.today = today
        self.cf = Casefiles(self.store, self._emit, self.pg, self.hermes, self.cp, self.pf)
        self.cf.delay = 0
        self.cf.analyst = self.an
        self.an.programs, self.an.competitors, self.pg.competitors = self.pg, self.cp, self.cp
        self.an.casefiles = self.cf

    async def _emit(self, ev):
        self.events.append(ev)

    def seed(self):
        self.ingest("W", "promo.xlsx", workbook())
        self.ingest("S", "okt.tsv", sales_35d())
        self.rd.evaluate()

        async def go():
            await self.an.run("t")
            await self.cf.wait_idle()
        asyncio.run(go())

    def report(self):
        return self.cf.state()["casefiles"][0]


class CatalogFallbackTest(Base):
    def test_data_only_signals_report_reaches_bos(self):
        self.seed()
        self.assertFalse([p for p in self.pg.list_programs() if p["status"] == "usulan"])   # nothing raw to the Bos
        cf = self.report()
        self.assertEqual(cf["region"], "Sumbar")
        self.assertEqual(cf["status"], "menunggu_bos")
        self.assertEqual([s["agent"] for s in cf["steps"]][:5], ["data", "scout", "strategi", "kalkulus", "desainer"])
        self.assertEqual(cf["designedBy"], "katalog")
        self.assertTrue(cf["programs"])
        self.assertTrue(all(p["status"] == "diajukan" for p in cf["programs"]))
        self.assertEqual(len({p["problemId"] for p in cf["programs"]}), len(cf["programs"]))   # one main program per signal
        self.assertTrue(any(r["what"].startswith("Profil wilayah") for r in cf["dataRequests"]))
        handoffs = [(e["from"], e["to"]) for e in self.events if e["type"] == "agent.handoff"]
        self.assertIn(("desainer", "bos"), handoffs)

    def test_new_scan_does_not_duplicate(self):
        self.seed()
        n = len(self.report()["programs"])

        async def again():
            await self.an.run("lagi")
            await self.cf.wait_idle()
        asyncio.run(again())
        self.assertEqual(len(self.cf.list()), 1)
        self.assertEqual(len(self.report()["programs"]), n)

    def test_acc_and_tolak_close_the_report(self):
        self.seed()
        cf = self.report()
        progs = cf["programs"]

        async def go():
            await self.cf.decide(cf["id"], progs[0]["id"], "acc")
            for p in progs[1:]:
                await self.cf.decide(cf["id"], p["id"], "tolak")
        asyncio.run(go())
        self.assertEqual(self.pg.get(progs[0]["id"])["status"], "dipilih")
        self.assertEqual(self.cf.get(cf["id"])["status"], "selesai")
        with self.assertRaises(ValueError):
            asyncio.run(self.cf.decide(cf["id"], progs[0]["id"], "acc"))

    def test_revisi_needs_a_note(self):
        self.seed()
        cf = self.report()
        with self.assertRaises(ValueError):
            asyncio.run(self.cf.decide(cf["id"], cf["programs"][0]["id"], "revisi", ""))

    def test_old_suggestions_retired(self):
        self.ingest("W", "promo.xlsx", workbook())
        self.ingest("S", "okt.tsv", sales_35d())
        self.rd.evaluate()
        self.an.casefiles = None                       # M7 behaviour: raw suggestions
        asyncio.run(self.an.run("m7"))
        self.assertTrue([p for p in self.pg.list_programs() if p["status"] == "usulan"])
        self.assertGreater(self.cf.retire_old_suggestions(), 0)
        self.assertFalse([p for p in self.pg.list_programs() if p["status"] == "usulan"])


class FreeformTest(Base):
    hermes_on = True

    def test_strategi_designs_freely_finance_sources_numbers(self):
        self.seed()
        cf = self.report()
        self.assertEqual(cf["designedBy"], "hermes")
        self.assertEqual(cf["summary"], STRATEGI["summary"])
        p = next(x for x in cf["programs"] if x["title"] == "Pekan Keluarga Air Dingin")
        self.assertTrue(p["freeform"])
        self.assertEqual(p["kind"], "event_lokal")
        self.assertEqual(p["durationDays"], 10)
        self.assertEqual(p["start"], "2026-11-06")
        poster = next(c for c in p["cost"]["items"] if c["item"] == "Poster A4")
        self.assertEqual(poster["unitPrice"], 25000)                       # archive price, not Strategi's
        self.assertIn("arsip", poster["source"])
        hadiah = next(c for c in p["cost"]["items"] if c["item"] == "Hadiah lomba")
        self.assertIsNone(hadiah["unitPrice"])                             # Strategi's guess is NOT used
        self.assertEqual(hadiah["source"], "data belum ada")
        self.assertIn("Hadiah lomba", p["missingData"])
        self.assertTrue(any("Hadiah lomba" in r["what"] for r in cf["dataRequests"]))
        up = next(a for a in p["assumptions"] if a["text"].startswith("Kenaikan"))
        self.assertIn("50%", up["text"])                                    # 80% capped
        self.assertIn("dibatasi", up["source"])
        prompt = next(x for x in self.hermes.prompts if "WILAYAH:" in x)
        self.assertIn("Kristen", prompt)                                    # the region profile reached Strategi

    def test_revisi_goes_back_to_strategi_then_bos(self):
        self.seed()
        cf = self.report()
        p = next(x for x in cf["programs"] if x["freeform"])

        async def go():
            await self.cf.decide(cf["id"], p["id"], "revisi", "kurangi biaya, cukup 7 hari")
            await self.cf.wait_idle()
        asyncio.run(go())
        new = self.pg.get(p["id"])
        self.assertEqual(new["status"], "diajukan")
        self.assertEqual(new["title"], "Pekan Keluarga (revisi)")
        self.assertEqual(new["durationDays"], 7)
        self.assertEqual(new["revisions"][0]["notes"], "kurangi biaya, cukup 7 hari")
        self.assertIn("REVISI DARI BOS", self.hermes.prompts[-1])
        self.assertEqual(self.cf.get(cf["id"])["status"], "menunggu_bos")


class ProfileTest(Base):
    hermes_on = True

    def test_region_profile_changes_moment_strength(self):
        asyncio.run(self.pf.research("Manado"))
        p = self.pf.get("Manado")
        self.assertEqual(p["religion"]["majority"], "Kristen")
        self.assertEqual(len(p["population"]), 1)                          # facts without a source are dropped
        self.assertEqual(p["momentFactors"], {"ramadan": 0.4, "natal": 1.9})
        ms = {m["kind"]: m for m in self.pf.weighted_moments("Manado", date(2027, 1, 1), date(2028, 1, 1))}
        self.assertLess(ms["ramadan"]["weight"], ms["natal"]["weight"])     # Natal beats Ramadan in Manado
        self.assertEqual(ms["natal"]["factor"]["source"], "riset web")
        self.assertIn("lokal", ms)                                          # Pengucapan Syukur in July
        other = {m["kind"]: m for m in self.pf.weighted_moments("Sumbar", date(2027, 1, 1), date(2028, 1, 1))}
        self.assertGreater(other["ramadan"]["weight"], other["natal"]["weight"])   # national weights elsewhere

    def test_bos_correction_wins(self):
        asyncio.run(self.pf.research("Manado"))
        self.pf.edit("Manado", {"factors": {"natal": 1.2}, "note": "Natal ramai tapi daya beli turun"})
        f = self.pf.factor("Manado", "natal")
        self.assertEqual((f["value"], f["source"]), (1.2, "koreksi Bos"))
        with self.assertRaises(ValueError):
            self.pf.edit("Manado", {"factors": {"lebaran-palsu": 1}})
        self.pf.edit("Manado", {"factors": {"natal": None}})
        self.assertEqual(self.pf.factor("Manado", "natal")["source"], "riset web")

    def test_without_hermes_marked_not_researched(self):
        pf = Profiles(self.store, Hermes("", "", enabled=False), self._emit, self.rd)
        asyncio.run(pf.research("Manado"))
        self.assertEqual(pf.get("Manado")["status"], "tidak tersedia")
        self.assertEqual(pf.factor("Manado", "ramadan")["source"], "umum")


class CatalogRevisionTest(Base):
    def test_revision_without_hermes_never_copies_another_program(self):
        self.seed()
        cf = self.report()
        p = cf["programs"][0]
        others = {x["title"] for x in cf["programs"] if x["id"] != p["id"]}

        async def go():
            await self.cf.decide(cf["id"], p["id"], "revisi", "kurangi biaya")
            await self.cf.wait_idle()
        asyncio.run(go())
        new = self.pg.get(p["id"])
        self.assertEqual(new["status"], "diajukan")
        self.assertNotIn(new["title"], others)
        self.assertEqual(new["revisions"][0]["notes"], "kurangi biaya")


class AutoLaneTest(Base):
    """M9 jalur otomatis: moment signals per region (profile-weighted, prepared 60/21 days ahead), new data that fits a
    running program becomes a new version of it, and the yearly plan per region."""

    def setUp(self):
        super().setUp()
        self.an.profiles = self.pf

    def moment_ids(self):
        return [p["id"] for p in self.an.problems("aktif") if p["kind"] == "peluang_momen"]

    def test_moment_strength_per_region_decides_when_to_prepare(self):
        self.seed()
        self.assertFalse(self.moment_ids())                     # Natal (51 days) is a small moment nationally: not yet
        self.pf.edit("Sumbar", {"factors": {"natal": 2.0}})     # Bos: Natal is big here
        asyncio.run(self.an.run("profil diubah"))
        ids = self.moment_ids()
        self.assertEqual(len(ids), 1)
        self.assertIn("natal", ids[0])
        p = next(x for x in self.an.problems("aktif") if x["id"] == ids[0])
        self.assertEqual(p["region"], "Sumbar")
        self.assertIn("koreksi Bos", p["summary"])

    def test_moment_flows_into_report_and_running_program_gets_a_new_version(self):
        self.seed()
        cf = self.report()
        wide = next(p for p in cf["programs"] if p["problemId"] == "omset_turun:wilayah:SUMBAR")

        async def acc_all():
            for p in cf["programs"]:
                await self.cf.decide(cf["id"], p["id"], "acc" if p["id"] == wide["id"] else "tolak")
        asyncio.run(acc_all())
        self.assertEqual(self.cf.get(cf["id"])["status"], "selesai")

        self.pf.edit("Sumbar", {"factors": {"natal": 2.0}})

        async def scan():
            await self.an.run("momen")
            await self.cf.wait_idle()
        asyncio.run(scan())
        new_cf = next(c for c in self.cf.state()["casefiles"] if c["status"] == "menunggu_bos")
        self.assertEqual(new_cf["steps"][0]["agent"], "kalender")          # a moment comes from Kalender, not Data
        up = next(p for p in new_cf["programs"] if p.get("replaces") == wide["id"])
        self.assertTrue(up["title"].startswith("Pembaruan · "))
        self.assertEqual(up["start"], "2026-12-22")                          # on the moment itself
        self.assertIn("omset_turun:wilayah:SUMBAR", up["problemIds"])

        asyncio.run(self.cf.decide(new_cf["id"], up["id"], "acc"))
        old = self.pg.get(wide["id"])
        self.assertLess(old["end"], up["start"])                            # never overlaps the new version
        self.assertEqual(old["status"], "dipilih")
        self.assertEqual(old["replacedBy"], up["id"])

    def test_yearly_plan_follows_data_and_asks_for_more(self):
        from bridge.roadmap import Roadmap
        self.seed()
        self.pf.edit("Sumbar", {"factors": {"natal": 2.0}})
        rm = Roadmap(self.rd, self.pf, self.pg, self.an)
        rm.today = lambda: date(2026, 11, 1)
        r = rm.state()["regions"][0]
        self.assertEqual(r["region"], "Sumbar")
        self.assertEqual(r["months"], 3)                                     # 35 days of sales -> minimum horizon
        self.assertIn("Riwayat penjualan Sumbar: kurang", r["dataRequest"]["what"])
        dec = next(c for c in r["columns"] if c["key"] == "2026-12")
        natal = next(m for m in dec["moments"] if m["label"] == "Natal")
        self.assertEqual((natal["big"], natal["prepFrom"]), (True, "2026-11-01"))   # 60 days ahead, from today
        self.assertTrue(any(p["status"] == "diajukan" for c in r["columns"] for p in c["programs"]))


class ReplaceTest(Base):
    def test_replace_cuts_running_and_swaps_not_started(self):
        self.seed()
        cf = self.report()
        a, b = cf["programs"][0], cf["programs"][1]
        self.cf._set_status(a["id"], "berjalan", start="2026-10-25", end="2026-12-31", durationDays=68)
        self.cf._set_status(b["id"], "dipilih", start="2026-12-25", end="2027-01-05")
        self.cf._replace(a["id"], {"id": "NEW1", "title": "Versi baru", "start": "2026-12-10"})
        self.cf._replace(b["id"], {"id": "NEW2", "title": "Versi baru 2", "start": "2026-12-10"})
        self.assertEqual((self.pg.get(a["id"])["status"], self.pg.get(a["id"])["end"]), ("berjalan", "2026-12-09"))
        self.assertEqual(self.pg.get(b["id"])["status"], "diganti")


class TeamChatHermes(FakeHermes):
    async def run(self, prompt, instructions="", on_event=None, session_id=None, agent=None):
        if "PESAN BOS" in prompt:
            self.prompts.append(prompt)
            return json.dumps({"answer": "Omset Air Dingin turun karena transaksi walk-in turun (arsip penjualan).",
                               "region": "Sumbar", "proposal": {"title": "Promo makan siang kantor", "idea": "Paket siang untuk pekerja",
                                                                "region": "Sumbar"},
                               "missingData": ["jumlah struk per jam"], "followUps": ["Bagaimana dengan GoFood?"]})
        return await super().run(prompt, instructions, on_event, session_id)


class TeamChatTest(Base):
    """M10 Tanya Tim: one chat for the whole team; Strategi coordinates; answers come from the archive; a proposal
    enters the region casefile flow only when the Bos says so."""
    hermes_on = True

    def setUp(self):
        super().setUp()
        from bridge.teamchat import TeamChat
        self.hermes = TeamChatHermes()
        self.cf.hermes = self.cp.hermes = self.pf.hermes = self.hermes
        self.tc = TeamChat(self.store, self._emit, self.hermes, self.an, self.pg, self.cf, self.pf, self.cp, None, self.rd)
        self.tc.delay = 0

    def ask(self, text, tid=None):
        async def go():
            th = await self.tc.ask(text, tid, by="Bos")
            await self.tc.wait_idle()
            return self.tc.thread(th["id"])
        return asyncio.run(go())

    def test_routes_agents_and_answers_from_context(self):
        self.seed()
        th = self.ask("Kenapa omset Sumbar turun dan berapa biaya promonya?")
        a = th["messages"][-1]
        self.assertEqual(a["status"], "selesai")
        self.assertEqual(a["by"], "hermes")
        self.assertEqual(a["region"], "Sumbar")
        self.assertEqual(a["agents"][:3], ["Strategi", "Data", "Finance"])
        prompt = self.hermes.prompts[-1]
        self.assertIn("SINYAL AKTIF", prompt)
        self.assertIn("Omset turun", prompt)                     # the archive's signals reached the team
        meet = [e for e in self.events if e["type"] == "meeting.update"]
        self.assertEqual(meet[-1]["agents"], ["strategi", "data", "kalkulus"])   # they sit at the Bos meeting table
        self.assertEqual(a["replies"][0]["agent"], "strategi")
        self.assertTrue(a["proposal"])
        self.assertFalse(a.get("proposed"))                        # chat never becomes a program by itself

    def test_follow_up_keeps_region_and_propose_starts_casefile(self):
        self.seed()
        th = self.ask("Bagaimana kondisi Sumbar?")
        th = self.ask("lalu solusinya apa?", th["id"])
        a = th["messages"][-1]
        self.assertEqual(a["region"], "Sumbar")

        async def go():
            await self.tc.propose(th["id"], a["id"], by="Bos")
            await self.cf.wait_idle()
        asyncio.run(go())
        rep = next(c for c in self.cf.list() if any(s["kind"] == "usulan_chat" for s in c["signals"]))
        self.assertEqual(rep["status"], "menunggu_bos")
        sid = next(s["id"] for s in rep["signals"] if s["kind"] == "usulan_chat")   # merged into the open report
        progs = [self.pg.get(x) for x in rep["programIds"]]
        self.assertTrue(any(sid in (p.get("problemIds") or []) and p["status"] == "diajukan" for p in progs))
        with self.assertRaises(ValueError):
            asyncio.run(self.tc.propose(th["id"], a["id"], by="Bos"))

    def test_without_hermes_answers_from_archive(self):
        from bridge.teamchat import TeamChat
        self.seed()
        tc = TeamChat(self.store, self._emit, Hermes("", "", enabled=False), self.an, self.pg, self.cf, self.pf, self.cp, None, self.rd)
        tc.delay = 0

        async def go():
            th = await tc.ask("ada masalah apa di Sumbar?", None, by="Staf")
            await tc.wait_idle()
            return tc.thread(th["id"])
        a = asyncio.run(go())["messages"][-1]
        self.assertEqual(a["by"], "arsip")
        self.assertIn("Hermes", a["text"])
        self.assertIn("Omset", a["text"])


class ResetTest(Base):
    """Reset untuk demo: 'kerja' empties the team's results but keeps the archive; 'total' empties the archive too;
    Bos settings and the Google connection always stay; a backup is written first."""

    def test_reset_levels(self):
        from bridge import admin
        self.seed()
        self.store.set_setting("programParams", {"promoDays": 10})
        self.store.set_setting("googleAuth", {"refresh": "x"})
        self.store.set_setting("teamChat", [{"id": "T"}])
        before = admin.counts(self.store)
        self.assertGreater(before["laporanWilayah"], 0)
        self.assertGreater(before["barisArsip"], 0)
        copy = admin.backup(self.store, self.tmp / "backups")
        self.assertTrue(copy.exists())

        admin.reset(self.store, "kerja", self.tmp / "materials", self.tmp / "uploads")
        after = admin.counts(self.store)
        self.assertEqual((after["masalah"], after["laporanWilayah"], after["program"]), (0, 0, 0))
        self.assertEqual(after["barisArsip"], before["barisArsip"])           # archive untouched
        self.assertIsNone(self.store.get_setting("teamChat"))
        self.assertEqual(self.store.get_setting("programParams"), {"promoDays": 10})

        async def again():                                                  # the team starts over from the same data
            await self.an.run("ulang")
            await self.cf.wait_idle()
        asyncio.run(again())
        self.assertEqual(self.cf.state()["casefiles"][0]["status"], "menunggu_bos")

        admin.reset(self.store, "total", self.tmp / "materials", self.tmp / "uploads")
        self.assertEqual(admin.counts(self.store)["barisArsip"], 0)
        self.assertEqual(self.store.get_setting("googleAuth"), {"refresh": "x"})   # no need to sign in again
        with self.assertRaises(ValueError):
            admin.reset(self.store, "semua", None, None)


class ResetApiTest(unittest.TestCase):
    def test_endpoint(self):
        import tempfile
        from pathlib import Path
        from fastapi.testclient import TestClient
        from bridge.app import create_app
        from bridge.config import Settings
        with tempfile.TemporaryDirectory() as tmp:
            s = Settings(hermes_enabled=False, db_path=Path(tmp) / "t.db", stage_delay=0, scheduler_enabled=False)
            with TestClient(create_app(s)) as c:
                self.assertIn("counts", c.get("/bridge/admin/reset").json())
                self.assertEqual(c.post("/bridge/admin/reset", json={"scope": "semua"}).status_code, 422)
                r = c.post("/bridge/admin/reset", json={"scope": "kerja"}).json()
                self.assertTrue(r["backup"].endswith(".db"))
                self.assertTrue((Path(tmp) / "backups" / r["backup"]).exists())
                self.assertEqual(c.post("/bridge/admin/reset", json={"scope": "total", "restart": False}).status_code, 200)


class ReportPdfTest(Base):
    """Every program in a region report has a downloadable submission PDF (and Excel)."""
    hermes_on = True

    def test_program_pdf(self):
        from bridge.reports import program_model, to_pdf, to_xlsx
        self.seed()
        cf = self.cf.get(self.report()["id"])
        for p in self.report()["programs"]:
            sigs = [x for x in cf["signals"] if x["id"] in p["problemIds"]]
            m = program_model(self.store, p, None, [], cf, sigs)
            heads = [s["heading"].strip() for s in m["sections"]]
            self.assertIn("Rancangan tim", heads)
            pdf = to_pdf(m)
            self.assertTrue(pdf.startswith(b"%PDF"))
            self.assertGreater(len(to_xlsx(m)), 1000)
        free = next(p for p in self.report()["programs"] if p.get("freeform"))
        m = program_model(self.store, free, None, [], cf, [])
        self.assertEqual(m["job"][0][1], "PEKAN KELUARGA AIR DINGIN")
        self.assertTrue(any("Hadiah lomba" in r[0] for s in m["sections"] if s.get("table") and s["heading"].startswith("Agar")
                            for r in s["table"]["rows"]))


class FocusTest(Base):
    """Fokus pengajuan 'promo' (default while resto data is thin): only region-level promo programs go to the Bos;
    resto sakit & resto-level signals stay as context. 'semua' brings every kind back."""

    def seed_pnl(self):
        from bridge.tests.test_ops import csv
        from bridge.tests.test_analyst import B
        self.ingest("W", "promo.xlsx", workbook())
        self.ingest("S", "okt.tsv", sales_35d())
        self.ingest("P", "pnl.csv", csv(["Outlet;Bulan;Omset;COGS;Gaji;Sewa;Total Expense;Net Profit",
                                         f"{B};2026-10;20000000;9000000;9000000;4000000;13000000;-2000000"]))
        self.rd.evaluate()

        async def go():
            await self.an.run("t")
            await self.cf.wait_idle()
        asyncio.run(go())

    def test_promo_focus(self):
        from bridge.casefile import PROMO_KINDS
        self.seed_pnl()
        self.assertTrue(any(p["kind"] == "resto_sakit" for p in self.an.problems("aktif")))
        cf = self.report()
        self.assertTrue(cf["programs"])
        self.assertTrue(all(p["kind"] in PROMO_KINDS for p in cf["programs"]))
        self.assertTrue(all(not p["problemId"].startswith(("resto_sakit", "omset_turun:outlet")) for p in cf["programs"]))
        self.assertTrue(any(c["kind"] in ("resto_sakit", "omset_turun") for c in cf["context"]))   # shown as context

    def test_switching_focus(self):
        self.store.set_setting("casefileFocus", "semua")
        self.seed_pnl()
        kinds = {p["kind"] for p in self.report()["programs"]}
        self.assertTrue(kinds - {"promo_paket", "event_lokal", "kampanye_lokal", "aktivasi_online", "promo_jam_sepi"})
        out = self.cf.set_focus("promo")
        self.assertGreater(out["retired"], 0)
        left = [self.pg.get(x) for x in self.cf.list()[0]["programIds"]]
        self.assertTrue(all(p["kind"] in ("promo_paket", "event_lokal", "kampanye_lokal", "aktivasi_online", "promo_jam_sepi") for p in left))
        with self.assertRaises(ValueError):
            self.cf.set_focus("resto")


class TeamMentionTest(TeamChatTest):
    def test_mentions_pick_who_answers(self):
        from bridge.teamchat import TeamChat
        self.assertEqual(TeamChat.mentions("@data @Finance tolong cek"), ["data", "kalkulus"])
        self.assertEqual(len(TeamChat.mentions("@semua rapat sebentar")), 8)
        self.assertEqual(TeamChat.mentions("halo tim, apa kabar?"), [])
        self.seed()
        th = self.ask("@scout @data menurutmu kenapa Sumbar sepi?")
        a = th["messages"][-1]
        self.assertEqual(a["agentIds"], ["scout", "data"])
        self.assertEqual(a["replies"][0]["agent"], "scout")
        prompt = self.hermes.prompts[-1]
        self.assertIn("PESERTA", prompt)
        self.assertIn("scout: Scout", prompt)
        says = [e for e in self.events if e["type"] == "meeting.say"]
        self.assertEqual(says[-1]["agentId"], "scout")


class RequestOpsTest(Base):
    """Automatic lane = promo per region + calendar moments. Resto sakit / stok programs exist only when the Bos asks
    in Tanya Tim; such a program survives the promo focus."""

    def test_resto_sakit_only_on_request(self):
        from bridge.teamchat import TeamChat
        from bridge.casefile import PROMO_KINDS
        FocusTest.seed_pnl(self)
        sick = next(p for p in self.an.problems("aktif") if p["kind"] == "resto_sakit")
        self.assertFalse(any(sick["id"] in (p.get("problemIds") or []) for p in self.pg.list_programs()))   # not automatic
        tc = TeamChat(self.store, self._emit, Hermes("", "", enabled=False), self.an, self.pg, self.cf, self.pf, self.cp, None, self.rd)
        tc.delay = 0
        outlet = sick["title"].split("·")[-1].split("—")[0].strip()

        async def go():
            th = await tc.ask(f"@finance tolong susun program untuk resto {outlet}", None, by="Bos")
            await tc.wait_idle()
            th = tc.thread(th["id"])
            a = th["messages"][-1]
            self.assertIn(sick["id"], a["proposal"]["signalIds"])
            await tc.propose(th["id"], a["id"], by="Bos")
            await self.cf.wait_idle()
        asyncio.run(go())
        prog = next(p for p in self.pg.list_programs() if sick["id"] in (p.get("problemIds") or []))
        self.assertEqual(prog["status"], "diajukan")
        self.assertTrue(prog.get("requested"))
        self.assertNotIn(prog["kind"], PROMO_KINDS)                      # an operational program, on request
        self.assertEqual(self.cf.apply_focus(), 0)                        # the promo focus leaves it alone
        self.assertEqual(self.pg.get(prog["id"])["status"], "diajukan")


class AgentHoldTest(unittest.IsolatedAsyncioTestCase):
    async def test_long_job_keeps_data_at_work(self):
        """A Google pull holds Data at work: a short step inside it saying "idle" does not send the avatar to play."""
        import tempfile
        from pathlib import Path
        from bridge.config import Settings
        from bridge.db import Store
        from bridge.pipeline import Pipeline
        with tempfile.TemporaryDirectory() as tmp:
            s = Settings(hermes_enabled=False, db_path=Path(tmp) / "t.db", stage_delay=0, scheduler_enabled=False)
            store = Store(s.db_path)
            ev: list[dict] = []

            async def emit(e):
                ev.append(e)
            p = Pipeline(s, store, Hermes("", "", enabled=False), emit)
            p.hold("data", "gsheet_sync")
            await p._agent("data", "idle", None, None)            # e.g. the Analyst scan inside the pull ends
            self.assertEqual((p.agents["data"]["state"], p.agents["data"]["tool"]), ("working", "gsheet_sync"))
            await p.release("data")
            self.assertEqual(p.agents["data"]["state"], "idle")
            store.close()


class FakeWeb:
    """Google-grounded research stand-in: answers market-price questions with offers + URLs."""
    enabled = True
    last_sources: list = []

    def __init__(self):
        self.prompts: list[str] = []

    async def run(self, prompt, instructions="", on_event=None, session_id=None, agent=None):
        self.prompts.append(prompt)
        items = [l[2:] for l in prompt.splitlines() if l.startswith("- ")]
        return json.dumps({"items": [{"item": i, "unit": "per lembar" if "Poster" in i else "per paket", "offers": [
            {"price": 6000, "seller": "Toko A", "url": "https://contoh.id/a"},
            {"price": 9000, "seller": "Toko B", "url": "https://contoh.id/b"},
            {"price": 18000, "seller": "Toko C", "url": "https://contoh.id/mati"}]} for i in items]})


class MarketPriceTest(Base):
    """Costs the archive has no price for are researched by Scout on the internet and filled in as a labelled market
    estimate (median of real offers, dead links dropped) — before the report reaches the Bos."""
    hermes_on = True

    def setUp(self):
        super().setUp()
        from bridge.market import MarketPrices
        self.web = FakeWeb()

        async def verify(urls):
            return {u: not u.endswith("/mati") for u in urls}
        self.cf.market = MarketPrices(self.store, self.web, self._emit, None, verify)

    def test_missing_price_researched(self):
        from bridge.reports import program_model
        self.seed()
        cf = self.report()
        p = next(x for x in cf["programs"] if x.get("freeform"))
        hadiah = next(c for c in p["cost"]["items"] if c["item"] == "Hadiah lomba")
        self.assertEqual(hadiah["unitPrice"], 7500)                         # median of the 2 live offers (6000, 9000)
        self.assertTrue(hadiah["estimate"])
        self.assertIn("perkiraan pasar (Scout)", hadiah["source"])
        self.assertNotIn("Hadiah lomba", p["missingData"])
        self.assertEqual(p["cost"]["total"], sum(c["total"] for c in p["cost"]["items"]))
        self.assertTrue(any("Konfirmasi harga Hadiah lomba" in r["what"] for r in cf["dataRequests"]))
        self.assertIn("scout", [s["agent"] for s in cf["steps"]][-4:])        # Scout walks in before the Desainer
        m = program_model(self.store, p, None, [], self.cf.get(cf["id"]), [])
        self.assertTrue(any(s["heading"].strip() == "Riset harga pasar (Scout)" for s in m["sections"]))
        n = len(self.web.prompts)
        asyncio.run(self.cf.market.estimate(["Hadiah lomba"], "Sumbar"))      # cached: no second search
        self.assertEqual(len(self.web.prompts), n)
