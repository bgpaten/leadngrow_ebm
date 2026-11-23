# Spesifikasi M6 — Siklus Riset Berkelanjutan (draf untuk dicek)

> Disusun 23 Nov 2026 dari diskusi dengan pemilik produk; diperbarui setelah membaca contoh data promo
> perusahaan `2026-11-13 Promo Tea & Milky Series Sumbar.xlsx` (lihat §8–§11). Mengganti alur M1–M5 ("1 berkas = 1 kampanye")
> menjadi **siklus riset berbasis Arsip Data**. Belum diimplementasi. Tanda **[ASUMSI]** = usulan saya
> yang perlu dikonfirmasi.

---

## 1. Prinsip

1. **Arsip Data = gudang pengetahuan, bukan pemicu.** Upload apa pun hanya *disimpan dan diklasifikasi*.
   Tidak ada kampanye yang lahir langsung dari upload.
2. **Setiap agent hanya maju kalau datanya cukup.** Jika kurang, agent **meminta data** (bukan mengarang).
3. **Tidak ada rumus/gaya karangan sendiri.** Finance memakai contoh perhitungan perusahaan dari arsip;
   Desainer memakai gaya desain perusahaan dari arsip. Jika referensi tidak ada → minta ke Bos.
4. **Dua tingkat:** *Rencana Program* (horizon s.d. 12 bulan) → berisi banyak *Kampanye* (momen + SKU).
5. **Bos menyetujui per kampanye**, diurutkan dari tanggal aksi terdekat. Perombakan juga diajukan ulang.
6. **Siklus tidak berhenti:** PDCA → Arsip → Strategi mengevaluasi → merombak kampanye yang belum jalan →
   menyimpan pola promo yang berhasil → dipakai lagi.

---

## 2. Arsip Data: jenis data & klasifikasi

| Jenis | Contoh | Dipakai oleh | Wajib? |
|---|---|---|---|
| `sales` Laporan penjualan per transaksi | format di §2.1 | Data, Strategi, Finance, PDCA | **Ya** |
| `catalog` Menu / SKU + harga jual | daftar produk, kategori, harga | Data, Strategi, Scout | **Ya** |
| `cost` HPP / COGS per produk | tabel HPP | Finance | **Ya** (lihat catatan §2.1) |
| `promo_calc` Contoh perhitungan promo perusahaan | Excel/PDF perhitungan promo lama | Finance (referensi metode) | Wajib sebelum Finance |
| `design_ref` Desain lama perusahaan | banner, feed IG, logo, brand guide | Desainer (referensi gaya) | Wajib sebelum Desain |
| `stock` Stok / slow-moving | laporan gudang | Strategi (opsional) | Tidak |
| `competitor` Data kompetitor | API/berkas dari Bos, hasil riset web | Scout | Tidak (dicari sendiri) |
| `social_insight` Insight media sosial | export Meta/TikTok insight | PDCA | Untuk PDCA |
| `pdca_report` Hasil PDCA siklus sebelumnya | dibuat sistem | Strategi | Otomatis |
| `pattern` Pola promo berhasil | dibuat sistem | Strategi | Otomatis |

Klasifikasi otomatis: tabel dikenali dari kolomnya (mis. ada `Produk`+`Qty`+`Sales`+`TanggalTransaksi`
→ `sales`); dokumen/gambar diklasifikasi Hermes. Pengguna bisa mengoreksi jenisnya di Pusat Data.

### 2.1 Format laporan penjualan perusahaan (dari contoh)

| Kolom | Arti / pemakaian |
|---|---|
| `ID`, `Outlet`, `IDKurirKota`, `Area`, `Kasir` | Lokasi & kasir → analisis per outlet/area |
| `TanggalOperasional` | Tanggal serial Excel (46327 = **1 Nov 2026**) |
| `TanggalTransaksi` | Serial + jam (46327.09699 = 1 Nov 2026 02:19) → pola jam/hari |
| `JenisTransaksi` | Kanal: `GO-FOOD`, `Point Of Sales`, … |
| `Produk`, `Kategori` | SKU & kategori (PRODUK BARU, MINUMAN, COMBO, …) |
| `Qty`, `Sales`, `SalesMinusNETTAX`, `Subtotal` | Volume & omzet (Subtotal = Sales − Discount) |
| `COGS`, `GrossProfit` | Biaya & laba kotor per baris |
| `Discount` | Nilai diskon per baris → indikasi pemakaian promo |

**Temuan pada contoh (perlu keputusan):**
- `COGS` banyak bernilai **0** (sehingga `GrossProfit = Sales`) → margin tidak bisa dihitung dari laporan
  ini saja. Finance butuh HPP dari sumber `cost` atau `promo_calc`. **[ASUMSI]** baris COGS=0 tidak dipakai
  untuk menghitung margin; Finance meminta data HPP.
- Tidak ada kolom **nama promo** — hanya nilai `Discount`. Untuk "berapa banyak promo A dipakai", sistem
  hanya bisa mengaitkan lewat *produk + periode kampanye + Discount>0*. Kalau sistem kasir bisa
  mengekspor kolom kode/nama promo, hasil PDCA jauh lebih akurat.

---

## 3. Alur siklus

```
          ┌──────────────── ARSIP DATA (semua upload & API, terklasifikasi) ◀─────────────┐
          ▼                                                                               │
T1 DATA: cek kecukupan ──kurang──▶ "Permintaan data" ke Bos (quest + checklist)           │
          │ cukup (otomatis)                                                              │
T2 SCOUT: riset kompetitor per produk dari katalog/penjualan (web + data/API kompetitor)  │
          ▼                                                                               │
T3 STRATEGI: Rencana Program (horizon) → daftar Kampanye (momen, SKU, kanal, tujuan)      │
          ▼   ── per kampanye, diproses berurutan dari tanggal aksi terdekat ──           │
T5 FINANCE: ambil sales+cost+promo_calc → hitung dengan metode perusahaan                  │
          │   referensi tidak ada → minta; tidak lolos → kembali ke Strategi              │
T7 DESAIN: pelajari design_ref → generate banner (AI image) sesuai gaya perusahaan        │
          │   referensi tidak ada → minta                                                 │
T6 BOS: tinjau paket (strategi + laporan finance detail + desain) → Setuju/Revisi/Tolak   │
          ▼ setuju                                                                        │
T8 PUBLISH: jadwal & posting (IAT cek bentrok)                                            │
          ▼                                                                               │
T9 PDCA: insight sosmed + laporan penjualan periode kampanye → skor vs standar ───────────┘
          └─▶ STRATEGI evaluasi: simpan POLA bila berhasil; usulkan PEROMBAKAN kampanye
              mendatang (diajukan ke Bos) bila kurang maksimal
```

