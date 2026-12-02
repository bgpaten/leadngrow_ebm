"""M7c — Katalog program: setiap masalah aktif mendapat 1–3 alternatif program, lengkap dengan target, aksi, biaya,
proyeksi, dan kelayakan (spec M7 §6).

Every number in a program says where it comes from:
  "arsip"   taken from company data (budget sheets → poster/spanduk/KOL prices, promo forms → customer saving %,
            price list → gross margin, PnL → COGS %, the problem's own evidence → baseline)
  "pola"    a past program of the same kind that met its goal (M6e patterns) — once results exist
  "asumsi"  a starting value the Bos can change (setting `programParams`) — clearly marked in the report
Programs are suggestions until the Bos picks one per problem ("dipilih"); execution & tracking come in M7f.
"""
from __future__ import annotations

import hashlib
import json
import logging
import sqlite3
import statistics
import time
from datetime import date, timedelta
from typing import Any, Awaitable, Callable

from . import gaps
from .db import Store

log = logging.getLogger("bridge.programs")
Emit = Callable[[dict[str, Any]], Awaitable[None]]

SCHEMA = """
CREATE TABLE IF NOT EXISTS program (id TEXT PRIMARY KEY, problem_id TEXT, kind TEXT, status TEXT, created_at REAL, body TEXT);
CREATE INDEX IF NOT EXISTS ix_program_problem ON program(problem_id, status);
"""
DEFAULT_PARAMS = {
    "leadDays": 3, "maxCostSharePct": 50,
    "promoDays": 14, "promoUpliftPct": 8,
    "eventDays": 3, "eventUpliftPct": 15, "eventAfterDays": 14, "eventAfterUpliftPct": 3, "eventCostRp": 2_000_000,
    "localDays": 14, "localUpliftPct": 5,
    "onlineDays": 14, "onlineUpliftPct": 15, "onlineCofundPct": 10, "onlineAdsRp": 500_000,
    "slowHourDays": 14, "slowHourUpliftPct": 20, "slowHourSharePct": 25, "slowHourDiscountPct": 15,
    "efficiencySavingPct": 5,
    "cogsCapturePct": 50, "cogsActionCostRp": 500_000,
    "stockDiscountPct": 20, "transferCostRp": 150_000,
    "grossMarginPct": 50,
}
PARAM_LABEL = {
    "promoUpliftPct": "Promo paket: kenaikan omset (%)", "eventUpliftPct": "Event: kenaikan omset saat event (%)",
    "eventCostRp": "Event: biaya per event (Rp)", "localUpliftPct": "Kampanye lokal: kenaikan omset (%)",
    "onlineUpliftPct": "Aktivasi online: kenaikan omset online (%)", "onlineCofundPct": "Aktivasi online: subsidi promo platform (%)",
    "onlineAdsRp": "Aktivasi online: iklan (Rp)", "slowHourUpliftPct": "Promo jam sepi: kenaikan omset jam itu (%)",
    "efficiencySavingPct": "Efisiensi: penghematan expense (%)", "cogsCapturePct": "Kontrol bahan: kelebihan COGS yang bisa ditekan (%)",
    "stockDiscountPct": "Penghabis stok: potongan (%)", "transferCostRp": "Transfer stok: biaya kirim per trip (Rp)",
    "maxCostSharePct": "Batas biaya: maks % dari tambahan laba kotor", "grossMarginPct": "Margin kotor bila data tidak ada (%)",
}
KIND = {
    "promo_paket": "Promo paket", "event_lokal": "Event / aktivasi lokal", "kampanye_lokal": "Kampanye lokal / KOL",
    "aktivasi_online": "Aktivasi kanal online", "promo_jam_sepi": "Promo jam sepi", "efisiensi_operasional": "Efisiensi operasional",
    "kontrol_bahan": "Kontrol bahan (COGS)", "penghabis_stok": "Menu / paket penghabis stok", "transfer_stok": "Transfer stok",
}
OPEN = {"usulan"}
RUNNING = {"dipilih", "berjalan", "melenceng"}       # a problem with one of these gets no new suggestions
BAND_HOURS = {"pagi": "sebelum 11.00", "siang": "11.00–15.00", "sore": "15.00–18.00", "malam": "setelah 18.00"}


def rp(v: float) -> str:
    return "Rp" + f"{round(v):,}".replace(",", ".")


def pid(problem_id: str, kind: str) -> str:
    return "PRG-" + hashlib.sha1(f"{problem_id}|{kind}".encode()).hexdigest()[:8].upper()


