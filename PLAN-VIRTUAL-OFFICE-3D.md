# Rencana Konkret — Lead n Grow HQ: Virtual Office 3D (ala Claw3D)

> Disusun 22 Nov 2026 dari: PRD *AI Agent Lead n Grow*, `PHASES.md`, `README.md`, kode `frontend/`,
> profil Hermes `~/AppData/Local/hermes/profiles/leadngrow/`, dan riset repo Claw3D.

---

## 0. TL;DR

- **Produk:** satu permukaan utama berupa **kantor virtual 3D** tempat 8 AI agent (satu per tahap PRD) bekerja,
  berjalan antar-ruangan, dan menunggu Bos di **Ruang Bos (Approval Gate, Tahap 6)**. Kanban & Data Center PRD
  tidak dibuang — mereka jadi **panel/overlay di dalam kantor** (layar monitor, papan tulis, brankas).
- **Keputusan arsitektur:** **lanjutkan codebase Vite + React Three Fiber yang sudah ada**, bukan fork Claw3D.
  Ambil *pola* Claw3D (state kantor diturunkan dari event, proxy WS dua-hop, adapter Hermes) — kodenya MIT, boleh
  dipinjam per-file dengan atribusi.
- **Celah terbesar saat ini bukan grafis, tapi backend:** Hermes **tidak punya** endpoint `/ws` yang diharapkan
  frontend, dan state kampanye (approval) hanya di memori Python. Perlu satu layanan kecil **`leadngrow-bridge`**.
- **Urutan:** (M0) rapikan fondasi 3D → (M1) bridge + event nyata → (M2) office 3D penuh ala Claw3D →
  (M3) panel PRD di dalam office → (M4) ingest/trigger nyata → (M5) hardening.

---

## 1. Hasil Riset — Kondisi Saat Ini

### 1.1 PRD (ringkas, yang memengaruhi frontend)
| Kebutuhan PRD | Implikasi untuk office 3D |
|---|---|
| 9 tahap, interupsi wajib Tahap 6 (`PAUSED_FOR_HUMAN_VALIDATION`) | Agent harus *berhenti* & berjalan ke Ruang Bos; tombol Setujui/Revisi/Tolak nyata |
| Kanban 6 kolom (Backlog, Planning & Financials, Approval, Asset, Publishing, PDCA) | Tetap ada sebagai **overlay "Pipeline"** (toggle) + representasi fisik: kartu = map/berkas yang dibawa agent |
| Data & API Management Center (Tab API, Tab Upload, Data Stream Log) | Dibuka dari **Ruang Arsip Data**; drag-drop file langsung ke scene |
| Approval card: ringkasan, sumber data, diskon ≤30%, margin ~20%, preview aset | Dialog meja Bos; tombol Setujui otomatis *disabled* bila melanggar batas |
| Trigger waktu / inventaris / data-inflow | Alarm/visual cue di kantor (lampu, notifikasi di papan) |
| Mode simulasi split-screen real-time | Office 3D **itu sendiri** adalah simulasinya; split = office + activity stream |
| KPI: ekstraksi skema >95%, 100% kepatuhan diskon/margin | Tampilkan di War Room PDCA |

### 1.2 Frontend (`frontend/`) — sudah lebih jauh dari yang tertulis
- Bukan Next.js (struktur di catatan menyebut "Next.js belum dibuat"), tapi **Vite 7 + React 18 + R3F 8 + drei 9
  + three 0.187 + Zustand + Tailwind**. `tsc --noEmit` **lolos tanpa error**.
- Ada dua implementasi scene: `src/game/` (2.5D isometrik DOM, lengkap: map 40×24, A*, store, simulasi 3 jalur,
  dialog 8 tool) dan `src/game3d/` (versi 3D WebGL: `Scene3D`, `Rooms3D`, `Agents3D` chibi, `HologramMaterial`).
  `App.tsx` sekarang memakai `OfficeApp3D`.
- `services/hermesClient.ts`: mode `mock` (default) & `live`. Live mengirim prompt
  *"Call tool X with …"* ke `/v1/chat/completions` dan membuka `ws://…/ws`.

**Masalah yang ditemukan di kode:**
1. `Rooms3D.gridToWorld()` menerapkan proyeksi isometrik ke koordinat dunia **padahal kamera ortografis 3D sudah
   isometrik** → proyeksi ganda, ruangan terdistorsi/miring dan klik-ke-lantai sulit.
2. Definisi ruangan ada di **3 tempat** dengan koordinat berbeda: `game/map.ts` (`ROOMS`, x:1…),
   `game3d/Rooms3D.ts` (`ROOM_DEFS`, gridX:2…), dan hard-coded di `OfficeApp3D.handleTeleport`.
3. Tahap 4 (Kalender) tidak punya ruang/objek sendiri di 3D (`ROOM_DEFS` lompat 3 → 5).
4. `OfficeApp3D` mendefinisikan `TopNav3D/LeftSidebar3D/RightPanel3D` **di dalam** komponen → remount tiap render.
5. Kontrak argumen tool frontend ≠ plugin: frontend kirim `{discountPct}`, plugin `calc_margin` minta
   `{items[], proposed_discount_pct}`; `ingest_api` minta `endpoint_id` enum, frontend kirim `{endpoint,url}`.
6. Live `callTool` bergantung pada LLM memilih tool → nondeterministik & lambat untuk hitungan pasti (margin).

