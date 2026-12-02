// Domain model for the virtual office (PRD model + game extensions).

export interface Point { x: number; y: number }

export type CampaignStatus =
  | 'RUNNING' | 'PAUSED_FOR_HUMAN_VALIDATION' | 'APPROVED'
  | 'REVISION' | 'REJECTED' | 'LIVE' | 'DONE'
export type Objective = 'acquisition' | 'bonding' | 'reactivation'
export type ScheduleType = 'annual' | 'incidental'

export interface Campaign {
  id: string
  title: string
  objective: Objective
  scheduleType: ScheduleType
  stage: number            // 1..9
  status: CampaignStatus
  discountPct: number
  netMarginPct: number
  dataSources: string[]
  assets: string[]
  revisionNotes: string[]
  path: 'pass' | 'reject' | 'revise'  // which demo scenario branch
  // Filled by leadngrow-bridge (optional in mock mode)
  strategy?: { headline: string; key_message?: string; channels?: string[]; cta?: string; audience?: string; source: string }
  schedule?: { start: string; end: string; anchor: string }
  signedBy?: string
  itemsAreSample?: boolean
  signedAt?: number
  signature?: string
  pdca?: {
    overall_achievement_pct?: number; status?: string; demo?: boolean
    views?: PdcaMetric; engagement?: PdcaMetric; conversions?: PdcaMetric; revenue?: PdcaMetric
  }
  history?: { stage: number; decision: string; notes?: string; by?: string; at: number }[]
}
export interface PdcaMetric { actual: number; plan: number; achievement_pct: number }

export type AgentState = 'idle' | 'walking' | 'working' | 'thinking' | 'waiting'
export interface Agent {
  id: string
  name: string
  role: string
  stage: number
  state: AgentState
  currentCampaignId: string | null
  log: string[]
  pos: Point
  path: Point[]
  facing: 'up' | 'down' | 'left' | 'right'
  /** Tool the agent is running right now (bridge mode), e.g. calc_margin or hermes:web_search */
  tool?: string | null
  /** Latest streamed Hermes text, shown as a speech bubble while the agent thinks */
  speech?: string
  /** Holding a campaign folder (set by the choreography, not by events) */
  carrying?: boolean
  /** True while the movement engine is stepping this agent along a path */
  walking?: boolean
  /** M11: what the agent does on a break (set by game/leisure.ts) — cleared the moment work arrives */
  activity?: AgentActivity | null
  /** walking tempo: 'kerja' (a task) is brisk, 'santai' (a break) is a stroll */
  pace?: 'kerja' | 'santai'
  /** speech is a short status line (break, 'Balik kerja!'), not streamed agent text */
  speechStatus?: boolean
}
export type LeisureKind = 'billiard' | 'pingpong' | 'cafe' | 'sofa' | 'chat' | 'stroll' | 'meeting'
export interface AgentActivity { kind: LeisureKind; face: Point | null; seat?: Point; until: number; partner?: string; arrived?: boolean }

export interface DataSource {
  id: string
  type: 'api' | 'file'
  name: string
  status: 'connected' | 'disconnected' | 'parsing' | 'parsed'
  lastSync: string
  uploadedBy: string
  detail?: string
}

export interface ApiEndpoint {
  id: string
  name: string
  url: string
  authType: 'bearer' | 'apikey' | 'basic' | 'none'
  tokenMasked: string
  polling: 'hourly' | 'daily' | 'realtime'
  status: 'connected' | 'disconnected'
  lastSync?: string
  rowCount?: number
  lastError?: string
}

export interface ParseResult {
  fileName: string
  schema: string[]
  rows: number
  preview: unknown[]
  status: 'extracting' | 'done' | 'error'
}

export interface ScrapeFinding {
  source: string
  title: string
  detail: string
}

export interface PdcaResult {
  campaignId: string
  views: number
  comments: number
  conversions: number
  roiPct: number
}

export interface Trigger {
  id: string
  type: 'time' | 'inventory' | 'data'
  label: string
  firedAt: string
}

export type WsEvent =
  | { type: 'agent.moved'; agentId: string; pos: Point }
  | { type: 'agent.stateChanged'; agentId: string; state: AgentState }
  | { type: 'campaign.stageChanged'; campaignId: string; stage: number }
  | { type: 'campaign.paused'; campaignId: string }
  | { type: 'data.ingested'; source: string }
  | { type: 'trigger.fired'; trigger: string }