class Programs:
    def __init__(self, store: Store, emit: Emit, readiness: Any = None, finance: Any = None):
        self.store = store
        self.emit = emit
        self.readiness = readiness
        self.finance = finance
        self.competitors: Any = None
        self.tracker: Any = None      # M7f: proposals & patterns live there
        self.executor: Any = None     # persiapan eksekusi after a pick
        self.today: Callable[[], date] = date.today
        with store._lock, store._conn:
            store._conn.executescript(SCHEMA)

    # ------------------------------------------------------------ settings
    def params(self) -> dict[str, float]:
        return {**DEFAULT_PARAMS, **(self.store.get_setting("programParams") or {})}

    def set_params(self, patch: dict[str, Any]) -> dict[str, float]:
        cur = self.params()
        for k, v in patch.items():
            if k in DEFAULT_PARAMS and v is not None:
                if not 0 <= float(v) <= 1_000_000_000:
                    raise ValueError(f"{k} di luar rentang")
                cur[k] = float(v)
        self.store.set_setting("programParams", cur)
        return cur

    def _edited(self) -> set[str]:
        return set((self.store.get_setting("programParams") or {}).keys())

    # ------------------------------------------------------------ queries
    def list_programs(self, include_old: bool = False) -> list[dict[str, Any]]:
        with self.store._lock:
            rows = self.store._conn.execute("SELECT body FROM program" + ("" if include_old else " WHERE status != 'kedaluwarsa'")).fetchall()
        return sorted((json.loads(r[0]) for r in rows), key=lambda p: (p["problemId"], p["rank"]))

    def get(self, program_id: str) -> dict[str, Any] | None:
        with self.store._lock:
            r = self.store._conn.execute("SELECT body FROM program WHERE id=?", (program_id,)).fetchone()
        return json.loads(r[0]) if r else None

    def state(self) -> dict[str, Any]:
        st = {"programs": self.list_programs(), "params": self.params(), "paramLabels": PARAM_LABEL, "kinds": KIND}
        if self.tracker:
            st.update(self.tracker.state())
        return st

    def _pola(self, kind: str, region: str | None) -> tuple[float, str] | None:
        """Realised uplift of programs of this kind that reached their goal (same region first) — replaces the
        starting assumption once results exist. Patterns whose problem came back count less."""
        if not self.tracker:
            return None
        pats = [p for p in self.tracker.patterns() if p["kind"] == kind and p.get("upliftPct") is not None]
        if not pats:
            return None
        same = [p for p in pats if p.get("region") == region] or pats
        vals = sorted(p["upliftPct"] for p in same for _ in range(1 if p.get("relapses") else 2))
        med = vals[len(vals) // 2]
        relapse = sum(1 for p in same if p.get("relapses"))
        return max(0.0, med), (f"pola: {len(same)} program tercapai{f' ({relapse} kambuh)' if relapse else ''}")

    # ------------------------------------------------------- archive facts
    def _facts(self, region: str | None, outlet: str | None) -> dict[str, Any]:
        q = lambda sql, *a: self.store._conn.execute(sql, a).fetchall()  # noqa: E731
        P = self.params()
        with self.store._lock:
            budget = q("SELECT item, price, sheet, row_no, region FROM promo_budget WHERE price > 0 ORDER BY rowid DESC")
            margins = [m for (m,) in q("SELECT margin_pct FROM price_region WHERE region=? AND margin_pct BETWEEN 1 AND 95",
                                       region)] if region else []
            from .opsdata import short_name
            names = (outlet, short_name(outlet)) if outlet else ()
            pnl = q("SELECT cogs, omset FROM pnl_outlet WHERE outlet IN (?, ?) ORDER BY period_start DESC LIMIT 1",
                    *names) if outlet else []
            try:
                om = q("SELECT margin_pct, month FROM outlet_margin WHERE outlet=? AND channel='offline' AND margin_pct "
                       "BETWEEN 1 AND 95 ORDER BY month DESC LIMIT 1", short_name(outlet)) if outlet else []
            except sqlite3.OperationalError:
                om = []
            pk = q("SELECT items, promo_price FROM promo_package")
        unit: dict[str, tuple[float, str]] = {}
        for item, price, sheet, row, reg in budget:                 # region's own budget first, then any
            key = ("poster" if "poster" in item.lower() else "spanduk" if "spanduk" in item.lower()
                   else "xbanner" if "banner" in item.lower() else "kol" if any(x in item.lower() for x in ("kol", "vlog", "influ")) else None)
            if key and (key not in unit or (reg == region and not unit[key][1].endswith(f"[{region}]"))):
                unit[key] = (price, f"arsip: {sheet} baris {row} [{reg}]")
        # gross margin: sales margin of the outlet (company dashboard) > PnL of the outlet > region price list > assumption
        if om:
            gm, gm_src = om[0][0], f"arsip: margin penjualan offline {om[0][1]} (dashboard margin)"
        elif pnl and pnl[0][0] is not None and pnl[0][1]:
            gm, gm_src = 100 - pnl[0][0] / pnl[0][1] * 100, "arsip: PnL outlet (1 − COGS/omset)"
        elif margins:
            gm, gm_src = statistics.median(margins), f"arsip: median margin {len(margins)} menu wilayah {region}"
        else:
            gm, gm_src = P["grossMarginPct"], "asumsi"
        savings = []
        for items, price in pk:
            normal = sum((i.get("price_inc") or 0) for i in json.loads(items or "[]"))
            if normal and price:
                savings.append((normal - price) / normal * 100)
        disc = (statistics.median(savings), f"arsip: median hemat pelanggan {len(savings)} paket promo") if savings else (12.0, "asumsi")
        outlets = 1
        if region and not outlet and self.readiness:
            r = next((x for x in (self.readiness.cached().get("regions") or []) if x["region"] == region), None)
            outlets = max(1, (r or {}).get("salesOutlets") or (r or {}).get("outlets") or 1)
        return {"unit": unit, "gm": gm, "gmSrc": gm_src, "disc": disc, "outlets": outlets}

    # ------------------------------------------------------------ generate
    def candidates(self, p: dict[str, Any]) -> list[str]:
        k, d, e = p["kind"], p.get("diagnosis") or {}, p.get("evidence") or {}
        if k == "omset_turun":
            out = ["kampanye_lokal", "event_lokal"] if d.get("mainCause") != "nilai per transaksi" else ["promo_paket"]
            hours = d.get("hours") or []
            if hours and (hours[0].get("changePct") or 0) <= -20:
                out.append("promo_jam_sepi")
            chans = d.get("channels") or []
            if any("food" in c["channel"].lower() and (c.get("changePct") or 0) <= -15 for c in chans):
                out.append("aktivasi_online")
            if p["scope"].startswith("wilayah"):
                out = ["promo_paket", "aktivasi_online", "kampanye_lokal"]
            return list(dict.fromkeys(out + ["promo_paket"]))
        if k == "online_turun":
            return ["aktivasi_online", "promo_paket"]
        if k == "produk_lemah":
            return ["promo_paket", "kampanye_lokal"]
        if k == "produk_baru":
            return ["event_lokal", "promo_paket"]
        if k == "resto_sakit":
            sides = set(d.get("sides") or [])
            only_net = sides == {"net"}          # loss without a single side out of standard: look at all levers
            out = []
            if "omset" in sides or only_net:
                out += ["promo_paket", "kampanye_lokal"]
            if "expense" in sides or only_net:
                out.append("efisiensi_operasional")
            if "cogs" in sides or only_net:
                out.append("kontrol_bahan")
            if "net" in sides and "promo_paket" not in out:
                out.append("promo_paket")            # a loss: more margin from extra sales also helps
            return out or ["promo_paket"]
        if k == "target_bulanan":
            return ["promo_paket", "aktivasi_online", "event_lokal"]
        if k == "ancaman_kompetitor":
            return ["promo_paket", "kampanye_lokal", "aktivasi_online"]
        if k == "stok_menumpuk":
            return ["penghabis_stok", "transfer_stok"]      # sell it through a package, or move it where it is used
        if k == "usulan_chat":                             # M10: an idea from Tanya Tim — Strategi shapes it, catalog = backup
            return ["promo_paket", "kampanye_lokal", "aktivasi_online", "event_lokal"]
        if k == "peluang_momen":                           # M9: ride the moment (Natal in Manado, Ramadan elsewhere…)
            return (["promo_paket", "aktivasi_online", "event_lokal"] if e.get("objective") != "bonding"
                    else ["promo_paket", "event_lokal", "aktivasi_online"])
        return []

    def build(self, p: dict[str, Any], kind: str) -> dict[str, Any]:
        P = self.params()
        edited = self._edited()
        src = lambda key: "diubah Bos" if key in edited else "asumsi"  # noqa: E731
        e, d = p.get("evidence") or {}, p.get("diagnosis") or {}
        outlet = e.get("outlet") or (e.get("scope") if e.get("scopeType") == "outlet" else None)
        F = self._facts(p.get("region"), outlet)
        gm = F["gm"]
        assumptions: list[dict[str, str]] = [{"text": f"Margin kotor {gm:.0f}%", "source": F["gmSrc"]}]
        cost: list[dict[str, Any]] = []
        actions: list[str] = []
        start = self.today() + timedelta(days=int(P["leadDays"]))

        # baseline per day (omset) + the goal from the problem's own numbers
        if p["kind"] == "resto_sakit":
            base = next((s["value"] for s in e.get("sides", []) if s["side"] == "omset"), 0) or 0   # omset per hari
        elif p["kind"] == "target_bulanan":
            base = e.get("currentDaily") or 0
        elif p["kind"] == "produk_baru":
            base = e.get("regionDaily") or 0
        elif p["kind"] in ("ancaman_kompetitor", "peluang_momen", "usulan_chat"):
            base = self._region_daily(p.get("region"))
        else:
            base = e.get("avgDaily") or 0
        goal = self._goal(p, base)

        def add_cost(label: str, qty: float, unit_key: str | None, fallback: float, source_key: str | None = None) -> None:
            price, s = (F["unit"][unit_key] if unit_key and unit_key in F["unit"] else
                        (fallback, src(source_key) if source_key else "asumsi"))
            cost.append({"item": label, "qty": qty, "unitPrice": round(price), "total": round(qty * price), "source": s})

        n_out = F["outlets"] if not outlet else 1
        extra_omset, saving, days = 0.0, 0.0, 14
        online_base = base
        margin = gm
        if kind == "promo_paket":
            days = int(P["promoDays"])
            disc, dsrc = F["disc"]
            pola = self._pola(kind, p.get("region"))
            up, up_src = (pola if pola else (P["promoUpliftPct"], src("promoUpliftPct")))
            extra_omset = base * up / 100 * days
            margin = gm - disc
            assumptions += [{"text": f"Kenaikan omset {up:g}% selama {days} hari", "source": up_src},
                            {"text": f"Potongan untuk pelanggan ±{disc:.1f}% (metode potong 30% margin)", "source": dsrc}]
            add_cost("Poster A4", 3 * n_out, "poster", 5000)
            add_cost("Spanduk", n_out, "spanduk", 175000)
            skus = [x["product"] for x in d.get("products", [])][:2] or ([e["product"]] if e.get("product") else [])
            actions = [f"Paket {(' + '.join(skus)) if skus else 'dari produk terlaris'} dengan harga metode perusahaan (Finance)",
                       "Pasang poster & spanduk di outlet", "Umumkan di Instagram & WhatsApp pelanggan"]
        elif kind == "event_lokal":
            days = int(P["eventDays"])
            up, after, aup = P["eventUpliftPct"], int(P["eventAfterDays"]), P["eventAfterUpliftPct"]
            extra_omset = base * (up / 100 * days + aup / 100 * after)
            assumptions += [{"text": f"Kenaikan {up:g}% saat event ({days} hari) dan {aup:g}% selama {after} hari sesudahnya",
                             "source": src("eventUpliftPct")}]
            add_cost("Biaya event (tempat, hadiah, tenaga)", n_out, None, P["eventCostRp"], "eventCostRp")
            add_cost("Poster A4", 5 * n_out, "poster", 5000)
            actions = ["Event di outlet (lomba makan / sampling produk / hiburan) akhir pekan",
                       "Undang komunitas & sekolah/kantor sekitar", "Liputan media sosial selama event"]
            days = days + after
        elif kind == "kampanye_lokal":
            days = int(P["localDays"])
            pola = self._pola(kind, p.get("region"))
            up, up_src = (pola if pola else (P["localUpliftPct"], src("localUpliftPct")))
            extra_omset = base * up / 100 * days
            assumptions += [{"text": f"Kenaikan omset {up:g}% selama {days} hari", "source": up_src}]
            add_cost("KOL / food vlogger lokal", 1, "kol", 1_500_000)
            add_cost("Poster A4 sekitar outlet", 10 * n_out, "poster", 5000)
            actions = ["KOL/food vlogger lokal mengulas outlet", "Sebar poster di radius 2 km (kampus, kantor, perumahan)",
                       "Iklan Instagram tertarget lokasi"]
        elif kind == "aktivasi_online":
            days = int(P["onlineDays"])
            online = next((c["avgDaily"] for c in d.get("channels", []) if "food" in c["channel"].lower()), None)
            online_base = online if online is not None else (base if p["kind"] == "online_turun" else base * 0.25)
            up = P["onlineUpliftPct"]
            extra_omset = online_base * up / 100 * days
            margin = gm - P["onlineCofundPct"]
            assumptions += [{"text": f"Omset online dasar {rp(online_base)}/hari", "source": "arsip: penjualan per kanal" if online is not None or p["kind"] == "online_turun" else "asumsi: 25% omset"},
                            {"text": f"Kenaikan {up:g}% omset online selama {days} hari", "source": src("onlineUpliftPct")},
                            {"text": f"Subsidi promo platform {P['onlineCofundPct']:g}% dari penjualan", "source": src("onlineCofundPct")}]
            add_cost("Iklan dalam aplikasi (GoFood/Grab/Shopee)", 1, None, P["onlineAdsRp"], "onlineAdsRp")
            actions = ["Aktifkan promo ongkir/diskon di GoFood, GrabFood, ShopeeFood", "Perbarui foto & deskripsi menu online",
                       "Iklan dalam aplikasi di jam makan"]
        elif kind == "promo_jam_sepi":
            days = int(P["slowHourDays"])
            band = (d.get("hours") or [{}])[0].get("band", "pagi")
            share, up = P["slowHourSharePct"], P["slowHourUpliftPct"]
            extra_omset = base * share / 100 * up / 100 * days
            margin = gm - P["slowHourDiscountPct"]
            assumptions += [{"text": f"Jam {band} ≈ {share:g}% omset harian", "source": src("slowHourSharePct")},
                            {"text": f"Kenaikan {up:g}% omset jam {band}, potongan {P['slowHourDiscountPct']:g}%", "source": src("slowHourUpliftPct")}]
            add_cost("Poster A4 jam promo", 3 * n_out, "poster", 5000)
            actions = [f"Promo khusus jam {band} ({BAND_HOURS.get(band, band)}) — jam yang paling turun",
                       "Info di kasir & Instagram story harian"]
        elif kind == "efisiensi_operasional":
            exp = next((s.get("amount") for s in e.get("sides", []) if s["side"] == "expense"), 0) or 0
            months = max(1, (date.fromisoformat(e.get("to", start.isoformat())) - date.fromisoformat(e.get("from", start.isoformat()))).days + 1) / 30
            days = 30
            saving = exp / months * P["efficiencySavingPct"] / 100
            assumptions += [{"text": f"Penghematan {P['efficiencySavingPct']:g}% expense/bulan", "source": src("efficiencySavingPct")},
                            {"text": f"Expense periode terakhir {rp(exp)}", "source": "arsip: PnL simulasi"}]
            actions = ["Tinjau jam operasional & jadwal shift pada jam sepi", "Cek pemakaian listrik/gas/air",
                       "Renegosiasi biaya terbesar pada PnL"]
        elif kind == "kontrol_bahan":
            side = next((s for s in e.get("sides", []) if s["side"] == "cogs"), None)
            goal_pct = side.get("goal", 70) if side else 70           # green zone starts below this COGS %
            omset = next((s.get("amount") for s in e.get("sides", []) if s["side"] == "omset"), 0) or 0
            months = max(1, (date.fromisoformat(e["to"]) - date.fromisoformat(e["from"])).days + 1) / 30 if e.get("to") else 1
            excess_pct = max(0.0, (side["value"] or 0) - goal_pct) if side else 0.0
            days = 30
            saving = omset / months * excess_pct / 100 * P["cogsCapturePct"] / 100
            add_cost("Pelatihan & audit waste", 1, None, P["cogsActionCostRp"], "cogsActionCostRp")
            assumptions += [{"text": f"COGS {side['value'] if side else '?'}% vs zona hijau < {goal_pct:g}%; "
                                     f"{P['cogsCapturePct']:g}% kelebihannya bisa ditekan",
                             "source": src("cogsCapturePct")}]
            var = e.get("variance") or []
            if var:
                assumptions.append({"text": f"Selisih bahan (over use) {rp(-(e.get('varianceTotal') or 0))}: "
                                            + ", ".join(f"{x['item']} {rp(-x['value'])}" for x in var[:3]),
                                    "source": "arsip: Lap Data Order & Data Stock resto"})
            actions = ([f"Telusuri selisih {x['item']} ({x['qty']:g} {x.get('unit') or ''}, {rp(-x['value'])})" for x in var[:3]]
                       + ["Audit waste & stok opname harian (INPUT DATA SO)", "Cek takaran resep vs BOM"]) if var else                 ["Audit waste & stok opname mingguan", "Cek takaran resep vs standar (BOM)", "Bandingkan harga bahan dengan pemasok lain"]
        elif kind in ("penghabis_stok", "transfer_stok"):
            items = (e.get("expiring") or []) + (e.get("items") or [])
            value = sum((x.get("value") or 0) for x in items)
            days = 14
            if kind == "penghabis_stok":
                disc = P["stockDiscountPct"]
                saving = value * (1 - disc / 100) * 0.5          # half of the excess sold at a discount instead of wasted/idle
                assumptions += [{"text": f"Potongan {disc:g}%; separuh kelebihan stok terjual lewat paket", "source": src("stockDiscountPct")}]
                add_cost("Poster menu penghabis stok", 3, "poster", 5000)
                actions = [f"Menu/paket yang memakai {', '.join(x['item'] for x in items[:3])}", "Promo terbatas waktu sebelum kedaluwarsa"]
            else:
                rec = e.get("recipients") or []
                moved = sum((r.get("value") or 0) for r in rec)
                saving = (sum((x.get("value") or 0) for x in (e.get("expiring") or []))
                          or (moved * 0.3 if rec else value * 0.3))
                trips = max(1, len({r["to"] for r in rec}))
                add_cost("Biaya kirim antar-resto", trips, None, P["transferCostRp"], "transferCostRp")
                if rec:
                    assumptions += [{"text": f"{len(rec)} kiriman ke resto sekota yang stoknya < 7 hari (nilai {rp(moved)}); "
                                             "30% nilainya = order yang tidak perlu dibeli + risiko rusak yang hilang",
                                     "source": "arsip: stok SO & BOM resto"}]
                    actions = [f"Kirim {r['qty']:g} {r.get('unit') or ''} {r['item']} ke {r['to']} (stok di sana {r['toDaysOfSupply']:g} hari)"
                               for r in rec[:5]] + ["Catat sebagai transfer di INPUT ORDER kedua resto"]
                else:
                    assumptions += [{"text": "Belum ada resto sekota yang kekurangan bahan ini; 30% nilai kelebihan", "source": "asumsi"}]
                    actions = ["Tawarkan kelebihan stok ke resto sekota lewat SPV/ACM", "Catat sebagai transfer di INPUT ORDER"]
        if kind in ("event_lokal", "aktivasi_online", "promo_jam_sepi"):
            pola = self._pola(kind, p.get("region"))      # M7f: realised result of past programs of this kind
            if pola:
                up, up_src = pola
                ref = online_base if kind == "aktivasi_online" else base
                extra_omset = ref * up / 100 * days
                assumptions = [a for a in assumptions if not a["text"].startswith("Kenaikan")]
                assumptions.append({"text": f"Kenaikan rata-rata {up:g}% selama {days} hari (hasil program sejenis)", "source": up_src})
        if p["kind"] == "peluang_momen" and e.get("date"):   # the program runs on the moment itself, not "as soon as possible"
            m0 = date.fromisoformat(e["date"])
            if m0 > start:
                start = m0
            mdays = max(1, int(e.get("days") or days))
            if kind != "event_lokal":
                extra_omset = extra_omset / days * mdays if days else extra_omset
                days = mdays
            assumptions.append({"text": f"Momen {e.get('moment')} {e['date']} ({mdays} hari)"
                                        + (f"; kekuatan di {p.get('region')} ×{e['factor']['value']:g}" if (e.get('factor') or {}).get('value', 1) != 1 else ""),
                                "source": (e.get("factor") or {}).get("source") or "kalender umum"})
        extra_gp = extra_omset * max(0.0, margin) / 100
        total_cost = sum(c["total"] for c in cost)
        benefit = extra_gp + saving
        net = benefit - total_cost
        flags = []
        if total_cost > P["maxCostSharePct"] / 100 * benefit:
            flags.append(f"biaya {rp(total_cost)} > {P['maxCostSharePct']:g}% dari manfaat {rp(benefit)}")
        if base <= 0 and extra_omset == 0 and saving == 0:
            flags.append("data dasar kurang untuk memproyeksikan hasil")
        per_day = benefit / days if days else 0
        end = start + timedelta(days=days - 1)
        comp = self._competitor_context(p.get("region"), e)
        if comp:
            actions = actions + [f"Bandingkan dengan kompetitor: {comp[0]['competitor']} — {comp[0]['item']}"
                                 + (f" {rp(comp[0]['price'])}" if comp[0].get("price") else "")
                                 + (f" ({comp[0]['promo']})" if comp[0].get("promo") else "")]
        title = f"{KIND[kind]} · {e.get('outlet') or e.get('location') or e.get('product') or p.get('region') or ''}".strip(" ·")
        return {
            "id": pid(p["id"], kind), "problemId": p["id"], "problemTitle": p["title"], "kind": kind, "kindLabel": KIND[kind],
            "title": title, "region": p.get("region"), "status": "usulan", "rank": 0, "createdAt": time.time(),
            "goal": goal, "actions": actions, "start": start.isoformat(), "end": end.isoformat(), "durationDays": days,
            "cost": {"items": cost, "total": round(total_cost)},
            "projection": {"baselineDaily": round(base), "extraOmset": round(extra_omset), "marginPct": round(margin, 1),
                           "extraGrossProfit": round(extra_gp), "saving": round(saving), "benefit": round(benefit),
                           "net": round(net), "roiPct": round(net / total_cost * 100) if total_cost else None,
                           "breakEvenDays": round(total_cost / per_day, 1) if per_day > 0 and total_cost else None},
            "feasible": not flags, "flags": flags, "assumptions": assumptions, "competitors": comp,
            "dataGaps": gaps.program(assumptions, cost),
        }

    def _region_daily(self, region: str | None) -> float:
        if not region or not self.readiness:
            return 0.0
        import sqlite3
        from pathlib import Path
        names = self.readiness.sales_outlets(region)
        if not names:
            return 0.0
        conn = sqlite3.connect(Path(self.store.path).resolve().as_uri() + "?mode=ro", uri=True, check_same_thread=False)
        try:
            ph = ",".join("?" * len(names))
            end = conn.execute(f"SELECT MAX(date) FROM omset_daily WHERE outlet IN ({ph})", names).fetchone()[0]
            if not end:
                return 0.0
            start = (date.fromisoformat(end) - timedelta(days=13)).isoformat()
            s, d = conn.execute(f"SELECT SUM(sales), COUNT(DISTINCT date) FROM omset_daily WHERE outlet IN ({ph}) AND date >= ?",
                                [*names, start]).fetchone()
            return (s or 0) / d if d else 0.0
        finally:
            conn.close()

    def _competitor_context(self, region: str | None, e: dict[str, Any]) -> list[dict[str, Any]]:
        """M7d: the region's latest competitor findings (with sources) shown next to the program."""
        if e.get("findings"):
            return e["findings"][:3]
        if not region or not self.competitors:
            return []
        fs = self.competitors.findings(region)
        prod = e.get("product")
        # the same product first (if the problem is about one), then active promos, then those that hit our products
        fs.sort(key=lambda f: (prod is not None and f.get("ourProduct") != prod, not f.get("promo"), not f.get("ourProduct")))
        return fs[:3]

    def _goal(self, p: dict[str, Any], base: float) -> dict[str, Any]:
        e, k = p.get("evidence") or {}, p["kind"]
        if k in ("omset_turun", "online_turun", "produk_lemah"):
            return {"metric": "omset per hari", "baseline": round(base), "target": e.get("avgDailyBefore"),
                    "text": f"kembali ke {rp(e.get('avgDailyBefore') or 0)}/hari (sebelum turun) dari {rp(base)}/hari"}
        if k == "produk_baru":
            tgt = (e.get("regionDaily") or 0) * 0.01
            return {"metric": "pangsa omset wilayah", "baseline": e.get("sharePct"), "target": 1.0,
                    "text": f"pangsa produk ≥ 1% omset wilayah (±{rp(tgt)}/hari)"}
        if k == "target_bulanan":
            return {"metric": "omset bulan ini", "baseline": e.get("projection"), "target": e.get("target"),
                    "text": f"menutup kekurangan target {e.get('month')}: {rp(e.get('neededDaily') or 0)}/hari di {e.get('daysLeft')} hari tersisa"}
        if k == "resto_sakit":
            bad = [s for s in e.get("sides", []) if s["bad"]]
            sehat = (e.get("standards") or {}).get("sehatPct", 75)
            return {"metric": "capaian poin", "baseline": e.get("score"), "target": sehat,
                    "text": f"capaian ≥ {sehat:g}% (SEHAT) dari {e.get('score', 0):g}%; sisi yang dikejar: "
                            + "; ".join(f"{s['label']} {s['standard']}" for s in bad)}
        if k == "usulan_chat":
            return {"metric": "omset per hari", "baseline": round(base), "target": round(base * 1.1),
                    "text": f"omset wilayah naik ≥10% selama program ({rp(base)} → {rp(base * 1.1)}/hari)"}
        if k == "peluang_momen":
            up = 10.0 * max(0.5, min(2.0, (e.get("factor") or {}).get("value") or 1.0))
            return {"metric": "omset per hari", "baseline": round(base), "target": round(base * (1 + up / 100)),
                    "text": f"omset wilayah naik ≥{up:g}% selama {e.get('moment')} ({rp(base)} → {rp(base * (1 + up / 100))}/hari)"}
        if k == "stok_menumpuk":
            return {"metric": "hari persediaan", "baseline": None, "target": e.get("limitDays"),
                    "text": f"persediaan ≤ {e.get('limitDays')} hari dan tidak ada yang kedaluwarsa"}
        return {"metric": "", "baseline": None, "target": None, "text": ""}

    # ------------------------------------------------------------- refresh
    def refresh(self, problems: list[dict[str, Any]]) -> dict[str, int]:
        """Regenerate suggestions for active problems (keeps Bos decisions); suggestions of solved problems expire."""
        with self.store._lock:
            rows = {r[0]: (r[1], r[2]) for r in self.store._conn.execute("SELECT id, problem_id, status FROM program").fetchall()}
        decided = {prob for prob, st in rows.values() if st in RUNNING}
        kinds_rejected: dict[str, set[str]] = {}
        with self.store._lock:
            for prob, kind in self.store._conn.execute("SELECT problem_id, kind FROM program WHERE status='ditolak'").fetchall():
                kinds_rejected.setdefault(prob, set()).add(kind)
        active = {p["id"]: p for p in problems if p["status"] == "aktif" and p["severity"] != "info"}
        made, expired = 0, 0
        new_rows: list[tuple] = []
        for prob_id, p in active.items():
            if prob_id in decided:
                continue
            try:
                progs = [self.build(p, k) for k in self.candidates(p) if k not in kinds_rejected.get(prob_id, set())]
                for prog in progs:                       # a finished/rejected program keeps its row: new id for the new round
                    n = 2
                    while prog["id"] in rows and rows[prog["id"]][1] not in OPEN:
                        prog["id"] = f"{pid(prob_id, prog['kind'])}-{n}"
                        n += 1
            except Exception:  # noqa: BLE001 — one odd problem must not stop the others
                log.exception("program build failed for %s", prob_id)
                continue
            useful = [x for x in progs if x["projection"]["benefit"] > 0]
            progs = useful or progs              # a program without any benefit is only shown when nothing else exists
            progs.sort(key=lambda x: (not x["feasible"], -x["projection"]["net"]))
            for i, prog in enumerate(progs[:3]):
                prog["rank"] = i + 1
                new_rows.append((prog["id"], prob_id, prog["kind"], "usulan", prog["createdAt"], json.dumps(prog, ensure_ascii=False)))
            made += len(progs[:3])
        with self.store._lock, self.store._conn:
            for prog_id, (prob, st) in rows.items():
                if st in OPEN and (prob in active and prob not in decided or prob not in active):
                    if prob in active:
                        self.store._conn.execute("DELETE FROM program WHERE id=?", (prog_id,))
                    else:
                        self.store._conn.execute(
                            "UPDATE program SET status='kedaluwarsa', body=json_set(body, '$.status', 'kedaluwarsa') WHERE id=?", (prog_id,))
                        expired += 1
            self.store._conn.executemany("INSERT OR REPLACE INTO program VALUES(?,?,?,?,?,?)", new_rows)
        return {"made": made, "expired": expired}

    async def decide(self, program_id: str, decision: str, notes: str = "", by: str = "Bos") -> dict[str, Any]:
        if decision not in ("choose", "reject"):
            raise ValueError("decision harus choose / reject")
        prog = self.get(program_id)
        if not prog:
            raise KeyError(program_id)
        if prog["status"] not in OPEN:
            raise ValueError(f"program sudah {prog['status']}")
        now = time.time()
        with self.store._lock, self.store._conn:
            def put(p: dict[str, Any]) -> None:
                self.store._conn.execute("UPDATE program SET status=?, body=? WHERE id=?",
                                         (p["status"], json.dumps(p, ensure_ascii=False), p["id"]))
            prog.update(status="dipilih" if decision == "choose" else "ditolak",
                        decision={"decision": decision, "notes": notes, "by": by, "at": now})
            put(prog)
            if decision == "choose":
                for (body,) in self.store._conn.execute("SELECT body FROM program WHERE problem_id=? AND id != ? AND status='usulan'",
                                                        (prog["problemId"], program_id)).fetchall():
                    sib = json.loads(body)
                    sib["status"] = "tidak dipilih"
                    put(sib)
        await self.emit({"type": "programs.updated", "programs": self.state()})
        await self.emit({"type": "log", "tone": "ok" if decision == "choose" else "info",
                         "text": f"bos  program {prog['title']} {'DIPILIH' if decision == 'choose' else 'ditolak'}"
                                 + (f" — {notes}" if notes else "")})
        if decision == "choose" and self.executor:
            self.executor.start(program_id)
        return prog
