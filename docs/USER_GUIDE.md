# Panduan Pengguna — Lead n Grow HQ 3D

Lead n Grow HQ adalah **kantor virtual 3D** tempat 8 AI agent menjalankan alur pemasaran 9 tahap
(PRD AI Agent Lead n Grow): dari data stok masuk, analisis, perhitungan diskon, **persetujuan Bos**,
desain, publikasi, sampai evaluasi PDCA. Anda melihat pekerjaan mereka sebagai aktivitas fisik di kantor,
dan turun tangan di titik yang penting — terutama **tanda tangan Bos di Tahap 6**.

---

## Daftar isi
1. [Peran: Bos dan Staf](#1-peran-bos-dan-staf)
2. [Masuk dan keluar](#2-masuk-dan-keluar)
3. [Mengenal layar](#3-mengenal-layar)
4. [Bergerak di kantor](#4-bergerak-di-kantor)
5. [Ruangan, agent, dan 9 tahap](#5-ruangan-agent-dan-9-tahap)
6. [Alur kampanye dari awal sampai akhir](#6-alur-kampanye-dari-awal-sampai-akhir)
7. [Memasukkan data — Pusat Data & API](#7-memasukkan-data--pusat-data--api)
8. [Rencana Program & kampanye manual — Papan Strategi](#8-rencana-program--kampanye-manual--papan-strategi)
9. [Pemicu otomatis](#9-pemicu-otomatis)
10. [Approval Gate — meninjau dan menandatangani (Bos)](#10-approval-gate--meninjau-dan-menandatangani-bos)
11. [Pipeline (Kanban)](#11-pipeline-kanban)
12. [Kalender Program](#12-kalender-program)
13. [Menara Pengamat — intel pasar](#13-menara-pengamat--intel-pasar)
14. [Meteran Margin](#14-meteran-margin)
15. [War Room PDCA & KPI](#15-war-room-pdca--kpi)
16. [Chat dengan agent](#16-chat-dengan-agent)
17. [Demo 3 jalur](#17-demo-3-jalur)
18. [Membaca status & indikator](#18-membaca-status--indikator)
19. [Batasan saat ini](#19-batasan-saat-ini)
20. [Pertanyaan umum](#20-pertanyaan-umum)
21. [Glosarium](#21-glosarium)

---

## 1. Peran: Bos dan Staf

| Kegiatan | Bos | Staf |
|---|:---:|:---:|
| Melihat kantor, pipeline, kalender, PDCA, log | ✅ | ✅ |
| Upload berkas, kirim data ke Tahap 1 | ✅ | ✅ |
| Membuat kampanye manual, jalankan demo | ✅ | ✅ |
| Chat dengan agent, scan intel, picu pemicu manual | ✅ | ✅ |
| **Setujui & TTD / Minta Revisi / Tolak** di Approval Gate | ✅ | ❌ |
| Mengubah aturan pemicu otomatis | ✅ | ❌ |
| Menambah/menghapus endpoint API (berisi token) | ✅ | ❌ |
| Menghapus sumber data | ✅ | ❌ |

Peran ditentukan oleh **kode akses** yang Anda pakai saat login (diberikan admin). Nama yang Anda isi saat
login menjadi **nama penandatangan resmi** di dokumen persetujuan.

---

## 2. Masuk dan keluar

1. Buka alamat kantor (mis. `https://office.perusahaan.com`).
2. Isi **Nama** dan **Kode akses**, klik **Masuk**.
3. Untuk keluar, klik **⏻** di pojok kanan atas (di samping nama Anda).

Catatan:
- Salah kode 5× dalam 1 menit → tunggu 1 menit.
- Sesi berlaku 12 jam. Jika server di-restart, Anda akan diminta login ulang — pekerjaan tidak hilang.
- Jika tertulis **"Bos · dev"**, login sedang dimatikan (hanya untuk uji lokal).

---

## 3. Mengenal layar

```
┌ TOP BAR ─ logo · OFFICE 3D · PIPELINE · DATA · KALENDER · PEMICU · PDCA · LOGS ─── status · ⚑ APPROVAL · ▶ DEMO · Anda ┐
├ SIDEBAR KIRI ┬────────────────── KANTOR 3D ───────────────────────┬ PANEL KANAN ──────────┤
│ 8 AI agent   │  9 ruangan, agent berjalan membawa map kampanye     │ Activity stream (log) │
│ + titik      │  layar di ruangan menampilkan data hidup            │ Quest log (tugas &    │
│   status     │                                                     │ peringatan)           │
│ Daftar       │                                                     │                       │
│ ruangan 1–8  │  [HUD bawah: petunjuk · ⏸ · 1x 2x 4x · 🎯 · ⟲ · ✦ · >_ ]                       │
└──────────────┴─────────────────────────────────────────────────────┴───────────────────────┘
```

**Tab di top bar**

| Tab | Membuka |
|---|---|
| OFFICE 3D | Kembali ke kantor (tutup overlay) |
| PIPELINE | Papan Kanban 6 kolom (juga tombol **P**) |
| DATA | Pusat Data & API |
| KALENDER | Kalender program |
| PEMICU | Konsol pemicu otomatis |
| PDCA | War Room PDCA & KPI |
| LOGS | Buka panel activity stream |

**Status di kanan atas**

| Tanda | Arti |
|---|---|
| ● BRIDGE (hijau) | Terhubung ke server, data asli |
| ◌ MENGHUBUNGKAN / ✕ BRIDGE OFFLINE | Koneksi putus — akan tersambung lagi otomatis |
| ○ MOCK | Mode simulasi tanpa server (data contoh) |
| ⚠ HERMES OFF | Mesin AI tidak terjangkau — tahap AI memakai cadangan template |
| ✕ n galat | Ada kegagalan teknis terbaru (arahkan kursor untuk melihat) |
| ⚑ n APPROVAL | Jumlah kampanye menunggu TTD Bos — klik untuk membuka baki |

---

## 4. Bergerak di kantor

| Aksi | Cara |
|---|---|
| Jalan (avatar Bos) | Klik lantai, atau **W A S D** |
| Teleport ke ruangan | Tombol **1–8**, atau klik nama ruangan di sidebar kiri |
| Geser kamera | Drag dengan klik kiri |
| Putar kamera | Drag dengan klik kanan |
| Zoom | Scroll |
| Kamera ikut Bos | Tombol **🎯 Ikuti Bos** (mati otomatis saat Anda menggeser kamera) |
| Kembali ke tampilan awal | **⟲** |
| Efek glow neon | **✦** (mati otomatis bila komputer melambat) |
| Jeda / kecepatan simulasi | **⏸ / 1x 2x 4x** |
| Interaksi | Klik **agent** (kartu karakter + chat) atau **objek** di ruangan (lihat tabel bab 5) |
| Tutup dialog/overlay | **Esc** atau ✕ |
| Upload cepat | **Seret berkas ke lantai kantor** |

Arahkan kursor ke objek untuk melihat namanya; objek yang bisa dibuka bertuliskan *klik untuk buka*.

---

## 5. Ruangan, agent, dan 9 tahap

| Tombol | Ruangan | Tahap | Agent | Objek yang bisa diklik |
|---|---|---|---|---|
| 1 | Ruang Arsip Data | 1 · Pengumpulan data | **Data** | Panel server / Scanner / Kotak masuk → Pusat Data · Papan log → Konsol pemicu |
| 2 | Menara Pengamat | 2 · Cek ombak eksternal | **Scout** | Dinding monitor → Intel pasar |
| 3 | Ruang Strategi | 3 · Tujuan program · 4 · Kalender | **Strategi**, **Kalender** | Papan tulis → buat kampanye · Kalender dinding → Kalender |
| 4 | Ruang Keuangan / Brankas | 5 · Kelayakan promo | **Kalkulus** | Meteran margin → cek diskon |
| 5 | Ruang Bos · Approval | 6 · Persetujuan manusia | **Anda (Bos)** | Meja Bos / Baki persetujuan → dokumen persetujuan |
| 6 | Studio Desain | 7 · Desain materi | **Desainer** | — |
| 7 | Studio Siaran | 8 · Publikasi | **Poster** | Terminal FB / IG / TikTok / WA |
| 8 | War Room PDCA | 9 · Monitoring | **Pemantau** | Layar radar / Roda PDCA → War Room |

---

## 6. Alur kampanye dari awal sampai akhir

Inilah yang terjadi untuk setiap kampanye, dan apa yang Anda lihat di kantor:

| Tahap | Yang dikerjakan sistem | Yang terlihat |
|---|---|---|
| **1 · Data** | Mengumpulkan item slow-moving dari berkas/API | Agent Data ke scanner; ruang Arsip menyala |
| **2 · Cek ombak** | Memakai hasil scan intel ≤24 jam (atau data contoh) | Scout ke dinding monitor |
| **3 · Strategi** | AI menyusun headline, pesan, kanal, CTA, audiens | Strategi ke papan tulis; gelembung teks AI di atas kepalanya |
| **4 · Kalender** | Menjadwalkan (insidental: mulai lusa; tahunan: H-5 gajian) | Kalender ke kalender dinding |
| **5 · Kelayakan** | Hitung net margin per item. **Diskon > 30% atau margin < 20% → DITOLAK** | Kalkulus ke meteran; layar NET MARGIN |
| **6 · Approval** | **Berhenti.** Menunggu keputusan Bos | Map ditaruh di baki Bos; ruang Bos berkedip merah; "n menunggu TTD" |
| **7 · Desain** | Membuat draf aset | Desainer menjemput map dari baki |
| **8 · Publikasi** | Cek bentrok jadwal (IAT), jadwalkan ke kanal | Poster ke terminal siaran |
| **9 · PDCA** | Hitung capaian plan vs actual | Pemantau ke radar; stempel **SELESAI**; laporan dibawa ke Arsip |

Setiap pindah tahap, agent tahap sebelumnya **berjalan membawa map kuning** ke ruangan berikutnya. Stempel
3D muncul saat **DISETUJUI**, **REVISI**, **DITOLAK**, atau **SELESAI**.

Cabang:
- **Ditolak di Tahap 5** → map dikembalikan ke Ruang Strategi; kampanye diarsipkan. Buat ulang dengan diskon
  yang masuk koridor.
- **Minta Revisi di Tahap 6** → kembali ke Tahap 3 dengan catatan Anda; AI menyusun ulang lalu kembali ke baki.
- **Tolak di Tahap 6** → diarsipkan.

---

## 7. Memasukkan data — Pusat Data & API

Buka lewat tab **DATA**, objek di Ruang Arsip, atau dengan menyeret berkas ke lantai kantor.

### 7.0 Google Sheets — data asli perusahaan (Bos)
Data operasional perusahaan diisi resto setiap hari di Google Sheets. Sistem membacanya langsung, seperti sebuah API,
dengan izin **hanya baca**: Google sendiri menolak setiap perubahan, jadi isi sheet tidak mungkin berubah karena sistem.

**Yang ditarik**
| Dari | Isi | Dipakai untuk |
|---|---|---|
| REKAP SIMULASI ALL RESTO → DATA RESTO (+ NGEUMI, DSRUPUT), DATABASE AREA COVER | PnL simulasi per resto, SPV/ACM, tanggal update | Status resto sehat, ringkasan per ACM |
| File *PNL SIMULASI* tiap resto (link di kolom LINK FILE) | stok opname harian, order masuk, pemakaian BOM, selisih bahan, rincian biaya, TC/APC harian, omset per kanal, target bulanan (bila diisi) | Stok menumpuk, transfer antar-resto, kontrol bahan, efisiensi, proyeksi target |
| Dashboard di LIVE COUNT → *DATA STATUS RESTO* | status & 4 sisi PnL tiap resto per bulan (Jan – bulan lalu) | Tren resto sakit |
| *SEARCHING BAR APC/TC* | omset, TC, APC harian semua resto (Jan – sekarang) | Omset turun, musim, proyeksi akhir bulan, pengawalan program — tanpa perlu unggah WIT |
| *MARGIN PENJUALAN PRODUK* | produk per resto per bulan (qty, sales, HPP, margin), margin resto online/offline | Margin kotor program, HPP per wilayah |

Bulan yang sudah lewat dibaca sekali; bulan berjalan & bulan lalu dibaca ulang setiap hari. *REKAP PENGGUNAAN BAHAN BAKU*
tidak dibaca dua kali karena isinya sudah datang dari file resto (order & BOM).

File resto hanya dibaca ulang bila tanggal update-nya di rekap berubah (dan sekali sehari untuk berjaga-jaga), sehingga
tetap di bawah batas Google (±50 file per menit). Perusahaan tidak punya stok gudang utama: stok dihitung per resto dan
transfer stok diusulkan **antar-resto di kota yang sama**.

**Menyiapkan (sekali, ±10 menit)**
1. Buka <https://console.cloud.google.com> dengan akun Google yang bisa membuka file-file tersebut → buat project
   (mis. *leadngrow*).
2. *APIs & Services → Library* → cari **Google Sheets API** → **Enable**.
3. *APIs & Services → OAuth consent screen* → User type **External** → isi nama aplikasi & email → pada *Scopes* tidak
   perlu menambah apa pun → *Test users*: tambahkan email Anda. Agar login tidak kedaluwarsa tiap 7 hari, setelah selesai
   klik **Publish app** (aplikasi pribadi; Google akan menampilkan peringatan "belum diverifikasi" saat login — pilih
   *Lanjutkan*).
4. *APIs & Services → Credentials → Create credentials → OAuth client ID* → tipe **Desktop app** → salin **Client ID** dan
   **Client secret**.
5. Di kantor: Pusat Data → **1 · Integrasi API** → bagian *Google Sheets* → tempel Client ID & secret → **Simpan OAuth
   client** (disimpan di server, tidak pernah dikirim ke browser). Alternatif: isi `GOOGLE_CLIENT_ID` dan
   `GOOGLE_CLIENT_SECRET` di `bridge/.env`.
6. Klik **Hubungkan Google (hanya baca)** → pilih akun → setujui izin *melihat spreadsheet Google Anda*. Sistem menolak
   bila izin yang diberikan lebih dari baca.
7. Tempel link *REKAP SIMULASI ALL RESTO* → **Simpan link rekap** → **↻ Tarik sekarang**. Tarikan pertama membaca semua
   file resto (±5 menit untuk ±250 file); berikutnya otomatis sesuai jadwal (*Tarik setiap*, default 1 jam).

**Sistem tetap berjalan dengan data yang ada.** Bila sebuah data tidak tersedia (mis. target bulanan belum diisi,
laporan WIT per transaksi tidak diunggah, tanggal kedaluwarsa tidak dicatat), analisis tetap dibuat dari data lain, dan
setiap kartu masalah, kartu program, serta laporan PDF/Excel memuat bagian **💡 Agar lebih optimal, butuh data**: data
apa, untuk apa, dan dari mana. Ringkasan seluruhnya ada di Pusat Data → Kecukupan → *Data yang dibutuhkan sistem*.

Status tarikan (file dibaca / tidak berubah / gagal, jumlah baris per rak) tampil di panel yang sama; file yang gagal
dibaca disebutkan namanya. **Putuskan** mencabut izin di Google. Menghapus sumber "Google Sheets" di daftar sumber
menghapus semua baris yang ditariknya dari arsip.

### 7.1 Tab 1 · Integrasi API (Bos)
1. Isi **Nama koneksi**, **URL** (`https://…`), **jenis auth** (Bearer / API Key / Basic `user:pass` /
   Tanpa auth), **token**, dan **polling** (per jam / harian / realtime).
2. Klik **＋ Tambah Endpoint**, lalu **▶ Test & Ingest**.
3. Jika berhasil: lampu hijau, jumlah baris, **akurasi skema**, dan pemetaan kolom tampil.

- Token tidak pernah ditampilkan lagi (selalu `••••`).
- **Per jam / harian**: server menarik data ulang otomatis.
- **Realtime**: sistem menampilkan alamat webhook dan `X-Webhook-Secret` untuk dikonfigurasi di sistem
  WMS/POS Anda.
- Setiap data API masuk diperiksa **pemicu stok mengendap** (bab 9).

### 7.2 Tab 2 · Upload Berkas
Format: **.xlsx, .xlsm, .csv, .tsv, .txt** (langsung dibaca, **hingga 1 GB**), **.pdf, .png, .jpg, .webp, .docx**
(dibaca AI/OCR, maks 5 MB).

**Berkas besar** (mis. laporan penjualan bulanan puluhan MB) diunggah **bertahap per 5 MB** lalu diproses di
latar belakang. Kartu berkas menampilkan progres upload, lalu progres parsing (jumlah baris, baris/detik,
sisa waktu) dengan tombol **⏸ Jeda / ▶ Lanjut / ✕ Batalkan**. Koneksi putus atau halaman tertutup? Pilih
berkas yang sama lagi — upload **melanjutkan** dari potongan terakhir. Server restart? Parsing lanjut sendiri
dari titik terakhir. Berkas yang persis sama tidak diproses dua kali (ditandai *Duplikat*). Untuk berkas sangat
besar, ekspor CSV lebih cepat daripada XLSX.

**Dirapikan ke rak.** Setelah terbaca, tiap sheet dikenali lalu isinya disusun ke rak berlabel: laporan penjualan
→ ringkasan harian per outlet & produk; sheet COGS → resep dan harga/HPP per wilayah; formulir promo → paket,
harga promo, pemohon & penyetuju; target → target per outlet; budget → biaya media. Kartu berkas menampilkan
jenis tiap sheet dan **catatan** bila ada yang janggal (mis. total di sheet tidak sama dengan jumlah barisnya,
nama paket kembar). Sheet yang tidak dikenali ditandai *Belum dirak* — tidak ditebak. Mengunggah laporan
penjualan untuk tanggal yang sudah ada: angka dari berkas **terbaru** yang dipakai, yang lama tetap disimpan.

1. Klik atau seret berkas ke kotak (atau ke lantai kantor).
2. Tabel langsung terbaca; **foto nota / laporan / flyer** menampilkan "OCR berjalan…" (30–90 detik), lalu
   badge **OCR Hermes** dan ringkasan isi.
3. Periksa **chip pemetaan kolom**: hijau = dikenali, merah = kolom wajib tidak ditemukan.
4. Upload **tidak lagi membuat kampanye otomatis**. Data dirapikan ke rak, lalu kecukupan data per wilayah dicek
   ulang (tab **5 · Kecukupan**). Untuk tabel stok kecil, tombol **🚀 Proses & Kirim ke Stage 1** masih tersedia
   bila Bos ingin menjalankan kampanye manual dari berkas itu.
5. OCR gagal? Klik **🔎 Ekstrak dengan Hermes (OCR)** untuk mencoba lagi.

### 7.2b Tab 4 · Rak Arsip
Ringkasan semua rak (Master · Promo · Penjualan) dengan jumlah entri; rak penjualan menampilkan rentang tanggal,
jumlah hari, dan outlet. Klik sebuah rak untuk melihat isinya: kotak **Cari** (produk/outlet/paket), filter
**Wilayah**, dan kolom *asal* (sheet · baris) untuk menelusuri ke berkas aslinya.

### 7.2c Tab 5 · Kecukupan data & Permintaan Data
**Data yang dibutuhkan sistem** (paling atas): 16 jenis data yang dibutuhkan untuk mendeteksi masalah (A), merancang &
menghitung program (B), dan laporan/materi (C), lengkap dengan kondisi sekarang dan bentuk yang diminta. Statusnya
dihitung otomatis dari arsip. Klik **⬇ Unduh daftar** untuk meneruskannya ke tim (CSV, bisa dibuka di Excel).

Siklus riset (Scout → Strategi → Finance → Desain → Bos) berjalan **per wilayah** dan baru mulai bila data wilayah
itu cukup. Kartu tiap wilayah menampilkan checklist:

| Syarat | Dari mana | Wajib untuk mulai |
|---|---|---|
| Daftar outlet | sheet Target wilayah | Ya |
| Harga per wilayah | sheet COGS wilayah | Ya |
| HPP produk | kolom HPP di sheet COGS | Ya |
| Penjualan ≥ 3 bulan (90 hari) | laporan penjualan outlet wilayah itu | Ya |
| Contoh perhitungan promo | formulir promo perusahaan | Untuk Finance (nanti) |

Bila semua syarat wajib terpenuhi, kartu menjadi **Siap · horizon N bln** (horizon = jumlah bulan data penjualan,
maks 12) dan muncul di Quest Log. Yang kurang menjadi **Permintaan Data** yang spesifik, misalnya *"Penjualan Sumbar
Agu–Okt 2026: … unggah laporan penjualan 25 Agu 2026 – 31 Okt 2026"*. Permintaan otomatis tercoret begitu datanya
masuk. Jumlah permintaan terbuka tampil di judul tab.

**Kebutuhan HPP & harga.** Menu yang terjual tetapi belum punya HPP & harga dengan nama yang sama di
wilayahnya dihitung per wilayah dan menjadi Permintaan Data (tidak menghalangi riset, tetapi dibutuhkan Finance).
Langkahnya:
1. Di bagian **Kebutuhan HPP & harga**, pilih wilayah lalu klik **⬇ Template {wilayah}** (atau **⬇ Semua wilayah**).
   Berkas CSV berisi menu yang perlu diisi, diurutkan dari yang dipakai Rencana Program (📋) lalu omset terbesar.
2. Isi kolom **HPP** dan **Harga Resto Inc PB1**. Kolom *Kandidat Nama di COGS* hanya saran nama mirip
   (mis. "Dada Hot TA" → "Dada TA"); sistem tidak memakainya otomatis. Ingat: **TA = take away**, berbeda
   dengan menu dine-in tanpa TA.
3. Unggah berkas itu di tab **Upload Berkas**. Baris yang terisi masuk rak *Harga & HPP per wilayah*; baris
   yang masih kosong tetap tercatat sebagai Permintaan Data. Boleh diisi bertahap.

**Outlet tanpa wilayah.** Laporan penjualan WIT tidak mencantumkan wilayah, hanya outlet dan area. Outlet
dicocokkan ke wilayah lewat nama di sheet Target (besar/kecil huruf dan spasi diabaikan). Outlet yang tidak ada di
sheet Target mana pun dikelompokkan per area. Bos memilih wilayahnya lalu klik **Tetapkan** (bisa dilepas lagi).
Sistem tidak menebak. Sheet COGS saja tidak dianggap wilayah. Sheet *COGS SBA* dan *Sultan Adam* berasal dari
perusahaan lama (kini semua di Evalinda Berkah Mandiri / D'Besto): disimpan sebagai arsip, diberi catatan, dan tidak
dipakai Finance.

### 7.3 Kolom yang dikenali otomatis
Minimal butuh **stok** dan **HPP**. Nama kolom tidak harus persis:

| Data | Contoh nama kolom yang dikenali |
|---|---|
| SKU | SKU, Kode, Kode Barang, Kode Produk, Item Code, Product Code, ID Produk, Barcode, PLU |
| Nama | Nama, Nama Barang, Nama Produk, Product, Item, Deskripsi |
| Stok (**wajib**) | Stok, Stock, Qty, Quantity, Inventory, Stock_Count, Jumlah, Persediaan, On Hand, Sisa Stok |
| HPP (**wajib**) | HPP, Harga Pokok, Modal, Harga Modal, Cost, COGS, Harga Beli, Buy Price |
| Harga jual | Harga, Harga Jual, Price, Selling Price, Retail Price, Sell Price (jika tidak ada: HPP × 1,5) |
| Hari idle | Umur Stok, Aging, Days Idle, Hari Idle, Days Since Sale |

Format angka seperti `Rp 12.500`, `12,500`, `1.234,5` dibaca dengan benar. Baris tanpa stok/HPP dilewati.

### 7.4 Tab 3 · Data Stream Log
Riwayat semua koneksi dan upload: status, jumlah baris, waktu, dan siapa pengunggahnya.

---

## 8. Rencana Program & kampanye manual — Papan Strategi

Klik **papan tulis** di Ruang Strategi.

### 8.0 Masalah (Analis)
Tab pertama Papan Strategi, **Masalah**, berisi masalah yang ditemukan Analis dari data penjualan — diperbarui setiap
ada data baru dan setiap jam:

| Jenis | Kapan muncul (default, bisa diubah Bos di *Aturan deteksi*) |
|---|---|
| Omset turun (outlet / wilayah) | rata-rata omset harian 7 hari data terakhir turun > 10% (outlet) / > 5% (wilayah) dibanding 28 hari sebelumnya |
| Penjualan online turun | GoFood/Grab/Shopee suatu wilayah turun > 15% |
| Produk melemah | produk (pangsa ≥ 1%) turun 20 poin lebih buruk dari wilayahnya |
| Produk baru belum naik | dijual ≥ 2 minggu, pangsa masih < 0,3% |
| Peluang momen | momen besar (Ramadan, Tahun Baru, 12.12, …) dalam 45 hari |

Setiap kartu menunjukkan **bukti angka** (periode, sebelum → sesudah, dampak per hari) dan, untuk outlet,
**diagnosis**: apakah yang turun jumlah transaksi atau nilai per transaksi, jam mana yang paling turun, kanal mana,
dan produk apa penyumbang penurunan terbesar. Masalah yang hilang ditandai *selesai*; bila muncul lagi ditandai
**kambuh**. Program untuk tiap masalah menyusul (M7c).

Begitu data operasional diunggah (template tersedia di Pusat Data → Kecukupan → *Data yang dibutuhkan sistem*), Analis
juga mendeteksi:

| Jenis | Data | Kapan muncul |
|---|---|---|
| **Resto sakit** | PnL simulasi (sheet DATA RESTO) | status **KURANG SEHAT** atau **TIDAK SEHAT** menurut standar perusahaan (zona tiap sisi → poin × bobot → capaian). Kartu menampilkan status, capaian, ACM/SPV, zona keempat sisi, dan arah programnya |
| **Proyeksi target akhir bulan** | penjualan + target bulanan | omset sejauh ini + perkiraan sisa bulan (pola hari dalam minggu) di bawah target; tampil kebutuhan omset per hari |
| **Stok menumpuk** | stok akhir (+ mutasi) | persediaan lebih dari 14 hari (resto) / 30 hari (gudang), atau akan kedaluwarsa sebelum terpakai |

**Usulan program.** Setiap kartu masalah memuat 1–3 alternatif program (promo paket, event lokal, kampanye lokal/KOL,
aktivasi GoFood/Grab/Shopee, promo jam sepi, efisiensi operasional, kontrol bahan, penghabis stok, transfer stok) yang
dipilih sesuai penyebab masalahnya. Tiap alternatif berisi **tujuan terukur**, aksi, jadwal, rincian biaya, dan proyeksi
(tambahan omset, manfaat, biaya, bersih, ROI, balik modal). Label sumber di setiap angka: **arsip** (data perusahaan,
mis. harga poster dari sheet Budget), **asumsi** (nilai awal yang bisa diubah Bos di *Asumsi perhitungan program*), atau
**diubah Bos**. Program yang biayanya melebihi batas kelayakan diberi peringatan ⚠. Bos klik **✓ Pilih program ini**
(alternatif lain otomatis "tidak dipilih") atau **✕ Tolak**.

**Pengawalan program.** Program yang sudah dipilih dipantau otomatis setiap ada data baru (bagian *Program terpilih &
pengawalannya* di tab Masalah): status *dipilih → berjalan → tercapai / tidak tercapai*, bilah progres (sekarang vs
tujuan), dan tanggal data terakhir. Bila setelah ≥ 3 hari data progresnya di bawah 50%, program ditandai **melenceng** dan
muncul **usulan pembaruan** (menjalankan alternatif lain yang menguntungkan, atau memperpanjang program) untuk diterima
atau ditolak Bos. Program yang **tercapai** disimpan sebagai *pola*: hasil nyatanya dipakai menggantikan angka asumsi pada
perhitungan program berikutnya (label sumber **pola**). Program yang tidak tercapai tetap tercatat, dan bila masalahnya
masih ada, Analis menyusun usulan baru.

**Laporan yang bisa diunduh.** Setiap kartu program punya tombol **⬇ PDF** dan **⬇ Excel** berisi *formulir pengajuan
program* (masalah & bukti, diagnosis, kompetitor, alternatif, program, perhitungan dengan sumber angka, pemantauan,
kolom tanda tangan). Kampanye promo di Baki Persetujuan juga punya **⬇ PDF / ⬇ Excel** berupa *formulir pengajuan promo*
dengan kolom seperti formulir perusahaan; Excel-nya berisi sheet Promo, Target, dan Budget. Nama pemohon dan kolom tanda
tangan diambil dari formulir promo perusahaan di arsip.

**Kesehatan resto & standarnya.** Unggah ekspor *REKAP SIMULASI ALL RESTO* (Google Sheets → File → Download → Microsoft
Excel .xlsx) di Pusat Data; sheet DATA RESTO (juga DATA RESTO NGEUMI / DSRUPUT dan DATABASE AREA COVER) langsung
dikenali. Tab Masalah lalu menampilkan **Kesehatan resto**: jumlah SEHAT / KURANG SEHAT / TIDAK SEHAT, tabel per ACM
(klik ACM untuk menyaring), dan daftar semua resto dengan zona tiap sisi. Standarnya sama dengan sheet STATUS:

| Sisi | Ukuran | Merah (1) | Oranye (2) | Kuning (3) | Hijau (4) | Putih (5) | Bobot |
|---|---|---|---|---|---|---|---|
| **Omset** | omset per hari | ≤ 2.000.000 | ≤ 3.500.000 | ≤ 5.500.000 | ≤ 9.000.000 | > 9.000.000 | 40% |
| **COGS** | % omset | ≥ 73 | ≥ 71 | ≥ 70 | ≥ 68 | < 68 | 30% |
| **Biaya** (expense) | % omset | > 25 | > 23 | > 20 | > 15 | ≤ 15 | 15% |
| **Profit** (net) | % omset | ≤ 5 | ≤ 6 | ≤ 8 | ≤ 10 | > 10 | 15% |

**Capaian** = Σ(bobot × poin) ÷ 5 → **SEHAT** ≥ 75% · **KURANG SEHAT** 50–75% · **TIDAK SEHAT** < 50%.

Bila status di sheet berbeda dengan hasil hitungan standar, sistem menandainya "mohon dicek". Kartu resto sakit juga
menampilkan **tanggal input omset terakhir** (⚠ bila ≥ 3 hari tertinggal dari resto lain), **selisih bahan baku** terbesar
(over use, dari file resto), biaya terbesar, dan catatan bila *stok akhir belum diisi* (COGS lalu dihitung tanpa persediaan
akhir — angka COGS menurut BOM ikut ditampilkan sebagai pembanding). Bos bisa mengubah batas
zona, bobot, dan batas status di *Standar resto sehat* (tombol *Kembalikan ke standar perusahaan* tersedia). Data
PnL/target/stok juga bisa ditarik lewat **Integrasi API** asalkan nama kolomnya sama dengan template atau DATA RESTO.

Diagnosis jam & transaksi butuh kolom *TanggalTransaksi* dan *Kasir* di laporan penjualan (format WIT). Laporan yang
diunggah sebelum fitur ini perlu diunggah ulang.

### 8.1 Rencana Program per wilayah (otomatis)
Begitu sebuah wilayah lolos gerbang kecukupan (bab 7.2c), siklus riset berjalan sendiri. Agent Data, Scout,
dan Strategi terlihat bekerja di kantor:

1. **Data** menganalisis penjualan outlet wilayah itu: produk teratas, produk baru, produk yang penjualannya
   turun (30 hari terakhir vs 30 hari sebelumnya), slow-moving, pola hari, kanal (online/POS), outlet yang
   omsetnya turun. Produk tambahan/kemasan (rata-rata < Rp2.000) tidak dijadikan SKU promo.
2. **Scout** meriset kompetitor untuk maksimal 7 produk prioritas. Temuan yang tersimpan < 7 hari dipakai
   ulang; sisanya dicari di web lewat mesin AI. Mesin AI mati → rencana tetap dibuat dengan catatan
   *tanpa data kompetitor*.
3. **Strategi** menyusun **Rencana Program** sepanjang horizon (3–12 bulan, mulai 7 hari dari hari ini):
   satu kampanye per bulan pada momen terkuat bulan itu (Ramadan, Pasca-Lebaran, Tahun Baru, HUT RI, 12.12,
   gajian, …), plus kampanye kedua untuk momen besar. Momen yang **bentrok dengan promo yang sudah berjalan**
   (formulir promo di arsip) dilewati dan dicatat.

Setiap kampanye berisi: tanggal aksi, tujuan, momen, **SKU dari data penjualan wilayah** (dengan angka
omset, porsi, tren), outlet (semua, atau fokus ke outlet yang omsetnya turun untuk reaktivasi), kanal, dan
**alasan berbasis data**. Kampanye tanpa SKU tidak dibuat. SKU yang harga/HPP-nya belum ada ditandai
kuning — Finance akan memintanya. Setelah rencana tersusun, **Finance langsung menghitung** tiap kampanye
(bab 10.1) dan statusnya tampil di kartu.

Tab wilayah di atas papan: ✓ ada rencana · ⚠ ada data penjualan baru sejak rencana dibuat · ⏳ riset sedang
berjalan · • data cukup tetapi belum ada rencana · … data belum cukup. Bos bisa klik **↻ Susun ulang**;
rencana lama disimpan sebagai riwayat.

Tanggal hari besar Islam dan Imlek adalah **perkiraan** — cek kalender resmi sebelum eksekusi.

### 8.3 Studio Desain (easel di Studio Desain)
Desainer meniru gaya desain perusahaan. Langkahnya:
1. Klik **easel** di Studio Desain → **＋ Unggah contoh desain / logo** (PNG/JPG/WEBP, maks 5 MB). Unggah beberapa
   banner/feed promo lama dan logo. Berkas yang namanya mengandung "logo" otomatis menjadi logo; ubah perannya lewat
   pilihan di bawah gambar (Contoh desain · Logo · Bukan referensi).
2. Sistem **mempelajari gaya**: palet warna diukur dari gambar, sedangkan tipografi, komposisi, motif, dan gaya foto
   dibaca AI. Hasilnya tampil di *Gaya yang dipelajari*. Klik **↻ Pelajari ulang gaya** bila referensi berubah.
3. Setiap kampanye yang sampai ke Bos otomatis dibuatkan **banner feed 1:1 dan story 9:16**. Teks, harga promo,
   harga normal, hemat %, tanggal, dan jumlah outlet selalu diambil dari data, tidak ditulis AI. AI hanya membuat
   foto/ilustrasinya. Bila mesin gambar AI belum diaktifkan admin, banner berlabel *draf layout · tanpa gambar AI*.
4. Banner tampil di Studio Desain dan di kartu kampanye pada Baki Persetujuan. **🎨 Buat ulang desain** membuat
   gambar AI baru. Setelah Bos menyetujui dengan harga sendiri, banner otomatis memakai harga itu.

Tanpa contoh desain, banner tidak dibuat dan muncul Permintaan Data *Desain perusahaan*.

### 8.2 Kampanye manual (alur lama)
Di bagian bawah papan, buka **Kampanye manual**:
1. Pilih tujuan: 🎯 Akuisisi · 🤝 Bonding · 🔄 Reaktivasi.
2. Isi nama kampanye, pilih jadwal tahunan / insidental, geser diskon.
3. Klik **🚀 Generate & Jalankan (Tahap 3→9)**.

Tanpa data upload/API, perhitungan memakai **inventori sampel** dan ditandai demikian di kartu persetujuan.

---

## 9. Pemicu otomatis

Tab **PEMICU** (atau papan log di Ruang Arsip). Bos dapat mengubah dan **💾 Simpan aturan**.

| Pemicu | Kapan aktif | Pengaturan |
|---|---|---|
| 📦 **Stok mengendap** | Setiap data API masuk: SKU idle ≥ N hari **dan** stok ≥ M unit → kampanye clearance khusus SKU itu (maks 1×/sumber/hari) | N hari, M unit, diskon · **⚡ Picu sekarang** |
| ⏰ **Waktu** | Sebulan sekali pada tanggal & jam WIB (default tgl 20 09:00 = 5 hari sebelum gajian) | tanggal, jam, menit, diskon · **⚡ Picu sekarang** |
| 🔁 **Polling API** | Menarik ulang endpoint per jam / harian | on/off |

Bagian **Riwayat pemicu** menunjukkan apa yang aktif, kapan, dan kampanye yang dibuat, termasuk catatan
*data cukup · wilayah* saat sebuah wilayah lolos gerbang kecukupan.

> Pemicu **Data masuk** dihapus (M6a-3): upload tidak lagi membuat kampanye. Data baru hanya membuat sistem
> mengecek ulang kecukupan data (bab 7.2c).

---

## 10. Approval Gate — meninjau dan menandatangani (Bos)

### 10.1 Kampanye Rencana Program — Baki Persetujuan (per kampanye)
Buka **Baki Persetujuan** di Ruang Bos, atau tab **Antrean Bos** di Papan Strategi. Semua kampanye dari semua
Rencana Program diurutkan dari **tanggal aksi terdekat**. Klik sebuah baris untuk membuka laporan Finance.

**Cara Finance menghitung (metode perusahaan, tidak membuat rumus sendiri).** Finance mempelajari metodenya
dari formulir promo perusahaan di arsip: besar potongan margin diukur dari formulir (saat ini **30% dari margin**),
lalu metode itu diuji ulang ke semua paket formulir (mis. "cocok 26/26 paket"). Tanpa formulir promo di arsip,
Finance berhenti dan meminta data. SKU kampanye dihitung sebagai satu paket:

| Langkah | Rumus |
|---|---|
| Per item | harga ex PB1 = harga inc ÷ 1,1 · margin = ex − HPP · potongan = margin × 30% · setelah potongan = ex − potongan |
| Harga promo | Σ setelah potongan × 1,1 → **dibulatkan ke Rp500 terdekat**; Bos boleh menyesuaikan |
| Profit paket | (harga promo ÷ 1,1 − Σ HPP) ÷ (harga promo ÷ 1,1) |
| Target per outlet | rata-rata omset harian (penjualan 30 hari terakhir ÷ jumlah hari data) × % target wilayah; target paket = target omset ÷ harga promo; profit = target omset × profit paket; total 30 hari |
| Budget media | budget formulir terakhir wilayah itu (jumlah × harga), dibandingkan dengan profit 30 hari |

Sumber setiap harga/HPP ditampilkan (sheet & baris). Status kampanye:

| Status | Arti |
|---|---|
| Menunggu data | HPP/harga salah satu SKU belum ada, atau formulir promo/% target wilayah belum ada. Isi lewat *Kebutuhan HPP & harga* (bab 7.2c); Finance menghitung ulang otomatis |
| Kembali ke Strategi | Profit paket di bawah profit terendah yang pernah disetujui di formulir arsip |
| Menunggu Bos | Finance lengkap — siap diputuskan |
| Disetujui / Revisi / Ditolak | Keputusan Bos (tercatat siapa, kapan, catatan, harga Finance & harga final) |

**Keputusan (Bos):** ubah **Harga promo final** bila perlu (profit & target dihitung ulang dengan harga itu; harga
Finance tetap tercatat), isi catatan, lalu **✓ Setujui**, **↺ Revisi** (catatan wajib), atau **✕ Tolak**. Kampanye
yang sudah diputuskan tidak dihitung ulang. Desain banner untuk kampanye yang disetujui menyusul (M6d).

### 10.2 Kampanye manual (alur lama)

Buka lewat **⚑ n APPROVAL** di top bar, meja/baki di Ruang Bos, atau kartu di kolom *Pending Approval*
pada Pipeline. Jika ada beberapa kampanye, pilih lewat tab di atas dokumen.

### Checklist sebelum menandatangani
1. **Ringkasan rencana** — target audiens, jenis & tanggal jadwal, headline/pesan/kanal/CTA.
   Label *(disusun Hermes)* = dari AI; *(template)* = cadangan saat AI tidak tersedia.
2. **Sumber data** — dari berkas/API mana. Label kuning **angka dari inventori sampel** berarti angka
   belum dari data asli Anda.
3. **Kalkulasi finansial** — badge **hijau** wajib untuk keduanya: diskon ≤ 30% dan net margin ≥ 20%.
   Jika ada yang merah, tombol Setujui terkunci (server juga menolak).
4. **Preview aset** — dibuat setelah disetujui (Tahap 7).
5. **Riwayat revisi** — catatan revisi sebelumnya.

### Keputusan
| Tombol | Syarat | Akibat |
|---|---|---|
| ✅ **SETUJUI & TTD** | Gambar tanda tangan di kotak TTD (nama otomatis dari akun Anda) | Lanjut Tahap 7–9; TTD tersimpan di kampanye |
| 📝 **MINTA REVISI** | Isi catatan revisi | Kembali ke Tahap 3 dengan catatan Anda |
| ❌ **TOLAK** | — | Kampanye diarsipkan |

Kotak TTD: gambar dengan mouse/jari; **Hapus** untuk mengulang. Staf melihat dokumen tetapi tanpa tombol
dan kotak TTD.

---

## 11. Pipeline (Kanban)

Tab **PIPELINE** atau tombol **P**. Enam kolom sesuai PRD:
*Backlog & Raw Data* (T1–2) · *Planning & Financials* (T3–5) · *Pending Approval Gate* (T6, menyala merah
bila ada antrean) · *Asset Generation* (T7) · *Publishing & Schedule* (T8) · *Active Monitoring / PDCA* (T9).

- Klik kartu → kamera meluncur ke ruangan yang sedang menanganinya; kartu Tahap 6 langsung membuka
  dokumen persetujuan.
- Strip **Diarsipkan** di bawah berisi kampanye yang ditolak.
- Kartu tidak bisa diseret: tahap dijalankan sistem, keputusan Anda lewat Approval Gate.

---

## 12. Kalender Program

Tab **KALENDER** atau kalender dinding di Ruang Strategi.
- Hijau = **gajian (tgl 25)** · kuning = **H-5 gajian (tgl 20)** · merah = libur nasional bertanggal tetap
  (1 Jan, 1 Mei, 1 Jun, 17 Agu, 25 Des) · garis ungu + angka = hari yang terisi jadwal kampanye.
- Daftar di bawah kalender: semua kampanye terjadwal beserta statusnya.
- Libur bergerak (Idul Fitri, Imlek, Nyepi, Waisak, dll.) **belum dimuat** — perhatikan manual.

---

## 13. Menara Pengamat — intel pasar

### 13.0 Pantau kompetitor per wilayah
Klik monitor di Menara Pengamat → tab **Pantau kompetitor per wilayah**.
- **Daftar kompetitor** per wilayah: daftar awal (Sabana, D'Kriuk, McDonald's, KFC) + tambahan Bos (**＋ wilayah ini** atau
  **＋ semua wilayah**) + kompetitor lokal yang **ditemukan Scout**. Klik ✕ untuk menghapus (kompetitor nasional hanya
  disembunyikan di wilayah itu).
- **Riset** berjalan otomatis saat Analis menemukan masalah tinggi/sedang baru di wilayah itu, atau saat Bos klik **🔍 Riset
  sekarang**. Paling sering sekali sehari per wilayah karena memakai mesin AI berbayar. Butuh Hermes aktif.
- **Temuan**: menu/paket, harga, promo, produk D'Besto yang disaingi, tanggal, dan tautan sumber. Temuan tanpa sumber atau
  lebih tua dari 60 hari dibuang.
- Promo kompetitor yang terbit ≤ 14 hari muncul sebagai masalah **Promo kompetitor** di tab Masalah, lengkap dengan usulan
  program tandingan. Usulan program lain di wilayah itu juga menampilkan konteks kompetitornya.

### 13.1 Scan bebas (fitur lama)


Klik dinding monitor di Menara Pengamat.
1. Ketik topik (mis. *promo kopi susu & minuman kemasan*), klik **🔍 Scan Web**.
2. Agent Scout mencari lewat web publik (30–90 detik).
3. Hasil: ringkasan + maks 5 temuan dengan **sumber ↗** dan tanggal terbit.

Hasil scan dipakai otomatis di Tahap 2 selama 24 jam. Selalu buka tautan sumber dan cek tanggalnya
sebelum mengambil keputusan.

---

## 14. Meteran Margin

Klik meteran di Ruang Keuangan untuk simulasi cepat: geser diskon → **Cek Kelayakan** → LOLOS/DITOLAK
dengan net margin. Perhitungan memakai inventori sampel (bukan kampanye tertentu).

---

## 15. War Room PDCA & KPI

### 15.1 PDCA Rencana Program (data nyata)
Klik **radar di War Room** (atau tab **PDCA & Pola** di Papan Strategi).

**Kapan dievaluasi.** Kampanye yang disetujui dievaluasi otomatis setelah periodenya selesai, asalkan laporan
penjualan untuk **periode kampanye dan periode pembanding** (panjang sama, tepat sebelum promo) sudah diunggah.
Kalau belum, muncul Permintaan Data dengan tanggal yang dibutuhkan, misalnya *"unggah laporan penjualan 15 Okt 2026 –
28 Okt 2026 untuk outlet Sumbar"*. Bos bisa klik **↻ Evaluasi sekarang** untuk hasil sementara.

**Standar "omset naik dan tidak ada resto sakit"** (bisa diubah Bos di *Standar keberhasilan*):

| Syarat | Default |
|---|---|
| Omset wilayah naik | > 0% (rata-rata harian semua outlet wilayah, selama vs sebelum promo) |
| Omset paket promo | ≥ target omset promo dari Finance |
| Tidak ada resto sakit | resto sakit = omset turun > 5% **atau** capaian paket < 50% |
| Profit paket | ≥ profit terendah yang pernah disetujui |

Paket promo dihitung dari baris penjualan **berdiskon** untuk produk paket di outlet kampanye selama periode (laporan
WIT belum punya kode promo). Insight media sosial ditampilkan sebagai pelengkap, bukan syarat. Ekspor insight
Meta/TikTok (CSV/XLSX berisi tanggal dan reach/impressions) bisa diunggah di Pusat Data sampai API tersedia.

**Sesudahnya:**
- **Berhasil** → disimpan sebagai **Pola**. Pada momen yang sama berikutnya, Strategi memakai tujuan dan SKU pola itu.
- **Belum berhasil** → Strategi membuat **usulan perombakan** untuk kampanye berikutnya di wilayah yang sama yang belum
  berjalan: fokus ke resto sakit, ganti SKU yang tidak laku, atau ubah tujuan ke reaktivasi. Klik **✓ Terima & ajukan
  ulang**: kampanye diubah, dihitung ulang Finance dan Desain, lalu kembali ke Baki Persetujuan untuk diputuskan lagi.
  Atau **✕ Tolak**.

### 15.2 KPI & PDCA kampanye manual (alur lama)

Tab **PDCA** di top bar.

| KPI (PRD §7) | Target |
|---|---|
| Akurasi ekstraksi skema | > 95% |
| Kepatuhan finansial (kampanye disetujui dalam koridor diskon/margin) | 100% |
| Kampanye selesai / ditolak | — |
| Rata-rata capaian PDCA | ≥ 90% *on track* |

Per kampanye tampil bar **views, interaksi, konversi, omzet**: aktual vs rencana, garis putih = target.
**Saat ini angka PDCA adalah angka demo** (label *demo*) sampai API media sosial/POS tersambung.

---

## 16. Chat dengan agent

Klik agent (di kantor atau sidebar kiri) → tab **💬 Chat**. Tanyakan, misalnya:
- *"Kampanye mana yang masih menunggu TTD?"* (ke Strategi)
- *"Kenapa kampanye Ramadan ditolak?"* (ke Kalkulus)

Agent menjawab berdasarkan data kampanye saat ini (±10–20 detik); jawabannya juga muncul sebagai gelembung
di atas kepalanya. Riwayat chat hanya bertahan selama halaman terbuka (hilang bila halaman di-reload).

---

## 17. Demo 3 jalur

Tombol **▶ DEMO 3 JALUR** membuat tiga kampanye contoh (skenario PRD §6.2):
1. **Lolos** — diskon 25%, menunggu TTD Anda.
2. **Ditolak** — diskon 35% (> 30%), berhenti di Tahap 5.
3. **Revisi** — diskon 28%; cobalah *Minta Revisi* lalu *Setujui*.

Kampanye demo adalah kampanye sungguhan di sistem (ikut tercatat di pipeline & KPI).

---

## 18. Membaca status & indikator

**Label di atas agent**

| Label | Arti |
|---|---|
| STANDBY | Menganggur |
| TRANSIT | Sedang berjalan (sering membawa map kampanye) |
| EXECUTING / nama tool (mis. `calc_margin`) | Sedang mengerjakan tahapnya |
| THINKING / `hermes` | Menunggu AI berpikir |
| WAITING | Menunggu |

Cincin di kaki agent berwarna sama dengan statusnya. Ruangan **menyala** ketika agentnya bekerja.

**Status kampanye**

| Status | Arti |
|---|---|
| RUNNING | Sedang diproses |
| PAUSED_FOR_HUMAN_VALIDATION | Menunggu TTD Bos |
| APPROVED | Disetujui, lanjut T7–T9 |
| REVISION | Kembali ke Strategi |
| REJECTED | Diarsipkan |
| DONE | Selesai sampai PDCA |

**Quest log (panel kanan bawah)**: ⚑ tugas untuk Bos, ⚠ peringatan/pemicu, ✅ selesai. Klik item ⚑ untuk
membuka baki persetujuan.

---

## 19. Batasan saat ini

- **Tahap 7 (desain)** pada kampanye manual (alur lama) masih nama draf aset. Kampanye Rencana Program sudah
  dibuatkan banner (bab 8.3); gambar AI butuh mesin gambar di Hermes diaktifkan admin, dan banner masih SVG
  (ekspor PNG menyusul bersama publikasi).
- **Tahap 8 (publikasi)** default **mock** — tidak ada yang diposting. Mode live baru mendukung Facebook Page
  (perlu diaktifkan admin); Instagram, TikTok, WhatsApp belum.
- **Angka PDCA kampanye manual** (alur lama) masih demo; PDCA Rencana Program memakai data penjualan nyata (bab 15.1).
- **Konektor API Meta/TikTok** belum ada; insight sosmed lewat unggah ekspor.
- **Libur bergerak** belum ada di kalender. Rencana Program memakai tanggal perkiraan untuk Ramadan, Lebaran,
  Idul Adha, dan Imlek (2027–2029).
- **Kampanye di Rencana Program yang disetujui** belum dibuatkan desain & jadwal publikasi (menyusul M6d).
- **Data kompetitor dari API/berkas Bos** belum bisa dimasukkan; Scout memakai pencarian web.
- **Cek bentrok jadwal (IAT)** hanya membandingkan kampanye di sistem ini; sistem IAT perusahaan belum
  tersambung.
- **Chat, OCR, scan web** butuh mesin AI aktif dan memakan 10–90 detik.

---

## 20. Pertanyaan umum

**Kampanye saya langsung ditolak.** Diskon > 30% atau net margin < 20%. Lihat Activity stream/Quest log
untuk alasannya, lalu buat ulang dengan diskon lebih kecil.

**Tombol SETUJUI abu-abu.** Salah satu badge finansial merah, atau Anda login sebagai Staf.

**Upload ditolak "kolom wajib tidak ditemukan".** Tambahkan kolom stok dan HPP (lihat tabel 7.3).

**Foto nota tidak terbaca.** Pastikan foto tegak, terang, dan tabelnya jelas; klik *Ekstrak dengan Hermes*
lagi. Jika tetap gagal, ketik ulang ke Excel/CSV.

**Strategi bertuliskan "(template)".** Mesin AI sedang tidak tersedia (lihat ⚠ HERMES OFF). Anda boleh
meminta revisi saat AI kembali normal.

**Kanan atas "○ MOCK".** Anda sedang membuka versi simulasi; hubungi admin.

**Tiba-tiba diminta login lagi.** Server baru di-restart atau sesi 12 jam habis. Data tetap aman.

**Kantor terasa lambat.** Matikan efek ✦, kecilkan zoom, tutup tab browser lain. Disarankan layar ≥ 1280 px
dan browser Chrome/Edge terbaru.

---

## 21. Glosarium

| Istilah | Arti |
|---|---|
| Approval Gate | Tahap 6: jeda wajib menunggu keputusan & TTD pimpinan |
| Bridge | Server penghubung kantor dengan mesin AI dan data |
| Hermes | Mesin AI (reasoning, OCR/vision, pencarian web) |
| Gerbang kecukupan | Cek per wilayah: master lengkap + penjualan ≥ 3 bulan, sebelum siklus riset mulai |
| Permintaan Data | Daftar data yang masih kurang, dibuat otomatis dari gerbang kecukupan |
| Rencana Program | Kumpulan kampanye per wilayah untuk 3–12 bulan, disusun Strategi dari data penjualan |
| Horizon | Panjang rencana = jumlah bulan data penjualan, maks 12 |
| Resto sakit | Outlet yang omsetnya turun > 5% atau capaian paket < 50% selama promo |
| Pola | Promo yang berhasil, disimpan untuk dipakai lagi pada momen yang sama |
| TA | Take away (dibawa pulang), mis. "Dada TA" — harganya terpisah dari menu dine-in |
| Slow-moving / stok mengendap | Barang yang lama tidak terjual |
| Net margin | (Pendapatan − HPP) ÷ pendapatan setelah diskon |
| HPP | Harga pokok penjualan / modal per unit |
| PDCA | Plan–Do–Check–Act: evaluasi hasil kampanye untuk siklus berikutnya |
| IAT | Sistem pengecekan agar promo/jadwal posting tidak bentrok |
| OCR | Membaca teks/angka dari gambar atau PDF |
| Mock | Mode simulasi tanpa aksi sungguhan |
