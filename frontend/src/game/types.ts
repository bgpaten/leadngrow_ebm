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
}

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
}

export interface TriggerRules {
  dataInflow: { enabled: boolean; discountPct: number; objective: Objective }
  inventory: { enabled: boolean; minDaysIdle: number; minStock: number; discountPct: number; objective: Objective }
  time: { enabled: boolean; dayOfMonth: number; hour: number; minute: number; discountPct: number; objective: Objective; label: string }
  polling: { enabled: boolean }
}
export interface TriggerLogEntry { kind: 'data' | 'inventory' | 'time'; label: string; campaignId?: string | null; detail?: string; at: number }
export interface IntelFinding { source: string; title: string; detail: string; url?: string; date?: string }
export interface IntelScan { at: number; query: string; summary: string; findings: IntelFinding[]; source: string; fromCache?: boolean }

export interface ChatLine { role: 'bos' | 'agent' | 'system'; text: string }

/** Events pushed by leadngrow-bridge on /bridge/ws (see bridge/app.py). */
export interface ApprovalCard {
  objective: Objective; scheduleType: ScheduleType; discountPct: number; netMarginPct: number
  targetMarginPct: number; maxDiscountPct: number; canApprove: boolean
}
export type OfficeEvent =
  | { type: 'snapshot'; campaigns: Campaign[]; agents: Record<string, { state: AgentState; campaignId: string | null; tool: string | null }>; events: OfficeEvent[]; sources?: SourceRecord[]; triggers?: { rules: TriggerRules; history: TriggerLogEntry[] }; intel?: IntelScan | null }
  | { type: 'source.upsert'; source: SourceRecord }
  | { type: 'source.deleted'; sourceId: string }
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
export interface BridgeHealth { hermes: { reachable: boolean; enabled: boolean }; recentErrors?: { type: string; text: string }[]; publish?: { mode: string } }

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
      | 'strategy' | 'margin' | 'intel' | 'broadcast' | 'radar' | 'trigger' | null
  agentId?: string
  campaignId?: string
  tab?: 'api' | 'file' | 'log'
}

/** Payload untuk membuat kampanye baru dari hasil input data / tool. */
export interface CampaignDraft {
  title: string
  objective: Objective
  scheduleType: ScheduleType
  discountPct: number
  dataSources: string[]
}
