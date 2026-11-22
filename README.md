# AI Agent Lead n Grow

Sistem otomatisasi pemasaran end-to-end berbasis **Hermes Framework** (backend reasoning engine) + **React** (frontend dashboard).

## Arsitektur

```
┌─────────────────────┐     HTTP/REST (OpenAI-compat)      ┌─────────────────────┐
│   React Frontend    │ ─────────────────────────────────▶ │  Hermes Backend     │
│   (Port 5173)       │ ◀───────────────────────────────── │  Profile: leadngrow │
│                     │   JSON + Tool Calling              │  hermes proxy       │
│  - Kanban Board     │                                    │  Port 8080          │
│  - Data Ingestion   │                                    │                     │
│  - Approval Gate    │                                    │  Brain: reasoning,  │
│  - PDCA Dashboard   │                                    │  tools, memory,     │
│  - Simulation Mode  │                                    │  skills, multimodal │
└─────────────────────┘                                    └─────────────────────┘
```

## Fitur Utama (9 Tahap PRD)

| Tahap | Nama | Deskripsi |
|-------|------|-----------|
| 1 | Pengumpulan Data Internal | Agregasi data penjualan & stok slow-moving via API WMS/ERP atau upload file |
| 2 | Cek Ombak Eksternal | Scraping tren pasar, promo kompetitor, data GoFood |
| 3 | Analisis & Tujuan | Strategi akuisisi / bonding / reaktivasi |
| 4 | Kalender Program | Jadwal tahunan (libur, gajian) + insidental |
| 5 | Kalkulasi Kelayakan | Max diskon 30%, target margin 20% |
| 6 | **Approval Gate** | Human-in-the-loop: Setujui / Revisi / Tolak |
| 7 | Generasi Desain | Asset grafis otomatis (flyer, banner, social) |
| 8 | Publikasi Otomatis | Upload ke FB, IG, TikTok, WhatsApp |
| 9 | Monitoring PDCA | Views, interaksi, konversi → input siklus berikutnya |

## Quick Start

### 1. Setup Hermes Profile (Backend)

```bash
# Copy profile config
mkdir -p ~/.hermes/profiles/leadngrow
cp -r hermes-profile/* ~/.hermes/profiles/leadngrow/

# Edit .env with your API keys
cp ~/.hermes/profiles/leadngrow/.env.example ~/.hermes/profiles/leadngrow/.env
# Edit: OPENROUTER_API_KEY=sk-or-...

# Start Hermes proxy (API server)
hermes --profile leadngrow proxy --port 8080
```

### 2. Start Bridge (leadngrow-bridge, :8090)

```bash
# dari root repo; butuh fastapi, uvicorn, httpx (bridge/requirements.txt)
cp bridge/.env.example bridge/.env   # isi API_SERVER_KEY = key api_server Hermes
python -m uvicorn bridge.app:app --port 8090
```

Bridge adalah satu-satunya backend yang dilihat browser: state machine 9 tahap, SQLite, approval gate,
dan klien Hermes (`/v1/runs` + SSE). Detail: `bridge/app.py` dan `PLAN-VIRTUAL-OFFICE-3D.md` §3 & M1.

### 3. Start Frontend

```bash
cd frontend
npm install
echo VITE_OFFICE_MODE=bridge > .env.local   # tanpa ini: mode mock (simulasi lokal)
npm run dev
# Open http://localhost:5173
```

Vite mem-proxy `/bridge` (REST + WebSocket) ke `http://127.0.0.1:8090`.

### 4. Login, tes, dan Docker (M5)

```bash
# bridge/.env — tanpa dua baris ini login mati (mode dev satu pengguna)
BOS_ACCESS_CODE=...      # boleh menandatangani di Approval Gate
STAFF_ACCESS_CODE=...    # operasional, tidak bisa memutuskan

# Tes
python -m unittest discover -s bridge/tests -t .   # dari root repo
cd frontend && npx vitest run

# Docker (bridge + frontend nginx di :3000; Hermes tetap di host)
docker compose up --build
```

Lihat `PLAN-VIRTUAL-OFFICE-3D.md` (bagian M0–M5) untuk status lengkap tiap milestone.

**Dokumentasi:** [Panduan deploy VPS/server](docs/DEPLOYMENT.md) · [Panduan pengguna](docs/USER_GUIDE.md)

### 4. Simulasi End-to-End (catatan lama, pra-3D)

1. Buka **Kanban Board** → lihat 6 kampanye dummy di berbagai tahap
2. Klik kartu → **Detail Modal** dengan 5 tab (Ringkasan, Keuangan, Persetujuan, Aset, PDCA)
3. Pindah kartu ke kolom **Approval** → buka **Approval Gate** → keputusan Setujui/Revisi/Tolak
4. Buka **Data & API Center** → kelola endpoint API & upload file (Excel, PDF, gambar)
5. Buka **Simulasi Visual** → jalankan animasi 9 tahap agent real-time
6. Buka **PDCA Dashboard** → monitoring performa kampanye

## Project Structure

