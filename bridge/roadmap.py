"""M9 — Rencana Tahunan per wilayah (peta jalan, bukan antrean persetujuan).

Strategi menjaga rencana 12 bulan ke depan untuk setiap wilayah — atau sepanjang yang datanya cukup:
  * momen kalender yang sudah dibobot profil wilayah (Natal kuat di Manado, Ramadan kuat di wilayah mayoritas muslim,
    event lokal dari riset Scout / koreksi Bos), dengan tanggal mulai disiapkan (60 hari untuk momen besar, 21 hari
    untuk momen kecil) — saat itu Kalender menjalankan alur berkas wilayah secara otomatis;
  * program yang sudah diajukan / di-ACC / berjalan pada bulannya.
Panjang rencana mengikuti kecukupan data: riwayat penjualan ≥ 12 bulan -> 12 bulan; lebih pendek -> sepanjang
riwayatnya (minimal 3 bulan), dan Bos mendapat permintaan data riwayat yang kurang.
Bos tidak perlu meng-ACC rencana ini; ACC tetap per program di Laporan Wilayah.
"""
from __future__ import annotations

from datetime import date, timedelta
from typing import Any, Callable

from .readiness import MONTHS_ID

MAX_MONTHS = 12
MIN_MONTHS = 3
SHOWN = ("disusun", "diajukan", "dipilih", "berjalan", "melenceng", "tercapai", "tidak tercapai")


def month_key(d: date) -> str:
    return f"{d.year}-{d.month:02d}"


def add_months(d: date, n: int) -> date:
    y, m = divmod(d.month - 1 + n, 12)
    return date(d.year + y, m + 1, 1)


class Roadmap:
    def __init__(self, readiness: Any, profiles: Any, programs: Any, analyst: Any = None):
        self.readiness, self.profiles, self.programs, self.analyst = readiness, profiles, programs, analyst
        self.today: Callable[[], date] = date.today

    def horizon(self, region: str) -> tuple[int, dict[str, Any] | None]:
        """(months, data request or None) from how much sales history the region has."""
        r = next((x for x in (self.readiness.cached().get("regions") or []) if x["region"] == region), None) if self.readiness else None
        months = float((r or {}).get("months") or 0)
        if months >= MAX_MONTHS:
            return MAX_MONTHS, None
        n = max(MIN_MONTHS, int(months))
        miss = MAX_MONTHS - int(months)
        since = (r or {}).get("salesFrom")
        return n, {"what": f"Riwayat penjualan {region}: kurang {miss} bulan" + (f" (sebelum {since})" if since else ""),
                   "why": f"rencana baru bisa {n} bulan; dengan 12 bulan riwayat, musim tahunan wilayah ini terbaca "
                          "dan rencana jadi setahun penuh"}

    def region(self, region: str, progs: list[dict[str, Any]] | None = None) -> dict[str, Any]:
        t = self.today()
        months, need = self.horizon(region)
        end = add_months(date(t.year, t.month, 1), months)
        R = self.analyst.rules() if self.analyst else {"momentLeadBig": 60, "momentLeadSmall": 21, "momentBigWeight": 8,
                                                        "momentMinWeight": 5}
        cols = {month_key(add_months(date(t.year, t.month, 1), i)): {
            "key": month_key(add_months(date(t.year, t.month, 1), i)),
            "label": f"{MONTHS_ID[add_months(date(t.year, t.month, 1), i).month - 1]} {add_months(date(t.year, t.month, 1), i).year}",
            "moments": [], "programs": []} for i in range(months)}
        prof = self.profiles.get(region)
        for m in self.profiles.weighted_moments(region, t, end, prof):
            if m["kind"] == "gajian" or m["weight"] < R["momentMinWeight"]:
                continue
            big = m["weight"] >= R["momentBigWeight"]
            prep = m["start"] - timedelta(days=int(R["momentLeadBig"] if big else R["momentLeadSmall"]))
            col = cols.get(month_key(m["start"]))
            if col is not None:
                col["moments"].append({"label": m["label"], "start": m["start"].isoformat(), "end": m["end"].isoformat(),
                                       "weight": m["weight"], "big": big, "prepFrom": max(prep, t).isoformat(),
                                       "factor": m["factor"]["value"], "source": m["factor"]["source"],
                                       "reason": m["factor"]["reason"], "estimate": m["estimate"], "local": bool(m.get("local"))})
        for p in progs if progs is not None else self.programs.list_programs():
            if p.get("region") != region or p["status"] not in SHOWN:
                continue
            col = cols.get(p["start"][:7])
            if col is None and p["start"] < t.isoformat() <= p["end"]:
                col = cols.get(month_key(t))                  # running since before this month
            if col is not None:
                col["programs"].append({"id": p["id"], "title": p["title"], "status": p["status"], "start": p["start"],
                                        "end": p["end"], "casefileId": p.get("casefileId")})
        return {"region": region, "months": months, "from": t.isoformat(), "to": (end - timedelta(days=1)).isoformat(),
                "columns": list(cols.values()), "dataRequest": need,
                "profileStatus": prof.get("status"), "religion": ((prof.get("override") or {}).get("religion")
                                                                 or (prof.get("religion") or {}).get("majority"))}

    def state(self) -> dict[str, Any]:
        regions = sorted({r["region"] for r in (self.readiness.cached().get("regions") or [])}) if self.readiness else []
        progs = self.programs.list_programs()
        return {"regions": [self.region(r, progs) for r in regions], "asOf": self.today().isoformat()}