### 1.3 Hermes (profil `leadngrow`, gateway v0.21.1)
- `config.yaml`: api_server port **8080**, CORS 5173/3000, toolset `leadngrow-core`, plugin `leadngrow-tools`
  (8 tool terdaftar). Model `anthropic/claude-3.5-sonnet` via OpenRouter (sudah usang — perbarui).
- **Endpoint yang benar-benar ada** (`gateway/platforms/api_server.py` & `api_server_runs.py`):
  `/v1/chat/completions`, `/v1/responses`, `/api/sessions/*` (+ `chat/stream` SSE),
  **`/v1/runs`, `/v1/runs/{id}/events` (SSE), `/v1/runs/{id}/approval`, `/steer`, `/stop`**, `/api/jobs/*` (cron),
  `/v1/toolsets`, `/v1/skills`, `/health`. **Tidak ada `/ws`.**
- Skill: `calc_margin`, `ingest_api`, `parse_file`, `generate_campaign` cukup berisi; `approval_gate`
  (`CAMPAIGN_STORE = {}` in-memory → hilang saat restart), `trigger_engine`, `scraper`, `pdca_metrics` masih mock.
- ⚠️ `platforms.api_server.key` tertulis **plaintext di config.yaml** → pindahkan ke
  `.env` (`API_SERVER_KEY`) dan jangan pernah ditaruh di bundle frontend.

### 1.4 Claw3D (github.com/iamlukethedev/Claw3D, MIT)
- Next.js 16 + React 19 + **R3F 9 / drei 10** + three 0.183, server Node kustom (`server/index.js`) sebagai proxy WS,
  Phaser untuk `/office/builder`.
- Arsitektur dua hop: **Browser ⇄ Studio (same-origin WS `/api/gateway/ws`) ⇄ gateway upstream**. Browser tidak
  pernah bicara langsung ke runtime agent; token tetap di server.
- Punya `server/hermes-gateway-adapter.js` (protokol gateway → Hermes HTTP, default `:8642`) — tapi masih generik
  (chat/sesi), bukan pipeline 9 tahap.
- Prinsip yang layak ditiru: *office behavior derived from gateway events, not imperative scene mutations*;
  kantor retro dengan meja, ruangan, navigasi, animasi, cue aktivitas; builder layout; chat dengan agent;
  approvals.

### 1.5 Kenapa tidak fork Claw3D
| | Fork Claw3D | Lanjutkan codebase sendiri (✅ dipilih) |
|---|---|---|
| Domain 9 tahap, approval berbatas 30%/20% | Harus ditulis ulang di atas model "agent/sesi" generik | Sudah ada store, tipe `Campaign`, simulasi 3 jalur, 8 dialog tool |
| Stack | Next 16/React 19, Node server, protokol OpenClaw v3 | Vite/React 18, ringan, sudah jalan |
| Hermes | Adapter chat generik | Bridge khusus pipeline (lihat §3) |
| Risiko | Proyek early-stage, breaking changes | Kendali penuh |

Yang **diambil** dari Claw3D: pola proxy dua-hop, reducer event→state kantor, ide builder layout (fase akhir),
gaya visual "retro office", kamera & navigasi. Bila menyalin file, simpan header lisensi MIT + catat di `NOTICE.md`.

---

## 2. Visi Office 3D

```
           ┌──────────── TOP BAR: jam · ⚑ n approval · ▶ demo · mode mock/live · Bos ──────────┐
┌─ROSTER───┐                                                                     ┌─ACTIVITY──┐
│8 agent + │   ┌Arsip Data┐ ┌Menara Intel┐ ┌Strategi + Kalender┐ ┌Brankas Keu.┐   │stream run │
│status    │   │ T1       │ │ T2         │ │ T3 · T4           │ │ T5         │   │tool call  │
│          │   └──────────┘ └────────────┘ └───────────────────┘ └────────────┘   │quest log  │
│ruangan → │          ── koridor (agent berjalan bawa "map kampanye") ──           │           │
│teleport  │   ┌Studio Desain┐  ┌ RUANG BOS (T6) ┐  ┌Studio Siaran┐ ┌War Room ┐   │           │
│          │   │ T7          │  │ meja + baki    │  │ T8          │ │ PDCA T9 │   │           │
└──────────┘   └─────────────┘  └────────────────┘  └─────────────┘ └─────────┘   └───────────┘
                     [overlay toggle: PIPELINE (Kanban 6 kolom) · DATA CENTER]
```

- **Kamera:** ortografis isometrik (default) + mode *follow agent* + mode *orbit bebas* (drei `MapControls`/
  `CameraControls`); zoom scroll, pan drag, angka 1–9 teleport, `F` fokus agent terpilih.
- **Agent:** 8 karakter low-poly (warna per tahap, sudah ada di `Agents3D.COLORS`), state
  `idle/walking/working/thinking/waiting` dengan animasi + gelembung status (`<Html>` drei) yang menampilkan
  tool yang sedang dipanggil, mis. "💰 calc_margin…".
- **Kampanye = objek fisik:** map berwarna yang dibawa agent dari ruang ke ruang; menumpuk di baki Bos saat
  `PAUSED_FOR_HUMAN_VALIDATION`; lampu ruang Bos berkedip merah selama ada antrean.
- **Objek interaktif** (klik → dialog): server rack & scanner (Data Center), dinding monitor (scraper), papan tulis
  & kalender dinding (strategi/T4), brankas + meteran margin (T5), meja Bos (approval), meja gambar (aset T7),
  antena siaran (publish T8), radar (PDCA T9), panel alarm (trigger).
