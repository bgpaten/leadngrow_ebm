"""M7 — Kebutuhan data: what the system needs from the company, with a live status from the archive (spec M7 §3.1b).

Shown in Pusat Data → Kecukupan so the Bos can forward it to the team. The status of each item is computed from the
shelves, never typed by hand: as soon as the data is uploaded the item turns green.
"""
from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from .db import Store
from .opsdata import TEMPLATES
from .research import parse_period

TEMPLATE_OF = {"pnl": "pnl", "target": "target", "stock": "stok", "stock_moves": "mutasi"}
SALES_TARGET_DAYS = 455      # Sep 2025 – Nov 2026: one year + the oldest promos' comparison periods


def _table_rows(store: Store, table: str) -> int:
    with store._lock:
        ok = store._conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone()
        return store._conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] if ok else 0


def data_needs(store: Store, readiness: Any = None, design: Any = None) -> dict[str, Any]:
    q = lambda sql, *a: store._conn.execute(sql, a).fetchall()  # noqa: E731
    with store._lock:
        lo, hi, days = q("SELECT MIN(date), MAX(date), COUNT(DISTINCT date) FROM sales_cover")[0]
        dates = {r[0] for r in q("SELECT DISTINCT date FROM sales_cover")}
        forms = q("SELECT title, region, period FROM promo_form")
        packages = q("SELECT COUNT(*) FROM promo_package")[0][0]
    # list_sources() takes the store lock itself (not re-entrant) — call it outside the block above
    sheets = [s for src in store.list_sources() for s in (src.get("sheets") or [])]
    rd = (readiness.cached() if readiness else {}) or {}
    unassigned = (rd.get("unassigned") or {}).get("count", 0)
    hpp = (store.get_setting("hppNeeds") or {}).get("regions") or {}
    hpp_missing = sum(r.get("count", 0) for r in hpp.values())
    hpp_menu = sum(r.get("menu", 0) for r in hpp.values())
    refs = len(design.refs()) if design else 0
    social = _table_rows(store, "social_insight")
    price_sheets = sorted({s.get("name", "").strip() for s in sheets
                           if s.get("name", "").strip().lower().startswith(("kenaikan", "harga baru"))})

    # which archived promos can be judged (sales for the promo period + an equal comparison period before it)
    judgeable = 0
    for _, _, period in forms:
        p = parse_period(period)
        if not p:
            continue
        n = (p[1] - p[0]).days + 1
        need = {(p[0] - timedelta(days=n) + timedelta(days=i)).isoformat() for i in range(2 * n)}
        if need and len(need & dates) >= 0.8 * len(need):
            judgeable += 1

    def item(no, key, label, prio, unlocks, status, detail, how):
        tpl = TEMPLATE_OF.get(key)
        return {"no": no, "key": key, "label": label, "priority": prio, "unlocks": unlocks, "status": status,
                "detail": detail, "how": how + (f" Template: {', '.join(TEMPLATES[tpl])}." if tpl else ""),
                "template": f"/bridge/templates/{tpl}.csv" if tpl else None}

    sales_status = "ada" if days >= 365 else "sebagian" if days else "belum"
    items = [
        item(1, "pnl", "PnL simulasi per outlet", "A", "Resto sakit dari omset, expense, COGS, net profit",
             "ada" if _table_rows(store, "pnl_outlet") else "belum",
             (f"{_table_rows(store, 'pnl_outlet')} baris PnL" if _table_rows(store, "pnl_outlet") else "belum ada di arsip"),
             "Contoh berkas + dokumentasi API. Kolom: outlet, periode, omset, COGS, expense per pos, net profit; 3–6 bulan."),
        item(2, "sick_standard", "Standar resto sakit (4 sisi)", "A", "Ambang resto sakit",
             "ada" if store.get_setting("sickStandard") else "belum",
             "ditetapkan Bos" if store.get_setting("sickStandard") else "belum ditetapkan — sementara memakai nilai awal",
             "Target omset, batas COGS %, batas expense %, margin bersih minimal."),
        item(3, "target", "Target bulanan per outlet/wilayah", "A", "Proyeksi omset akhir bulan",
             "ada" if _table_rows(store, "target_monthly") else "belum",
             (f"{_table_rows(store, 'target_monthly')} baris target" if _table_rows(store, "target_monthly") else "belum ada di arsip"),
             "Kolom: outlet (atau wilayah), bulan, target omset."),
        item(4, "sales", "Laporan penjualan produk (format WIT)", "A",
             "Tren, musim, omset turun, produk lemah, penilaian promo lama", sales_status,
             (f"{days} hari ({lo} – {hi}); butuh ±15 bulan (Sep 2025 – sekarang)" if days else "belum ada"),
             "Satu berkas per bulan, format sama dengan 'Penjualan Produk 01 November 2026'."),
        item(5, "stock", "Stok akhir resto & gudang", "A", "Stok menumpuk, transfer stok",
             "ada" if _table_rows(store, "stock_snapshot") else "belum",
             (f"{_table_rows(store, 'stock_snapshot')} baris stok" if _table_rows(store, "stock_snapshot") else "belum ada di arsip"),
             "Kolom: lokasi (resto/gudang), item, qty, satuan, nilai, tanggal, kedaluwarsa (bila ada); harian/mingguan."),
        item(6, "price_dates", "Tanggal berlaku kenaikan harga", "A", "Harga & HPP yang benar per periode",
             "belum", (f"daftar harga ada ({', '.join(price_sheets[:3])}{'…' if len(price_sheets) > 3 else ''}), tanggal berlakunya tidak"
                       if price_sheets else "belum ada"),
             "Tanggal mulai harga baru per wilayah (sheet Kenaikan / HARGA BARU)."),
        item(7, "outlets", "Master outlet lengkap", "A", "Pemetaan outlet ke wilayah, jam operasional",
             "sebagian" if rd.get("regions") else "belum",
             (f"{unassigned} outlet penjualan belum punya wilayah; jam operasional & status belum ada" if rd.get("regions")
              else "belum ada sheet Target"),
             "Kolom: outlet, wilayah, area, kota, jam buka–tutup, status, tanggal buka."),
        item(8, "stock_moves", "Mutasi stok (masuk, pakai, transfer, waste)", "B", "Program penghabis/transfer stok",
             "ada" if _table_rows(store, "stock_move") else "belum",
             (f"{_table_rows(store, 'stock_move')} baris mutasi" if _table_rows(store, "stock_move") else "belum ada di arsip"),
             "Kolom: lokasi, item, jenis mutasi, qty, tanggal."),
        item(9, "hpp", "HPP & harga per wilayah", "B", "Perhitungan Finance",
             "ada" if hpp_menu and not hpp_missing else "sebagian" if hpp_menu else "belum",
             f"{hpp_missing} dari {hpp_menu} menu terjual belum punya HPP" if hpp_menu else "menunggu laporan penjualan",
             "Unduh template di bagian Kebutuhan HPP & harga, isi, unggah kembali."),
        item(10, "promo_history", "Riwayat program/promo + hasilnya", "B", "Pola program yang berhasil",
             "ada" if forms and judgeable == len(forms) else "sebagian" if forms else "belum",
             (f"{len(forms)} formulir promo; {judgeable} bisa dinilai dengan penjualan yang ada" if forms else "belum ada"),
             "Formulir promo lama + laporan penjualan periode promo (lihat no. 4)."),
        item(11, "calc_examples", "Contoh perhitungan per jenis program", "B", "Finance meniru metode perusahaan",
             "sebagian" if packages else "belum",
             ("promo paket ✓ (" + str(packages) + " paket); event, transfer stok, KOL/iklan, platform online belum"
              if packages else "belum ada"),
             "Contoh hitungan event, biaya kirim transfer stok, rate card KOL/iklan, komisi & biaya promo GoFood/Grab/Shopee."),
        item(12, "program_rules", "Aturan program", "B", "Kelayakan biaya program", "belum", "belum ditetapkan",
             "Batas biaya per program, waktu persiapan minimal, pelaksana tiap jenis program."),
        item(13, "competitors", "Daftar kompetitor per wilayah", "B", "Riset kompetitor terarah",
             "ada" if store.get_setting("competitors") else "sebagian",
             "diubah tim" if store.get_setting("competitors") else "daftar awal (Sabana, D'Kriuk, McDonald's, KFC); Scout menambah sendiri",
             "Nama kompetitor per kota + akun IG/GoFood resmi D'Besto."),
        item(14, "report_formats", "Contoh format laporan perusahaan", "C", "Laporan PDF/Excel seperti format perusahaan",
             "sebagian" if forms else "belum", "formulir pengajuan promo ✓; format jenis program lain belum" if forms else "belum ada",
             "Formulir pengajuan per jenis program, laporan bulanan resto, laporan PnL."),
        item(15, "design", "Contoh desain & logo", "C", "Banner/poster sesuai gaya perusahaan",
             "ada" if refs else "belum", f"{refs} referensi" if refs else "belum ada", "Unggah di Studio Desain (easel)."),
        item(16, "social", "Ekspor insight media sosial", "C", "Engagement di PDCA", "ada" if social else "belum",
             f"{social} baris" if social else "belum ada", "Ekspor CSV/XLSX Meta/TikTok: tanggal, platform, reach, impressions, engagement."),
    ]
    open_ = [i for i in items if i["status"] != "ada"]
    return {"items": items, "open": len(open_), "openA": sum(1 for i in open_ if i["priority"] == "A"),
            "asOf": date.today().isoformat()}
