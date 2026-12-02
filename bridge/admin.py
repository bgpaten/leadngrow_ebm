"""Reset untuk demo — kembali ke nol tanpa kehilangan pengaturan.

Dua tingkat (hanya Bos):
  kerja   hasil kerja tim dihapus: sinyal, laporan wilayah, program & materinya, kampanye lama, chat Tanya Tim,
          profil wilayah, riset kompetitor, log kejadian. Arsip data & sambungan Google tetap — tim bisa langsung
          bekerja lagi dari nol dengan data yang sama.
  total   seperti `kerja` + arsip data dikosongkan (semua rak, unggahan, data tarikan Google). Sambungan Google &
          pengaturan tetap, jadi tarikan berikutnya mengisi ulang arsip dari awal.
Selalu disimpan: pengaturan Bos (aturan analis, asumsi program, standar resto sehat, daftar kompetitor, pemetaan
outlet->wilayah, pemicu), gaya & contoh desain, sambungan Google.
Sebelum menghapus, database disalin utuh ke data/backups/ (bisa dipulihkan dengan menyalin balik saat bridge mati).
"""
from __future__ import annotations

import logging
import shutil
import sqlite3
import time
from pathlib import Path
from typing import Any

from .db import Store

log = logging.getLogger("bridge.admin")

WORK_TABLES = ("problem", "program", "casefile", "campaigns", "events", "research_plan", "competitor_watch",
               "competitor_finding")
WORK_SETTINGS = ("analystLastRun", "changeProposals", "competitorRuns", "healthRows", "healthSummary", "intel",
                 "patterns", "programPatterns", "programProposals", "regionProfiles", "teamChat", "triggerLog",
                 "triggerSeen", "dataRequests")
DATA_TABLES = ("uploads", "ingest_jobs", "source_rows", "master_region", "master_outlet", "master_product",
               "price_region", "price_channel", "recipe", "promo_form", "promo_package", "promo_target_summary",
               "promo_target", "promo_budget", "sales_stage", "sales_hourly", "sales_daily", "social_insight",
               "sales_cover", "pnl_outlet", "target_monthly", "stock_snapshot", "stock_move", "outlet_org",
               "item_variance", "pnl_line", "outlet_daily", "outlet_channel_daily", "product_month", "outlet_margin",
               "resto_file")
DATA_SETTINGS = ("googleDash", "googleFiles", "googleSyncLast", "hppNeeds", "readiness")
KEPT = ("casefileFocus", "analystRules", "competitors", "designStyle", "googleAuth", "googleClient", "googleSync", "outletRegion",
        "pdcaStandard", "programParams", "sickStandard", "triggerRules")


def backup(store: Store, folder: Path) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    dest = folder / f"{Path(store.path).stem}-sebelum-reset-{time.strftime('%Y%m%d-%H%M%S')}.db"
    out = sqlite3.connect(dest)
    try:
        with store._lock:
            store._conn.backup(out)
    finally:
        out.close()
    return dest


def counts(store: Store) -> dict[str, int]:
    """What a reset would remove — shown in the confirmation."""
    def n(table: str) -> int:
        try:
            return store._conn.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0]
        except sqlite3.OperationalError:
            return 0
    with store._lock:
        out = {"masalah": n("problem"), "laporanWilayah": n("casefile"), "program": n("program"),
               "kampanyeLama": n("campaigns"), "sumberData": n("sources")}
        out["barisArsip"] = sum(n(t) for t in DATA_TABLES if t not in ("uploads", "ingest_jobs"))
    return out


def reset(store: Store, scope: str, materials_dir: Path | None, uploads_dir: Path | None) -> dict[str, Any]:
    if scope not in ("kerja", "total"):
        raise ValueError("scope harus 'kerja' atau 'total'")
    tables = WORK_TABLES + (DATA_TABLES if scope == "total" else ())
    keys = WORK_SETTINGS + (DATA_SETTINGS if scope == "total" else ())
    removed: dict[str, int] = {}
    kept_files: set[str] = set()
    with store._lock, store._conn:
        for t in tables:
            try:
                removed[t] = store._conn.execute(f'DELETE FROM "{t}"').rowcount
            except sqlite3.OperationalError:
                continue                                   # table never created in this install
        store._conn.executemany("DELETE FROM settings WHERE key=?", [(k,) for k in keys])
        if scope == "total":                               # data sources go, design references stay
            import json
            rows = store._conn.execute("SELECT id, data FROM sources").fetchall()
            gone = 0
            for sid, body in rows:
                src = json.loads(body)
                if src.get("designRole"):
                    if src.get("path"):
                        kept_files.add(Path(src["path"]).name)
                    continue
                store._conn.execute("DELETE FROM sources WHERE id=?", (sid,))
                gone += 1
            removed["sources"] = gone
    if scope == "total":                                   # give the disk space back (hundreds of MB of rows)
        with store._lock:
            store._conn.execute("VACUUM")
    for folder, keep in ((materials_dir, set()), (uploads_dir if scope == "total" else None, kept_files)):
        if folder and folder.exists():
            for child in folder.iterdir():
                if child.name in keep:
                    continue
                shutil.rmtree(child, ignore_errors=True) if child.is_dir() else child.unlink(missing_ok=True)
    log.warning("reset %s: %s", scope, {k: v for k, v in removed.items() if v})
    return {"scope": scope, "removed": {k: v for k, v in removed.items() if v}, "kept": list(KEPT)}