/** A Data Center source as sent by leadngrow-bridge (tokens are never included). */
export interface SourceRecord {
  id: string
  type: 'api' | 'file'
  name: string
  status: 'untested' | 'connected' | 'error' | 'parsed' | 'needs_ocr' | 'extracting' | 'committed'
    | 'queued' | 'parsing' | 'paused' | 'cancelled' | 'duplicate' | 'design_ref'
  designRole?: 'contoh' | 'logo' | null
  /** who set designRole: 'auto' (upload / vision model) or 'bos' (chosen by hand, never overwritten) */
  designRoleBy?: string
  uploadedBy: string
  createdAt: number
  lastSync?: number
  url?: string; authType?: string; tokenMasked?: string; polling?: string; lastError?: string | null
  kind?: 'table' | 'text' | 'document'
  rows?: number; columns?: string[]; preview?: unknown[]; mapping?: Record<string, string>
  missing?: string[]; schemaAccuracy?: number; itemCount?: number; note?: string; bytes?: number
  campaignId?: string
  mock?: boolean
  ocr?: boolean
  webhookSecret?: string
  /** Big-file ingestion (chunked upload + background parse) */
  big?: boolean
  progress?: IngestProgress
  sheets?: { name: string; rows: number; columns: string[] }[]
  duplicateOf?: string
  /** M6a-2: how each sheet was recognised and filed onto the archive shelves */
  classification?: SheetClassification[]
  shelfSummary?: Record<string, number>
  warnings?: string[]
  shelvedAt?: number
}
export type SheetKind = 'sales' | 'cogs' | 'promo_form' | 'promo_target' | 'promo_budget' | 'unknown' | 'error' | 'skip'
  | 'menu_price' | 'hpp_list' | 'pnl' | 'target' | 'stock_snapshot' | 'stock_move' | 'area_cover' | 'social_insight'
export interface AiDecision { type: string; reason?: string; aliases?: Record<string, string>; regions?: string[]; headerRow?: number
  rejected?: boolean; proposed?: string; by?: 'agent' | 'aturan' }
export interface SheetClassification {
  sheet: string; type: SheetKind; region: string | null; shelves: Record<string, number>; warnings: string[]
  coverage?: { dateFrom: string; dateTo: string; days: number; outlets: number; products: number }
  ai?: AiDecision
}
/** One labelled archive shelf ("rak") */
export interface ShelfInfo { name: string; label: string; rows: number; dateFrom?: string; dateTo?: string; outlets?: number; days?: number }
export interface ShelfPage { shelf: string; label: string; columns: string[]; total: number; rows: Record<string, unknown>[] }
export interface IngestProgress { bytesDone: number; bytesTotal: number; rowsDone: number; rowsBad: number; rate: number; etaSec: number | null }
/** Client-side state of a file being uploaded in chunks */
export interface LocalUpload { id: string; name: string; sent: number; total: number; status: 'uploading' | 'finishing' | 'error' | 'cancelled'; error?: string }

