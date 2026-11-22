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

### M2 — Office 3D ala Claw3D (7–10 hari)
- [ ] Interior per ruang (low-poly, instanced): meja, kursi, monitor bercahaya, rak server, brankas, papan tulis,
      kalender dinding, antena, radar. Gunakan `InstancedMesh`/`Merged` drei untuk perabot berulang.
- [ ] Karakter agent: tingkatkan chibi ke model GLTF ringan (mis. dari Kenney/Quaternius, lisensi CC0) dengan
      animasi idle/walk/type via `useAnimations`; fallback ke chibi prosedural yang sudah ada.
- [ ] Gelembung status `<Html>` (tool aktif, progress), label nama, ring warna state, map kampanye di tangan.
- [ ] Event-driven cues: lampu ruang menyala saat aktif, monitor menampilkan teks stream (`agent.message`),
      alarm trigger, confetti/stempel saat approve/reject.
- [ ] Kamera: mode isometrik / follow / orbit; transisi halus (`CameraControls.setLookAt` dengan transition).
- [ ] Post-processing hemat: Bloom ringan untuk neon, matikan otomatis jika FPS < 45 (`PerformanceMonitor` drei).
- [ ] Siang/malam mengikuti jam (Asia/Jakarta) — opsional.
- **DoD:** Demo 3 jalur terlihat "hidup" seperti Claw3D: agent jalan antar ruang membawa map, layar monitor
  ber-stream, ruang Bos berkedip saat ada antrean; ≥50 FPS di iGPU laptop.

### M3 — Fitur PRD sebagai panel di dalam office (5–7 hari)
- [ ] **Approval dialog (PRD §4.3) lengkap:** ringkasan tujuan & jenis jadwal, sumber data, diskon & net margin
      (badge merah jika >30% / < target), preview aset, catatan revisi wajib untuk "Minta Revisi", TTD elektronik
      (nama + timestamp; kanvas tanda tangan opsional). Validasi ganda di bridge.
- [ ] **Overlay Pipeline (Kanban 6 kolom PRD §4.2)**: read-mostly, klik kartu → kamera ke agent; drag hanya
      untuk kolom yang diizinkan (tidak boleh melompati T6).
- [ ] **Data Center (PRD §4.1)**: Tab API (URL, auth Bearer/API Key/Basic, polling, Test), Tab Upload
      (drag-drop .xlsx/.xls/.csv/.pdf/.png/.jpg/.webp/.docx/.txt — juga drop file langsung ke scene → agent Data
      menjemput), pratinjau JSON tree, tombol "Proses & Kirim ke Stage 1", Data Stream Log (status koneksi,
      riwayat upload + pengunggah + waktu).
- [ ] **Kalender program (T4)**: kalender dinding Jan–Des dengan libur nasional & tanggal gajian + insidental.
- [ ] **War Room PDCA (T9 + KPI §7)**: views, komentar, konversi, plan vs actual, kepatuhan diskon/margin 100%,
      akurasi ekstraksi skema.
- [ ] Chat dengan agent (ala Claw3D): klik agent → tab "Chat" ke sesi Hermes (`/api/sessions/{id}/chat/stream`)
      melalui bridge.
- **DoD:** Semua alur PRD §4 bisa dilakukan tanpa keluar dari office; skenario PRD §6.2 (pass/reject/revise)
  berjalan di mode live.

### M4 — Ingest & trigger nyata (≈ PHASES Phase 2–3, 2–3 minggu)
- [ ] `parse_file`: tabular (pandas/openpyxl) dengan deteksi header sinonim ("Stok/Inventory/Qty/Stock_Count");
      PDF/gambar via model vision Hermes; ukur akurasi skema (target >95%) dengan set file uji.
- [ ] `ingest_api`: endpoint dari DB bridge (bukan enum hard-coded), polling scheduler.
- [ ] Trigger: waktu → Hermes `/api/jobs` (cron Asia/Jakarta); inventaris → evaluasi ambang setelah tiap ingest;
      data-inflow → setelah commit upload.
- [ ] `scraper` nyata (GoFood/IG/kompetitor) dengan rate-limit & cache; cek IAT (mock) sebelum jadwal publish.
- **DoD:** Upload Excel stok nyata → kampanye otomatis lahir lewat trigger data-inflow dan sampai T6.

### M5 — Hardening (≈ Phase 4, 1–2 minggu)
- [ ] Auth: login sederhana (Bos vs staf), `STUDIO_ACCESS_TOKEN`-style cookie untuk bridge; hanya role Bos boleh
      decision.
- [ ] Publish nyata (Meta/TikTok/WA Business) di belakang feature flag.
- [ ] Docker Compose: `hermes` + `bridge` + `frontend` (nginx); Postgres/Redis hanya bila SQLite tak cukup.
- [ ] Observability: log event ke tabel `events`, panel "Logs" di office, alert bila run Hermes gagal.
- [ ] Tes: Vitest (reducer `applyEvent`, validasi margin), pytest (state machine bridge), Playwright 1 skenario
      end-to-end (demo 3 jalur di mode mock).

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