- **Overlay Pipeline:** Kanban 6 kolom PRD sebagai panel kaca; klik kartu → kamera terbang ke agent/ruang yang
  memegangnya. Ini menjaga kepatuhan PRD §4.2 tanpa merusak konsep office.

---

## 3. Arsitektur Target

```
Browser (Vite/R3F, :5173)
   │  REST  /bridge/*            WS /bridge/ws  (event kantor, same-origin via Vite proxy)
   ▼
leadngrow-bridge  (Python FastAPI, :8090)  ← BARU
   │  • pegang API_SERVER_KEY (tidak pernah ke browser)
   │  • orkestrator pipeline 9 tahap (state machine per kampanye)
   │  • SQLite: campaigns, stage_history, approvals, data_sources, triggers, events
   │  • panggil tool deterministik LANGSUNG (import skill python): calc_margin, parse_file(tabular), pdca_metrics
   │  • panggil Hermes untuk tahap berbasis reasoning: POST /v1/runs + baca /v1/runs/{id}/events (SSE)
   │  • terjemahkan event run (tool.started/completed, message delta) → OfficeEvent
   ▼
Hermes gateway profil leadngrow (:8080)  — tidak diubah, hanya config & skill
```

**Kenapa bridge, bukan frontend langsung ke Hermes:** (1) Hermes tak punya WS event kantor; (2) kunci API harus
di server; (3) state kampanye & approval harus persisten (sekarang hilang saat restart); (4) pemetaan tool→agent→
ruang adalah logika domain, bukan urusan scene; (5) sama dengan pola dua-hop Claw3D.

### 3.1 Kontrak event (bridge → browser)
Perluas `WsEvent` di `game/types.ts` (backward compatible):
```ts
type OfficeEvent =
  | { type: 'snapshot'; campaigns: Campaign[]; agents: AgentStatus[]; sources: DataSource[] }
  | { type: 'campaign.created'; campaign: Campaign }
  | { type: 'campaign.stageChanged'; campaignId: string; stage: number; status: CampaignStatus }
  | { type: 'campaign.paused'; campaignId: string; approval: ApprovalCard }   // T6
  | { type: 'campaign.decided'; campaignId: string; decision: 'approve'|'revise'|'reject'; notes?: string }
  | { type: 'agent.task'; agentId: string; campaignId: string; roomKey: string; tool?: string; state: AgentState }
  | { type: 'tool.result'; tool: string; campaignId?: string; ok: boolean; summary: string }
  | { type: 'agent.message'; agentId: string; delta: string }                 // streaming teks Hermes
  | { type: 'data.ingested'; source: DataSource }
  | { type: 'trigger.fired'; trigger: Trigger }
  | { type: 'run.error'; campaignId?: string; message: string }
```
Prinsip Claw3D: **scene tidak menerima koordinat dari server**. Server hanya bilang "agent X sekarang mengerjakan
tool Y untuk kampanye Z di ruang R"; frontend yang memutuskan jalur A* & animasi. Jadi `agent.moved` dihapus dari
kontrak live (tetap boleh di mock).

### 3.2 REST bridge
| Method | Path | Fungsi |
|---|---|---|
| GET | `/bridge/health` | status bridge + Hermes (`/health`) |
| GET | `/bridge/snapshot` | state penuh untuk hydrate store |
| POST | `/bridge/campaigns` | buat kampanye dari draft (papan tulis strategi) |
| POST | `/bridge/campaigns/{id}/decision` | `approve`/`revise`/`reject` + notes (validasi server: diskon ≤30, margin ≥ target) |
| POST | `/bridge/sources/api` · `/test` | tambah & tes endpoint (token disimpan terenkripsi, dikembalikan `••••`) |
| POST | `/bridge/sources/upload` (multipart) | upload file → parse → pratinjau JSON |
| POST | `/bridge/sources/{id}/commit` | "Proses & Kirim ke Stage 1" → memicu pipeline (trigger data-inflow) |
| GET/POST | `/bridge/triggers` · `/{id}/fire` | trigger waktu/inventaris/data (waktu → `/api/jobs` cron Hermes) |
| POST | `/bridge/tools/{name}` | konsol tool manual dari objek di scene (dengan argumen sesuai skema plugin) |

### 3.3 Pemetaan tahap → agent → ruang → tool
| Tahap | Agent (id) | Ruang (`roomKey`) | Tool / sumber | Eksekusi |
|---|---|---|---|---|
| 1 | Data | `archive` | `ingest_api`, `parse_file` | langsung (tabular) / Hermes (OCR/vision) |
| 2 | Scout | `intel` | `scraper` | Hermes run |
| 3 | Strategi | `strategy` | `generate_campaign` | Hermes run |
| 4 | Kalender | `strategy` (pojok kalender) | `trigger_engine` + kalender libur/gajian | langsung |
| 5 | Kalkulus | `finance` | `calc_margin` | **langsung, deterministik** |
| 6 | — (Bos) | `boss` | `approval_gate` | **jeda**, menunggu REST decision |
| 7 | Desainer | `design` | (baru) `generate_asset` | Hermes run / image model |
| 8 | Poster | `broadcast` | (baru) `publish_post` — mock sampai Phase 4 | langsung |
| 9 | Pemantau | `warroom` | `pdca_metrics` → umpan balik ke T1 | langsung |

Revisi → kembali ke T3 dengan `revisionNotes`; Tolak → `REJECTED`, map kampanye dibawa ke lemari arsip.

