# AI Agent Lead n Grow — Virtual Office 2.5D (Isometrik) — LEAD n GROW HQ

> **Status M0 (22 Nov 2026):** render kini **3D WebGL (React Three Fiber)** dengan kamera ortografis
> isometrik — bukan lagi DOM 2.5D. Bagian di bawah yang membahas `isoProject`, `Scene.tsx`, `Furniture.tsx`
> sudah usang; file tersebut diarsipkan di `frontend/_legacy-2d/`. Layout tunggal: `src/game/map.ts`;
> scene: `src/game3d/` (`Scene3D`, `Rooms3D`, `Agents3D`, `world.ts`, `materials.ts`). Lihat
> `../PLAN-VIRTUAL-OFFICE-3D.md`.


Frontend bergaya **command-center cyberpunk 2.5D isometrik**: dark navy + neon
cyan/magenta, lantai berbentuk diamond, panel tipis (top nav + roster agent +
activity stream), dan scene kantor sebagai **hero** — bukan dashboard. Anda
sebagai Bos berjalan mengamati 8 AI agent bekerja; 9 tahap PRD terlihat sebagai
aktivitas fisik antar-ruangan. Gateway Hermes hanya *control plane* — produk
ini adalah kantornya.

## 1. Render engine — pilihan & alasan

**HTML/CSS + transform isometrik (2.5D)**, bukan Three.js/WebGL 3D sungguhan.
(1) Gambar referensi adalah proyeksi isometrik 3/4 (voxel/pixel-art), jadi 2.5D
lebih mirip daripada primitive 3D WebGL. (2) Grid logika 40×24 (A*, soliditas,
klik) tetap dipakai — hanya *render* yang dipetakan ke diamond 64×32 via
`isoProject`/`isoUnproject`, jadi tidak ada hit-testing rumit. (3) Seluruh
interaksi (klik objek, drag-drop file, dialog teks revisi) sudah alami di DOM,
dan CSS glow + depth-sorting (urutan `x+y`) cukup untuk kesan 3D. Diuji ~57 FPS
dengan 960 tile. Jalur migrasi ke PixiJS tetap tersedia di balik `Scene.tsx`.

## 2. Menjalankan

```bash
cd C:/Users/Hi/leadngrow/frontend
npm install
npm run dev        # http://localhost:5173
npm run build      # tsc && vite build
```

Desktop-first ≥1280px. Di <900px muncul gate "kunci kamera ke Ruang Bos".

## 3. Kontrol

| Aksi | Cara |
|---|---|
| Jalan | WASD atau klik lantai (A* pathfinding, klik di-unproject dari diamond) |
| Teleport ruang | Angka 1–8 |
| Interaksi | Klik agent / objek di ruangan, atau klik nama agent di sidebar kiri |
| Zoom | Scroll (0.5x–2x, awal 0.72x) |
| Pan | Drag scene |
| Tutup dialog | ✕ / Esc / klik luar |
| Simulasi 3 jalur | Tombol "▶ DEMO 3 JALUR" (top nav) |
| Log Hermes | Panel Activity Stream di kanan (toggle lewat top nav) |

## 3.1 Tata letak command-center

```
┌─────────────────────────────────────────────────────────────┐
│ TOP NAV • LEAD n GROW HQ | Office Agents Pipelines Logs     │
│         [jam]  [⚑ n APPROVAL] [▶ DEMO 3 JALUR] [avatar]     │
├───────────┬─────────────────────────────────────┬───────────┤
│ ROSTER    │                                     │ ACTIVITY  │
│ 8 agent   │   SCENE ISOMETRIK 2.5D              │ STREAM +  │
│ + status  │   (960 diamond tile, 8 ruangan,     │ TASKS     │
│ dot       │    agent, props, neon sign)         │ (log WS)  │
│           │                                     │           │
│           │   quest log mengambang di bawah     │           │
└───────────┴─────────────────────────────────────┴───────────┘
```

Top nav & sidebar hanya **shortcut**: klik agent di roster → kartu karakter +
kamera teleport; semua fitur PRD tetap dibuka dari klik ruangan/objek di scene.

## 4. Peta & ruangan

`src/game/map.ts` — grid logika 40×24 (A*), dirender isometrik ke diamond
64×32 (~1280×768 world sebelum zoom 0.72). 8 ruangan:
1 Arsip Data · 2 Intel · 3-4 Strategi · 5 Keuangan/Brankas · 6 Ruang Bos ·
7 Studio Desain · 8 Studio Siaran · 9 War Room PDCA. Data `TILESET` dan
`ROOMS` kompatibel Tiled (gid → file `src/assets/tiles/{gid}.png`).
`isoProject`/`isoUnproject` memisahkan grid logika dari render transform.

## 5. Modul