Tahap 4 (Kalender) melebur ke Tahap 3: kalender = jadwal kampanye di dalam Rencana Program.

---

## 4. Aturan per tahap

### T1 Data — gerbang kecukupan (otomatis)
- **Minimum untuk mulai siklus (per wilayah):** data master §9 (outlet, produk & harga per wilayah, HPP)
  **dan** `sales` ≥ **3 bulan** untuk outlet di wilayah itu.
- **Horizon rencana** = jumlah bulan data penjualan, maks 12. **[ASUMSI]** 3–11 bulan data → rencana
  sepanjang itu; ≥12 bulan → rencana 12 bulan (agar musim/momen tahunan terbaca).
- Siklus mulai **otomatis** begitu minimum terpenuhi, dan dievaluasi ulang setiap ada data baru.
- Jika kurang: agent Data membuat **Permintaan Data** yang spesifik (mis. "penjualan Agu–Okt 2026 outlet
  Cijerah", "HPP untuk 12 produk kategori COMBO") — tampil di Quest log, Pusat Data, dan kartu agent.

### T2 Scout — riset terarah
- Daftar produk prioritas diambil dari data (mis. top seller, produk baru, slow-moving per kategori).
- Sumber: data/API kompetitor di arsip (jika Bos menyediakan) → lalu web (Hermes `web_search`).
- Output per produk: kompetitor, harga, promo aktif, tanggal & sumber. Disimpan ke arsip (`competitor`).

### T3 Strategi — Rencana Program
- Input: sales (tren, musim, jam, kanal, outlet), catalog, stock, competitor, pattern, pdca_report.
- Output: Rencana Program berisi N kampanye: nama, tujuan (akuisisi/bonding/reaktivasi), momen & tanggal,
  SKU, kanal, alasan berbasis data (dengan angka sumbernya).
- Kampanye tanpa SKU tidak boleh lanjut ke Finance.

### T5 Finance
- Mencari `promo_calc` di arsip dan **meniru metode perhitungannya**; jika tidak ada → Permintaan Data,
  kampanye berhenti di Finance. **Tidak membuat rumus sendiri.**
- Mengambil penjualan & HPP periode yang relevan untuk SKU kampanye.
- Metode perusahaan sudah teridentifikasi dari contoh (§10): yang dipotong adalah **30% dari margin**, bukan 30%
  dari harga. Ini menggantikan aturan lama sistem ("diskon harga ≤ 30%, margin ~20%").
- Finance juga menghitung **target per outlet** dan **budget media** dengan metode §10.2–§10.3.
- Laporan finance detail (asumsi, sumber data, perhitungan per SKU, proyeksi) **ikut di kartu persetujuan Bos**.

### T7 Desain
- Mempelajari `design_ref` (warna, tipografi, komposisi, logo) → ringkasan gaya disimpan.
- Generate banner per kanal (feed 1:1, story 9:16) dengan AI image generation sesuai ringkasan gaya.
- Tanpa referensi → Permintaan Data.

### T6 Bos — per kampanye
- Antrean diurutkan dari tanggal aksi terdekat. Paket: strategi, laporan finance detail (format formulir
  pengajuan perusahaan §10.4), target per outlet, budget, desain final.
- Setuju → T8. Revisi → kembali ke tahap yang relevan (Strategi/Finance/Desain) dengan catatan. Tolak → arsip.

### T8 Publish — seperti sekarang (mock / live per kanal), dijalankan pada tanggal kampanye.

### T9 PDCA & evaluasi
- Sumber: insight media sosial (views, interaksi) + laporan penjualan periode kampanye
  (Qty/Sales SKU kampanye, baris dengan `Discount>0`, dibanding periode sebelumnya).
- **Standar default [ASUMSI]:** promo "berhasil" bila uplift penjualan SKU ≥ **15%** vs periode pembanding
  **dan** capaian PDCA ≥ **90%**. Bisa diubah Bos.
- Berhasil → simpan **Pola** (momen, kategori, mekanik, besaran diskon, kanal, hasil).
- Kurang → Strategi menyusun **usulan perombakan** untuk kampanye yang belum dieksekusi → diajukan ke Bos.

---

## 5. Dampak ke sistem yang ada

| Bagian | Perubahan |
|---|---|
| Pemicu data-inflow (M4) | Dihapus sebagai pembuat kampanye; diganti "evaluasi kecukupan" setiap ada data baru |
| Pemicu stok & waktu | **[ASUMSI]** tetap, tetapi menyisipkan kampanye insidental ke Rencana Program yang ada |
| `calc_margin` (skill bawaan) | Tidak lagi jadi metode utama; hanya pagar batas PRD |
| Tahap 7 (placeholder) | Diganti generate gambar sungguhan (Hermes `image_gen`) |
| PDCA (angka demo) | Diganti data nyata: laporan penjualan + insight sosmed |
| Model data | Baru: `ArchiveItem(type)`, `DataRequest`, `ProgramPlan`, `Campaign(planId, actionDate)`, `Pattern`, `ChangeProposal` |
| UI | Pusat Data: jenis data + checklist kecukupan + Permintaan Data; Pipeline: tampilan Rencana → Kampanye; Approval: antrean per tanggal aksi + laporan finance detail + desain |

---

## 6. Usulan tahapan implementasi

| Langkah | Isi | Hasil yang bisa dicek |
|---|---|---|
| M6a | Klasifikasi arsip + parser laporan penjualan (tanggal serial Excel, kanal, diskon) + gerbang kecukupan + Permintaan Data | Upload laporan penjualan → checklist hijau/merah, tidak ada kampanye otomatis |
| M6b | Scout terarah per produk + Strategi membuat Rencana Program (horizon dari data) | Rencana 3–12 bulan berisi kampanye ber-SKU |
| M6c | Finance berbasis `promo_calc` + laporan detail di kartu Bos; antrean per tanggal aksi | Kartu Bos menampilkan perhitungan metode perusahaan |
| M6d | Desain: ringkasan gaya dari `design_ref` + generate banner AI | Banner muncul di kartu persetujuan |
| M6e | PDCA nyata + Pola + usulan perombakan ke Bos | Upload penjualan pasca-promo → skor, pola tersimpan, usulan perombakan |

---

## 7. Keputusan (23 Nov 2026)

| # | Topik | Keputusan |
|---|---|---|
| 1 | Data cukup | Setuju: master + penjualan ≥ 3 bulan; horizon = bulan data (maks 12) |
| 2 | Contoh perhitungan promo | Jadi **referensi metode Finance**; Finance mencari di arsip, kalau tidak ada **minta**, tidak membuat rumus sendiri |
| 3 | Mulai siklus | Otomatis saat data cukup |
| 4 | Persetujuan | Per kampanye, diurutkan dari tanggal aksi terdekat |
| 5 | Finance | Tidak ada tahap persetujuan terpisah; laporan detail ikut di kartu persetujuan |
| 6 | Kompetitor | Dicari sendiri: arsip/API kompetitor dari Bos (jika ada) lalu web |
| 7 | Desain | Gambar di-generate AI, gaya dipelajari dari desain perusahaan di arsip |
| 8 | Perombakan pasca-PDCA | Diajukan ulang ke Bos |
| 9 | Kode promo di ekspor kasir | Belum ada di WIT; akan ada setelah migrasi ke ERP internal → sistem mendukung keduanya (§11) |
| 10 | Standar berhasil | "Omset naik dan tidak ada resto sakit" → standar dibuat sistem (§10.5), bisa diubah Bos |
| 11 | Insight sosmed | Lewat API (belum tersedia) → siapkan konektor (§11) |
| 12 | Cakupan rencana | Dari contoh: **per wilayah**, target per outlet (§8) |
| 13 | Pembagi rata-rata omset | **Jumlah hari** data penjualan (6 di Sumbar, 7 di wilayah lain) |
| 14 | Rantai persetujuan | Satu peran **Bos** dulu |
| 15 | Potongan margin | **30% tetap** (sama di semua wilayah contoh); tetap disimpan sebagai parameter |
| 16 | Harga bahan baku | Boleh diunggah; jika belum ada, HPP diambil dari kolom HPP sheet COGS |
| 17 | Data besar | Upload bertahap + proses di latar belakang, boleh lambat asal tidak crash (§14) |

---

## 8. Temuan dari contoh data promo perusahaan

Berkas berisi **25 sheet**: 4 sheet (COGS, Promo, Target, Budget) untuk tiap wilayah **Sumbar, Kalsel,
Jabodetabek, Sumut, Manado**, ditambah 4 sheet **HPP menu/produk** (dikoreksi 23 Nov — sebelumnya keliru
disebut brand; ini juga bukan nama combo):

| Sheet | Isi sebenarnya |
|---|---|
| `COGS SBA` | HPP & harga **menu minuman** (Thai Tea, Green Tea, Taro, Cookies N Cream, Mango Float, Lemon/Apple/Mango Tea, Red Velvet, Boba/Cookie Putters…), bahan berlabel "Biang … SUMBAR". Arti singkatan "SBA" belum diketahui |
| `Sultan Adam` | Menu **bakso** (Kuah Sapi/KS, Kuah Ayam/KA, varian) dengan "Harga Kalimantan", **HPP + BOP 13%**, harga online, target penjualan per porsi. "BANJARMASIN - SULTAN ADAM" adalah **outlet** di sheet Target Kalsel → kemungkinan menu khusus outlet itu |
| `Kunyah` | Produk **Kunyah** (Small/Medium/Large/Sadas/Lada Hitam/Box) dengan perbandingan **Before/After** perubahan resep (berat mentah/matang, porsi per batch) dan dampaknya ke HPP & margin |
| `Nasi Saudi` | **HPP R&D menu baru** ("HPP MENU EBM": Nasi Kabsah, Sambal Ndomble) lengkap dengan harga bahan baku & BOM |

Catatan: singkatan "KS" dipakai untuk dua hal berbeda — *Kriuk & Sajuak* (combo promo Sumbar) dan *Kuah Sapi*
(menu bakso). Master produk harus menyimpan nama lengkap, bukan singkatan.

Contoh dua wilayah pertama:

| Sheet | Isi | Arti untuk sistem |
|---|---|---|
| `COGS SUMBAR` / `COGS Kalsel` (±7.000 baris) | Kiri: **resep/BOM** per produk (bahan baku, jumlah, satuan, harga satuan, total). Kanan: **daftar produk** dengan HPP, harga resto exc/inc pajak, margin Rp/%, **harga online = +50%**, pembulatan harga online | Data master produk & HPP; harga **berbeda per wilayah** (mis. Combo 1: Rp19.000 Sumbar vs Rp17.000 Kalsel) |
| `Promo Sumbar` / `Promo Kalsel` | **Formulir pengajuan promo** Divisi Pemasaran: promo "Combo Kriuk & Sajuak (KKS)", paket KS1–KS5 (ayam + minuman Tea/Milky), perhitungan per item, harga promo bulat, periode 16 Nov–16 Des 2026, wilayah "All Sumatera", media promo, kolom tanda tangan | Template laporan Finance + metode hitung (§10.1) + rantai persetujuan (§10.4) |
| `Target Sumbar` | 38 outlet (Padang, Pekanbaru, Sumbar) dengan penjualan, rata-rata omset, target promo, perkiraan omset & profit, total 30 hari | Metode target per outlet (§10.2) |
| `Budget Sumbar` | Biaya media: Poster A4 35 × Rp5.000, spanduk, KOL food vlogger Rp1.500.000 → total Rp1.675.000 | Metode budget (§10.3) |

Tema promo berbeda per wilayah: Sumbar *Combo Kriuk & Sajuak*, Kalsel & Manado *Milky*, Jabodetabek & Sumut
*Sambal Matah*.

**Kesimpulan cakupan:** satu promo dirancang **per wilayah** (harga & HPP per wilayah, berlaku untuk semua outlet
di wilayah itu), lalu **target dihitung per outlet**. Jadi Rencana Program dibuat per wilayah; kampanye
berisi daftar outlet + target masing-masing.

**Catatan kualitas data pada contoh:**
- Formula merujuk berkas lain (`[1]` harga bahan baku, `[2]` daftar harga, `[12]` penjualan). Nilainya terbaca
  (tersimpan sebagai cache), tetapi **sumber aslinya ada di luar berkas** → itulah sebabnya perlu data master.
- Tanggal di kepala formulir (pengajuan/mulai/selesai = Feb 2025) tidak sama dengan periode di bawahnya
  (16 Nov–16 Des 2026) — kemungkinan template belum diperbarui. Sistem akan memakai periode yang konsisten.
- Sheet COGS Kalsel masih memuat nama produk berlabel "(SUMBAR)" — master produk perlu dirapikan per wilayah.
- Metode HPP **bisa berbeda per menu**: menu bakso (sheet Sultan Adam) memakai **HPP + BOP 13%** (overhead)
  sebelum menghitung margin, sedangkan menu ayam & minuman memakai HPP resep saja.
- Ada data **perubahan resep** (Kunyah Before/After) dan **HPP menu R&D** (Nasi Saudi) — jenis data yang juga
  perlu raknya sendiri.

---

## 9. Data master yang dibutuhkan

| Master | Kolom inti | Sumber awal (dari contoh) |
|---|---|---|
| **Lini menu** | nama (ayam, minuman, bakso, …), metode HPP (resep saja / + BOP %), outlet/wilayah yang menjual | sheet COGS per wilayah, COGS SBA, Sultan Adam |
| **Wilayah** | kode, nama (Sumbar, Kalsel, Jabodetabek, Sumut, Manado, …), pajak resto (PB1 10%), **% target promo** | nama sheet, sheet Target |
| **Outlet** | kode, nama ("PADANG - AIR PACAH"), wilayah, area, kota, status aktif | sheet Target, kolom `Outlet`/`Area` laporan penjualan |
| **Produk** | nama, kategori, varian, aktif | COGS (kanan), laporan penjualan |
| **Harga per wilayah** | produk, wilayah, harga resto inc/exc pajak, harga online, pembulatan online | COGS (kanan) |
| **Bahan baku** | nama, satuan, harga satuan, tanggal berlaku | berkas harga bahan baku (eksternal) |
| **Resep / BOM** | produk, bahan baku, jumlah, satuan, **versi resep + tanggal berlaku** (before/after) | COGS (kiri), Kunyah, Nasi Saudi |
| **HPP** | produk, wilayah, HPP = Σ(jumlah × harga bahan) | dihitung dari BOM atau impor COGS |
| **Promo** | kode, nama, wilayah, periode, paket (isi produk), harga promo, outlet, status | formulir promo |
| **Penjualan** | baris transaksi (§2.1) + `promo_code` opsional | WIT sekarang, ERP nanti |

Import awal: unggah workbook seperti contoh → sistem membaca COGS (BOM + daftar harga) dan Target (outlet)
menjadi master, lalu pengguna mengonfirmasi. Ke depan master bisa diisi dari ERP internal.

---

## 10. Metode perusahaan (diekstrak dari contoh — dipakai Finance apa adanya)

### 10.1 Harga promo paket (sheet Promo)
Per item dalam paket (PB1 = pajak resto 10%):

| Kolom | Rumus |
|---|---|
| Harga in PB1 | dari daftar harga wilayah |
| Harga ex PB1 | Harga in PB1 ÷ 1,1 |
| Margin | Harga ex PB1 − HPP |
| Margin setelah promo | Margin × (1 − **30%**) — sama di 5 wilayah (52 baris formula dicek); jadi parameter default 30% |
| Slashing value | Margin − Margin setelah promo (= 30% dari margin) |
| Harga setelah potongan | Harga ex PB1 − Slashing value |
| Profit % item | (Harga setelah potongan − HPP) ÷ Harga setelah potongan |

Per paket: Σ harga setelah potongan (ex PB1) → × 1,1 → **dibulatkan ke Rp500 terdekat** = harga promo
(contoh KS1: 22.706 → **22.500**; KS2: 23.406 → **23.500**; KS5: 41.486 → **41.500**).
Profit paket = (harga promo ÷ 1,1 − Σ HPP) ÷ (harga promo ÷ 1,1) — di formulir berlabel "Customer Discount"
(KS1 28,1%, KS2 31,1%, KS3 32,3%, KS4 35,4%, KS5 22,6%); rata-ratanya (29,3%) menjadi "Rata-rata Profit".
Potongan yang dirasakan pelanggan tetap bisa ditampilkan (KS1: Rp25.500 → Rp22.500 = hemat 11,8%).

### 10.2 Target per outlet (sheet Target)
| Kolom | Rumus |
|---|---|
| Rata-rata omset **harian** | Penjualan ÷ **jumlah hari data** (Sumbar 6, wilayah lain 7 → jelas jumlah hari). Sistem menghitung jumlah hari langsung dari tanggal di laporan penjualan |
| Target omset promo | Rata-rata omset harian × **% target wilayah** (Sumbar/Kalsel/Sumut 5%, Jabodetabek 3%, Manado 7%) |
| Target paket | Target omset ÷ rata-rata harga promo (contoh Rp26.100) |
| Perkiraan profit | Target omset × rata-rata profit (29,3%) |
| Total wilayah 30 hari | Σ target harian outlet × 30 (contoh: omset Rp304,4 jt, profit Rp97,2 jt) |

### 10.3 Budget media (sheet Budget)
Σ (jumlah × harga) per item media (poster, spanduk, KOL). Ditampilkan di kartu persetujuan dan dibandingkan
dengan perkiraan profit promo.

### 10.4 Rantai persetujuan pada formulir
Mengajukan: Marketing Manager · Menyetujui: Direktur Administrasi · Mengetahui: Sales Eksisting Manager,
Finance Manager, Direktur. **Keputusan: untuk saat ini cukup satu peran Bos**; nama-nama di formulir hanya
dicetak di laporan sebagai referensi.

### 10.5 Standar keberhasilan (usulan sistem, bisa diubah Bos)
"Omset naik dan tidak ada resto sakit", diukur di akhir periode promo terhadap periode pembanding dengan
panjang sama sebelum promo:

| Ukuran | Standar default |
|---|---|
| Omset wilayah | naik (> 0%) **dan** omset paket promo ≥ target omset promo §10.2 |
| Resto sakit | outlet dengan omset turun **> 5%** vs pembanding **atau** capaian target paket **< 50%** |
| Promo berhasil | omset wilayah naik **dan** tidak ada resto sakit **dan** profit paket ≥ profit terendah yang disetujui |
| Engagement sosmed | ditampilkan, bukan syarat (sampai API tersedia) |

Promo berhasil → disimpan sebagai **Pola**. Ada resto sakit → Strategi mengajukan perombakan khusus outlet tersebut.

---

## 11. Integrasi yang disiapkan

| Sumber | Sekarang | Nanti | Disiapkan di sistem |
|---|---|---|---|
| Penjualan | Ekspor WIT (tanpa kode promo) | API/ekspor ERP internal (dengan kode promo) | Adapter impor per sumber; kolom `promo_code` opsional. Tanpa kode → atribusi lewat produk paket + outlet + periode + `Discount > 0` |
| Master (produk, harga, BOM, outlet) | Workbook seperti contoh | ERP internal | Import workbook + endpoint API master |
| Insight sosmed | Belum ada API | Meta Graph Insights, TikTok Business API | Konektor dengan status "belum dikonfigurasi", tempat token, skema metrik (reach, impressions, engagement, clicks per posting); sementara bisa unggah ekspor CSV |
| Kompetitor | Web search | API dari Bos (jika ada) | Konektor API generik di Pusat Data (tipe `competitor`) |

---

## 12. Pertanyaan terbuka

Tidak ada yang memblokir. Keputusan #13–#17 menjawab pertanyaan sebelumnya. Yang bisa disusulkan kapan saja:
1. Arti singkatan **"SBA"** pada `COGS SBA` (menu minuman).
2. Apakah sheet **Sultan Adam** = menu bakso khusus outlet BANJARMASIN - SULTAN ADAM (atau lini menu yang lebih luas)?
3. Apakah menu bakso, Kunyah, dan menu R&D (Nasi Kabsah) ikut siklus promo, atau fokus menu ayam & minuman dulu?

---

## 13. Arsip sebagai "rak" (data langsung dirapikan saat masuk)

Setiap upload atau tarikan API **langsung dirapikan** ke rak berlabel, sehingga agent tidak perlu mencari dari
berkas mentah lagi.

```
UPLOAD / API ─▶ Berkas mentah disimpan apa adanya (bukti & audit, tidak diubah)
                  │
                  ▼  pengenalan jenis (per sheet / per kolom) + normalisasi
   ┌─────────────────────────── RAK BERLABEL ───────────────────────────┐
   │ master.wilayah · master.outlet · master.produk                      │
   │ master.harga_wilayah · master.bahan_baku · master.resep · master.hpp│
   │ master.lini_menu · resep.versi (before/after) · menu.rnd            │
   │ penjualan.transaksi · penjualan.harian (agregat outlet×produk×kanal)│
   │ promo.formulir · promo.paket · promo.target_outlet · promo.budget   │
   │ desain.referensi · kompetitor.temuan · sosmed.insight · pdca.hasil  │
   │ pola.promo                                                          │
   └─────────────────────────────────────────────────────────────────────┘
```

- **Satu berkas bisa mengisi banyak rak.** Contoh workbook promo: sheet COGS → `master.resep`, `master.hpp`,
  `master.harga_wilayah`; sheet Promo → `promo.formulir` + `promo.paket`; Target → `master.outlet` +
  `promo.target_outlet`; Budget → `promo.budget`.
- **Label & jejak asal** pada setiap baris rak: berkas/API sumber, sheet, baris, waktu masuk, pengunggah.
  Agent menyebut sumbernya di laporan ("HPP Prekto Rani 1 TA dari COGS SUMBAR baris 412").
- **Prioritas sumber HPP:** harga bahan baku × resep (jika berkas harga bahan diunggah) → kolom HPP sheet COGS →
  minta data.
- **Versi:** data baru tidak menimpa diam-diam. Harga/HPP yang berubah disimpan dengan tanggal berlaku, dan
  rak lama tetap bisa dirujuk untuk promo yang sudah berjalan.
- **Konflik/duplikat** (mis. produk "(SUMBAR)" di sheet Kalsel) ditandai untuk dicek di Pusat Data, tidak
  dibuang otomatis.
- Agent Data di kantor 3D terlihat "menyusun rak" saat proses ini berjalan.

---

## 14. Data besar: upload & parsing bertahap

**Masalah sistem saat ini:** upload dikirim sebagai satu JSON base64 (maks 5 MB) dan diparsing di memori sekaligus.
Laporan penjualan ±60 MB/bulan akan gagal atau membuat server kehabisan memori.

**Prinsip:** lambat tidak apa-apa, asal **tidak crash, tidak hilang, dan bisa dilanjutkan**.

| Lapisan | Solusi |
|---|---|
| **Upload** | Browser memotong berkas jadi **potongan 5 MB** dan mengirim berurutan (`POST /bridge/uploads` → `PUT …/chunks/{n}` → `POST …/complete`). Langsung ditulis ke disk, tidak ditahan di memori. **Bisa dilanjutkan** bila koneksi putus (server mengingat potongan yang sudah diterima). Checksum per potongan dan per berkas. Batas default 1 GB per berkas (bisa diubah). |
| **Antrean kerja** | Setelah upload selesai, berkas masuk **antrean pemrosesan di latar belakang** (satu pekerja, satu berkas besar pada satu waktu), terpisah dari server yang melayani UI, sehingga kantor tetap responsif. |
| **Parsing streaming** | CSV dibaca **baris per baris**; XLSX dibaca dengan parser XML **streaming** (`iterparse`, sel lama dibuang dari memori), bukan memuat seluruh sheet. Pemakaian memori tetap kecil berapa pun ukuran berkas. |
| **Tulis bertahap** | Baris disimpan per **batch 5.000** dalam satu transaksi. Setiap batch menyimpan **checkpoint** (baris terakhir). Jika server restart, proses lanjut dari checkpoint, bukan dari awal. |
| **Anti-duplikat** | Sidik jari berkas (hash) + kunci baris (outlet, waktu transaksi, produk, kasir, ID) → upload ulang berkas atau periode yang tumpang tindih tidak menggandakan data. |
| **Agregasi** | Selama parsing, sistem sekaligus membangun `penjualan.harian` (outlet × produk × kanal × hari: qty, sales, diskon, subtotal). Agent dan Finance membaca agregat ini — jutaan baris mentah tidak pernah dikirim ke AI. |
| **Progres di UI** | Kartu berkas menampilkan tahap (mengunggah → antre → parsing → merapikan rak → selesai), % byte/baris, baris per detik, perkiraan sisa waktu, serta tombol **Jeda / Lanjut / Batalkan**. Baris rusak dicatat (maks contoh 100 baris) tanpa menghentikan proses. |
| **API** | Penarikan **per halaman/per rentang tanggal** (mis. per hari), jeda antar permintaan, retry dengan backoff, checkpoint "sudah ditarik sampai tanggal X", lalu **sinkron inkremental** (hanya data baru). Tepat untuk WIT maupun ERP nanti. |
| **Penyimpanan** | ±60 MB/bulan ≈ ratusan ribu baris/bulan ≈ beberapa juta baris/tahun. SQLite (WAL + indeks) masih sanggup untuk tahap awal satu server; untuk banyak wilayah × multi-tahun disarankan pindah ke **PostgreSQL** (lapisan penyimpanan dibuat terpisah agar migrasinya mudah). |
| **Saran operasional** | Untuk berkas sangat besar, ekspor **CSV** lebih cepat dan ringan diproses daripada XLSX. Nginx: batas body cukup untuk 1 potongan (≥ 6 MB), bukan seluruh berkas. |

Dengan ini, upload laporan penjualan 60 MB berjalan beberapa menit di latar belakang dengan progres terlihat,
dan server tetap melayani pengguna lain.

---

## 15. Urutan implementasi yang direvisi

Karena data besar dan rak adalah fondasi semua tahap, M6a dipecah dan didahulukan:

| Langkah | Isi | Hasil yang bisa dicek |
|---|---|---|
| **M6a-1** ✅ | Upload bertahap (chunk + resume) + antrean latar belakang + parser CSV/XLSX streaming + checkpoint + progres UI | Upload CSV/XLSX ratusan MB tanpa crash; progres & lanjut-setelah-restart terlihat |
| **M6a-2** ✅ | Rak berlabel + pengenalan jenis per sheet + import workbook promo (COGS/Promo/Target/Budget → master & promo) + parser laporan penjualan (tanggal serial Excel) + agregat harian | Workbook contoh terurai jadi master wilayah/outlet/produk/harga/HPP; penjualan → agregat harian |
| **M6a-3** ✅ | Gerbang kecukupan per wilayah + Permintaan Data; hapus pemicu "upload = kampanye" | Checklist per wilayah; tidak ada kampanye otomatis dari upload |
| **M6b** ✅ | Scout terarah per produk + Rencana Program per wilayah | Rencana 3–12 bulan, kampanye ber-SKU + outlet |
| M6c | Finance dengan metode §10 (30% margin, pembulatan Rp500, target per outlet, budget) + laporan di kartu Bos | Angka sama persis dengan formulir contoh |
| M6d | Desain dari referensi gaya + generate banner | Banner di kartu persetujuan |
| M6e | PDCA (penjualan + konektor sosmed) + standar §10.5 + Pola + usulan perombakan | Skor promo, resto sakit terdeteksi, pola tersimpan |

### Status M6a-1 (selesai 23 Nov 2026)
- `bridge/bigdata.py`: sesi upload potongan 5 MB (`/bridge/uploads`, checksum SHA-256 per potongan, bisa
  dilanjutkan), SHA-256 berkas untuk deteksi duplikat, satu worker latar belakang (thread), pembaca CSV/TSV
  streaming (delimiter otomatis `, ; tab |`) dan XLSX streaming (`iterparse`, semua sheet, kolom ber-header
  kosong dilewati), batch 5.000 baris + checkpoint, jeda/lanjut/batal, lanjut otomatis setelah restart.
  Baris mentah disimpan **nilai saja** (header sekali per sheet) di tabel `source_rows`. SQLite mode WAL.
- Frontend: berkas `.csv .tsv .txt .xlsx` otomatis lewat upload bertahap (retry + backoff, lanjut lewat
  localStorage bila halaman di-reload); kartu menampilkan progres upload & parsing, baris/detik, sisa waktu,
  tombol Jeda/Lanjut/Batalkan. Dokumen/gambar tetap jalur lama (maks 5 MB, OCR).
- Terukur: workbook promo asli (25 sheet) → 35.874 baris, memori puncak 15,5 MB; CSV penjualan 57 MB /
  400 ribu baris → selesai beberapa detik di browser uji; **172 MB / 1,2 juta baris: dijeda di 60.000, bridge
  di-restart, dilanjutkan → tepat 1.200.000 baris tanpa duplikat**. ±43 ribu baris/detik, database ±1,5× ukuran CSV.
- Belum (M6a-2): sheet berbentuk formulir (Promo/Target) belum diurai — header formulir tidak di baris pertama;
  pemetaan item stok/HPP sengaja tidak ditampilkan untuk tabel besar (Qty penjualan ≠ stok).
- Catatan kapasitas: ±60 MB penjualan/bulan ≈ ±90 MB database/bulan untuk baris mentah. Setelah rak M6a-2
  (agregat harian) ada, baris mentah lama bisa diringkas/diarsipkan karena berkas asli tetap tersimpan.

### Status M6a-2 (selesai 23 Nov 2026)
- Baris mentah kini disimpan **posisional** (nomor baris asli + semua sel), jadi sheet berbentuk formulir tetap
  bisa diurai. `bridge/shelves.py` mengenali tiap sheet (penjualan · COGS · formulir promo · target · budget ·
  belum dikenali) lalu merapikannya ke rak dengan asal (berkas · sheet · baris):
  `master_region/outlet/product`, `price_region` (HPP & harga per wilayah, ber-`valid_from`), `recipe`,
  `promo_form`, `promo_package`, `promo_target`, `promo_target_summary`, `promo_budget`, `sales_daily`.
  Wilayah diambil dari nama sheet (`COGS Kalsel`, `Target Sumbar`, ...). Sheet yang tidak dikenali **tidak
  ditebak** — dilaporkan "belum dirak" (Sultan Adam, Kunyah, Nasi Saudi menunggu jawaban §12).
- Penjualan: tanggal serial Excel → tanggal, diringkas per tanggal × outlet × kanal × produk (qty, sales,
  diskon, subtotal, COGS, jumlah baris, baris berdiskon). Satu ekspor yang terpecah ke beberapa sheet (batas
  1.048.576 baris Excel) digabung. Upload yang tumpang tindih: view `sales_effective` memakai **upload terbaru**
  per tanggal+outlet; data lama tetap disimpan, jadi menghapus berkas baru mengembalikan angka lama.
- API: `GET /bridge/shelves`, `GET /bridge/shelves/{rak}?q=&region=&limit=&offset=`. Menghapus sumber ikut
  membersihkan entri raknya. UI: kartu berkas menampilkan jenis tiap sheet + catatan; tab **4 · Rak Arsip**
  menampilkan isi rak (cari, filter wilayah, halaman).
- **Uji pada workbook asli** (24 sheet, ±4 detik): 5 wilayah, 199 outlet, 1.078 harga/HPP, 34.451 baris resep,
  5 formulir, 26 paket, 15 baris budget. Harga KS1–KS5 terbaca **22.500 / 23.500 / 21.000 / 22.000 / 41.500**;
  Target Sumbar 38 outlet, pembagi 6, 5%; budget Sumbar Rp1.675.000. **Metode §10.1 cocok persis di 26/26 paket**
  (hitung ulang = kolom "Harga In TAX pb1" formulir, selisih ≤ Rp1).
  Laporan penjualan asli 90 MB / 1,33 juta baris (2 sheet) → 320.943 ringkasan harian, 173 outlet, 638 produk,
  1–23 Nov 2026, ±3,5 menit.
- Temuan dari workbook (ditampilkan sebagai catatan, tidak dikoreksi otomatis):
  1. **Pembulatan harga promo dipilih manual**, bukan "ke Rp500 terdekat": KS3 21.415,93 → 21.000 (terdekat
     21.500); Kalsel Milky 1 19.978 → 20.500. Selisih disimpan sebagai `rounding_delta`. → **Perlu konfirmasi
     aturan pembulatan untuk M6c** (usulan: Finance menghitung ke Rp500 terdekat lalu Bos boleh menyesuaikan).
  2. **Manado memakai harga promo Kalsel** (20.500/21.500/16.500/19.500/17.500) padahal HPP-nya lebih tinggi —
     Milky 3 & 5 berselisih > Rp1.000 dari hitungan.
  3. **GRAND TOTAL Target Sumbar tidak menjumlah 3 outlet terakhir** (Payakumbuh, Simpang lambau, Tunggul Hitam):
     omset target 30 hari di sheet Rp304,4 jt, jumlah 38 outlet **Rp332,0 jt**. Profit Rp97,2 jt sudah benar.
  4. Promo Sumut punya dua paket bernama "Sambal Matah 4" (isi berbeda) — disimpan dengan nomor paket.
  5. "Tanggal Mulai" di beberapa formulir sisa template (Sumbar: Feb 2025 vs PERIODE Nov 2026) — PERIODE dipakai.
- Belum: aturan pembulatan (temuan 1) dan angka acuan target Sumbar (temuan 3) menunggu konfirmasi sebelum M6c.

### Status M6a-3 (selesai 23 Nov 2026)
- `bridge/readiness.py`: gerbang per wilayah dievaluasi setiap arsip berubah (berkas selesai dirak, OCR
  selesai, sumber dihapus) dan saat bridge menyala. Syarat wajib: daftar outlet, harga per wilayah, HPP,
  penjualan ≥ **90 hari** untuk outlet wilayah itu. Contoh perhitungan promo ditampilkan sebagai syarat
  Finance, tidak memblokir. Horizon = ⌊hari/30⌋ bulan, maks 12. Saat pertama kali lolos, wilayah ditandai
  `readySince` + log + riwayat pemicu ("data cukup · wilayah"). Scout/Strategi baru berjalan di M6b.
- **Upload ≠ kampanye**: pemicu `dataInflow` dihapus (aturan & UI). Tombol manual "Kirim ke Stage 1" untuk
  tabel stok kecil tetap ada.
- Wilayah = yang punya daftar outlet (sheet Target). Sheet COGS saja (COGS SBA) bukan wilayah (§12).
- Outlet penjualan → wilayah: cocok nama dengan sheet Target (abaikan huruf besar/kecil & spasi), lalu
  penetapan Bos per area/outlet (`PUT /bridge/readiness/assign`, outlet mengalahkan area). Tidak ditebak.
- Permintaan Data spesifik, berstatus open/done (`dataRequests`), misalnya rentang tanggal penjualan yang
  kurang dihitung mundur dari tanggal data paling awal. API: `GET /bridge/readiness`,
  `POST /bridge/readiness/refresh`. Snapshot WS memuat `readiness`; event `readiness.updated`.
- UI: tab **5 · Kecukupan** (kartu wilayah + checklist + progres 90 hari, Permintaan Data, outlet tanpa
  wilayah per area dengan Tetapkan/Lepas); Quest Log menerima permintaan baru & wilayah yang siap.
- **Uji pada data asli** (workbook promo + penjualan 1–23 Nov 2026): 5 wilayah, semua syarat master ✓,
  penjualan 22–23 hari → belum siap. 134 dari 173 outlet penjualan cocok otomatis. **39 outlet di 10 area**
  (Bandung, Banjarmasin, Batam, Bekasi, Bogor, Depok, Jakarta, Manado, Medan, Tangerang) tidak ada di sheet
  Target → perlu ditetapkan Bos. Permintaan yang muncul: penjualan **25/26 Agu – 31 Okt 2026** untuk tiap wilayah.

### Status M6b (selesai 23 Nov 2026)
- `bridge/research.py`: siklus riset per wilayah, mulai **otomatis** saat wilayah pertama kali lolos gerbang
  kecukupan (dan saat bridge menyala untuk wilayah siap yang belum punya rencana); Bos bisa **Susun ulang**
  (`POST /bridge/research/run`). Rencana lama disimpan berstatus `superseded`. Rencana ditandai *stale* bila arsip
  memuat penjualan lebih baru dari dasar rencana.
  1. **Analisis** (koneksi SQLite baca-saja, tidak mengunci kantor): dari `sales_effective` untuk outlet wilayah —
     top seller, produk baru (kategori "BARU" / muncul ≤ 30 hari terakhir), penjualan turun (30 hari terakhir vs 30
     hari sebelumnya ≤ −15%), slow-moving, pola hari, kanal online/POS, outlet yang omsetnya turun ≥ 5%, musim
     (hanya bila data ≥ 12 bulan). Add-on/kemasan (rata-rata < Rp2.000) tidak dijadikan SKU.
  2. **Scout**: maks 7 produk prioritas. Temuan kompetitor di arsip (< 7 hari, rak `competitor_finding`) dipakai
     ulang, sisanya dicari lewat Hermes `web_search` (3 produk per run, wajib url sumber). Hermes mati → rencana
     tetap dibuat dengan catatan "tanpa data kompetitor".
  3. **Strategi**: jendela = hari ini + 7 hari s.d. + horizon bulan. Satu kampanye per bulan pada momen terkuat
     (Ramadan, Pasca-Lebaran, Tahun Baru, HUT RI, 9.9–12.12, Natal, Idul Adha, Imlek, gajian, …; hari besar Islam &
     Imlek 2027–2029 = **perkiraan**), kampanye kedua bila ada momen besar. Momen yang **bentrok dengan promo
     berjalan** (PERIODE formulir promo di arsip) dilewati & dicatat. Tujuan dari momen, disesuaikan data (tren
     wilayah turun ≥ 5% → kampanye pertama reaktivasi; musim sepi/ramai bila data ≥ 12 bulan). SKU hanya dari
     penjualan wilayah, rotasi antarkampanye; **kampanye tanpa SKU tidak dibuat**. Reaktivasi fokus ke outlet yang
     omsetnya turun. Tiap kampanye membawa alasan berbasis angka. Hermes (opsional) hanya memperbaiki nama & hook.
  - Status kampanye: `menunggu_finance` (M6c).
- API: `GET /bridge/plans`, `GET /bridge/plans/{id}` (+ riwayat), `POST /bridge/research/run` (Bos). Snapshot WS memuat
  `research`; event `plan.updated`, `research.status`.
- UI: papan tulis Ruang Strategi → **Papan Strategi · Rencana Program** (tab per wilayah, ringkasan data, kartu
  kampanye urut tanggal aksi, SKU + perannya, alasan, riset Scout, produk teratas, promo berjalan & momen yang
  dilewati, Susun ulang). Form kampanye manual lama tetap ada di bagian bawah. Kartu wilayah di tab Kecukupan
  menautkan ke rencananya. Agent Data → Scout → Strategi terlihat bekerja di kantor.
- **Uji pada data asli** (workbook + penjualan 1–23 Nov 2026, ditambah **riwayat sintetis** Agu–Okt hasil menggeser
  data November karena data asli baru 23 hari): 5 wilayah lolos (110–115 hari, horizon 3 bulan), riset 5 wilayah
  ±16 detik. Tiap wilayah 3 kampanye (Tahun Baru 29 Des, Gajian 25 Jan, Ramadan 8 Feb). Sumbar: Promo 12.12
  dilewati karena bentrok dengan promo KKS (16 Nov–16 Des 2026). Angka tren pada uji ini berasal dari data sintetis.
- **Temuan penting untuk M6c:** sebagian besar menu yang terjual **tidak punya harga/HPP dengan nama yang sama** di
  sheet COGS — mis. Sumbar 218 dari 259 menu (penjualan "Dada **Hot** TA", "… (Lv3)"; COGS "Dada TA"). Sistem tidak
  menyamakannya diam-diam: kandidat nama mirip ditampilkan (Sumbar 129 menu, mis. Dada Hot TA → Dada TA) dan
  harus dikonfirmasi. → **Perlu keputusan:** apakah varian Hot/Level memakai HPP & harga yang sama dengan menu
  dasarnya? Jika ya, M6c cukup memakai tabel pemetaan nama yang dikonfirmasi Bos.
- Belum: data kompetitor dari API/berkas Bos (Scout baru memakai web), kampanye belum masuk Finance & antrean Bos.

Uji penerimaan M6c: memasukkan data contoh harus menghasilkan **harga promo KS1–KS5 = 22.500 / 23.500 / 21.000 /
22.000 / 41.500** dan target Sumbar 30 hari **≈ Rp304,4 jt omset / Rp97,2 jt profit**, sama dengan formulir perusahaan.