---

## 4. Rencana Kerja per Milestone

Estimasi untuk 1 developer full-time. Tiap milestone punya *Definition of Done* (DoD) yang bisa didemokan.

### M0 — Fondasi 3D rapi (3–4 hari) — ✅ selesai 22 Nov 2026
- [x] **Satu sumber kebenaran layout**: `src/game/map.ts` (bukan file baru — modul ini sudah dipakai store,
      simulasi & A*). Berisi ruang + `door` per ruang, objek interaktif, `stand`, `WORKSTATIONS` meja agent,
      dan walkability (dinding perimeter solid kecuali pintu). Duplikasi `ROOM_DEFS` & daftar teleport hard-coded
      dihapus; sidebar, teleport, dan scene 3D membaca `ROOMS`.
- [x] `game3d/world.ts`: 1 tile = 1 unit dunia, tanpa proyeksi; isometrik murni dari kamera ortografis.
      Klik lantai → raycast → grid → A* → Bos berjalan (klik vs drag dibedakan lewat `e.delta`).
      WASD (cek walkable, diabaikan saat mengetik / dialog terbuka), 1–8 teleport + kamera meluncur.
- [x] Area Kalender (T4) di Ruang Strategi diberi label "T4 · KALENDER" + meja agent Kalender.
- [x] `OfficeApp3D` dipecah: panel di `game/Shell.tsx` (TopNav, LeftSidebar, RightPanel, SceneHud), hook
      `useOfficeRuntime` (event Hermes, jam, trigger waktu — sebelumnya hilang di versi 3D) & `useBossControls`.
- [x] Bug: `SmallScreenGate` dirender tanpa syarat sehingga scene tidak pernah terlihat → kini hanya < 900px.
- [x] Geometri/material dipakai bersama (`game3d/materials.ts`) — sebelumnya `new BoxGeometry` per render.
- [x] `git init` + `.gitignore`. File 2.5D (`Scene`, `Furniture`, `OfficeApp`, `HUD`, `HologramMaterial`)
      dipindah ke `frontend/_legacy-2d/` (bukan dihapus; hapus manual bila sudah yakin).
- [ ] Upgrade opsional ke R3F 9/drei 10/React 19 — ditunda.
- Catatan untuk M2: simulasi lama membuat tiap agent "berjalan ke mejanya sendiri", jadi agent belum berpindah
  ruang membawa map kampanye.
- **DoD:** Bos bisa jalan klik-ke-lantai di 3D, teleport 1–9 tepat ke ruang yang benar, 60 FPS di laptop target,
  simulasi demo 3 jalur tetap berjalan di mode mock.

### M1 — `leadngrow-bridge` + event nyata (5–7 hari) — ✅ selesai 22 Nov 2026
**Temuan spike (gateway v0.21.1):** `POST /v1/runs` → 202 `{run_id}`; SSE `/v1/runs/{id}/events` mengirim
`message.delta`, `reasoning.available`, `tool.started/completed`, `approval.request`, `run.completed/failed/cancelled`.
⚠️ **Toolset `leadngrow-core` tidak termuat** di gateway: Hermes menjawab "tool `calc_margin` tidak tersedia",
lalu menghitung manual dengan `execute_code`. Satu run ≈ 28 ribu token input (prompt toolset bawaan).
Ini membuktikan tool deterministik harus dipanggil langsung oleh bridge.

- [x] `bridge/` (FastAPI + uvicorn + httpx + sqlite3, tanpa dependensi baru: memakai venv Hermes), port 8090.
- [x] State machine T1→T9 di `bridge/pipeline.py`, cabang reject (diskon > 30% / margin < target di T5) dan
      revise (kembali ke T3 dengan catatan wajib). T6 tidak memblokir coroutine: status
      `PAUSED_FOR_HUMAN_VALIDATION` disimpan dan `decide()` memulai run baru → aman saat restart.
- [x] SQLite `bridge/data/leadngrow.db` (campaigns + event log). `resume_all()` melanjutkan kampanye yang
      sedang berjalan saat bridge mati.
- [x] Klien Hermes `bridge/hermes.py` (`/v1/runs` + SSE). Dipakai untuk T3 (strategi JSON, `HERMES_STAGES=3`,
      bisa `2,3`). Delta teks di-batch → `agent.message` (gelembung bicara di atas agent). Gagal/timeout →
      fallback ke template `generate_campaign` dan `run.error` dilaporkan.
- [x] Tool langsung dari `hermes-profile/skills/*.py` (kini disalin ke repo dari profil AppData):
      `calc_margin`, `pdca_metrics`, `scraper` (mock), `generate_campaign`. `calc_margin` sendiri diam-diam
      memotong diskon ke 30% → batas 30% ditegakkan bridge **sebelum** memanggilnya.
- [x] REST: `GET /bridge/health|snapshot`, `POST /bridge/campaigns`, `POST /bridge/campaigns/{id}/decision`
      (validasi server: 409 bila tidak PAUSED, diskon > 30, margin < 20, revisi tanpa catatan),
      `POST /bridge/demo`, `POST /bridge/tools/calc_margin`. WS `/bridge/ws`: `snapshot` lalu event, ping 25 dtk.
