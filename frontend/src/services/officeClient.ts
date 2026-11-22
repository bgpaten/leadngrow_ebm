import { useOffice } from '@/game/store'
import { runSimulation, resolveApproval, startCampaignFromInput } from '@/game/simulation'
import type { BridgeHealth, CampaignDraft, IntelScan, Objective, OfficeEvent, ScheduleType, Session, SourceRecord, TriggerRules } from '@/game/types'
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

async function post<T>(path: string, body: unknown, method = 'POST'): Promise<T> {
  const r = await fetch(path, { method, headers: { 'Content-Type': 'application/json' }, body: method === 'DELETE' ? undefined : JSON.stringify(body ?? {}) })
  if (r.status === 204) return undefined as T
  if (r.status === 401 && !path.startsWith('/bridge/auth/')) markLoggedOut()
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
    ws.onclose = ev => {
      if (stopped) return
      if (ev.code === 4401) { markLoggedOut(); return } // session missing/expired: show login, stop retrying
      if (useOffice.getState().link !== 'offline') store().addTerminal('bridge terputus — mencoba lagi…', 'warn')
      useOffice.setState({ link: 'offline' })
      timer = setTimeout(open, Math.min(5000, 500 * 2 ** retry++))
    }
  }
  open()
  return () => { stopped = true; clearTimeout(timer); ws?.close() }
}

function markLoggedOut() {
  const s = useOffice.getState().session
  if (s.authEnabled) useOffice.setState({ session: { ...s, user: null } })
}

