"""M6e: PDCA from real sales (§10.5), patterns reused by Strategy, change proposals decided by the Bos."""
from __future__ import annotations

import asyncio
import io
import time
import unittest
from datetime import date

from bridge.finance import Finance
from bridge.pdca import Pdca
from bridge.tests.test_research import OUTLETS, ResearchBase, rich_sales
from bridge.tests.test_shelves import SALES_HDR, workbook

A, B = OUTLETS            # "PADANG - AIR DINGIN", "PADANG - AEK TAMPANG"
BASE = 46327              # 1 Nov 2026


def sales(rows: list[tuple[int, str, str, int, int, int]]) -> bytes:
    """rows: (day offset from 1 Nov 2026, outlet, product, qty, unit price, discount per unit)."""
    out = io.StringIO()
    out.write(SALES_HDR)
    for d, o, p, q, price, disc in rows:
        sub = q * (price - disc)
        out.write(f"1\t{o}\tKOTA PADANG\t{BASE + d}\tPoint Of Sales\t{p}\tAYAM\t{q}\t{q * price}\t0\t{q * disc}\t{sub}\n")
    return out.getvalue().encode()


def history(sick_b: bool) -> bytes:
    """Sep 22 – Oct 31. Campaign = 22–28 Oct (days -10..-4), comparison = 15–21 Oct."""
    rows = []
    for d in range(-40, 0):
        in_camp = -10 <= d <= -4
        for o in (A, B):
            k = 0.7 if (sick_b and o == B and in_camp) else 1.0
            rows += [(d, o, "Rani 1 TA", int(20 * k), 14000, 0), (d, o, "Milky Apple", int(10 * k), 8500, 0)]
            if in_camp and not (sick_b and o == B):
                rows += [(d, o, "Rani 1 TA", 8, 14000, 3000), (d, o, "Milky Apple", 8, 8500, 1500)]
    return sales(rows)


