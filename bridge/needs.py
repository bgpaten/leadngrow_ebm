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
        try:
            slo, shi, sdays = q("SELECT MIN(date), MAX(date), COUNT(DISTINCT date) FROM outlet_daily WHERE omset_wit > 0")[0]
        except Exception:  # noqa: BLE001 — shelves not created in this process
            slo, shi, sdays = None, None, 0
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

    sales_status = "ada" if days >= 365 else "sebagian" if days or sdays else "belum"
    omset_status = "ada" if sdays >= 300 or days >= 365 else "sebagian" if sdays or days else "belum"
    items = [
        item(1, "pnl", "PnL simulasi per outlet", "A", "Resto sakit dari omset, expense, COGS, net profit",
             "ada" if _table_rows(store, "pnl_outlet") else "belum",
             (f"{_table_rows(store, 'pnl_outlet')} baris PnL" if _table_rows(store, "pnl_outlet") else "belum ada di arsip"),
             "Hubungkan Google Sheets di Pusat Data dan isi link 'REKAP SIMULASI ALL RESTO' — rekap & file tiap resto "
             "ditarik berkala (hanya baca). Alternatif: unduh .xlsx lalu unggah."),
        item(2, "sick_standard", "Standar resto sehat (zona, poin, bobot)", "A", "Status SEHAT / KURANG / TIDAK SEHAT",
             "ada", "diubah Bos (awal: standar perusahaan)" if store.get_setting("sickStandard")
             else "standar perusahaan (sheet STATUS): bobot omset 40, COGS 30, biaya 15, profit 15; SEHAT ≥ 75%",
             "Bila standar perusahaan berubah, ubah di tab Masalah → Standar resto sehat."),
        item(2.5, "area_cover", "Resto → SPV → ACM", "A", "Masalah & prioritas per ACM",
             "ada" if _table_rows(store, "outlet_org") else "belum",
             (f"{_table_rows(store, 'outlet_org')} resto" if _table_rows(store, "outlet_org") else "belum ada di arsip"),
             "Ikut terbaca dari DATA RESTO / DATABASE AREA COVER (kolom RESTO, SPV, ACM)."),
        item(3, "target", "Target bulanan per outlet/wilayah", "A", "Proyeksi omset akhir bulan",
             "ada" if _table_rows(store, "target_monthly") else "belum",
             (f"{_table_rows(store, 'target_monthly')} resto/wilayah punya target" if _table_rows(store, "target_monthly")
              else "belum ada — kolom TARGET OMSET PER BULAN di file resto masih kosong"),
             "Isi TARGET OMSET PER BULAN di sheet INPUT OMSET (RESTO) tiap file resto — otomatis terbaca. Tanpa target, "
             "sistem tetap jalan (resto sakit & omset turun), hanya proyeksi capaian target yang tidak dihitung."),
        item(3.5, "omset_daily", "Omset & transaksi harian per resto (setahun)", "A",
             "Tren, musim, omset turun, proyeksi akhir bulan, pengawalan program", omset_status,
             (f"{sdays} hari dari sheet ({slo} – {shi})" if sdays else "belum ada") + (f"; {days} hari dari WIT" if days else ""),
             "Otomatis dari dashboard SEARCHING BAR APC/TC (Google Sheets)."),
        item(4, "sales", "Laporan penjualan produk harian (format WIT)", "B",
             "Diagnosis per produk, jam & kanal; produk lemah; penilaian promo lama", sales_status,
             (f"{days} hari ({lo} – {hi})" if days else "belum ada")
             + ("; ringkasan produk per bulan ada dari dashboard margin" if _table_rows(store, "product_month") else ""),
             "Ekspor WIT harian (dengan TanggalTransaksi & Kasir). Tanpa ini sistem tetap jalan memakai omset harian & "
             "ringkasan produk bulanan dari sheet; yang hilang hanya penyebab per produk/jam."),
        item(5, "stock", "Stok resto (stok opname harian)", "A", "Stok menumpuk, transfer antar-resto",
             "ada" if _table_rows(store, "stock_snapshot") else "belum",
             (f"{_table_rows(store, 'stock_snapshot')} baris stok" if _table_rows(store, "stock_snapshot") else "belum ada di arsip"),
             "Otomatis dari file PnL simulasi tiap resto (sheet INPUT DATA SO) setelah Google Sheets dihubungkan di "
             "Pusat Data. Perusahaan belum punya stok gudang utama — tidak diperlukan; transfer dihitung antar-resto."),
        item(6, "price_dates", "Tanggal berlaku kenaikan harga", "A", "Harga & HPP yang benar per periode",
             "belum", (f"daftar harga ada ({', '.join(price_sheets[:3])}{'…' if len(price_sheets) > 3 else ''}), tanggal berlakunya tidak"
                       if price_sheets else "belum ada"),
             "Tanggal mulai harga baru per wilayah (sheet Kenaikan / HARGA BARU)."),
        item(7, "outlets", "Master outlet lengkap", "A", "Pemetaan outlet ke wilayah, jam operasional",
             "sebagian" if rd.get("regions") else "belum",
             (f"{unassigned} outlet penjualan belum punya wilayah; jam operasional & status belum ada" if rd.get("regions")
              else "belum ada sheet Target"),
             "Kolom: outlet, wilayah, area, kota, jam buka–tutup, status, tanggal buka."),
        item(8, "stock_moves", "Order masuk & pemakaian BOM per resto", "B", "Hari persediaan, program penghabis/transfer stok",
             "ada" if _table_rows(store, "stock_move") else "belum",
             (f"{_table_rows(store, 'stock_move')} baris mutasi" if _table_rows(store, "stock_move") else "belum ada di arsip"),
             "Otomatis dari file resto (INPUT ORDER & INPUT DATA BOM) lewat Google Sheets."),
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
    for n, i in enumerate(items, start=1):
        i["no"] = n
    open_ = [i for i in items if i["status"] != "ada"]
    return {"items": items, "open": len(open_), "openA": sum(1 for i in open_ if i["priority"] == "A"),
            "asOf": date.today().isoformat()}