export interface TriggerRules {
  inventory: { enabled: boolean; minDaysIdle: number; minStock: number; discountPct: number; objective: Objective }
  time: { enabled: boolean; dayOfMonth: number; hour: number; minute: number; discountPct: number; objective: Objective; label: string }
  polling: { enabled: boolean }
}
export interface TriggerLogEntry { kind: 'data' | 'inventory' | 'time' | 'readiness'; label: string; campaignId?: string | null; detail?: string; at: number }
/** M6b research cycle: Scout per produk + Rencana Program per wilayah */
export type PlanObjective = 'acquisition' | 'bonding' | 'reactivation'
export interface CompetitorFinding { competitor: string; item: string; price: number | null; promo: string | null; url: string; date: string; source?: string; product?: string }
export interface PlanSku {
  product: string; category: string | null; role: string; hasPrice: boolean; priceCandidate: string | null; priceInc: number | null; hpp: number | null
  evidence: { qty: number; sales: number; share: number; trendPct: number | null; outlets: number }
}
export interface PlanCampaign {
  id: string; planId: string; region: string; name: string; hook: string; objective: PlanObjective
  moment: string; momentKind: string; estimate: boolean; actionDate: string; endDate: string
  skus: PlanSku[]; outlets: { mode: 'all' | 'focus'; count: number; list: string[] }; channels: string[]
  rationale: string[]; competitors: CompetitorFinding[]; status: string; source: 'template' | 'hermes'
  finance?: PlanFinance
  design?: CampaignDesign
  pdca?: PlanPdca
  decision?: { decision: 'approve' | 'revise' | 'reject'; notes: string; by: string; at: number; financePrice: number | null; finalPrice: number | null }
}
/** M7a Analis */
export interface Problem {
  id: string; kind: string; kindLabel: string; scope: string; region: string | null
  severity: 'tinggi' | 'sedang' | 'rendah' | 'info'; status: 'aktif' | 'selesai'; title: string; summary: string; impact: number
  evidence: Record<string, any>
  diagnosis: {
    receipts?: { perDay: number; perDayBefore: number; changePct: number | null }
    ticket?: { value: number; valueBefore: number; changePct: number | null }
    mainCause?: string; note?: string; sides?: string[]; programDirection?: string[]
    hours?: { band: string; changePct: number | null }[]
    channels?: { channel: string; avgDaily: number; avgDailyBefore: number; changePct: number | null }[]
    products?: { product: string; lossPerDay: number }[]
  }
  firstSeen: number; lastSeen: number; relapses: number; resolvedAt?: number
  history: { at: number; severity: string; summary: string }[]
  dataGaps?: { need: string; why: string; how: string }[]
}
/** Company resto-sehat standard (sheet STATUS): zones per side -> points -> weights -> capaian -> status */
export type Zone = 'Red' | 'Orange' | 'Yellow' | 'Green' | 'White'
export interface HealthSide { label: string; unit: 'Rp' | '%'; op: 'le' | 'ge' | 'gt'; bounds: number[]; weight: number }
export interface HealthStandard { sides: Record<'omset' | 'cogs' | 'expense' | 'net', HealthSide>; points: number[]
  sehatPct: number; kurangPct: number; minTargetPct: number; source: string }
export interface HealthCount { total: number; sehat: number; kurang: number; tidak: number; avgScore: number | null }
export interface HealthSummary extends HealthCount { byAcm: (HealthCount & { acm: string })[]; brands: string[]; periods: string[]
  mismatch: { outlet: string; sheet: string; sheetScore: number | null; computed: string; score: number }[] }
export interface HealthRow { outlet: string; key: string; region: string | null; acm: string | null; spv: string | null; brand: string
  period: string; to: string; score: number; status: 'SEHAT' | 'KURANG SEHAT' | 'TIDAK SEHAT'; zones: Zone[]; values: (number | null)[]
  sheetStatus: string | null; lastInput?: string | null; staleDays?: number | null }
export interface AnalystState { rules: Record<string, number>; lastRun: { at: number; reason: string; found: number } | null; problems: Problem[]
  sickStandard: HealthStandard; sickStandardChanged: boolean; zones: { key: Zone; label: string; point: number }[]
  health: HealthSummary | null; healthRows: HealthRow[] }
/** Google Sheets (read-only) as a data source */
export interface GoogleProgress { phase: 'rekap' | 'files' | 'dash' | 'analysis'; label: string; done: number; total: number
  item: string | null; startedAt: number; perMinute: number }
export interface GoogleAnalysis { problems: number; programs: number; byKind: { kind: string; label: string; count: number }[]
  health: { total: number; sehat: number; kurang: number; tidak: number } | null }
export interface GoogleState {
  auth: { configured: boolean; clientFromEnv: boolean; clientIdHint: string | null; connected: boolean; email: string | null; connectedAt: number | null }
  config: { rekapId: string | null; intervalMin: number; enabled: boolean }
  running: boolean; files: number; readOnly: boolean; progress?: GoogleProgress | null
  last: { at: number; reason: string; read: number; skipped: number; failed: number; files?: number; seconds?: number; apiCalls?: number
    rows: Record<string, number>; error?: string; rekap?: { title: string }
    dashboards?: { title: string; kind?: string; read?: number; rows?: number; tabs?: number; skipped?: string; error?: string }[]
    archive?: { files: number; rows: Record<string, number> }; analysis?: GoogleAnalysis } | null
  filesFailed: { name: string; error: string }[]
}
/** M7d competitor watch */
export interface CompetitorFindingRow { region: string; competitor: string; item: string; price: number | null; promo: string | null
  kind: string; ourProduct: string | null; url: string; date: string | null; foundAt?: number }