```
src/
├── game/
│   ├── map.ts          # tile + definisi 8 ruangan + grid solid
│   ├── pathfinding.ts  # A*
│   ├── types.ts        # model Campaign/Agent/DataSource/WsEvent
│   ├── store.ts        # Zustand (single source of truth)
│   ├── simulation.ts   # engine demo 90detik, 3 jalur, human gate
│   ├── Scene.tsx       # render isometrik + kamera + input (isoProject)
│   ├── Shell.tsx       # top nav, roster agent, activity stream
│   ├── Dialogs.tsx     # dialog game + input data/API + tool console
│   ├── HUD.tsx         # HUD, quest log, terminal, small-screen gate
│   └── OfficeApp.tsx   # assembly + trigger PRD 6.1
├── services/
│   └── hermesClient.ts # REST + WS + MOCK mode + event emitter + 8 tool wrappers
└── assets/{tiles,sprites}/
```

## 6. Fungsi nyata — input data, API, dan 8 tool (PRD 6.1)

Semua tombol di scene benar-benar memanggil tool lewat `hermesClient` (mode
`mock` tanpa backend, atau `live` ke gateway). Hasilnya masuk ke Zustand,
activity stream, dan quest log — bukan sekadar tampilan.

| Objek / dialog di scene | Aksi nyata | Tool Hermes |
|---|---|---|
| Panel Server / Scanner / Kotak Masuk (Arsip) | Tambah endpoint, simpan token sebagai `••••`, **Test & Ingest** → baris masuk data source | `ingest_api` |
| Mesin Scanner → tab Upload | Drop `.xlsx/.csv/.pdf/.jpg/…`, parsing multimonodal, preview skema + baris, **Proses & Kirim ke Stage 1** → kampanye jalan sampai DONE | `parse_file` |
| Papan Tulis Strategi | Isi nama, tujuan (Akuisisi/Bonding/Reaktivasi), jadwal, diskon → **Generate & Jalankan (Tahap 3→9)** | `generate_campaign` |
| Papan Log Aliran Data | Konsol pemicu waktu/stok/data → **Picu Sekarang** | `trigger_engine` |
| Dinding Monitor / Peta Kompetitor | **Scan Sekarang** → temuan GoFood/tren/sosmed | `scraper` |
| Meteran Margin | Geser diskon → **Cek Kelayakan** → net margin & lolos/tolak | `calc_margin` |
| Layar Radar / Roda PDCA | **Ambil Metrik** → views, komentar, konversi, ROI per kampanye | `pdca_metrics` |
| Meja Bos / Baki Persetujuan | Setujui / Tolak / Minta Revisi (human gate Tahap 6) | `approval_gate` |

Alur data-inflow: endpoint terhubung atau berkas terparsed → pemicu data →
`startCampaignFromInput()` membuat kampanye → 9 tahap berjalan fisik antar
ruangan → approval Bos → publish → PDCA → laporan kembali ke Arsip.

Token/API key tidak pernah ditampilkan mentah; hanya disimpan sebagai `••••`.

## 7. Skenario demo (PRD 6.2)

Klik **MULAI SIMULASI**. Tiga kampanye berjalan otomatis:
- **pass** — diskon 25% lolos Kalkulus, disetujui Bos, publish, PDCA, laporan kembali ke Arsip.
- **reject** — diskon 35% > batas 30% → stempel DITOLAK, kembali ke Strategi.
- **revise** — Bos minta revisi → kembali ke Tahap 3 → lolos setelah revisi.

 tombol SETUJUI otomatis nonaktif bila `discountPct > 30` atau margin di bawah target.
Pause/2x/4x berlaku pada simulasi.

## 8. Ganti mock → backend Hermes asli

`src/services/hermesClient.ts`:
- Set `VITE_HERMES_MODE=live` dan `VITE_HERMES_URL=http://host:8080/v1` di `.env.local`.
- `callTool()` memanggil `POST /v1/chat/completions` (tool_choice required) —
  endpoint yang sama dengan 8 tool leadngrow-core.
- `connectSocket()` membuka `ws://host:8080/ws` dan menerima event:
  `agent.moved`, `agent.stateChanged`, `campaign.stageChanged`, `campaign.paused`,
  `data.ingested`, `trigger.fired` (lihat `WsEvent` di `types.ts`).
- `emit()` / `onHermesEvent()` adalah bus lokal; pada mode live, pipe `ws.onmessage`
  sudah langsung ke `emit`, jadi store & scene tidak perlu diubah.

## 9. Ganti aset

Lihat `src/assets/README.md`. Emoji → spritesheet dengan mengubah satu titik
render di `Scene.tsx`; glyph tile → PNG dengan mengubah `renderTiles()`.

## 10. Catatan desain

Menghapus `SimulationMode` lama dan seluruh halaman dashboard/Kanban/Card-grid.
Satu-satunya permukaan adalah office. Dialog hanya muncul sebagai "dialog game"
saat objek diklik, dan bisa ditutup kembali ke scene. Semua warna teks dialog
memenuhi kontras WCAG AA; `prefers-reduced-motion` dimanfaatkan oleh CSS.
EOF