- [x] Frontend `services/officeClient.ts`: mode `mock` (simulasi lama) / `bridge` (`VITE_OFFICE_MODE=bridge`),
      reconnect dengan backoff, status link di top bar. `store.applyOfficeEvent()` satu reducer.
      Dialog Approval, Strategi, Upload "Kirim ke Stage 1", Meteran Margin, tombol Demo → `officeClient`.
      `hermesClient.ts` tinggal mock; proxy Vite hanya `/bridge` (browser tidak pernah menyentuh Hermes).
- [x] Tes: 9 unittest (`python -m unittest discover -s bridge/tests -t .`) — pass/reject/revise, validasi
      keputusan, restart, urutan agent, REST + WS.
- [x] E2E nyata (22 Nov): kampanye → Hermes membuat strategi JSON → T5 net margin 29,5% → berhenti di T6 →
      SETUJUI dari dialog → T7–T9 → DONE; restart bridge → data tetap, frontend tersambung ulang.
- [ ] **Belum (butuh keputusanmu, menyentuh instalasi Hermes di AppData):** pindahkan key dari `config.yaml` ke
      `.env`, ganti model `anthropic/claude-3.5-sonnet`, perbaiki pemuatan plugin `leadngrow-tools`, dan
      pertimbangkan menonaktifkan toolset `terminal`/`code_execution`/`browser` untuk platform `api_server`
      (saat ini aktif dengan `approval_mode: never`).
- Catatan: agent menunjukkan status/tool/teks Hermes secara langsung, tetapi belum berjalan antar-ruang
  membawa map kampanye — itu bagian M2. Aset T7, publish T8, dan angka PDCA T9 masih placeholder/demo
  (diberi label di UI & payload).

### M2 — Office 3D ala Claw3D (7–10 hari) — ✅ selesai 22 Nov 2026
- [x] **Koreografi fisik** (`game/choreography.ts` + `game/movement.ts`), sama untuk mode mock & bridge karena
      hanya mengamati store:
      - agent `working` → berjalan ke *workspot*-nya (scanner, dinding monitor, papan tulis, kalender, meteran
        margin, easel, antena, radar) dan menghadap prop;
      - tahap p → n → agent(p) membawa map kampanye ke ruang n, lalu pulang; T5 → T6: Kalkulus menaruh map di
        baki Bos; keluar dari T6 (setuju/revisi): agent tujuan menjemput map dari baki;
      - DITOLAK di T5 → map dibawa kembali ke Ruang Strategi; DONE → Pemantau membawa laporan PDCA ke Arsip.
      Satu antrean per agent (maks 3 aksi tertunda) supaya dua sistem tidak berebut posisi dan scene tidak
      tertinggal jauh dari backend. Simulasi mock kini hanya mengubah state (tidak menggerakkan agent).
- [x] Cue berbasis event: ruang menyala saat agent-nya bekerja; Ruang Bos berkedip + tumpukan map dan badge
      "n menunggu TTD" di baki; stempel 3D DISETUJUI / REVISI / DITOLAK / SELESAI; layar prop menampilkan
      data hidup (headline strategi, jadwal, net margin, PDCA); gelembung teks Hermes (JSON dibersihkan).
- [x] Interior: tanaman, sofa Bos, karpet, dispenser, layar tren besar di Menara Pengamat, tanda ON AIR,
      ticker Keuangan, lampu status War Room. Dekor solid ditempatkan di luar semua rute (26 titik penting
      dicek saling terjangkau).
- [x] Kamera: tombol 🎯 Ikuti Bos (mati otomatis saat kamera digeser manual), ⟲ reset ke isometrik awal,
      orbit klik-kanan (sudah dari M0).
- [x] Bloom neon via `postprocessing` vanilla (`game3d/Bloom.tsx`); tombol ✦; `PerformanceMonitor` mematikan
      bloom dan menurunkan DPR bila FPS < 45. Catatan: `@react-three/postprocessing` 3.2.2 di package.json butuh
      R3F 9/React 19, jadi tidak dipakai.
- [x] Pacing: langkah agent 100 ms/tile; `STAGE_DELAY` bridge default 2,5 dtk.
- [x] Diuji 22 Nov: demo bridge (setuju, revisi dengan Hermes, tolak) dan demo mock; 60 FPS dengan bloom di
      1440×900 (browser pane — belum diuji di iGPU laptop target).
- [ ] Ditunda: model GLTF CC0 untuk karakter (butuh unduh aset — perlu izinmu), siang/malam, instancing
      (belum perlu, FPS sudah 60).
- Catatan: di mode bridge tahap berjalan lebih cepat dari jalan kaki, jadi agent sering terlihat "TRANSIT"
  daripada bekerja di workspot. Naikkan `STAGE_DELAY` bila ingin lebih teatrikal.

### M3 — Fitur PRD sebagai panel di dalam office (5–7 hari) — ✅ selesai 22 Nov 2026
- [x] **Approval Gate (PRD §4.3)** `game/dialogs/Approval.tsx`: tab bila beberapa kampanye menunggu; target audiens
      & jenis jadwal + tanggal, strategi (Hermes/template), sumber data (+ tanda "inventori sampel"), badge diskon/
      margin merah bila di luar koridor, preview aset, riwayat revisi. **TTD elektronik**: nama penandatangan +
      kanvas tanda tangan (wajib untuk Setujui) → PNG disimpan di kampanye (`signedBy`, `signedAt`, `signature`).
      Catatan revisi wajib. Bridge tetap memvalidasi ulang (409).