export interface CompetitorState {
  lists: Record<string, { name: string; source: string; removed?: boolean }[]>; regions: string[]
  perRegion: Record<string, { name: string; source: string }[]>
  runs: Record<string, { at: number; reason: string; status: string; found?: number; dropped?: number; error?: string; newCompetitors?: string[] }>
  running: string[]; findings: CompetitorFindingRow[]; hermes: boolean
}
/** M7c programs */
export interface ProgramItem {
  id: string; problemId: string; problemTitle: string; kind: string; kindLabel: string; title: string; region: string | null
  status: 'usulan' | 'disusun' | 'diajukan' | 'dipilih' | 'tidak dipilih' | 'ditolak' | 'kedaluwarsa' | 'berjalan' | 'melenceng' | 'tercapai' | 'tidak tercapai'
  rank: number; createdAt: number
  /** M8 berkas wilayah */
  casefileId?: string; problemIds?: string[]; freeform?: boolean; idea?: string; why?: string; theme?: string; outlets?: string[]
  missingData?: string[]; alternatives?: { title: string; net: number }[]; replaces?: string; replacedBy?: string
  revisions?: { decision: string; notes: string; by: string; at: number }[]
  tracking?: { progressPct?: number | null; actual?: number; target?: number; baseline?: number | null; unit?: string; dataTo?: string | null
    dataDays?: number; note?: string; final?: boolean; achieved?: boolean; at: number }
  goal: { metric: string; baseline: number | null; target: number | null; text: string }
  actions: string[]; start: string; end: string; durationDays: number
  cost: { items: { item: string; qty: number; unitPrice: number | null; total: number; source: string; missing?: boolean }[]; total: number }
  projection: { baselineDaily: number; extraOmset: number; marginPct: number; extraGrossProfit: number; saving: number; benefit: number
    net: number; roiPct: number | null; breakEvenDays: number | null }
  feasible: boolean; flags: string[]; assumptions: { text: string; source: string }[]; competitors?: CompetitorFindingRow[]
  decision?: { decision: string; notes: string; by: string; at: number }
  dataGaps?: { need: string; why: string; how: string }[]
  execution?: ProgramExecution
  materials?: ProgramMaterials
}
/** M8 berkas wilayah: one report per region, prepared by the team before the Bos sees it */
export interface CasefileSignal { id: string; kind: string; kindLabel?: string; title: string; summary: string; severity: string; impact?: number }
export interface RegionProfileBrief {
  status?: string; researched: boolean; religion?: string | null; religionNote?: string | null; bosNote?: string | null
  payday?: { day: number; note: string } | null; facts: Record<string, string[]>
  topMoments: { label: string; start: string; weight: number; factor: number; source: string; reason: string }[]; sources: string[]
}
export interface Casefile {
  id: string; region: string; status: 'riset' | 'strategi' | 'desain' | 'menunggu_bos' | 'selesai'; stageLabel: string
  createdAt: number; updatedAt: number; submittedAt?: number; decidedAt?: number; rounds: number
  signals: CasefileSignal[]; watch: CasefileSignal[]; signalIds: string[]; context?: CasefileSignal[]
  steps: { agent: string; label: string; text: string; at: number }[]
  research?: { competitors?: CompetitorFindingRow[]; competitorStatus?: string; competitorError?: string; profile?: RegionProfileBrief; note?: string }
  summary?: string | null; notes?: string | null; designedBy?: 'hermes' | 'katalog'; strategiNote?: string
  dataRequests?: { what: string; why: string; programId: string | null }[]
  programIds: string[]; programs: ProgramItem[]; updates: ProgramProposal[]; waiting: number
}
/** M9 Rencana Tahunan per wilayah */
export interface RoadmapMoment { label: string; start: string; end: string; weight: number; big: boolean; prepFrom: string
  factor: number; source: string; reason: string; estimate: boolean; local: boolean }
