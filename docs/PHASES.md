# AI Agent Lead n Grow — Development Phases

## Phase 1: Foundation & Core Loop (Week 1-2)
**Goal:** End-to-end flow with dummy data — React Kanban ↔ Hermes proxy

### Backend (Hermes profile `leadngrow`)
- [ ] Profile config: model, tools, memory, proxy port 8080
- [ ] Skills untuk 9 tahap: parser, reasoning, financial, approval gate
- [ ] Dummy data generator (slow-moving items, sales history, competitor trends)
- [ ] Hermes tools: `ingest_api`, `parse_file`, `calc_margin`, `generate_campaign`, `approval_gate`

### Frontend (React + Vite)
- [ ] Project scaffold: React 18, TypeScript, Tailwind, React Router
- [ ] Kanban Board: 7 columns (Backlog → PDCA)
- [ ] Data & API Management Center (2 tabs: API config, File upload)
- [ ] API client ke Hermes proxy (`/v1/chat/completions` + tool calling)
- [ ] WebSocket/SSE untuk real-time updates

### Integration
- [ ] Dummy data flow: Upload Excel → Parse → Stage 1 → ... → Stage 9
- [ ] Approval Gate UI: card detail + Approve/Revision/Reject buttons
- [ ] Simulation mode toggle (split-screen view)

---

## Phase 2: Dynamic Ingestion & Multimodal (Week 3-4)
**Goal:** Real ingestion pipeline (API + file parsers) + OCR/Vision

### Backend
- [ ] API Connector skill: REST/GraphQL, auth (Bearer, API Key, Basic), polling scheduler
- [ ] Tabular Parser skill: Excel/CSV → JSON schema (auto-detect headers)
- [ ] Vision & OCR skill: PDF/Image → structured data (sales receipts, competitor flyers)
- [ ] Data Stream Log: connection status, upload history, extraction preview

### Frontend
- [ ] API Config form: URL, auth, polling interval, test connection
- [ ] Drag-drop upload zone: .xlsx/.csv/.pdf/.png/.jpg/.docx
- [ ] Extraction preview panel (JSON tree view)
- [ ] "Proses & Kirim ke Stage 1" button → triggers Hermes

---

## Phase 3: External Triggers & Integrations (Week 5-6)
**Goal:** Time/Inventory/Data-inflow triggers + Social/GoFood scraping

### Backend
- [ ] Trigger engine: cron (time), webhook (inventory), file watch (data-inflow)
- [ ] Scraper skill: GoFood, social media trends, competitor promos
- [ ] IAT coordination check (mock for now)
- [ ] PDCA metrics calculator (views, engagement, conversion)

### Frontend
- [ ] Trigger config UI: schedule, inventory threshold, webhook URL
- [ ] Calendar view: annual promo + payday/holiday markers
- [ ] Publishing queue: FB/IG/TikTok/WA status
- [ ] PDCA dashboard: real-time metrics cards

---

## Phase 4: Production Hardening (Week 7-8)
**Goal:** Swap dummy → real, auth, deploy

- [ ] Auth: JWT/API key for Hermes proxy, React protected routes
- [ ] Real ERP/WMS API connectors (replace dummy)
- [ ] Real social media APIs (Meta, TikTok, WhatsApp Business)
- [ ] Docker compose: Hermes + React + Postgres (memory) + Redis (queue)
- [ ] CI/CD: GitHub Actions → VPS
- [ ] Observability: logs, metrics, alerting

---

## Project Structure

```
leadngrow/
├── hermes-profile/          # Hermes profile `leadngrow`
│   ├── config.yaml
│   ├── .env                  # API keys (NOT committed)
│   ├── skills/               # Custom skills for 9 stages
│   │   ├── ingest-api/
│   │   ├── parse-file/
│   │   ├── calc-margin/
│   │   ├── generate-campaign/
│   │   ├── approval-gate/
│   │   ├── trigger-engine/
│   │   ├── scraper/
│   │   └── pdca-metrics/
│   └── memory/               # SQLite + FTS5
│
├── frontend/                 # React + Vite + TS + Tailwind
│   ├── src/
│   │   ├── components/
│   │   │   ├── KanbanBoard/
│   │   │   ├── DataIngestionHub/
│   │   │   ├── ApprovalGate/
│   │   │   └── PDCADashboard/
│   │   ├── hooks/
│   │   ├── services/
│   │   │   ├── hermesClient.ts
│   │   │   └── dummyData.ts
│   │   ├── types/
│   │   └── App.tsx
│   ├── package.json
│   └── vite.config.ts
│
├── docker-compose.yml        # Phase 4
├── README.md
└── PHASES.md
```

---

## Dummy Data Specs (Phase 1)

```typescript
// Slow-moving items
interface SlowMovingItem {
  sku: string;
  name: string;
  category: string;
  stock: number;
  daysIdle: number;
  unitCost: number;
  lastSaleDate: string;
}

// Sales history
interface SalesRecord {
  date: string;
  sku: string;
  qty: number;
  revenue: number;
  channel: 'offline' | 'gofood' | 'shopee' | 'tokopedia';
}

// Competitor promo
interface CompetitorPromo {
  competitor: string;
  platform: 'instagram' | 'gofood' | 'website';
  promoType: 'discount' | 'bundle' | 'cashback';
  discountPct: number;
  startDate: string;
  endDate: string;
  imageUrl?: string;
}
```

---

## Hermes Tool Contracts (Phase 1)

```yaml
# ingest_api
name: ingest_api
description: Pull data from configured REST API endpoint
parameters:
  endpoint_id: string
  params?: object

# parse_file
name: parse_file
description: Parse uploaded file (Excel/CSV/PDF/Image) → structured JSON
parameters:
  file_base64: string
  mime_type: string
  source: 'sales' | 'inventory' | 'competitor' | 'financial'

# calc_margin
name: calc_margin
description: Calculate promo feasibility (max 30% disc, target 20% net margin)
parameters:
  items: SlowMovingItem[]
  proposed_discount_pct: number
  target_margin_pct: number

# generate_campaign
name: generate_campaign
description: Create campaign strategy (acquisition/bonding/reactivation)
parameters:
  trigger_type: 'time' | 'inventory' | 'data_inflow'
  data_summary: object
  business_goal: string

# approval_gate
name: approval_gate
description: Pause workflow, present card for human approval
parameters:
  campaign_id: string
  summary: object
  action: 'approve' | 'revise' | 'reject'
  notes?: string
```