class PdcaTest(ResearchBase):
    def setUp(self):
        super().setUp()
        self.rs.today = lambda: date(2026, 11, 1)
        self.fin = Finance(self.store, self._emit, self.rs, self.rd)
        self.pdca = Pdca(self.store, self._emit, self.rs, self.rd, self.fin)
        self.rs.finance = self.rd.finance = self.fin
        self.rd.pdca = self.pdca

    async def _emit(self, ev):
        self.events.append(ev)

    def seed(self, sick_b: bool = False, with_sales: bool = True):
        self.ingest("W", "promo.xlsx", workbook())
        with self.store._lock, self.store._conn:
            self.store._conn.executemany(
                "INSERT INTO price_region(product, region, hpp, price_inc, source_id) VALUES(?, 'Sumbar', ?, ?, 'X')",
                [("Rani 1 TA", 6000, 14000), ("Milky Apple", 3500, 8500), ("Combo 1", 8000, 19000)])
        if with_sales:
            self.ingest("S", "okt.tsv", history(sick_b))
        else:
            self.ingest("S", "sep.tsv", sales([(d, o, "Rani 1 TA", 20, 14000, 0) for d in range(-40, -12) for o in (A, B)]))
        self.rd.evaluate()
        skus = [{"product": "Rani 1 TA", "category": "AYAM", "role": "top seller", "hasPrice": True},
                {"product": "Milky Apple", "category": "MINUMAN", "role": "top seller", "hasPrice": True}]
        target = {"outlets": [{"outlet": o, "targetOmset": 39000, "targetPkgs": 2.05, "finalPkgs": 2.05} for o in (A, B)]}
        c1 = {"id": "PLN-T-K01", "planId": "PLN-T", "region": "Sumbar", "name": "Gajian Okt: Rani + Milky", "hook": "",
              "objective": "bonding", "moment": "Gajian", "momentKind": "gajian", "estimate": False,
              "actionDate": "2026-10-22", "endDate": "2026-10-28", "skus": skus,
              "outlets": {"mode": "all", "count": 2, "list": [A, B]}, "channels": ["poster outlet"], "rationale": [],
              "competitors": [], "status": "disetujui", "source": "template",
              "finance": {"package": {"price": 20000, "finalPrice": 19000, "profitPct": 40.0, "finalProfitPct": 37.0,
                                      "savingPct": 11.0, "finalSavingPct": 15.6}, "targets": target, "method": {"cutPct": 30}},
              "decision": {"decision": "approve", "by": "Bos", "at": time.time(), "financePrice": 20000, "finalPrice": 19000}}
        c2 = {**c1, "id": "PLN-T-K02", "name": "Tahun Baru: Rani + Milky", "moment": "Tahun Baru 2027", "momentKind": "tahun-baru",
              "actionDate": "2026-12-29", "endDate": "2027-01-04", "status": "menunggu_bos", "decision": None,
              "rationale": ["data"], "objective": "acquisition"}
        plan = {"id": "PLN-T", "region": "Sumbar", "status": "active", "createdAt": time.time(), "trigger": "auto",
                "basis": {"salesTo": "2026-10-31"}, "window": {"start": "2026-11-08", "end": "2027-03-08"},
                "insights": {"pools": {"top": ["Rani 1 TA", "Milky Apple", "Combo 1"], "slow": []}},
                "topProducts": [{"product": "Combo 1", "category": "COMBO", "hasPrice": True, "qty": 1, "sales": 1, "share": 1,
                                 "trendPct": None}],
                "campaigns": [c1, c2]}
        self.rs._save(plan)

    def camp(self, cid):
        return next(c for c in self.rs.plans()[0]["campaigns"] if c["id"] == cid)

    def test_success_saves_pattern(self):
        self.seed()
        done = asyncio.run(self.pdca.refresh())
        self.assertEqual(done, ["PLN-T-K01"])
        c = self.camp("PLN-T-K01")
        self.assertEqual(c["status"], "selesai")
        r = c["pdca"]
        self.assertTrue(r["success"], r["checks"])
        self.assertEqual(r["comparison"], {"from": "2026-10-15", "to": "2026-10-21", "days": 7})
        self.assertGreater(r["region"]["upliftPct"], 0)
        self.assertEqual(r["package"]["sold"], 112.0)                         # 8 per outlet per day × 2 × 7
        self.assertEqual(r["package"]["omset"], 112 * 19000)                  # Bos final price
        self.assertEqual(r["package"]["targetOmset"], 39000 * 2 * 7)
        self.assertFalse(r["package"]["estimated"])
        self.assertEqual(r["sickOutlets"], [])
        pats = self.pdca.patterns()
        self.assertEqual(len(pats), 1)
        self.assertEqual((pats[0]["momentKind"], pats[0]["skus"]), ("gajian", ["Rani 1 TA", "Milky Apple"]))
        self.assertEqual(self.pdca.proposals(), [])
        self.assertEqual(asyncio.run(self.pdca.refresh()), [])               # final results are not redone

    def test_sick_outlet_makes_proposal_and_bos_accepts(self):
        self.seed(sick_b=True)
        asyncio.run(self.pdca.refresh())
        r = self.camp("PLN-T-K01")["pdca"]
        self.assertFalse(r["success"])
        self.assertEqual(r["sickOutlets"], [B])
        sick = next(o for o in r["outlets"] if o["outlet"] == B)
        self.assertLess(sick["changePct"], -5)
        self.assertEqual(sick["achievementPct"], 0.0)
        props = self.pdca.proposals()
        p = next(x for x in props if x["kind"] == "outlet_focus")
        self.assertEqual((p["targetCampaign"], p["status"]), ("PLN-T-K02", "open"))
        self.assertIn(B, p["text"])

        async def go():
            await self.pdca.decide_proposal(p["id"], True)
            with self.assertRaises(ValueError):
                await self.pdca.decide_proposal(p["id"], False)              # already decided
        asyncio.run(go())
        c2 = self.camp("PLN-T-K02")
        self.assertEqual((c2["objective"], c2["outlets"]["list"]), ("reactivation", [B]))
        self.assertEqual(c2["status"], "menunggu_bos")                       # back through Finance, Bos decides again
        self.assertIsNone(c2.get("decision"))
        self.assertTrue(any("Dirombak setelah PDCA" in x for x in c2["rationale"]))
        self.assertEqual(len(c2["finance"]["targets"]["outlets"]), 1)

    def test_missing_sales_is_a_data_request(self):
        self.seed(with_sales=False)
        st = asyncio.run(self.rd.refresh("t"))
        c = self.camp("PLN-T-K01")
        self.assertEqual(c["status"], "disetujui")
        self.assertEqual(c["pdca"]["status"], "menunggu_data")
        req = next(x for x in st["requests"] if x["id"] == "PLN-T-K01:pdca")
        self.assertIn("15 Okt 2026 – 28 Okt 2026", req["text"])

    def test_standard_is_editable(self):
        self.seed(sick_b=True)
        self.pdca.set_standard({"outletDropPct": 50, "minAchievementPct": 0})
        res = asyncio.run(self.pdca.evaluate("PLN-T-K01"))
        self.assertEqual(res["sickOutlets"], [])
        with self.assertRaises(ValueError):
            self.pdca.set_standard({"outletDropPct": 5000})


class PatternReuseTest(ResearchBase):
    def test_strategy_follows_a_saved_pattern(self):
        self.store.set_setting("patterns", [{"id": "POLA-1", "campaignId": "X", "region": "Sumbar", "moment": "Tahun Baru 2026",
                                             "momentKind": "tahun-baru", "objective": "bonding",
                                             "skus": ["Combo 1", "Rani 1 TA"], "result": {"regionUpliftPct": 12, "achievementPct": 140}}])
        self.ready_sumbar()

        async def go():
            await self.rd.refresh("t")
            await self.rs.wait_idle()
        asyncio.run(go())
        ny = next(c for c in self.rs.plans()[0]["campaigns"] if c["momentKind"] == "tahun-baru")
        self.assertEqual(ny["objective"], "bonding")
        self.assertEqual([s["product"] for s in ny["skus"]], ["Combo 1", "Rani 1 TA"])
        self.assertTrue(any("Pola berhasil" in r and "POLA-1" in r for r in ny["rationale"]))


class SocialInsightTest(ResearchBase):
    def test_insight_export_is_shelved(self):
        csv = "Tanggal;Platform;Postingan;Reach;Impressions;Engagement;Clicks\n2026-10-23;Instagram;Promo gajian;1200;3000;150;40\n"
        self.ingest("I", "insight.csv", csv.encode())
        src = self.store.get_source("I")
        self.assertEqual(src["classification"][0]["type"], "social_insight")
        pdca = Pdca(self.store, None, self.rs, self.rd, None)
        csv_conn = next(c for c in pdca.connectors() if c["id"] == "csv")
        self.assertEqual((csv_conn["rows"], csv_conn["status"]), (1, "aktif"))
        self.assertEqual(next(c for c in pdca.connectors() if c["id"] == "meta")["status"], "belum dikonfigurasi")


if __name__ == "__main__":
    unittest.main()