export interface RoadmapRegion {
  region: string; months: number; from: string; to: string; profileStatus?: string; religion?: string | null
  dataRequest: { what: string; why: string } | null
  columns: { key: string; label: string; moments: RoadmapMoment[]; programs: { id: string; title: string; status: string; start: string; end: string; casefileId?: string }[] }[]
}
export interface RoadmapState { regions: RoadmapRegion[]; asOf: string }
/** M10 Tanya Tim */
export interface TeamMessage {
  id: string; role: 'user' | 'team'; by?: string; text: string; at: number
  status?: 'berpikir' | 'selesai' | 'gagal'; agents?: string[]; agentIds?: string[]; region?: string | null; replyTo?: string
  replies?: { agent: string; name: string; text: string }[]
  proposal?: { title: string; idea?: string; region: string | null; signalIds?: string[] } | null
  proposed?: { at: number; by: string; region: string; signals?: string[] }
  missingData?: string[]; followUps?: string[]; sources?: string[]
}
export interface TeamThread { id: string; title: string; createdAt: number; updatedAt: number; messages: TeamMessage[] }
export interface TeamChatState { threads: TeamThread[]; hermes: boolean }
export interface CasefilesState { casefiles: Casefile[]; running: string[]; stages: Record<string, string>; focus?: 'promo' | 'semua'; focuses?: Record<string, string> }
export interface MaterialAsset { id: string; channel: 'instagram' | 'facebook' | 'tiktok' | 'whatsapp' | null; group: 'sosmed' | 'cetak'
  label: string; width: number; height: number; url: string }
export interface MaterialPost { status: 'draf' | 'terposting' | 'manual' | 'error'; caption: string; detail?: string | null; at?: number; postId?: string }
export interface ProgramMaterials {
  status: 'siap' | 'tidak_perlu'; at: number; note?: string
  copy?: { headline: string; tagline: string; offer?: string | null; cta: string; source: string }
  style?: string; picture?: string; assets?: MaterialAsset[]; posts?: Record<string, MaterialPost>
}
export interface ExecTask { id: string; text: string; pic: string; due: string; step: 'persiapan' | 'pelaksanaan' | 'evaluasi'
  done: boolean; doneAt?: number | null; doneBy?: string | null }
export interface ProgramExecution {
  status: 'menyiapkan' | 'siap'; startedAt: number; readyAt?: number
  steps: { agent: string; label: string; text: string; at: number; skipped?: boolean }[]
  tasks?: ExecTask[]; pic?: { outlet?: string | null; spv?: string | null; acm?: string | null }
  budget?: { total: number; items: { item: string; qty: number; unitPrice: number; total: number; source: string }[]; requestBy: string
    benefit: number | null; net: number | null; breakEvenDays: number | null; note: string }
  brief?: { headline: string; message: string; where: string | null; period: string; formats: string[]; deadline: string; note: string } | null
  message?: string
  monitor?: { metric: string | null; target: number | null; baseline: number | null; firstCheck: string; text: string }
}
export interface ProgramProposal { id: string; programId: string; problemId: string; reason: string; status: 'open' | 'diterima' | 'ditolak'
  action: 'tambah_alternatif' | 'perpanjang' | 'susun_ulang'; text: string; altId?: string; days?: number; createdAt: number }
export interface ProgramPattern { id: string; programId: string; kind: string; kindLabel: string; problemKind: string; region: string | null
  upliftPct: number | null; cost: number; relapses: number; title: string; at: number }
export interface ProgramsState { programs: ProgramItem[]; params: Record<string, number>; paramLabels: Record<string, string>; kinds: Record<string, string>
  proposals?: ProgramProposal[]; patterns?: ProgramPattern[] }