- [x] **Pipeline Kanban (PRD §4.2)** `game/PipelineOverlay.tsx`: 6 kolom PRD sebagai overlay kaca (tab PIPELINE /
      tombol P); kolom Approval menyala bila ada antrean; klik kartu → kamera ke ruang yang menangani, kartu T6 →
      langsung ke lembar approval; strip "Diarsipkan" untuk yang ditolak. **Sengaja read-only** (tanpa drag):
      tahap dimiliki pipeline bridge, Bos bertindak lewat Approval Gate.
- [x] **Data & API Center (PRD §4.1)** `game/dialogs/DataCenter.tsx` + `bridge/sources.py` + `bridge/ingest.py`:
      - Tab API: nama, URL (http/https), Bearer / API Key / Basic, polling, **Test & Ingest** = GET sungguhan dari
        bridge; token disimpan di SQLite bridge, tidak pernah dikirim balik (`••••`).
      - Tab Upload: drop/klik, atau **drop berkas langsung ke lantai kantor 3D** (Bos teleport ke Arsip).
        CSV (skill `parse_file`) & XLSX (pembaca stdlib, tanpa openpyxl) → **pemetaan header pintar**
        (Stok/Inventory/Qty/Stock_Count, HPP/Modal/Cost, Harga Jual/Price, format "Rp 12.500" / "1.234,5"),
        akurasi skema per berkas, pratinjau JSON. PDF/gambar/DOCX/.xls lama disimpan berstatus "Perlu OCR (M4)".
      - "Proses & Kirim ke Stage 1": nama/tujuan/jadwal/diskon → kampanye memakai **item nyata dari berkas/API**;
        tanpa kolom stok/HPP → 422 dengan nama kolom yang hilang; berkas non-tabel memakai inventori sampel (ditandai).
      - Tab Data Stream Log: status koneksi, riwayat upload, waktu, pengunggah.
- [x] **Kalender Program (T4)** `game/dialogs/Calendar.tsx` (tab KALENDER): kalender bulanan nyata (Senin-pertama),
      gajian tgl 25 & pemicu H-5, libur nasional **bertanggal tetap** saja, rentang jadwal semua kampanye.
      Libur bergerak (Idul Fitri, Imlek, Nyepi, dll.) sengaja tidak dikarang — perlu daftar resmi SKB 3 Menteri.
- [x] **War Room PDCA (T9 + KPI §7)** `game/dialogs/WarRoom.tsx` (tab PDCA): KPI akurasi ekstraksi skema (>95%),
      kepatuhan finansial (100%), kampanye selesai, rata-rata capaian; bar plan-vs-actual per metrik (views,
      interaksi, konversi, omzet). Angka PDCA masih demo dan diberi label.
- [x] **Chat agent (ala Claw3D)** `game/dialogs/Character.tsx` → `POST /bridge/agents/{id}/chat` → Hermes
      `/v1/runs` dengan `session_id` per agent dan konteks kampanye live; teks juga muncul di gelembung agent.
      Dipakai `/v1/runs`, bukan `/api/sessions/*/chat/stream`, supaya satu klien Hermes saja.
- [x] Tes bridge: 18 unittest (+9: sinonim header, format angka, XLSX, API endpoint dengan transport tiruan &
      masking token, CSV → commit → item nyata, kolom hilang → 422, PDF → needs_ocr, chat 503/404, TTD tersimpan).
- [x] E2E di browser (bridge + Hermes): drop CSV ke lantai → parsing 100% → Kirim ke Stage 1 → margin 31,6% dari
      item CSV → TTD digambar → DONE; Pipeline, Kalender, War Room, chat Strategi (jawaban berbasis data, ±20 dtk).
      Mode mock juga dicek (upload & catatan mock).
- Bug yang ditemukan & diperbaiki saat uji: upload ganda (efek StrictMode), Esc tidak menutup dialog saat fokus
  di input.
- Belum: polling terjadwal endpoint API, OCR/vision PDF & gambar, angka PDCA nyata → M4/M5.

### M4 — Ingest & trigger nyata (≈ PHASES Phase 2–3) — ✅ selesai 22 Nov 2026
- [x] **Parsing**: CSV + XLSX (stdlib, M3) dengan pemetaan header sinonim. **PDF / gambar / DOCX → OCR lewat Hermes**:
      bridge menyimpan berkas asli di `bridge/data/uploads/` lalu meminta Hermes membacanya (`vision_analyze` untuk
      gambar, tool file untuk dokumen) dan membalas JSON tabel → dinormalisasi seperti CSV. Berjalan di latar
      belakang (status "OCR berjalan…"), tombol "Ekstrak dengan Hermes" untuk ulang. Agent Data terlihat berpikir.
- [x] **Akurasi skema**: set fixture 10 variasi header (ID/EN, "Kode Barang", "Qty", "Harga Pokok", "HPP/UNIT", …)
      di `bridge/tests/test_triggers.py` → akurasi pemetaan >95% (lolos 100%).
- [x] **Polling API** dari DB bridge: endpoint "per jam"/"harian" ditarik ulang otomatis oleh scheduler bridge;
      "realtime" mendapat **webhook** `POST /bridge/webhooks/{id}` dengan header `X-Webhook-Secret` (dibandingkan
      constant-time).
