# Spesifikasi M7 — Analis Masalah → Program (draf untuk dicek)

> Disusun 24 Nov 2026 dari diskusi dengan pemilik produk. Belum diimplementasi. Tanda **[ASUMSI]** = usulan
> yang perlu dikonfirmasi. Melanjutkan M6 (`SPEC-M6-SIKLUS-RISET.md`): yang sudah dibangun di M6 dipakai ulang,
> tetapi **pemicunya berubah** — dari "data cukup + momen kalender" menjadi **"ada masalah di data perusahaan"**.

---

## 1. Tujuan

Software ini dipakai untuk **menyelesaikan masalah yang terlihat dari data perusahaan** (D'Besto, F&B) dengan
merancang **program** yang tepat, lalu mengawalnya sampai tujuan tercapai. Contoh:

| Masalah yang terdeteksi | Program yang dirancang (contoh) |
|---|---|
| Resto sakit (PnL simulasi rugi / memburuk) | Paket khusus outlet, event lokal, aktivasi GoFood, perbaikan layanan, penyesuaian jam operasional |
| Stok di gudang / resto menumpuk | Transfer stok antar-outlet, menu/paket penghabis stok, promo terbatas waktu |
| Omset turun, diproyeksikan tidak mencapai target akhir bulan | Program pengejar target: promo jam sepi, kampanye lokal, aktivasi kanal online |
| Kompetitor meluncurkan promo di wilayah yang sama | Program tandingan / pembeda |

Hasilnya **program**, tidak terbatas promo. Setiap program punya **perhitungan yang jelas** (biaya, proyeksi
tambahan omset/laba, titik impas) dan **target tujuan yang terukur**. Program dipantau terus sampai tujuannya
tercapai atau diubah.

---

## 2. Perubahan dibanding M6

| M6 (sekarang) | M7 |
|---|---|
| Siklus mulai saat data wilayah cukup, kampanye disusun dari kalender momen | Siklus mulai saat **Analis mendeteksi masalah**; momen kalender tetap ada sebagai salah satu jenis peluang |
| Hasil = kampanye promo paket | Hasil = **program** dari katalog jenis program (§6), bisa beberapa alternatif per masalah |
| Data internal: penjualan + master | + **stok akhir resto & gudang**, **PnL simulasi** (API), **target bulanan** |
| Riset kompetitor untuk produk prioritas | Riset **per wilayah, fleksibel**, dipicu masalah (+ rutin bila perlu) |
| PDCA di akhir periode promo | **Pemantauan 24 jam**: progres terhadap target dihitung terus, program diperbarui bila melenceng |
| Laporan di layar | Laporan **PDF + Excel** yang bisa diunduh, mengikuti format laporan perusahaan |

---

## 3. Sumber data

### 3.1 Internal
| Data | Isi | Sumber | Status |
|---|---|---|---|
| Penjualan produk | per outlet × produk × kanal × hari | ekspor WIT (sudah dirak M6) → API ERP nanti | ✅ ada |
| Transaksi | per struk: jam, kanal, nilai, item | kolom TanggalTransaksi di ekspor WIT | sebagian (jam belum diolah) |
| Stok akhir | per resto & gudang × item × tanggal | **belum ada** — format ditanyakan (§12) | ❌ |
| PnL simulasi | per outlet: omset, HPP, biaya, laba | **API** (dijanjikan) | ❌ |
| Target bulanan | per outlet / wilayah | **belum ada** — sumber ditanyakan (§12) | ❌ |
| Master | wilayah, outlet, produk, harga, HPP, resep | workbook promo (M6a-2) + template HPP | ✅ sebagian |
| Formulir & laporan perusahaan | contoh format pengajuan/laporan | arsip (formulir promo KKS sudah ada) | sebagian |

Data yang belum ada **tidak ditebak**: setiap detektor yang butuh data itu berhenti dan membuat Permintaan Data,
seperti di M6.

### 3.1b Daftar kebutuhan data (untuk dikumpulkan dari tim)
Prioritas: **A** = dibutuhkan untuk mendeteksi masalah · **B** = untuk merancang & menghitung program ·
**C** = untuk laporan & pengembangan. "Contoh" cukup 1 berkas asli (boleh disamarkan) agar formatnya bisa dibaca.

| # | Data | Kolom inti yang dicari | Periode / frekuensi | Prioritas | Status |
|---|---|---|---|---|---|
| 1 | **PnL simulasi per outlet** | sheet DATA RESTO dari "REKAP SIMULASI ALL RESTO" (omset/hari, COGS %, expend %, % profit, nominal profit, jumlah hari, SPV, ACM) — ekspor .xlsx dulu, API nanti | setiap pembaruan; arsip bulan-bulan sebelumnya untuk tren | A | format ✅, unggah ❌ |
| 2 | **Standar resto sehat** | zona, poin, bobot, batas status (sheet STATUS) | sekali (diperbarui bila berubah) | A | ✅ terpasang |
| 3 | **Target bulanan** per outlet / wilayah | outlet, bulan, target omset (dan target lain bila ada) | per bulan | A | ❌ |
| 4 | **Laporan penjualan produk** (sudah ada formatnya) | sesuai ekspor WIT | harian, **minimal 3 bulan**, idealnya 12 bulan | A | 23 hari |
| 5 | **Stok akhir resto & gudang** | lokasi, item, qty, satuan, nilai/harga, tanggal, kedaluwarsa (bila ada) | harian/mingguan, 1–3 bulan | A | ❌ |
| 6 | **Mutasi stok** (masuk, pemakaian, transfer, waste) | lokasi, item, jenis mutasi, qty, tanggal | sama dengan stok | B | ❌ |
| 7 | **Master outlet lengkap** | outlet, wilayah, area, kota/alamat, jam operasional, status, tanggal buka | sekali | A | sebagian (workbook PAHE menambah 47 outlet Bandung; jam operasional & status belum ada) |
| 8 | **HPP & harga per wilayah** (template dari sistem) | sesuai template `kebutuhan-hpp.csv` | sekali + bila berubah | B | sebagian (1.086 menu kosong) |
| 9 | **Riwayat program/promo yang pernah dijalankan** + hasilnya | nama, jenis, wilayah/outlet, periode, biaya, hasil | 6–12 bulan terakhir | B | 10 formulir (Okt 2025 – Des 2026); **hasilnya belum ada** — butuh penjualan periode-periode itu (#4) |
| 10 | **Contoh perhitungan per jenis program** | event, transfer stok (biaya kirim), KOL/iklan (rate card), platform online (komisi & biaya promo) | sekali | B | promo ✅, lainnya ❌ |
| 11 | **Aturan program** | batas biaya, waktu persiapan minimal, siapa pelaksana tiap jenis | sekali | B | ❌ |
| 12 | **Daftar kompetitor yang dikenal tim** per wilayah + akun resmi D'Besto | nama, kota, akun IG/GoFood | sekali (Scout menambah sendiri) | B | ❌ |
| 13 | **Contoh format laporan perusahaan** | formulir pengajuan per jenis program, laporan bulanan resto, laporan PnL | sekali | C | formulir promo ✅ |
| 14 | **Contoh desain & logo** perusahaan | banner, feed, poster, logo | sekali | C | ❌ |
| 15 | **Ekspor insight media sosial** (sampai API ada) | tanggal, platform, posting, reach, impressions, engagement | per bulan | C | ❌ |
| 16 | **Tanggal berlaku kenaikan harga** (sheet *Kenaikan* / *HARGA BARU*) | tanggal mulai harga baru per wilayah/menu | per perubahan harga | A | ❌ (daftar harga ada, tanggalnya tidak) |

### 3.1c Temuan dari 3 berkas (24 Nov 2026)
Berkas: laporan penjualan 1–23 Nov 2026, workbook promo Tea & Milky (Sumbar), workbook promo PAHE 25K (Bandung).
1. **Workbook PAHE 25K adalah versi lain dari workbook yang sama**, berisi formulir promo lain per wilayah. Gabungan
   kedua workbook = **10 formulir promo** sejak Okt 2025: Sambal Matah (Jabodetabek, Sumut), Milky (Kalsel, Manado),
   Family Bucket (Sumbar; online di Kalsel & Manado, Mar–Apr 2026), Pas Kali (Sumut, Sep–Okt 2026), PAHE 25K (Bandung,
   3 Nov – 3 Des 2026), KKS (Sumbar, 16 Nov – 16 Des 2026). Ini riwayat program yang berharga untuk Pola — **hasilnya
   bisa diukur bila penjualan periode-periode itu diunggah**.
2. **Metode harga tidak selalu "potong 30% margin".** Metode itu cocok untuk KKS, Milky, Sambal Matah, PAHE 25K, tetapi
   Family Bucket berselisih +Rp15.000 s.d. +Rp28.000 dari hitungan dan Pas Kali −Rp2.700 s.d. −Rp4.500. Tampaknya ada
   metode lain (mis. paket online memakai harga online +50%, atau paket besar dihitung berbeda) → **perlu dikonfirmasi**.
3. **Paket bisa berisi item yang sama lebih dari sekali** (PAHE 25K A = 2× Sayap TA + Nasi TA + Lemon Tea TA; C = 3×
   Sayap TA). Finance & PDCA M6 menganggap 1 per item → perlu mendukung jumlah per item.
4. **Bandung** ada di sheet *Target Jabodetabek* (47 outlet), tetapi formulirnya menulis "Wilayah Bandung" dengan target
   dan budget sendiri → perlu dipastikan apakah Bandung wilayah tersendiri atau bagian Jabodetabek.
5. **Kenaikan harga**: sheet *Kenaikan {wilayah}* dan *HARGA BARU* berisi harga sebelum/sesudah kenaikan (umumnya
   +Rp1.000, ada yang +Rp500/+Rp2.000) beserta masukan para **ACM** per area. Varian **Hot** harganya **sama dengan
   menu dasarnya** (Dada Hot = Dada = Rp12.000 → Rp13.000) — menguatkan kandidat nama di Kebutuhan HPP. Sistem belum
   merak sheet ini (rak harga berversi menyusul) dan **tanggal berlakunya tidak tercantum**.
6. **Sheet Kenaikan Online**: harga online = harga resto + persentase per menu (bukan selalu +50%).
7. Target Sumbar versi Family Bucket juga tidak menjumlah 2 outlet terakhir (pola yang sama dengan KKS) — kemungkinan
   rumus GRAND TOTAL di templat perusahaan tidak ikut diperluas saat outlet bertambah.
8. Laporan penjualan sudah memuat **ID transaksi, kasir, jam transaksi, dan kanal** → diagnosis per jam & per struk
   (jumlah transaksi vs nilai per transaksi) bisa dibuat tanpa data tambahan.

### 3.2 Eksternal
- **Produk D'Besto**: dari data penjualan (sudah ±638 produk) dicocokkan dengan menu resmi (website / GoFood) yang
  dicari Scout.
- **Kompetitor per wilayah, fleksibel**: daftar awal (Sabana, D'Kriuk, McDonald's, KFC, …) ditambah kompetitor lokal yang
  ditemukan Scout di kota outlet (mis. pencarian "ayam goreng {kota}"). Bos bisa menambah/menghapus kompetitor per wilayah.
- **Program kompetitor**: promo, paket, harga, event yang sedang berjalan — dengan tautan sumber dan tanggal
  (temuan > 60 hari dibuang, sama seperti M6b).

---

## 4. Analis: detektor masalah

Setiap detektor menghasilkan **Masalah** dengan: jenis, lokasi (outlet/wilayah/gudang), tingkat keparahan, angka
buktinya, sejak kapan, dan status (`baru` → `ditangani` → `selesai` / `kambuh`). Masalah yang sama tidak dibuat
dua kali; angkanya diperbarui.

| # | Detektor | Data | Aturan awal **[ASUMSI]** — bisa diubah Bos |
|---|---|---|---|
| D1 | **Resto sakit** | PnL simulasi | Standar perusahaan (§4.1): zona per sisi → poin × bobot → capaian; masalah bila **KURANG SEHAT** atau **TIDAK SEHAT** |
| D2 | **Tidak capai target bulan ini** | penjualan harian + target bulanan | Proyeksi akhir bulan = omset sejauh ini + rata-rata harian (dengan pola hari dalam minggu) × sisa hari; masalah bila proyeksi < target. Dicek setiap hari |
| D3 | **Omset turun** | penjualan | Per outlet / wilayah / kanal / produk: minggu ini vs rata-rata 4 minggu sebelumnya turun > ambang |
| D4 | **Stok menumpuk** | stok akhir + penjualan | Hari persediaan (stok ÷ rata-rata pemakaian harian) > ambang, atau mendekati kedaluwarsa. Resto & gudang |
| D5 | **Produk lemah** | penjualan | Produk baru yang tidak naik setelah N minggu; produk yang pangsanya turun tajam |
| D6 | **Ancaman kompetitor** | riset Scout | Promo/produk kompetitor baru di wilayah yang menyasar kategori yang sama |
| D7 | **Peluang momen** | kalender | Momen besar mendatang (Ramadan, Lebaran, gajian, …) — dari M6b |

### 4.1 Resto sakit — 4 sisi (keputusan #8, #9)
Resto sakit ditentukan dari PnL simulasi per outlet, dilihat dari empat sisi, memakai **standar perusahaan** (sheet
STATUS pada "2026.11 REKAP SIMULASI ALL RESTO"):

| Sisi | Ukuran | Merah (1) | Oranye (2) | Kuning (3) | Hijau (4) | Putih (5) | Bobot |
|---|---|---|---|---|---|---|---|
| **Omset** | omset per hari | ≤ 2.000.000 | ≤ 3.500.000 | ≤ 5.500.000 | ≤ 9.000.000 | > 9.000.000 | 40% |
| **COGS** | % omset | ≥ 73 | ≥ 71 | ≥ 70 | ≥ 68 | < 68 | 30% |
| **Biaya** (expense) | % omset | > 25 | > 23 | > 20 | > 15 | ≤ 15 | 15% |
| **Profit** (net) | % omset | ≤ 5 | ≤ 6 | ≤ 8 | ≤ 10 | > 10 | 15% |

**Capaian** = Σ(bobot × poin) ÷ 5 → **SEHAT** ≥ 75% · **KURANG SEHAT** 50–75% · **TIDAK SEHAT** < 50%.

Dicek terhadap seluruh baris DATA RESTO Nov 2026: zona dan capaian cocok, kecuali satu baris yang zona biayanya di
sheet tampak salah ketik. Bila status di sheet berbeda dengan hitungan,
kartu dan ringkasan menandainya. Bos dapat mengubah batas zona, bobot, dan batas status (dan mengembalikannya).

Sisi berzona Merah/Oranye/Kuning menentukan **jenis program** yang dicari, karena penyebabnya berbeda; tujuan program
adalah capaian ≥ 75% (SEHAT), dengan target per sisi = masuk zona Hijau:

| Sisi | Ukuran | Bermasalah bila | Arah program |
|---|---|---|---|
| **Omset** | omset vs target bulanan, vs bulan lalu, vs outlet sejenis | di bawah target / turun dari periode sebelumnya | menaikkan transaksi: promo, event, kampanye lokal, aktivasi online |
| **Expense** (biaya operasional) | expense ÷ omset, rincian per pos (gaji, sewa, utilitas, marketing, komisi ojol, …) | rasio di atas standar atau pos tertentu melonjak | efisiensi: jam operasional, penjadwalan tenaga, renegosiasi biaya |
| **COGS** | COGS ÷ omset aktual vs COGS teoretis dari resep/HPP | di atas standar atau jauh di atas teoretis (indikasi waste/kebocoran/harga bahan naik) | kontrol bahan: stok, resep, waste, penyesuaian harga/menu |
| **Net profit** | laba bersih & margin bersih | rugi atau margin di bawah batas | kombinasi dari sisi yang paling menekan laba |

Setiap kartu resto sakit menampilkan status & capaian, ACM/SPV, keempat sisi (nilai, zona, poin × bobot, target zona
hijau) dan tren 3 periode, supaya Bos langsung melihat **kenapa** resto itu sakit — bukan hanya bahwa ia sakit. Di atas
daftar masalah ada **Kesehatan resto**: jumlah SEHAT / KURANG / TIDAK SEHAT, tabel per ACM (seperti LIVE COUNT), dan
daftar semua resto dengan zona tiap sisi.

### Diagnosis (sebelum merancang program)
Untuk tiap masalah, Analis memecah penyebabnya dari data transaksi agar programnya tepat sasaran:
jumlah transaksi vs nilai per transaksi, kanal (POS vs online), jam & hari, produk yang turun, perbandingan dengan
outlet sejenis di wilayah yang sama, dan aktivitas kompetitor di kota itu.

---

## 5. Pemantauan 24 jam

- **Data internal** dicek ulang setiap kali data masuk (upload, sinkron API) dan secara berkala **[ASUMSI: tiap 1 jam]** —
  tanpa biaya AI.
- **API** (PnL simulasi, stok, penjualan/ERP) ditarik berkala dengan checkpoint (§14 M6) begitu API tersedia.
- **Riset kompetitor** (memakai AI, berbiaya): **saat dibutuhkan** — ketika ada masalah baru atau program baru disusun
  untuk wilayah itu. Hasil disimpan dan dipakai ulang; riset ulang paling cepat **sekali sehari per wilayah**.
- Masalah baru, program baru, atau program yang melenceng → **langsung** muncul di antrean Bos (Quest Log + log).

---

## 6. Katalog jenis program

Satu masalah bisa menghasilkan **beberapa alternatif program**, diurutkan dari dampak/kelayakan terbaik. Setiap
jenis punya perhitungan wajib dan target tujuannya sendiri.

| Jenis | Cocok untuk | Perhitungan (Finance) | Target tujuan (contoh) |
|---|---|---|---|
| **Promo paket** | D1–D3, D5, D7 | Metode perusahaan §10 M6 (potongan 30% margin, Rp500, target per outlet, budget) | omset paket ≥ target, omset outlet naik |
| **Menu / paket penghabis stok** | D4 | nilai stok yang terselamatkan vs potongan harga; margin tetap ≥ batas | stok turun ke X hari persediaan sebelum tanggal Y |
| **Transfer stok antar-outlet / dari gudang** | D4 | biaya kirim vs nilai stok & risiko kedaluwarsa; outlet penerima yang pemakaiannya tinggi | stok outlet asal normal, tanpa kehabisan di outlet penerima |
| **Event / aktivasi lokal** | D1–D3 | biaya event (tempat, materi, hadiah, tenaga) vs proyeksi tambahan transaksi; titik impas | tambahan transaksi/hari selama & sesudah event |
| **Kampanye lokal / KOL** | D1–D3, D6 | biaya KOL/iklan vs jangkauan & konversi (pakai data PDCA/Pola bila ada) | kunjungan/omset outlet naik X% |
| **Aktivasi kanal online (GoFood/Grab/Shopee)** | D3 (kanal online turun), D6 | biaya promo platform/komisi vs tambahan pesanan | pangsa online kembali ke ≥ X% |
| **Penyesuaian jam operasional** | D1 (biaya tinggi di jam sepi) | penghematan biaya (dari PnL) vs omset yang hilang di jam itu | laba outlet naik tanpa omset turun > X% |
| **Perbaikan layanan / operasional** | D1, D3 (jika penyebabnya bukan harga) | biaya perbaikan vs pemulihan omset | indikator layanan / omset pulih |
| **Kampanye momen** | D7 | seperti promo paket | seperti promo paket |

Aturan umum:
- **Tidak ada rumus karangan**: perhitungan promo mengikuti metode perusahaan dari arsip; jenis program lain
  memakai perhitungan biaya-manfaat sederhana yang **ditunjukkan langkahnya** di laporan. Bila perusahaan punya contoh
  perhitungan untuk jenis itu (mis. formulir event), Finance menirunya (sama seperti `promo_calc`).
- **Batas biaya** **[ASUMSI]**: biaya program ≤ X% dari tambahan laba yang diproyeksikan, dan program dengan titik impas
  lebih lama dari periodenya ditandai berisiko. Angka X ditetapkan Bos (§12).
- Setiap program wajib punya **target angka + tenggat**. Program tanpa target terukur tidak boleh diajukan.

---

## 7. Tujuan & pengawalan program

- Program yang berjalan dihitung progresnya terhadap target **setiap hari** (dari data yang masuk).
- **Melenceng** (proyeksi tidak mencapai target pada tenggat) → Analis menyusun **pembaruan program** (tambah/ganti
  aksi, geser fokus outlet, naikkan intensitas) → diajukan ulang ke Bos (keputusan M6 #8).
- **Tercapai** → program selesai, disimpan sebagai **Pola** (M6e) beserta konteks masalahnya, dipakai lagi untuk
  masalah serupa.
- Masalah yang **kambuh** setelah program selesai dicatat agar Analis belajar program mana yang hasilnya bertahan.

---

## 8. Persetujuan & laporan

- Saat ini **hanya Bos** yang menerima dan memutuskan (Setuju / Revisi / Tolak) per program, diurutkan dari yang
  paling mendesak (keparahan masalah, lalu tanggal aksi).
- **Laporan bisa diunduh dalam dua bentuk:**
  - **PDF** untuk dibaca dan dibagikan Bos ke tim;
  - **Excel** untuk diolah tim (perhitungan lengkap, target per outlet, jadwal aksi, penanggung jawab).
- **Format mengikuti laporan perusahaan yang ada.** Untuk promo: struktur formulir pengajuan promo (seperti formulir
  KKS: kepala formulir, periode, paket & perhitungan per item, target per outlet, budget media, kolom tanda tangan).
  Untuk jenis program lain: struktur serupa; bila perusahaan punya format sendiri (mis. formulir event, laporan transfer
  stok), contohnya diminta lewat Permintaan Data lalu ditiru.
- Isi laporan program: masalah & buktinya, diagnosis, temuan kompetitor (dengan sumber), alternatif yang dipertimbangkan,
  program terpilih, perhitungan, target & tenggat, jadwal aksi, materi desain (bila ada), dan cara pemantauannya.

---

## 9. Yang dipakai ulang dari M6

| Bagian M6 | Dipakai untuk |
|---|---|
| Arsip & rak berlabel, upload data besar, Permintaan Data | semua data internal baru (stok, PnL, target) |
| Kecukupan data per wilayah | prasyarat tiap detektor |
| Scout (riset web dengan sumber) | riset kompetitor per wilayah |
| Finance metode perusahaan | program jenis promo; pola "tiru contoh perusahaan" untuk jenis lain |
| Desain banner (gaya dari arsip) | materi program yang butuh visual |
| Antrean & keputusan Bos, penulisan rencana atomik | antrean program |
| PDCA, resto sakit, Pola, usulan perombakan | pengawalan program (§7), menjadi pemantauan harian |

---

## 10. Model data baru (ringkas)

- `Problem` — jenis, lokasi, keparahan, bukti (angka + sumber), status, riwayat.
- `Program` — jenis (§6), masalah yang ditangani, alternatif, perhitungan, target (KPI + nilai + tenggat), aksi &
  jadwal, status (draf → menunggu Bos → berjalan → selesai / diperbarui), progres harian.
- `CompetitorWatch` — wilayah, kompetitor, temuan (produk, harga, program, sumber, tanggal).
- Rak baru: `stock_snapshot` (resto/gudang × item × tanggal), `pnl_outlet` (outlet × periode), `target_monthly`.

---

## 11. Urutan implementasi usulan

| Langkah | Isi | Hasil yang bisa dicek |
|---|---|---|
| **M7a** ✅ | Entitas Masalah + detektor dari data yang **sudah ada** (D3 omset turun, D5 produk lemah, D7 momen) + pemantauan berkala | Daftar masalah dengan bukti angka, muncul otomatis |
| **M7b** ✅ | Rak & konektor data baru: stok (upload dulu), target bulanan, PnL simulasi (adapter API, sementara upload) → D1, D2, D4 | Resto sakit, proyeksi target, stok menumpuk terdeteksi |
| **M7c** ✅ | Katalog program + generator alternatif per masalah + perhitungan & target per jenis | Masalah → 1–3 program dengan perhitungan & target |
| **M7d** ✅ | Riset kompetitor per wilayah (daftar fleksibel, dipicu masalah, cache harian) + pencocokan produk D'Besto | Temuan kompetitor per wilayah dengan sumber |
| **M7e** ✅ | Laporan PDF + Excel mengikuti format perusahaan | Bos mengunduh laporan program |
| **M7f** ✅ | Pengawalan harian: progres vs target, program melenceng → pembaruan ke Bos | Program yang melenceng memunculkan usulan pembaruan |

---

### Status M7a (selesai 24 Nov 2026)
- `bridge/analyst.py` — Analis berjalan setiap arsip berubah (setelah gerbang kecukupan), saat bridge menyala, dan
  **berkala tiap jam** (`ANALYST_INTERVAL_S`, aktif bila scheduler menyala). Membaca rak penjualan lewat koneksi SQLite
  baca-saja. Periode: **7 hari data terbaru vs 28 hari sebelumnya** (diukur dari tanggal data terakhir, bukan hari ini).
- Detektor dari data penjualan saja: **omset turun** (outlet & wilayah), **penjualan online turun** (GoFood/Grab/Shopee
  per wilayah), **produk melemah** (turun jauh lebih cepat dari wilayahnya, pangsa ≥ 1%), **produk baru belum naik**
  (mulai dijual ≥ 2 minggu lalu, pangsa < 0,3%), **peluang momen** (momen besar ≤ 45 hari). Keparahan: ≥ 25% tinggi,
  ≥ 15% sedang, lainnya rendah. Ambang disimpan di `analystRules` dan bisa diubah Bos.
- **Diagnosis per outlet**: transaksi/hari vs nilai per transaksi (penyebab utama), jam yang paling turun
  (pagi/siang/sore/malam), kanal, dan produk penyumbang penurunan. Laporan WIT tidak punya nomor struk: **struk =
  outlet + waktu transaksi + kasir** (kolom `ID` ternyata kode outlet). Rak baru `sales_hourly` (tanggal × outlet × kanal
  × jam: jumlah struk, omset). Data yang diunggah sebelum M7a tidak punya jam/struk → diagnosis meminta unggah ulang.
- Masalah tidak dobel: sama → diperbarui (riwayat 10 terakhir); tidak terdeteksi lagi → `selesai`; muncul lagi →
  **kambuh** (dihitung). Masalah tinggi/sedang baru → Quest Log; semua → log.
- **Kebutuhan data** (`bridge/needs.py`): 16 butir §3.1b dengan status otomatis dari arsip (ada/sebagian/belum),
  tampil paling atas di Pusat Data → Kecukupan, bisa diunduh (`GET /bridge/needs.csv`).
- API: `GET /bridge/problems`, `POST /bridge/problems/run`, `PUT /bridge/analyst/rules`, `GET /bridge/needs(.csv)`.
  Event `problems.updated`; snapshot memuat `analyst` & `needs`.
- UI: Papan Strategi → tab **Masalah** (filter wilayah, kartu dengan bukti, diagnosis, kambuh, aturan deteksi).
- Uji: 6 tes skenario (outlet −41% dengan diagnosis "jumlah transaksi −44%, nilai/struk +6%, pagi −66%", wilayah,
  online, produk melemah vs ikut turun bersama wilayah, produk baru, momen, siklus aktif → selesai → kambuh, data lama
  tanpa jam) + API; 104 tes bridge lulus. Diuji langsung di UI dengan data contoh tes.
- Belum (M7b): resto sakit (PnL), proyeksi target bulanan, stok menumpuk — menunggu datanya; tercantum di Kebutuhan data.

### Status M7b (selesai 24 Nov 2026)
- `bridge/opsdata.py` — rak baru `pnl_outlet`, `target_monthly`, `stock_snapshot`, `stock_move`, dikenali otomatis dari
  nama kolom (toleran huruf/spasi + sinonim, mis. omzet/revenue, laba bersih/net profit, HPP/COGS). **Template CSV**
  per jenis (`GET /bridge/templates/{pnl|target|stok|mutasi}.csv`) — tautannya ada di daftar Kebutuhan data.
  Kolom biaya PnL di luar template tetap diterima sebagai rincian expense; Total Expense & Net Profit dihitung bila kosong.
- **Konektor API**: sumber API (Pusat Data → Integrasi API) yang mengembalikan baris JSON dengan nama kolom yang sama
  otomatis masuk rak yang sama (setiap sinkron = tarik penuh, data lama sumber itu diganti) lalu Analis jalan ulang.
  Begitu dokumentasi API PnL/stok perusahaan ada, cukup memetakan nama field-nya.
- Detektor baru di Analis (`bridge/analyst_ops.py`):
  - **Resto sakit (4 sisi)** dari periode PnL terbaru per outlet: omset (capaian target bulanan / turun vs periode
    lalu), COGS % omset, expense % omset (+ 3 pos biaya terbesar), net profit/margin. Rugi → tinggi; ≥ 2 sisi → sedang;
    1 sisi → rendah. Kartu menampilkan tabel 4 sisi, tren 3 periode, dan **arah program** per sisi (§4.1).
  - **Proyeksi target akhir bulan** per outlet & wilayah: omset s.d. tanggal data terakhir + rata-rata per hari-dalam-minggu
    (4 minggu terakhir) × sisa hari; masalah bila proyeksi < target; menampilkan kebutuhan omset per hari. Kekurangan
    ≥ 10% tinggi, ≥ 5% sedang.
  - **Stok menumpuk** per lokasi (resto/gudang): hari persediaan = stok ÷ pemakaian harian (dari mutasi pakai/transfer/
    waste 28 hari, atau selisih dua stok bila mutasi belum ada) > batas (resto 14, gudang 30 hari **[ASUMSI]**), atau akan
    **kedaluwarsa sebelum terpakai** (≤ 7 hari → tinggi).
- **Standar resto sakit** (`PUT /bridge/standards/sick`, Bos): COGS maks, expense maks, margin bersih min, omset turun
  maks, capaian target min. Sampai ditetapkan, nilai awal **sementara** (COGS 40%, expense 45%, margin 0%, turun 10%,
  target 100%) dipakai dan setiap kartu menulis "standar sementara".
- Uji: 7 tes (pembacaan bulan & jenis, PnL dengan pos biaya perusahaan, resto sakit + standar Bos, proyeksi target
  outlet/wilayah, stok mutasi/selisih/kedaluwarsa, rekaman API → rak + Kebutuhan data, template & endpoint);
  111 tes bridge lulus. Diuji langsung di UI dengan data contoh tes.

### Status M7c (selesai 24 Nov 2026)
- `bridge/programs.py` — setiap scan Analis membuat ulang **1–3 alternatif program** untuk tiap masalah aktif (bukan
  peluang momen, yang ditangani Rencana Program M6), diurutkan: layak dulu, lalu manfaat bersih terbesar. Masalah yang
  sudah dipilih programnya tidak dibuat ulang; usulan untuk masalah yang selesai menjadi `kedaluwarsa`.
- Katalog: promo paket, event/aktivasi lokal, kampanye lokal/KOL, aktivasi kanal online, promo jam sepi, efisiensi
  operasional, kontrol bahan (COGS), menu/paket penghabis stok, transfer stok. Pemilihan dari masalah & diagnosisnya:
  transaksi turun → kampanye lokal/event; nilai per struk turun → promo paket; jam tertentu turun ≥ 20% → promo jam sepi;
  GoFood/Grab/Shopee turun → aktivasi online; resto sakit → program per sisi yang bermasalah (omset → promo/kampanye,
  expense → efisiensi, COGS → kontrol bahan, rugi → + promo); stok → penghabis & transfer.
- Isi tiap program: tujuan terukur dari bukti masalahnya (mis. "kembali ke Rp555.429/hari", "menutup kekurangan target
  Rp909.091/hari di 11 hari"), aksi, jadwal (mulai hari ini + 3 hari), pos biaya, proyeksi (tambahan omset, margin,
  laba kotor / penghematan, manfaat, biaya, bersih, ROI, balik modal), kelayakan (biaya ≤ 50% manfaat **[ASUMSI]**).
- **Setiap angka bersumber**: *arsip* (harga poster/spanduk/KOL dari sheet Budget, hemat pelanggan dari paket formulir
  promo, margin dari PnL outlet atau median margin menu wilayah, baseline dari bukti masalah), *asumsi* (nilai awal di
  `programParams`, bisa diubah Bos → "diubah Bos"), *pola* (disiapkan untuk hasil program nyata). Program tanpa manfaat
  tidak ditampilkan bila ada alternatif lain.
- Bos memilih satu program per masalah (`POST /bridge/programs/{id}/decision` choose/reject + catatan); alternatif lain
  menjadi "tidak dipilih". API lain: `GET /bridge/programs`, `PUT /bridge/programs/params`. Event `programs.updated`.
- UI: di tab Masalah, setiap kartu masalah memuat blok **Usulan program** (kartu per alternatif dengan tujuan, aksi,
  angka, peringatan kelayakan, rincian biaya & asumsi berlabel sumber, tombol Pilih/Tolak) + editor **Asumsi perhitungan**.
- Perbaikan: penghentian bridge kini menunggu pekerjaan sesudah parsing (cek kecukupan → Analis → program) selesai
  sebelum database ditutup — sebelumnya bisa crash saat mati.
- Uji: 5 tes (alternatif & urutan untuk outlet turun, harga poster dari arsip, hemat pelanggan dari arsip & asumsi diubah
  Bos, program resto sakit/stok + margin dari PnL, pilih → tidak dibuat ulang → masalah selesai → kedaluwarsa) + API;
  116 tes bridge lulus. Diuji langsung di UI dengan data contoh tes.
- Belum: laporan PDF/Excel (M7e), riset kompetitor per wilayah (M7d), eksekusi & pemantauan program terpilih (M7f).

### Status M7d (selesai 24 Nov 2026)
- `bridge/competitors.py` — **daftar kompetitor fleksibel**: daftar awal (Sabana, D'Kriuk, McDonald's, KFC) berlaku semua
  wilayah; Bos menambah/menghapus per wilayah atau untuk semua wilayah (kompetitor nasional bisa disembunyikan di satu
  wilayah); kompetitor lokal yang ditemukan Scout otomatis masuk dengan label "ditemukan Scout".
- **Riset saat dibutuhkan** (keputusan #7): otomatis ketika Analis menemukan masalah tinggi/sedang **baru** (atau kambuh) di
  suatu wilayah, atau ketika Bos menekan *Riset sekarang*; paling sering **sekali per 24 jam per wilayah** (Bos boleh
  memaksa). Hermes `web_search` menerima kota-kota outlet wilayah itu (dari master outlet/area), daftar kompetitor, dan
  **produk D'Besto terlaris di wilayah itu** (60 hari) agar setiap temuan dipetakan ke produk yang disaingi.
- Validasi temuan: wajib URL http(s) + tanggal ≤ 60 hari (sisanya dibuang & dihitung), maks 15 per riset, produk yang
  disaingi hanya diterima bila memang dijual D'Besto di wilayah itu. Rak `competitor_watch`, status riset `competitorRuns`.
  Hermes mati → status "tidak tersedia", tidak ada yang dikarang.
- Detektor **ancaman kompetitor** (D6): promo kompetitor ≤ 14 hari di suatu wilayah → masalah (sedang bila menyaingi
  produk kita, selain itu rendah) → usulan program tandingan (promo paket, kampanye lokal, aktivasi online).
- Usulan program untuk wilayah yang punya temuan menampilkan **konteks kompetitor** (3 temuan teratas, bersumber) dan aksi
  "Bandingkan dengan kompetitor …".
- API: `GET/PUT /bridge/competitors`, `POST /bridge/competitors/research` {region, force}. Event `competitors.updated`.
- UI: **Menara Pengamat** (mode bridge) → tab *Pantau kompetitor per wilayah* (chip kompetitor + sumbernya, tambah/hapus,
  riset sekarang, status riset terakhir, tabel temuan dengan tautan) dan *Scan bebas* (fitur lama).
- Uji: 6 tes (daftar fleksibel, riset + validasi + batas harian + kompetitor baru, pemetaan produk, ancaman & konteks
  program, riset otomatis sekali saat masalah baru, tanpa Hermes) + API; 122 tes bridge lulus. Diuji di UI dengan hasil
  riset tiruan (bridge uji tanpa Hermes) — **riset web sungguhan belum dicoba** karena perlu Hermes aktif.

### Status M7e (selesai 24 Nov 2026)
- `bridge/reports.py` — dua laporan, masing-masing dibangun sekali lalu dirender ke **PDF dan Excel**:
  - **Formulir pengajuan program** (M7c): kop D'Besto · Evalinda Berkah Mandiri · Divisi Pemasaran, pemohon/jabatan,
    tanggal pengajuan/mulai/selesai, jenis pekerjaan, periode, untuk keperluan, wilayah/resto; lalu masalah & bukti
    (+ tabel 4 sisi untuk resto sakit), diagnosis, kompetitor terkait (bersumber), alternatif yang dipertimbangkan,
    program (tujuan, periode, aksi), perhitungan (pos biaya + sumber, proyeksi, ROI, balik modal, kelayakan), asumsi &
    sumber angka, pemantauan, kolom tanda tangan.
  - **Formulir pengajuan promo** (M6 kampanye): kolom persis formulir perusahaan per item (Harga In PB1, Harga ex PB1,
    HPP, Margin, Margin setelah promo, Profit %, Slashing value, Harga setelah Pot), Harga Ex/In TAX PB1, pembulatan
    Finance & harga final Bos, customer discount, metode; **Target per outlet** (Resto, Penjualan, Rata-rata Omset, Target
    Pencapaian Promo, target paket, perkiraan profit, total 30 hari); **Budget media**; alasan Strategi; tanda tangan.
    Excel-nya berisi sheet **Promo · Target · Budget** seperti workbook perusahaan.
  - Pemohon & nama/jabatan tanda tangan diambil dari formulir promo perusahaan di arsip (wilayah yang sama lebih dulu),
    dicetak sebagai referensi (persetujuan di sistem tetap satu peran Bos).
- **Tanpa dependensi baru**: `bridge/pdfw.py` (PDF A4, Helvetica, teks dibungkus, tabel dengan header berulang di halaman
  baru, nomor halaman) dan `bridge/xlsxw.py` (XLSX: banyak sheet, angka sebagai angka sehingga bisa dijumlah, gaya
  header/total, lebar kolom). Tidak memasang paket ke venv Hermes.
- API: `GET /bridge/reports/program/{id}.pdf|xlsx`, `GET /bridge/reports/campaign/{id}.pdf|xlsx`. UI: tombol ⬇ PDF / ⬇ Excel
  di setiap kartu program dan di kartu kampanye Baki Persetujuan (bila Finance lengkap).
- Perbaikan stabilitas: `Store.close()` kini mengambil kunci (menutup koneksi saat thread lain sedang memakainya
  membuat proses crash), dan shutdown modul Sources menunggu pekerjaan latarnya. Suite tes lulus 6× berturut-turut.
- Uji: penulis PDF (validasi xref, halaman ke-2, karakter khusus) & XLSX (XML valid, escape), laporan program & promo
  (isi kunci, sheet Promo/Target/Budget, angka sebagai angka), endpoint; diuji langsung — keempat unduhan dari UI.
- Belum: format laporan perusahaan untuk jenis program selain promo (menunggu contoh dari tim — butir 13 Kebutuhan data).

### Status M7f (selesai 24 Nov 2026)
- `bridge/tracking.py` — program yang dipilih Bos dikawal setiap scan Analis (data masuk + tiap jam):
  `dipilih` → `berjalan` (tanggal mulai tiba) → `tercapai` / `tidak tercapai` (periode selesai dan datanya sudah ada).
  Selama berjalan: progres terhadap tujuan; bila sudah ≥ 3 hari data dan progres < 50% → **melenceng** + **usulan
  pembaruan** ke Bos (jalankan juga alternatif terbaik yang manfaat bersihnya positif, atau perpanjang program ½ durasi).
  Progres yang pulih ≥ 50% mengembalikan status ke berjalan. Usulan tidak dibuat dobel.
- Ukuran tujuan diambil dari rak yang sama dengan masalahnya: omset per hari (outlet / wilayah / online / produk) vs
  tujuan "kembali ke sebelum turun"; pangsa produk baru ≥ 1%; omset bulan ini (proyeksi, lalu realisasi di akhir bulan)
  vs target; 4 sisi PnL periode sesudah program dimulai; hari persediaan stok terbaru.
- **Tercapai → pola program** (`programPatterns`): kenaikan omset nyata per jenis program. Perhitungan program berikutnya
  memakai pola ini (label sumber "pola: n program tercapai") menggantikan asumsi untuk promo paket, kampanye lokal, event,
  aktivasi online, dan promo jam sepi; pola yang masalahnya **kambuh** dicatat dan bobotnya dikurangi.
- **Tidak tercapai** → catatannya disimpan; masalah yang masih aktif mendapat usulan program baru (ID baru, catatan lama
  tidak tertimpa; jenis yang pernah ditolak Bos tidak diusulkan lagi). Urutan scan: pengawalan dulu, baru usulan, sehingga
  program yang baru selesai langsung membuka putaran usulan berikutnya.
- API: `POST /bridge/program-proposals/{id}/decision` {accept}. State program kini memuat `proposals` & `patterns`.
- UI (tab Masalah): **Usulan pembaruan program** (Terima/Tolak), **Program terpilih & pengawalannya** (status, periode,
  tujuan, bilah progres: sekarang vs tujuan, data s.d.), **Pola program yang berhasil**; kartu program menampilkan progresnya.
- Uji: 5 tes skenario (belum mulai → tercapai → pola dipakai perhitungan baru; melenceng → usulan perpanjang → diterima;
  alternatif menguntungkan → tambah alternatif; tidak tercapai → usulan baru tanpa menimpa) + API; 156 tes bridge lulus
  stabil 3×. Diuji langsung di UI (data contoh tes): program melenceng, usulan diterima, program tambahan terjadwal.
- Catatan: detektor "omset turun" membandingkan dengan 28 hari sebelumnya — omset yang **terus** rendah lama-lama tidak
  lagi terbaca "turun". Untuk itu ada proyeksi target bulanan & resto sakit (PnL), yang membandingkan dengan target/standar.

### Penyesuaian dengan "REKAP SIMULASI ALL RESTO" (25 Nov 2026)
- `bridge/health.py` — standar perusahaan (zona → poin → bobot → capaian → status), dapat diubah Bos
  (`PUT /bridge/standards/sick` dengan `sides`/`sehatPct`/`kurangPct`, atau `{"reset": true}`). Persen dibandingkan pada
  2 desimal, sama seperti tampilan sheet. Standar lama sementara (COGS 40% dst.) dihapus.
- Importir (`opsdata.parse_sim`): sheet DATA RESTO / DATA RESTO NGEUMI / DATA RESTO DSRUPUT dikenali walau header-nya di
  bawah baris judul kelompok dan nama kolom berulang (OMSET ×4, COGS ×2, EXPEND ×2) — kolom dibedakan dari isinya
  (tanggal, teks zona, omset per hari vs total). Angka format Indonesia (923.919 · 71,07%) dan ekspor .xlsx (tanggal
  serial, persen pecahan) sama-sama terbaca. Disimpan: persen per sisi, omset/hari, jumlah hari, COGS BOM, status &
  capaian dari sheet (untuk pembanding); Rupiah diturunkan dari persen untuk laporan. Brand dari nama sheet.
- **Resto → SPV → ACM** (`outlet_org`): dari DATA RESTO dan DATABASE AREA COVER. Nama pendek di sheet ("AIR DINGIN")
  dicocokkan dengan nama outlet penjualan ("PADANG - AIR DINGIN") untuk wilayahnya.
- Analis: `health_rows` (periode terbaru tiap resto) → ringkasan per ACM (`healthSummary`, `healthRows`) → masalah untuk
  yang tidak SEHAT (TIDAK SEHAT → tingkat tinggi, KURANG SEHAT → sedang; dampak = rugi per hari).
- Program: baseline omset per hari dari sisi omset; kontrol bahan menghitung kelebihan COGS terhadap batas zona hijau;
  tujuan = capaian ≥ 75%. Pengawalan: progres = kenaikan capaian menuju 75%; tercapai bila resto SEHAT.
- Laporan PDF/Excel: tabel sisi berisi nilai, zona, poin × bobot, target zona hijau; judul memuat capaian, ACM, SPV.
- UI tab Masalah: **Kesehatan resto** (jumlah per status, tabel per ACM yang bisa diklik untuk menyaring, daftar semua
  resto dengan zona), filter ACM, tabel zona di kartu, editor **Standar resto sehat**.
- Belum: REKAP OMSET RESTO (omset harian per resto) & STATUS SINKRONASI HARIAN belum dibaca (omset harian sudah dari
  laporan penjualan WIT); Ngeumi & D'Sruput ikut dinilai dengan standar yang sama — perlu dikonfirmasi apakah standarnya
  sama. Akses langsung ke Google Sheet belum ada (unggah ekspor .xlsx; nanti akun layanan/API).
- Uji: 3 tes baru (zona & bobot perusahaan + ubah/kembalikan standar, sheet DATA RESTO lengkap dengan baris judul &
  angka format Indonesia, DATABASE AREA COVER) + API; 158 tes bridge lulus stabil 3×. Diuji langsung di UI dengan data
  contoh (bukan data perusahaan).

### Google Sheets sebagai sumber data (25 Nov 2026)
- Data asli perusahaan ada di Google Sheets dan diisi resto setiap hari → diperlakukan seperti API (keputusan #10).
  `bridge/gsheets.py`: login OAuth akun Bos (client *Desktop app*, PKCE, scope **spreadsheets.readonly** saja — token
  dengan izin lebih dari baca ditolak), refresh token & client secret hanya di SQLite lokal. `SheetsReader` ≤ 50
  permintaan/menit dengan backoff 429/5xx. `GoogleSync`: rekap (DATA RESTO, NGEUMI, DSRUPUT, DATABASE AREA COVER) → rak
  yang sama dengan unggahan; link per resto diambil dari *smart chip* kolom A; file resto dibaca ulang bila tanggal update
  di rekap berubah atau sudah > 24 jam. Jadwal default 1 jam (bisa 30 mnt – 1 hari). Sumber tercatat sebagai
  `GS-REKAP` (type `gsheet`); menghapusnya membersihkan semua baris `GS-*`.
- `bridge/gsresto.py`: template file *PNL SIMULASI* per resto → `stock_snapshot` (INPUT DATA SO), `stock_move` masuk
  (INPUT ORDER) & pakai (INPUT DATA BOM), `item_variance` (Lap Data Order & Data Stock: stok awal, order, stok akhir,
  terpakai vs WIT, selisih Rp), `pnl_line` (Lap Laba_Rugi Harian), `outlet_daily` (TC/APC harian), `resto_file` (COGS
  BOM, status OVER/UNDER USE, update SO). Lokasi = nama lengkap "KOTA - RESTO" (sama dengan laporan penjualan).
- **Tidak ada stok gudang utama** (keputusan #11): stok menumpuk per resto (SO ÷ pemakaian BOM); transfer stok =
  antar-resto **sekota** yang persediaannya < 7 hari (jumlah = kelebihan vs kebutuhan 7 hari penerima).
- Resto sakit kini memuat: tanggal input omset terakhir (tertinggal ≥ 3 hari ditandai), selisih bahan terbesar, biaya
  terbesar, dan catatan "stok akhir belum diisi" (COGS PnL tanpa persediaan akhir) dengan COGS BOM sebagai pembanding.
  Program kontrol bahan menyebut bahan dengan selisih terbesar.
- Endpoint: `GET /bridge/google`, `PUT /bridge/google/client`, `POST /bridge/google/auth/start`,
  `GET /bridge/google/callback`, `DELETE /bridge/google/auth`, `PUT /bridge/google/config`, `POST /bridge/google/sync`.
- **Semua yang ada di sheet ditarik** (keputusan #12). `bridge/gsdash.py` — dashboard yang ditautkan di LIVE COUNT
  (ditemukan otomatis dari *smart chip*): DATA STATUS RESTO (tab per bulan → `pnl_outlet` riwayat, nama resto
  disamakan dengan nama di rekap), SEARCHING BAR APC/TC (tab per bulan → `outlet_daily` + `master_outlet` per AREA),
  MARGIN PENJUALAN PRODUK (DB PENJUALAN → `product_month` + `price_region`; MARGIN PENJUALAN OFFLINE/ONLINE →
  `outlet_margin`). Bulan lampau dibaca sekali, bulan berjalan & lalu diperbarui harian; bulan berjalan status resto
  datang dari rekap. REKAP PENGGUNAAN BAHAN BAKU dilewati (turunan data order/BOM yang sudah ditarik per resto).
  File resto kini juga: INPUT OMSET (RESTO) → `outlet_channel_daily` (omset per kanal per hari) dan TARGET OMSET PER
  BULAN / HARIAN → `target_monthly` (hanya bila diisi).
- View `omset_daily`: omset harian per outlet = WIT (bila ada untuk tanggal itu) + omset harian dari sheet untuk
  tanggal lainnya. Deteksi omset turun, proyeksi target, pengawalan program, dan baseline program memakai view ini,
  sehingga Analis berjalan dengan riwayat setahun walau tanpa unggahan WIT. Diagnosis per produk/jam/kanal tetap dari WIT.
- Margin kotor program: margin penjualan offline resto (dashboard) > PnL resto > median menu wilayah > asumsi.
- **Kekurangan data** (`bridge/gaps.py`): setiap masalah (`dataGaps`) dan program (asumsi & harga asumsi) menyebut data
  yang membuatnya lebih tepat — data, untuk apa, dari mana. Tampil di kartu masalah & program (💡) dan sebagai bagian
  *Agar lebih tepat, dibutuhkan data* di laporan PDF/Excel. Daftar kebutuhan: "Omset & transaksi harian per resto"
  (dari sheet) ditambahkan; laporan WIT turun ke prioritas B (pelengkap diagnosis).
- Uji: parser template resto, sinkron dengan pembaca palsu (rekap → file → rak → Analis → transfer antar-resto,
  file tidak dibaca ulang bila tidak berubah, hapus sumber), OAuth (hanya baca, secret tidak bocor ke snapshot).

## 12. Keputusan & pertanyaan

### Keputusan (24 Nov 2026)
| # | Topik | Keputusan |
|---|---|---|
| 1 | Jenis program | Semua jenis boleh (promo, event, transfer stok, kampanye lokal, jam operasional, layanan, kanal online, …) asal **perhitungannya jelas dan sampai tujuan** |
| 2 | Resto sakit | Ditentukan dari **PnL simulasi** (lewat API nanti); rugi, margin rendah, dan omset turun termasuk alasannya |
| 3 | Kompetitor | **Per wilayah, fleksibel** (tidak kaku pada satu daftar) |
| 4 | Pemantauan | **24 jam**; masalah langsung dibuatkan program / program yang ada diperbarui |
| 5 | Penerima | **Bos** dulu; laporan diperjelas dan **bisa diunduh** agar mudah diteruskan ke tim |
| 6 | Format laporan | **PDF dan Excel**, sebisa mungkin **sama dengan format laporan perusahaan** saat ini |
| 7 | Riset kompetitor | **Saat dibutuhkan**, maksimal sekali sehari per wilayah |
| 8 | Resto sakit | Dinilai dari **omset, expense, COGS, dan net profit** (§4.1) |
| 9 | Standar resto sehat | Mengikuti **standar perusahaan** di "REKAP SIMULASI ALL RESTO" (zona, poin, bobot 40/30/15/15, SEHAT ≥ 75%) dan formatnya (25 Nov 2026) |
| 10 | Sumber data | Google Sheets perusahaan dibaca langsung secara berkala (hanya baca) dengan akun Google Bos |
| 11 | Stok | Tidak ada stok gudang utama; stok per resto, transfer antar-resto |
| 12 | Kelengkapan data | Semua kolom yang ada di sheet ditarik; data yang tidak ada tidak menghentikan sistem — laporan ke Bos menyebut data apa yang membuatnya lebih optimal |

### Masih terbuka (tidak memblokir M7a)
1. **API PnL simulasi & stok**: dari sistem mana, kolom apa saja, per hari atau per bulan? Contoh respons/berkas akan
   sangat membantu.
2. **Target bulanan** per outlet/wilayah: sudah ada? siapa yang menentukan?
3. **Data stok**: format, frekuensi, ada tanggal kedaluwarsa? Berapa hari persediaan dianggap "menumpuk"?
4. **Ukuran "sampai tujuan"** per jenis program (usulan di §6) — sesuai cara perusahaan?
5. **Batas biaya program** (plafon per program atau maksimal % dari tambahan laba).
6. Contoh **format laporan perusahaan** untuk jenis program selain promo (event, transfer stok, dll.), bila ada.
7. **Metode harga Family Bucket & Pas Kali** (tidak mengikuti potong 30% margin — §3.1c no. 2).
8. **Bandung**: wilayah sendiri atau bagian Jabodetabek? (§3.1c no. 4)
9. **Kenaikan harga**: tanggal berlaku per wilayah, dan apakah HPP varian Hot sama dengan menu dasarnya?
10. **ACM** itu jabatan apa, dan apakah nanti ikut menerima laporan/program per area?

### Persiapan eksekusi & penataan panel Analis (26 Nov 2026)
- `bridge/execution.py` — begitu Bos memilih program (atau menerima usulan "tambah alternatif"), agent kantor
  menyiapkannya bergiliran dan map program berpindah meja di kantor 3D (`agent.handoff`):
  Strategi (rencana kerja: tiap aksi → tugas + PIC SPV/ACM dari rekap + tanggal) → Kalender (persiapan H-3 s.d. evaluasi)
  → Kalkulus (anggaran & batas pengajuan dana) → Desainer (brief poster/spanduk/konten — dilewati bila tidak perlu)
  → Poster (pesan instruksi siap disalin ke WhatsApp; sistem tidak mengirim sendiri) → Pemantau (ukuran & cek pertama).
  Hasil di `program.execution`; Bos mencentang tugas yang sudah dikerjakan (`PUT /bridge/programs/{id}/tasks/{tid}`).
  Program terpilih lama tanpa persiapan: tombol "Siapkan eksekusi" (`POST /bridge/programs/{id}/prepare`).
  Event kecil `program.execution` dikirim alih-alih state program penuh (megabyte). Pengawalan (tracking) tidak pernah
  menimpa daftar tugas.
- Panel Analis dibagi: baris KPI (resto, masalah, usulan menunggu, program berjalan) + sub-tab **Ringkasan** (alur kerja
  6 langkah, ubin jenis masalah, kesehatan resto per ACM), **Masalah & usulan** (daftar ringkas kiri + detail kanan, saring
  jenis/tingkat/wilayah/ACM/cari), **Program berjalan** (fase tiap program, persiapan, tugas, pesan, anggaran, brief,
  usulan pembaruan, pola), **Pengaturan** (standar resto sehat, asumsi program, aturan deteksi).

### Materi program → Studio Desain & Studio Siaran (26 Nov 2026)
- `bridge/materials.py` — dibuat Desainer saat persiapan eksekusi (atau "Buat materi desain"/"Buat ulang"):
  **sosmed** Instagram (feed 1:1, story 9:16), Facebook (post 1.91:1), TikTok (cover 9:16), WhatsApp (status 9:16,
  broadcast 1:1) + caption per kanal; **cetak** poster A4 & spanduk 1×3 m bila aksi program menyebutnya. PNG via Pillow.
  Teks untuk pelanggan (bukan tujuan internal): template per jenis program, opsional ditulis ulang Hermes (angka yang
  tidak ada di fakta ditolak). Foto: `IMAGE_API_URL`/`IMAGE_MODEL` (OpenAI-compatible) → Hermes `image_generate` →
  tanpa foto (layout warna brand, berlabel). Warna dari gaya Studio Desain; tanpa referensi → merah/kuning default.
  Program internal (kontrol bahan, efisiensi, transfer stok) tidak dibuatkan materi.
- **Studio Siaran**: per program, 4 kartu kanal (gambar, caption bisa diedit & disalin, unduh, 🚀 Posting, tandai
  "sudah diposting manual"). Tombol Posting aktif hanya bila API kanalnya tersambung (`Publisher.can_post`; Facebook Page
  foto `POST /{page}/photos` saat `PUBLISH_MODE=live` + token) — kanal lain menyusul bersama auto-post & analitik.
- **Studio Desain**: galeri materi program (bahan cetak di depan, unduh untuk cetak, laporan PDF).
- **Laporan program (PDF)**: bagian *Rencana kerja* (tugas, PIC, tenggat, status) dan *Materi untuk dipasang di resto*
  dengan gambar (JPEG tertanam; `pdfw.Pdf.image`).
- API: `GET /bridge/materials/{prog}/{nama}.png[?dl=1]`, `POST /bridge/programs/{id}/materials {newPicture}`,
  `POST /bridge/programs/{id}/posts/{kanal} {action: post|manual|reset, caption}`. Event `program.materials`.

### Harga menu, contoh promo, dan pengambilan data dari arsip (26 Nov 2026)
- **Daftar harga menu** (`shelves.menu_cols/menu_rows`, jenis sheet `menu_price`): kolom produk/menu + harga, panjang
  (kolom Wilayah) atau lebar (satu kolom per wilayah yang dikenal); wilayah juga dari nama sheet/berkas
  ("Harga Menu Sumbar.xlsx"). Masuk rak `price_region` (harga jual, harga online; HPP kosong). Sheet perusahaan lama
  (SBA / Sultan Adam) tidak masuk. Rupiah "19.000" dibaca 19000.
- **Gambar harga menu**: hasil OCR Hermes yang berbentuk daftar harga langsung dirak ke `price_region` (wilayah dari nama
  berkas atau ringkasan OCR).
- Finance & Riset menggabungkan **HPP dan harga jual dari berkas berbeda** per produk (harga terbaru menang).
- **Contoh gambar promo** yang diunggah di Pusat Data bisa dijadikan referensi Desainer ("🎨 Contoh desain" / "Logo").
- **Ambil data dari arsip** (event `archive.fetch`): sebelum Strategi, Kalkulus, Desainer, dan Pemantau bekerja,
  avatar Data mengantar map dari Ruang Arsip ke meja agent itu; bila Data sedang sibuk, agent berjalan sendiri ke arsip.
- **Excel lama (.xls)** dibaca `bridge/xlsread.py` (BIFF8 di OLE2, tanpa dependensi; diuji setara xlrd pada ekspor POS).
- **Master produk POS** ("PRODUK - MULTI JUAL (WILAYAH)"): Harga Jual Normal → `price_region.price_inc`; Harga Jual
  GoFood → `online_price`; semua kolom harga kanal → rak baru `price_channel`: GoFood, GrabFood, **Harga Jual 4 =
  ShopeeFood**, **Harga Jual 5 = online lain** (dikonfirmasi perusahaan); kolom bernomor lain disimpan dengan namanya. Harga Beli tidak dipakai sebagai HPP. Harga 0 =
  tidak dijual di kanal itu. Varian level (Lv1–3) satu harga per produk. Kategori → `master_product`.
- **TA = take away**: produk "X TA" adalah versi bawa pulang dari X; bila "X TA" tidak punya HPP sendiri, Finance memakai
  HPP X. Harga online berlaku untuk varian TA.
- Baris harga berwilayah "#N/A (… XLOOKUP …)" dari dashboard Google dibuang (saat bridge menyala & saat tarik ulang).
- **Pustakawan (model ikut merapikan arsip)** — `bridge/librarian.py`. Sheet yang tidak dikenali aturan ditanyakan ke
  Hermes: jenis rak, baris judul kolom, arti tiap kolom (dipetakan ke kolom baku rak), wilayah, atau "lewati" (lembar
  bantu). Kode memeriksa keputusan itu: jenis harus ada, kolom harus ada di sheet, dan setelah kolom dinamai ulang
  aturan harus mengenali sheet sebagai jenis yang sama — kalau tidak, ditolak dan alasannya ditampilkan. Wilayah hanya
  diterima bila dikenal arsip atau tertulis di nama berkas. Lembar kosong / satu kolom tanpa judul dilewati tanpa
  memanggil model. Di kartu berkas: 🤖 "dikenali agent sebagai …" + pemetaan kolomnya. Diuji dengan Hermes asli
  (Opus): kolom "Hrg Beli" sengaja tidak dipetakan, baris judul ke-3 dan wilayah dari nama berkas terbaca.
- Satu daftar harga untuk beberapa wilayah ("(JABODETABEK BANDUNG)") masuk ke semua wilayah yang disebut.
- Unggah banyak berkas sekaligus (dipilih / di-drop bersamaan, diproses berurutan). Tombol lama "Kirim ke Stage 1"
  kini "Buat kampanye dari stok ini" dan hanya muncul untuk tabel stok yang tidak dirak.