export interface DataNeed { no: number; key: string; label: string; priority: 'A' | 'B' | 'C'; unlocks: string; status: 'ada' | 'sebagian' | 'belum'; detail: string; how: string; template?: string | null }
export interface DataNeeds { items: DataNeed[]; open: number; openA: number; asOf: string }
/** M6e PDCA */
export interface PlanPdca {
  at: number; status: 'dievaluasi' | 'menunggu_data'; final?: boolean; missing?: string
  period: { from: string; to: string; days: number }; comparison: { from: string; to: string; days: number }
  success?: boolean; checks?: { regionUp: boolean; packageTarget: boolean; noSickOutlet: boolean; profit: boolean }
  region?: { avgDaily: number; avgDailyBefore: number; upliftPct: number | null; outlets: number }
  package?: { price: number; sold: number; omset: number; targetOmset: number; achievementPct: number | null; profitPct: number | null
    minProfitPct: number | null; estimated: boolean; skus: { product: string; promoQty: number; qtyBefore: number }[] }
  outlets?: { outlet: string; avgDaily: number; avgDailyBefore: number; changePct: number | null; pkgs: number; targetPkgs: number; achievementPct: number | null; sick: boolean; reasons: string[] }[]
  sickOutlets?: string[]; social?: { platform: string; posts: number; reach: number | null; impressions: number | null; engagement: number | null; clicks: number | null }[]
  attribution?: string
}
export interface PdcaState {
  standard: Record<string, number>
  patterns: { id: string; campaignId: string; region: string; moment: string; momentKind: string; objective: string; skus: string[]; categories: string[]
    mechanic: string; price: number | null; savingPct: number | null; channels: string[]; result: { regionUpliftPct: number | null; achievementPct: number | null; profitPct: number | null }; at: number }[]
  proposals: { id: string; region: string; planId: string; fromCampaign: string; targetCampaign: string; targetName: string; kind: string; text: string
    status: 'open' | 'diterima' | 'ditolak'; createdAt: number; decidedAt?: number; decidedBy?: string }[]
  connectors: { id: string; name: string; status: string; note?: string; rows?: number; dateFrom?: string | null; dateTo?: string | null }[]
}
/** M6d design */
export interface CampaignDesign {
  status: 'siap' | 'menunggu_referensi'; at: number; note?: string; source?: string; styleAt?: number; price?: number | null
  hero?: { prompt: string; files: Record<string, string>; error?: string }
  assets?: { format: 'feed' | 'story'; ratio: string; width: number; height: number; url: string }[]
}
export interface DesignStyle {
  at?: number; ok?: boolean; reason?: string; source?: string; palette?: { hex: string; share: number }[]; font?: string | null
  typography?: string; layout?: string; motifs?: string; tone?: string; imagery?: string; summary?: string
}
export interface DesignAsset { id: string; type: 'logo' | 'produk' | 'maskot' | 'elemen'; label: string; file: string; url: string
  from: string; fromName: string; w: number; h: number; at: number }
export interface DesignState { style: DesignStyle; refs: { id: string; name: string; role: 'contoh' | 'logo' | null; createdAt?: number }[]; needsRefs: boolean
  assets?: DesignAsset[]; assetTypes?: Record<string, string>; vision?: boolean }