- [x] **Trigger engine** `bridge/triggers.py` (aturan bisa diubah di **Konsol Pemicu**, tab PEMICU):
      - data-inflow: berkas tabel / hasil OCR berisi kolom stok+HPP langsung dikirim ke Tahap 1;
      - inventory: setiap ingest API, SKU idle ≥ N hari **dan** stok ≥ M unit → kampanye clearance khusus SKU itu
        (maks 1×/sumber/hari), plus tombol "Picu sekarang";
      - waktu: tanggal & jam WIB (default tgl 20 09:00 = H-5 gajian), maks 1×/bulan, plus "Picu sekarang".
      Jam dipegang **bridge**, bukan Hermes `/api/jobs`: cron Hermes akan menjalankan prompt agent di Hermes,
      padahal yang perlu terjadi adalah run pipeline bridge. Zona waktu WIB tetap (UTC+7) agar tidak butuh tzdata.
      Riwayat pemicu tersimpan & tampil di konsol.
- [x] **Cek Ombak (Tahap 2)** `bridge/intel.py`: scan web lewat Hermes `web_search` (bukan scraping GoFood/IG yang
      melanggar ToS & butuh login), cache 24 jam dipakai Tahap 2, rate-limit 10 menit. Dialog Menara Pengamat
      menampilkan ringkasan, temuan, tanggal terbit, dan tautan sumber.
- [x] **Cek IAT (PRD §6.3)** di Tahap 8: jadwal yang bentrok di kanal yang sama dengan kampanye lain digeser ke
      sehari setelahnya, dicatat di kampanye. Sistem IAT eksternal belum tersambung (cek internal saja).
- [x] Tes: 28 unittest (+10: data-inflow otomatis & bisa dimatikan, validasi aturan, inventory 1×/hari + manual,
      webhook secret, gambar tersimpan untuk OCR, intel butuh Hermes, pemicu waktu 1×/bulan, geser IAT, akurasi header).
- [x] **DoD terpenuhi (22 Nov, live):** upload XLSX stok → kampanye otomatis lewat data-inflow → sampai Tahap 6.
      Juga: gambar tabel stok → OCR Hermes (≈40 dtk, 3 baris, skema 100%, angka "6.500" terbaca benar) → kampanye
      otomatis → Tahap 6 dengan margin 25,6% dari item hasil OCR. Scan web Hermes ≈63 dtk, 5 temuan bersumber.
- Catatan jujur: scan web pertama mengembalikan berita **akhir 2024** meski diminta 30 hari terakhir. Prompt
  diperketat (wajib tanggal terbit, buang >60 hari, tanggal hari ini disertakan) — **belum diuji ulang**.
  Konten PDF teks belum diuji live (venv Hermes tidak punya pypdf/pymupdf; tergantung tool Hermes yang tersedia).

### M5 — Hardening (≈ Phase 4) — ✅ selesai 22 Nov 2026 (Docker belum diuji build)
- [x] **Login & peran** `bridge/auth.py`: dua kode akses di `bridge/.env` (`BOS_ACCESS_CODE`, `STAFF_ACCESS_CODE`).
      Cookie sesi acak HttpOnly + SameSite=Strict (12 jam, `COOKIE_SECURE=1` di balik HTTPS), rate-limit 5 gagal/menit.
      Semua `/bridge/*` butuh login kecuali `health`, `auth/*`, dan `webhooks/*` (punya secret sendiri); WebSocket
      ditolak dengan kode 4401 tanpa sesi. **Hanya Bos**: keputusan Approval Gate, ubah aturan pemicu, kelola
      endpoint API (kredensial), hapus sumber. Penandatangan = nama akun yang login (nama dari klien diabaikan).
      Tanpa kode → login mati (mode dev, chip "Bos · dev", peringatan di log).
      Frontend: layar login, chip pengguna + logout, staf melihat kartu approval tanpa tombol/kanvas TTD,
      tombol Bos-only nonaktif.
- [x] **Publikasi di balik flag** `bridge/publish.py`: `PUBLISH_MODE=mock` (default, tidak ada yang keluar) /
      `live`. Adapter nyata baru **Facebook Page feed** (Graph API, `META_PAGE_ID` + `META_PAGE_TOKEN`) —
      **belum pernah diuji ke Page sungguhan**. Instagram/TikTok/WhatsApp tercatat "skipped" sampai adapternya ada.
      Hasil per kanal disimpan di kampanye; galat publish → `run.error`.
- [x] **Docker** `docker-compose.yml` + `bridge/Dockerfile` + `frontend/Dockerfile` (nginx, proxy `/bridge` + WS,
      body 8 MB, timeout 300 dtk). Hermes tetap di host. `docker compose config` valid, tetapi **build/run belum
      diuji** karena Docker Desktop tidak berjalan. Catatan: gateway Hermes mendengarkan di 127.0.0.1:8080 sehingga
      tidak terjangkau dari container — ikat ke 0.0.0.0 (sudah ber-API-key) atau jalankan bridge langsung di host.
      Postgres/Redis tidak ditambahkan: SQLite cukup untuk satu kantor.
- [x] **Observability**: `GET /bridge/health` (ringkas tanpa login; detail setelah login: uptime, Hermes, scheduler,
      mode publish, jumlah kampanye per status, 10 galat terakhir). Top bar: "⚠ HERMES OFF" & "✕ n galat"
      (polling 30 dtk). `run.error` juga memunculkan quest peringatan. Penolakan bisnis (diskon > 30%) dicatat
      sebagai peringatan, bukan galat.
- [x] **Tes**: bridge 34 unittest (+6: login wajib, rate-limit, staf tidak bisa memutuskan, penandatangan dari sesi,
      logout, WS 4401, publisher mock/live/skipped). Frontend **Vitest** 5 tes (reducer snapshot/upsert/sumber,
      gelembung bicara, riwayat pemicu, keterjangkauan layout). CI GitHub Actions `.github/workflows/ci.yml`
      (belum pernah jalan — repo belum punya remote).
