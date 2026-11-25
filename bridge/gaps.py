"""Data gaps: the system always runs on the data it has; every problem and program also says which data would make it
more precise ("agar lebih optimal butuh data A / B"), so the Bos knows what to ask the team for.

Each gap: {"need": what data, "why": what it would improve, "how": where it would come from}.
"""
from __future__ import annotations

import sqlite3
from typing import Any

from .opsdata import short_name
from .readiness import okey


class Context:
    """What the archive holds, read once per Analyst scan."""

    def __init__(self, conn: sqlite3.Connection):
        q = lambda sql, *a: conn.execute(sql, a).fetchall()  # noqa: E731

        def safe(sql: str, *a: Any) -> list[tuple]:
            try:
                return q(sql, *a)
            except sqlite3.OperationalError:
                return []
        self.wit_outlets = {okey(r[0]) for r in safe("SELECT DISTINCT outlet FROM sales_cover")}
        self.hourly_outlets = {okey(r[0]) for r in safe("SELECT DISTINCT outlet FROM sales_hourly")}
        self.targets = {okey(r[0]) for r in safe("SELECT DISTINCT scope FROM target_monthly WHERE scope_type='outlet'")}
        self.target_short = {short_name(r[0]) for r in safe("SELECT DISTINCT scope FROM target_monthly WHERE scope_type='outlet'")}
        self.expiry = bool(safe("SELECT 1 FROM stock_snapshot WHERE expiry IS NOT NULL LIMIT 1"))
        self.margin = {r[0] for r in safe("SELECT DISTINCT outlet FROM outlet_margin")}
        self.variance = {short_name(r[0]) for r in safe("SELECT DISTINCT location FROM item_variance")}
        self.history = len(safe("SELECT DISTINCT period FROM pnl_outlet"))


WIT = {"need": "Laporan penjualan produk WIT per transaksi (dengan TanggalTransaksi & Kasir)",
       "why": "penyebab per produk, jam, dan kanal belum bisa diurai — penurunan dihitung dari omset harian di sheet",
       "how": "unggah ekspor WIT harian di Pusat Data, atau sediakan lewat API"}
HOURLY = {"need": "Kolom TanggalTransaksi & Kasir di laporan WIT",
          "why": "diagnosis jam sepi & jumlah transaksi per jam", "how": "ekspor WIT dengan kolom lengkap"}
TARGET = {"need": "Target omset bulanan per resto",
          "why": "capaian target & proyeksi akhir bulan untuk resto ini",
          "how": "isi TARGET OMSET PER BULAN di sheet INPUT OMSET (RESTO) file resto"}
CLOSING = {"need": "Stok akhir (SO) bulan berjalan di file resto",
           "why": "COGS PnL saat ini menghitung semua stok sebagai terpakai", "how": "isi Total Qty STOK AKHIR / INPUT DATA SO"}
EXPIRY = {"need": "Tanggal kedaluwarsa bahan baku",
          "why": "peringatan bahan yang akan kedaluwarsa sebelum terpakai", "how": "kolom kedaluwarsa di INPUT DATA SO / data gudang"}
VARIANCE = {"need": "Data order & stok per bahan (Lap Data Order & Data Stock)",
            "why": "bahan mana yang over use", "how": "file PnL simulasi resto lewat Google Sheets"}


def problem(p: dict[str, Any], ctx: Context | None) -> list[dict[str, str]]:
    if ctx is None:
        return []
    e, d, k = p.get("evidence") or {}, p.get("diagnosis") or {}, p["kind"]
    out: list[dict[str, str]] = []
    outlet = e.get("outlet") or (p.get("scope", "").split(":", 1)[1] if p.get("scope", "").startswith("outlet:") else "")
    if k == "omset_turun" and outlet:
        if okey(outlet) not in ctx.wit_outlets:          # the drop was measured on the sheets' daily omset only
            out.append(WIT)
        elif okey(outlet) not in ctx.hourly_outlets:
            out.append(HOURLY)
    elif k == "omset_turun" and not ctx.wit_outlets:
        out.append(WIT)
    if k == "resto_sakit":
        name = short_name(outlet)
        if name not in ctx.target_short:
            out.append(TARGET)
        if "Stok akhir belum diisi" in (p.get("summary") or ""):
            out.append(CLOSING)
        if name not in ctx.variance:
            out.append(VARIANCE)
    if k == "stok_menumpuk" and not ctx.expiry:
        out.append(EXPIRY)
    return out


ASSUMPTION_NEED = [  # assumption text prefix -> the data that would replace it
    ("Margin kotor", {"need": "Margin penjualan per resto", "why": "margin kotor program memakai asumsi",
                      "how": "dashboard MARGIN PENJUALAN PRODUK (offline) atau HPP per menu"}),
    ("Kenaikan", {"need": "Riwayat program sejenis beserta hasilnya", "why": "kenaikan omset memakai asumsi",
                  "how": "pilih & kawal program di sistem — hasilnya otomatis menjadi pola"}),
    ("Potongan", {"need": "Contoh perhitungan promo/penghabis stok perusahaan", "why": "besaran potongan memakai asumsi",
                  "how": "formulir promo lama atau aturan diskon perusahaan"}),
    ("Penghematan", {"need": "Rincian biaya per pos per resto", "why": "persentase penghematan memakai asumsi",
                     "how": "Lap Laba_Rugi Harian di file resto"}),
    ("Jam", {"need": "Penjualan per jam (WIT dengan TanggalTransaksi)", "why": "porsi omset jam sepi memakai asumsi",
             "how": "ekspor WIT lengkap"}),
    ("Belum ada resto sekota", {"need": "Stok resto lain di kota yang sama", "why": "resto penerima transfer belum terlihat",
                                "how": "file PnL simulasi resto sekota lewat Google Sheets"}),
]


def program(assumptions: list[dict[str, str]], cost: list[dict[str, Any]]) -> list[dict[str, str]]:
    out: list[dict[str, str]] = []
    for a in assumptions:
        if a.get("source") != "asumsi":
            continue
        g = next((g for pre, g in ASSUMPTION_NEED if a["text"].startswith(pre)), None)
        g = g or {"need": f"Data untuk: {a['text']}", "why": "angka ini masih asumsi", "how": "contoh perhitungan perusahaan"}
        if g not in out:
            out.append(g)
    priced = [c["item"] for c in cost if c.get("source") == "asumsi"]
    if priced:
        out.append({"need": "Harga satuan biaya program (" + ", ".join(priced[:3]) + ")",
                    "why": "biaya program memakai harga asumsi", "how": "sheet Budget promo / rate card vendor"})
    return out