/** M6c Finance (company method §10) */
export interface PlanFinance {
  at: number; status: string
  method: { cutPct?: number; cutSamples?: number; cutAgree?: number; packagesChecked?: number; packagesMatched?: number; rounding?: string; minProfitPct?: number | null }
  missing: { kind: string; text: string; product?: string; candidate?: string | null }[]
  warnings: string[]
  package?: {
    items: { name: string; priceInc: number; priceEx: number; hpp: number; margin: number; marginAfter: number; slashing: number; priceAfter: number; profitPct: number | null }[]
    sumAfterEx: number; inTax: number; price: number; roundingDelta: number; hppSum: number; normalPrice: number
    profitPct: number | null; savingPct: number | null; sources: { product: string; priceRow: string; source: string }[]
    finalPrice?: number; finalProfitPct?: number | null; finalSavingPct?: number | null
  }
  targets?: {
    from: string | null; to: string | null; targetPct: number; sheetDivisor: number | null
    outlets: { outlet: string; sales: number; days: number; avgDaily: number; targetOmset: number; targetPkgs: number | null; profit: number; finalPkgs?: number; finalProfit?: number }[]
    omsetDaily: number; profitDaily: number; omset30: number; profit30: number; pkgsDaily: number; finalProfit30?: number
  }
  budget?: { fromPromo: string; total: number; vsProfit30: number; items: { category: string | null; item: string; qty: number | null; price: number | null; total: number; source: string }[] }
}
export interface ProgramPlan {
  id: string; region: string; status: 'active' | 'superseded'; createdAt: number; trigger: 'auto' | 'manual'; stale: boolean
  basis: { salesFrom: string | null; salesTo: string | null; salesDays: number; horizonMonths: number; outlets: number; products: number; menu: number; priced: number; candidates: number }
  window: { start: string; end: string }
  insights: {
    totalSales: number; avgDaily: number; trend30Pct: number | null
    weekday: { day: string; idx: number }[]; bestDay: { day: string; idx: number } | null; worstDay: { day: string; idx: number } | null
    monthly: { month: string; sales: number; days: number; avgDaily: number }[]
    season: { low: number[]; high: number[]; index: Record<string, number> } | null
    channels: { channel: string; share: number; online: boolean }[]
    outletsDeclining: { outlet: string; sales: number; trendPct: number | null }[]
    pools: { top: string[]; new: string[]; declining: string[]; slow: string[] }
  }
  topProducts: { product: string; category: string | null; qty: number; sales: number; share: number; trendPct: number | null; hasPrice: boolean; priceCandidate: string | null }[]
  scout: { source: string; note: string; products: { product: string; why: string; category: string | null; avgPrice: number; cached: boolean; findings: CompetitorFinding[] }[] }
  runningPromos: { id: string; title: string; start: string; end: string }[]
  skipped: { moment: string; date: string; reason: string }[]
  notes: string[]
  campaigns: PlanCampaign[]
}
export interface ResearchState { plans: ProgramPlan[]; running: { region: string; step: string; trigger: string; startedAt: number }[] }
/** M6a-3 readiness gate per region */
export interface ReadinessCheck { key: 'outlets' | 'prices' | 'hpp' | 'sales' | 'promo_calc' | 'hpp_menu'; label: string; ok: boolean; blocking: boolean; detail: string }
export interface RegionReadiness {
  region: string; ready: boolean; checks: ReadinessCheck[]; salesDays: number; salesFrom: string | null; salesTo: string | null
  months: number; horizonMonths: number; outlets: number; salesOutlets: number; targetPct: number | null; daysDivisor: number | null
  readySince: number | null
  menuSold?: number; menuMissingHpp?: number
}
export interface DataRequest { id: string; region: string | null; kind: 'outlets' | 'cogs' | 'sales' | 'assign' | 'hpp' | 'design' | 'pdca' | 'master'; text: string; status: 'open' | 'done'; createdAt: number; doneAt: number | null; missingDays?: number }
export interface HppNeed { region: string; product: string; category: string | null; qty: number; sales: number; candidate: string | null; inPlan: boolean }
export interface Readiness {
  evaluatedAt: number; minDays: number; salesFrom: string | null; salesTo: string | null
  regions: RegionReadiness[]
  unassigned: { count: number; days: number; areas: string[]; outlets: { outlet: string; area: string | null; days: number }[] }
  assignments: { areas: Record<string, string>; outlets: Record<string, string> }
  requests: DataRequest[]
}
export interface IntelFinding { source: string; title: string; detail: string; url?: string; date?: string }
export interface IntelScan { at: number; query: string; summary: string; findings: IntelFinding[]; source: string; fromCache?: boolean }

export interface ChatLine { role: 'bos' | 'agent' | 'system'; text: string }