- [x] `@react-three/postprocessing` (tidak dipakai, butuh R3F 9) dihapus karena memblokir `npm install`.
- [x] Diuji live: layar login → masuk sebagai staf → kartu approval tanpa tombol → logout kembali ke login.
- [ ] Ditunda: Playwright e2e (unduh browser ±100 MB), adapter IG/TikTok/WA, enkripsi token API di SQLite.

---

## 5. Struktur Folder Target

```
leadngrow/
├── bridge/                       # BARU — FastAPI, :8090
│   ├── app.py                    # REST + WS
│   ├── pipeline.py               # state machine 9 tahap
│   ├── hermes.py                 # klien /v1/runs + SSE → OfficeEvent
│   ├── tools.py                  # import langsung skill deterministik
│   ├── db.py                     # SQLite schema
│   └── tests/
├── frontend/
│   └── src/
│       ├── office/               # (ganti game/ + game3d/)
│       │   ├── layout.ts         # satu sumber ruang/objek/pintu
│       │   ├── pathfinding.ts
│       │   ├── scene/            # OfficeCanvas, Rooms, Props, Agents, CameraRig, Effects
│       │   ├── ui/               # TopBar, Roster, Activity, PipelineOverlay, dialogs/*
│       │   ├── store.ts          # Zustand + applyEvent
│       │   └── types.ts          # Campaign, OfficeEvent, …
│       └── services/
│           ├── officeClient.ts   # interface transport
│           ├── mockTransport.ts  # simulasi 3 jalur (dari simulation.ts)
│           └── bridgeTransport.ts
├── hermes-profile/               # sinkron dengan ~/AppData/Local/hermes/profiles/leadngrow
├── docs/PRD.pdf
├── PHASES.md · PLAN-VIRTUAL-OFFICE-3D.md · NOTICE.md (atribusi MIT bila menyalin Claw3D)
└── docker-compose.yml            # M5
```

---

## 6. Cara Menjalankan (setelah M1)

Tiga proses, masing-masing di terminal sendiri:
```powershell
# 1. Hermes gateway profil leadngrow (:8080) — seperti biasa kamu jalankan
# 2. Bridge (:8090), dari root repo
cd C:\Users\Hi\leadngrow; python -m uvicorn bridge.app:app --port 8090
# 3. Frontend (:5173)
cd C:\Users\Hi\leadngrow\frontend; npm run dev
```
- `frontend/.env.local`: `VITE_OFFICE_MODE=bridge` (atau hapus/`mock` untuk demo tanpa backend).
- `bridge/.env` (lihat `bridge/.env.example`): `HERMES_URL`, `API_SERVER_KEY` (sama dengan key Hermes),
  `HERMES_STAGES`, `STAGE_DELAY`. Bila `API_SERVER_KEY` kosong, bridge membaca key dari `config.yaml`
  profil Hermes dan mencatat peringatan.
- Tes bridge: `python -m unittest discover -s bridge/tests -t .`

---

## 7. Risiko & Mitigasi

| Risiko | Mitigasi |
|---|---|
| Event SSE `/v1/runs` Hermes berubah antar versi (gateway v0.21.1) | Mapper terisolasi di `bridge/hermes.py` + tes kontrak dengan rekaman event |
| LLM tidak memanggil tool yang diminta | Tool pasti dipanggil langsung oleh bridge; LLM hanya untuk reasoning/teks |
| Performa WebGL di laptop kantor | Instancing, low-poly, `PerformanceMonitor`, bloom bisa dimatikan, fallback DPR 1 |
| Scope creep visual | DoD per milestone; aset CC0 siap pakai, bukan modeling sendiri |
| Keamanan kunci API | Kunci hanya di `.env` bridge/Hermes; hapus key plaintext di `config.yaml` sekarang |
| Kepatuhan finansial | Validasi diskon ≤30% & margin ≥ target di **bridge** (bukan hanya UI) |

---

## 8. Langkah Pertama yang Disarankan (minggu ini)

1. `git init` di `leadngrow/` + `.gitignore`; pindahkan key plaintext `platforms.api_server.key` dari `config.yaml` ke `.env`.
2. Kerjakan M0 (layout tunggal + perbaikan `gridToWorld`) — ini membuka semua pekerjaan 3D berikutnya.
3. Spike 1 hari: panggil `POST /v1/runs` + baca `/v1/runs/{id}/events` dari skrip Python untuk mencatat bentuk
   event asli Hermes sebelum menulis mapper M1.

---

### Sumber
- PRD: `Dokumen Spesifikasi Kebutuhan Produk (PRD)_ AI Agent Lead n Grow.pdf`
- Claw3D: [repo](https://github.com/iamlukethedev/Claw3D) ·
  [README](https://raw.githubusercontent.com/iamlukethedev/Claw3D/main/README.md) ·
  [ARCHITECTURE](https://raw.githubusercontent.com/iamlukethedev/Claw3D/main/ARCHITECTURE.md) ·
  [docs/hermes-gateway.md](https://raw.githubusercontent.com/iamlukethedev/Claw3D/main/docs/hermes-gateway.md) ·
  [VISION](https://raw.githubusercontent.com/iamlukethedev/Claw3D/main/VISION.md)
- Hermes: `hermes-agent/gateway/platforms/api_server.py`, `api_server_runs.py` (route table)