export const officeClient = {
  // ------------------------------------------------------------------ auth
  async checkSession(): Promise<Session> {
    let session: Session = { checked: true, authEnabled: false, user: { name: 'Bos', role: 'bos' } }
    if (OFFICE_MODE === 'bridge') {
      try {
        const r = await fetch('/bridge/auth/me')
        const d = await r.json()
        session = { checked: true, authEnabled: Boolean(d.authEnabled), user: d.user ?? null }
      } catch { session = { checked: true, authEnabled: false, user: { name: 'Bos', role: 'bos' } } }
    }
    useOffice.setState({ session })
    return session
  },

  async login(name: string, code: string): Promise<void> {
    const d = await post<{ authEnabled: boolean; user: Session['user'] }>('/bridge/auth/login', { name, code })
    useOffice.setState({ session: { checked: true, authEnabled: d.authEnabled, user: d.user } })
  },

  async logout(): Promise<void> {
    await post('/bridge/auth/logout', {})
    markLoggedOut()
  },

  async health(): Promise<BridgeHealth | null> {
    if (OFFICE_MODE !== 'bridge') return null
    try {
      const h = await (await fetch('/bridge/health')).json() as BridgeHealth
      useOffice.setState({ health: h })
      return h
    } catch { useOffice.setState({ health: null }); return null }
  },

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

  async decide(campaignId: string, decision: Decision, notes = '', signer = 'Bos', signature?: string): Promise<void> {
    if (OFFICE_MODE === 'bridge') {
      await post(`/bridge/campaigns/${encodeURIComponent(campaignId)}/decision`, { decision, notes, decidedBy: signer, signature })
      return
    }
    if (decision === 'approve') useOffice.getState().patchCampaign(campaignId, { signedBy: signer, signedAt: Date.now() / 1000, signature })
    resolveApproval(campaignId, decision === 'approve' ? 'APPROVE' : decision === 'revise' ? 'REVISE' : 'REJECT')
    await hermesClient.callTool('approval_gate', { campaignId, decision })
  },

  async runDemo(): Promise<void> {
    if (OFFICE_MODE === 'bridge') { await post('/bridge/demo', {}); return }
    await runSimulation()
  },

  // ---------------------------------------------------------- Data Center
  async addApiSource(input: { name: string; url: string; authType: string; token: string; polling: string }): Promise<SourceRecord> {
    if (OFFICE_MODE === 'bridge') return post('/bridge/sources/api', input)
    return mockUpsert({ id: `SRC-${Date.now()}`, type: 'api', name: input.name, url: input.url, authType: input.authType,
      polling: input.polling, tokenMasked: input.token ? '••••••••' : 'tanpa token', status: 'untested', uploadedBy: 'Bos', createdAt: now(), mock: true })
  },

  async testApiSource(id: string): Promise<SourceRecord> {
    if (OFFICE_MODE === 'bridge') return post(`/bridge/sources/${encodeURIComponent(id)}/test`, {})
    const src = useOffice.getState().sources.find(x => x.id === id)!
    return mockUpsert({ ...src, status: 'connected', rows: 128, itemCount: 128, schemaAccuracy: 100, lastSync: now(),
      columns: ['sku', 'stock', 'unit_cost', 'price'], note: 'hasil mock — jalankan bridge untuk koneksi sungguhan' })
  },

  async uploadFile(file: File): Promise<SourceRecord> {
    if (OFFICE_MODE === 'bridge') {
      const contentBase64 = await fileToBase64(file)
      return post('/bridge/sources/upload', { filename: file.name, mime: file.type, contentBase64 })
    }
    const tabular = /\.(csv|xlsx)$/i.test(file.name)
    return mockUpsert({ id: `SRC-${Date.now()}`, type: 'file', name: file.name, uploadedBy: 'Bos', createdAt: now(), lastSync: now(),
      kind: tabular ? 'table' : 'document', status: tabular ? 'parsed' : 'needs_ocr', rows: tabular ? 64 : 0, itemCount: tabular ? 64 : 0,
      columns: tabular ? ['SKU', 'Inventory', 'Price', 'Sales'] : [], schemaAccuracy: tabular ? 75 : 0, bytes: file.size,
      preview: tabular ? [{ SKU: 'SKU-001', Inventory: 150, Price: 45000, Sales: 23 }] : [], mock: true,
      note: 'hasil mock — jalankan bridge untuk parsing sungguhan' })
  },

  async commitSource(id: string, draft: { title?: string; objective: Objective; scheduleType: ScheduleType; discountPct: number }): Promise<void> {
    if (OFFICE_MODE === 'bridge') { await post(`/bridge/sources/${encodeURIComponent(id)}/commit`, draft); return }
    const src = useOffice.getState().sources.find(x => x.id === id)!
    mockUpsert({ ...src, status: 'committed' })
    await startCampaignFromInput({ title: draft.title || src.name, objective: draft.objective, scheduleType: draft.scheduleType,
      discountPct: draft.discountPct, dataSources: [src.name] })
  },

  async deleteSource(id: string): Promise<void> {
    if (OFFICE_MODE === 'bridge') { await post(`/bridge/sources/${encodeURIComponent(id)}`, null, 'DELETE'); return }
    useOffice.getState().applyOfficeEvent({ type: 'source.deleted', sourceId: id })
  },

  async extractSource(id: string): Promise<SourceRecord> {
    if (OFFICE_MODE === 'bridge') return post(`/bridge/sources/${encodeURIComponent(id)}/extract`, {})
    throw new Error('OCR butuh bridge + Hermes (mode mock)')
  },

  // -------------------------------------------------------------- triggers
  async updateTriggers(rules: Partial<{ [K in keyof TriggerRules]: Partial<TriggerRules[K]> }>): Promise<void> {
    if (OFFICE_MODE !== 'bridge') throw new Error('Aturan pemicu disimpan di bridge (mode mock)')
    const r = await post<{ rules: TriggerRules }>('/bridge/triggers', { rules }, 'PUT')
    useOffice.setState({ triggerRules: r.rules })
  },

  async fireTrigger(kind: 'time' | 'inventory'): Promise<number> {
    if (OFFICE_MODE === 'bridge') return (await post<{ campaigns: unknown[] }>(`/bridge/triggers/${kind}/fire`, {})).campaigns.length
    await hermesClient.fireTrigger(kind)
    await startCampaignFromInput({ title: kind === 'time' ? 'Kampanye gajian (H-5)' : 'Clearance stok mengendap', objective: kind === 'time' ? 'acquisition' : 'reactivation',
      scheduleType: kind === 'time' ? 'annual' : 'incidental', discountPct: kind === 'time' ? 15 : 20, dataSources: ['WMS Inventory (mock)'] })
    return 1
  },

  async intelScan(query: string, force = true): Promise<IntelScan> {
    if (OFFICE_MODE === 'bridge') {
      const r = await post<IntelScan>('/bridge/intel/scan', { query, force })
      useOffice.setState({ intel: r })
      return r
    }
    const res = await hermesClient.scrape('all') as { findings: IntelScan['findings'] }
    const r: IntelScan = { at: Date.now() / 1000, query, summary: 'Hasil mock — jalankan bridge untuk scan web lewat Hermes.', findings: res.findings, source: 'mock' }
    useOffice.setState({ intel: r })
    return r
  },

  // ------------------------------------------------------------------ chat
  async chat(agentId: string, message: string): Promise<string> {
    if (OFFICE_MODE === 'bridge') {
      const r = await post<{ reply: string }>(`/bridge/agents/${encodeURIComponent(agentId)}/chat`, { message })
      return r.reply
    }
    return 'Mode mock: jalankan leadngrow-bridge (VITE_OFFICE_MODE=bridge) supaya saya bisa menjawab lewat Hermes.'
  },

  async calcMargin(discountPct: number): Promise<MarginResult> {
    if (OFFICE_MODE === 'bridge') return post<MarginResult>('/bridge/tools/calc_margin', { discountPct })
    return hermesClient.calcMargin(discountPct) as Promise<MarginResult>
  },
}

const now = () => Date.now() / 1000

function mockUpsert(source: SourceRecord): SourceRecord {
  useOffice.getState().applyOfficeEvent({ type: 'source.upsert', source })
  return source
}

function fileToBase64(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const r = new FileReader()
    r.onload = () => resolve(String(r.result).split(',', 2)[1] ?? '')
    r.onerror = () => reject(r.error ?? new Error('gagal membaca berkas'))
    r.readAsDataURL(file)
  })
}