/** Events pushed by leadngrow-bridge on /bridge/ws (see bridge/app.py). */
export interface ApprovalCard {
  objective: Objective; scheduleType: ScheduleType; discountPct: number; netMarginPct: number
  targetMarginPct: number; maxDiscountPct: number; canApprove: boolean
}
export type OfficeEvent =
  | { type: 'snapshot'; campaigns: Campaign[]; agents: Record<string, { state: AgentState; campaignId: string | null; tool: string | null }>; events: OfficeEvent[]; sources?: SourceRecord[]; triggers?: { rules: TriggerRules; history: TriggerLogEntry[] }; intel?: IntelScan | null; readiness?: Readiness | Record<string, never>; research?: ResearchState; design?: DesignState; pdca?: PdcaState; analyst?: AnalystState; needs?: DataNeeds; programs?: ProgramsState; competitors?: CompetitorState; google?: GoogleState; casefiles?: CasefilesState; teamChat?: TeamChatState }
  | { type: 'competitors.updated'; competitors: CompetitorState }
  | { type: 'google.sync'; running: boolean; state?: GoogleState; progress?: GoogleProgress }
  | { type: 'programs.updated'; programs: ProgramsState }
  | { type: 'casefile.updated'; casefile: Casefile }
  | { type: 'teamchat.updated'; thread: TeamThread }
  | { type: 'meeting.update'; agents: string[]; chatId: string; seconds: number }
  | { type: 'meeting.say'; agentId: string; text: string }
  | { type: 'office.reset'; scope: 'kerja' | 'total'; by: string }
  | { type: 'profiles.updated'; region: string }
  | { type: 'program.execution'; programId: string; execution: ProgramExecution }
  | { type: 'program.materials'; programId: string; materials: ProgramMaterials }
  | { type: 'agent.handoff'; from: string; to: string; programId?: string; casefileId?: string }
  | { type: 'archive.fetch'; agentId: string; what: string }
  | { type: 'problems.updated'; analyst: AnalystState }
  | { type: 'pdca.updated'; pdca: PdcaState }
  | { type: 'design.updated'; style: DesignStyle }
  | { type: 'readiness.updated'; readiness: Readiness }
  | { type: 'plan.updated'; plan: ProgramPlan }
  | { type: 'research.status'; region: string; step: string | null; running: boolean }
  | { type: 'source.upsert'; source: SourceRecord }
  | { type: 'source.deleted'; sourceId: string }
  | { type: 'source.progress'; sourceId: string; status: SourceRecord['status']; progress: IngestProgress }
  | { type: 'data.ingested'; source: string }
  | { type: 'trigger.fired'; trigger: string; kind?: TriggerLogEntry['kind']; campaignId?: string | null; detail?: string }
  | { type: 'triggers.updated'; rules: TriggerRules }
  | { type: 'intel.updated'; intel: IntelScan }
  | { type: 'campaign.upsert'; campaign: Campaign }
  | { type: 'campaign.paused'; campaignId: string; title: string; approval: ApprovalCard }
  | { type: 'campaign.decided'; campaignId: string; decision: 'approve' | 'revise' | 'reject'; notes: string; by: string }
  | { type: 'agent.task'; agentId: string; state: AgentState; campaignId: string | null; tool: string | null }
  | { type: 'agent.message'; agentId: string; campaignId: string; text: string }
  | { type: 'tool.result'; tool: string; campaignId: string; agentId: string; stage: number; ok: boolean; summary: string }
  | { type: 'run.error'; campaignId?: string; message: string }
  | { type: 'log'; text: string; tone?: 'info' | 'ok' | 'warn' | 'err' }
  | { type: 'ping' }

/** Short-lived 3D effect (stamp / banner) floating over a room. */
export interface Fx { id: string; kind: 'approve' | 'reject' | 'revise' | 'done'; roomId: number; text: string }

export interface SessionUser { name: string; role: 'bos' | 'staf' }
export interface Session { checked: boolean; authEnabled: boolean; user: SessionUser | null }
export interface BridgeHealth { hermes: { reachable: boolean; enabled: boolean }; recentErrors?: { type: string; text: string }[]; publish?: { mode: string; posting?: Record<string, { ready: boolean; why: string }> } }

export type LinkStatus = 'mock' | 'connecting' | 'online' | 'offline'

export interface QuestLogItem {
  id: string
  text: string
  time: string
  kind: 'info' | 'warn' | 'task' | 'success'
  roomId?: number
}

export interface TerminalLog { id: string; time: string; text: string; tone?: 'info' | 'ok' | 'warn' | 'err' }

export interface DialogState {
  kind: 'character' | 'approval' | 'data-api' | 'data-log' | 'calendar' | 'warroom'
      | 'strategy' | 'plan-queue' | 'design' | 'margin' | 'intel' | 'broadcast' | 'radar' | 'trigger' | 'region-report' | 'roadmap' | 'team-chat' | 'reset' | 'settings' | null
  agentId?: string
  casefileId?: string
  campaignId?: string
  tab?: 'api' | 'file' | 'log' | 'rak' | 'ready'
  view?: 'problems' | 'plan' | 'queue' | 'pdca'
}

/** Payload untuk membuat kampanye baru dari hasil input data / tool. */
export interface CampaignDraft {
  title: string
  objective: Objective
  scheduleType: ScheduleType
  discountPct: number
  dataSources: string[]
}