```
leadngrow/
├── hermes-profile/           # Hermes profile `leadngrow`
│   ├── config.yaml           # Model, tools, memory, proxy, skills
│   ├── .env.example          # Template environment variables
│   └── skills/               # Custom skills untuk 9 tahap
│       ├── ingest-api/       # REST API connector (WMS, POS, GoFood)
│       ├── parse-file/       # Excel/CSV/PDF/Image parser
│       ├── calc-margin/      # Financial feasibility engine
│       ├── generate-campaign/# Strategy generation
│       ├── approval-gate/    # Human-in-the-loop gate
│       ├── trigger-engine/   # Time/Inventory/Data-inflow triggers
│       ├── scraper/          # Competitor, social, GoFood scraping
│       └── pdca-metrics/     # PDCA calculation
│
├── frontend/                 # React + Vite + TS + Tailwind
│   ├── src/
│   │   ├── components/
│   │   │   ├── KanbanBoard/      # Drag-drop 7 kolom
│   │   │   ├── DataIngestionHub/ # API config + File upload
│   │   │   ├── ApprovalGate/     # Stage 6 decision UI
│   │   │   ├── PDCADashboard/    # Metrics & Plan vs Actual
│   │   │   ├── SimulationMode/   # Split-screen agent animation
│   │   │   └── Layout/           # Sidebar navigation
│   │   ├── services/
│   │   │   ├── hermesClient.ts   # OpenAI-compat API client
│   │   │   └── dummyData.ts      # LocalStorage dummy data
│   │   └── types/index.ts        # TypeScript interfaces
│   └── package.json
│
├── PHASES.md                 # Development roadmap (4 phases)
└── README.md
```

## Development Phases

| Phase | Fokus | Durasi |
|-------|-------|--------|
| **1** | Foundation & Core Loop (Kanban ↔ Hermes proxy, dummy data) | 1-2 minggu |
| **2** | Dynamic Ingestion & Multimodal (API connector, file parsers, OCR) | 3-4 minggu |
| **3** | External Triggers & Integrations (Scraper, social APIs, triggers) | 5-6 minggu |
| **4** | Production Hardening (Auth, real APIs, Docker, CI/CD) | 7-8 minggu |

Lihat `PHASES.md` untuk detail lengkap.

## Tech Stack

- **Backend**: Hermes Framework (Python/TypeScript), OpenRouter/Claude/Gemini
- **Frontend**: React 18, TypeScript, Vite, Tailwind CSS, Zustand, TanStack Query
- **Drag & Drop**: @hello-pangea/dnd
- **Charts**: Native CSS (no chart lib needed)
- **State**: LocalStorage (Phase 1) → PostgreSQL + Redis (Phase 4)
- **Deployment**: Docker Compose, Vercel (frontend), VPS (backend)

## Hermes Skills (Backend Tools)

| Skill | Tool Name | Fungsi |
|-------|-----------|--------|
| ingest-api | `ingest_api` | Pull data dari endpoint REST terkonfigurasi |
| parse-file | `parse_file` | Parse Excel/CSV/PDF/Image → JSON terstruktur |
| calc-margin | `calc_margin` | Hitung feasibility promo (max 30% disc, target 20% margin) |
| generate-campaign | `generate_campaign` | Buat strategi kampanye dari trigger & data |
| approval-gate | `approval_gate` | Pause workflow, present card, handle approve/revise/reject |

## Environment Variables

```bash
# ~/.hermes/profiles/leadngrow/.env
OPENROUTER_API_KEY=sk-or-xxxx
# OPENAI_API_KEY=sk-xxxx (untuk embeddings)

# Phase 2-3 APIs
WMS_API_URL=https://api.wms.example.com
WMS_API_TOKEN=xxx
SALES_API_URL=https://api.pos.example.com
SALES_API_TOKEN=xxx
GOFOOD_API_KEY=xxx
META_APP_ID=xxx
META_APP_SECRET=xxx
```

## Dummy Data (Phase 1)

Semua data dummy di-generate di `frontend/src/services/dummyData.ts`:
- 23 item slow-moving dengan stok, harga, hari idle
- 6 kampanye di berbagai tahap Kanban
- 3 endpoint API (WMS, Sales, GoFood)
- 3 file upload (Excel, PDF)
- Parsing results, margin calculations, strategies, approval gates

## Production Deployment (Phase 4)

```yaml
# docker-compose.yml (akan dibuat di Phase 4)
services:
  hermes:
    build: ./hermes-profile
    ports: ["8080:8080"]
    env_file: .env
    volumes: ["./hermes-profile:/root/.hermes/profiles/leadngrow"]
  
  frontend:
    build: ./frontend
    ports: ["3000:80"]
  
  postgres:
    image: postgres:15
    environment:
      POSTGRES_DB: leadngrow
    volumes: ["pgdata:/var/lib/postgresql/data"]
  
  redis:
    image: redis:7
    volumes: ["redisdata:/data"]
```

## License

Internal project - PT EVALINDA BERKAH MANDIRI