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
}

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

/** Events pushed by leadngrow-bridge on /bridge/ws (see bridge/app.py). */
export interface ApprovalCard {
  objective: Objective; scheduleType: ScheduleType; discountPct: number; netMarginPct: number
  targetMarginPct: number; maxDiscountPct: number; canApprove: boolean
}
export type OfficeEvent =
  | { type: 'snapshot'; campaigns: Campaign[]; agents: Record<string, { state: AgentState; campaignId: string | null; tool: string | null }>; events: OfficeEvent[] }
  | { type: 'campaign.upsert'; campaign: Campaign }
  | { type: 'campaign.paused'; campaignId: string; title: string; approval: ApprovalCard }
  | { type: 'campaign.decided'; campaignId: string; decision: 'approve' | 'revise' | 'reject'; notes: string; by: string }
  | { type: 'agent.task'; agentId: string; state: AgentState; campaignId: string | null; tool: string | null }
  | { type: 'agent.message'; agentId: string; campaignId: string; text: string }
  | { type: 'tool.result'; tool: string; campaignId: string; agentId: string; stage: number; ok: boolean; summary: string }
  | { type: 'run.error'; campaignId?: string; message: string }
  | { type: 'log'; text: string; tone?: 'info' | 'ok' | 'warn' | 'err' }
  | { type: 'ping' }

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
  kind: 'character' | 'approval' | 'data-api' | 'data-log' | 'calendar'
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
