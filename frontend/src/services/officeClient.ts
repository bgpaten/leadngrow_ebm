import { useOffice } from '@/game/store'
import { runSimulation, resolveApproval, startCampaignFromInput } from '@/game/simulation'
import type { CampaignDraft, OfficeEvent } from '@/game/types'
import { hermesClient, onHermesEvent } from './hermesClient'

/**
 * The one door from the UI to the backend.
 *
 * - mock   (default): the local simulation in game/simulation.ts drives everything.
 * - bridge (VITE_OFFICE_MODE=bridge): leadngrow-bridge over same-origin /bridge
 *   (REST) and /bridge/ws (OfficeEvents). The browser never talks to Hermes.
 */
export const OFFICE_MODE: 'mock' | 'bridge' = import.meta.env.VITE_OFFICE_MODE === 'bridge' ? 'bridge' : 'mock'

export type Decision = 'approve' | 'revise' | 'reject'
export interface MarginResult { valid: boolean; netMarginPct: number | null; reason?: string; sampleData?: boolean }

async function post<T>(path: string, body: unknown): Promise<T> {
  const r = await fetch(path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })
  const data = await r.json().catch(() => ({}))
  if (!r.ok) throw new Error(typeof data?.detail === 'string' ? data.detail : `HTTP ${r.status}`)
  return data as T
}

function connectBridge(): () => void {
  const store = useOffice.getState
  let ws: WebSocket | null = null
  let stopped = false
  let retry = 0
  let timer: ReturnType<typeof setTimeout> | undefined

  const open = () => {
    if (stopped) return
    useOffice.setState({ link: 'connecting' })
    const url = `${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}/bridge/ws`
    ws = new WebSocket(url)
    ws.onopen = () => {
      retry = 0
      useOffice.setState({ link: 'online' })
      store().addTerminal('bridge terhubung · /bridge/ws', 'ok')
    }
    ws.onmessage = ev => {
      try {
        const e = JSON.parse(ev.data) as OfficeEvent
        if (e.type !== 'ping') store().applyOfficeEvent(e)
      } catch { /* ignore malformed frame */ }
    }
    ws.onclose = () => {
      if (stopped) return
      if (useOffice.getState().link !== 'offline') store().addTerminal('bridge terputus — mencoba lagi…', 'warn')
      useOffice.setState({ link: 'offline' })
      timer = setTimeout(open, Math.min(5000, 500 * 2 ** retry++))
    }
  }
  open()
  return () => { stopped = true; clearTimeout(timer); ws?.close() }
}

export const officeClient = {
  /** Start receiving events. Returns an unsubscribe function. */
  connect(): () => void {
    if (OFFICE_MODE === 'bridge') return connectBridge()
    useOffice.setState({ link: 'mock' })
    const unsub = onHermesEvent(useOffice.getState().applyEvent)
    return () => { unsub() }
  },

  async createCampaign(draft: CampaignDraft): Promise<void> {
    if (OFFICE_MODE === 'bridge') { await post('/bridge/campaigns', draft); return }
    await startCampaignFromInput(draft)
  },

  async decide(campaignId: string, decision: Decision, notes = ''): Promise<void> {
    if (OFFICE_MODE === 'bridge') {
      await post(`/bridge/campaigns/${encodeURIComponent(campaignId)}/decision`, { decision, notes, decidedBy: 'Bos' })
      return
    }
    resolveApproval(campaignId, decision === 'approve' ? 'APPROVE' : decision === 'revise' ? 'REVISE' : 'REJECT')
    await hermesClient.callTool('approval_gate', { campaignId, decision })
  },

  async runDemo(): Promise<void> {
    if (OFFICE_MODE === 'bridge') { await post('/bridge/demo', {}); return }
    await runSimulation()
  },

  async calcMargin(discountPct: number): Promise<MarginResult> {
    if (OFFICE_MODE === 'bridge') return post<MarginResult>('/bridge/tools/calc_margin', { discountPct })
    return hermesClient.calcMargin(discountPct) as Promise<MarginResult>
  },
}
