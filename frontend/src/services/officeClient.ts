import { useOffice } from '@/game/store'
import { runSimulation, resolveApproval, startCampaignFromInput } from '@/game/simulation'
import type { BridgeHealth, CampaignDraft, AnalystState, CompetitorState, DesignState, GoogleState, ProgramsState, RoadmapState, TeamThread, CasefilesState, HppNeed, PdcaState, IntelScan, LocalUpload, Objective, OfficeEvent, ScheduleType, Readiness, ResearchState, Session, ShelfInfo, ShelfPage, SourceRecord, TriggerRules } from '@/game/types'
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


// ------------------------------------------------------------ chunked upload (M6a-1)
const BIG_TABLE = /\.(csv|tsv|txt|xlsx|xlsm|xls)$/i
const sleep = (ms: number) => new Promise(r => setTimeout(r, ms))
const cancelled = new Set<string>()

async function sha256Hex(buf: ArrayBuffer): Promise<string | null> {
  try {
    if (!crypto?.subtle) return null // not a secure context (plain http on an IP): skip per-chunk checksum
    const d = await crypto.subtle.digest('SHA-256', buf)
    return [...new Uint8Array(d)].map(b => b.toString(16).padStart(2, '0')).join('')
  } catch { return null }
}

function setUpload(u: LocalUpload | null, id: string) {
  useOffice.setState(s => {
    const uploads = { ...s.uploads }
    if (u) uploads[id] = u; else delete uploads[id]
    return { uploads }
  })
}

/**
 * Upload a big CSV/XLSX in 5 MB chunks. Each chunk is retried with backoff; the session id is kept in
 * localStorage so re-selecting the same file (even after a page reload) resumes instead of restarting.
 */
async function uploadChunked(file: File): Promise<SourceRecord> {
  const key = `lng-upload:${file.name}:${file.size}:${file.lastModified}`
  type Session = { id: string; chunkSize: number; totalChunks: number; received: number[]; status: string }
  let up: Session | null = null
  try {
    const saved = localStorage.getItem(key)
    if (saved) {
      const r = await fetch(`/bridge/uploads/${encodeURIComponent(saved)}`)
      if (r.ok) { const d = await r.json() as Session; if (d.status === 'uploading') up = d }
    }
  } catch { /* storage unavailable: just start fresh */ }
  if (!up) {
    up = await post<Session>('/bridge/uploads', { filename: file.name, size: file.size, mime: file.type })
    try { localStorage.setItem(key, up.id) } catch { /* ignore */ }
  }
  const s = up
  const done = new Set(s.received)
  let sent = [...done].reduce((a, n) => a + Math.min(s.chunkSize, file.size - n * s.chunkSize), 0)
  setUpload({ id: s.id, name: file.name, sent, total: file.size, status: 'uploading' }, s.id)
  try {
    for (let n = 0; n < s.totalChunks; n++) {
      if (cancelled.has(s.id)) throw new Error('dibatalkan')
      if (done.has(n)) continue
      const buf = await file.slice(n * s.chunkSize, Math.min(file.size, (n + 1) * s.chunkSize)).arrayBuffer()
      const sum = await sha256Hex(buf)
      for (let attempt = 0; ; attempt++) {
        try {
          const r = await fetch(`/bridge/uploads/${encodeURIComponent(s.id)}/chunks/${n}`, {
            method: 'PUT', body: buf, headers: sum ? { 'X-Chunk-Sha256': sum } : {},
          })
          if (r.status === 401) markLoggedOut()
          if (!r.ok) throw new Error((await r.json().catch(() => ({})))?.detail ?? `HTTP ${r.status}`)
          break
        } catch (err) {
          if (attempt >= 5 || cancelled.has(s.id)) throw err
          setUpload({ id: s.id, name: file.name, sent, total: file.size, status: 'uploading', error: `koneksi bermasalah — mencoba lagi (${attempt + 1}/5)` }, s.id)
          await sleep(1000 * 2 ** attempt)
        }
      }
      sent += buf.byteLength
      setUpload({ id: s.id, name: file.name, sent, total: file.size, status: 'uploading' }, s.id)
    }
    setUpload({ id: s.id, name: file.name, sent: file.size, total: file.size, status: 'finishing' }, s.id)
    const src = await post<SourceRecord>(`/bridge/uploads/${encodeURIComponent(s.id)}/complete`, {})
    try { localStorage.removeItem(key) } catch { /* ignore */ }
    setUpload(null, s.id)
    // A small file can be parsed before this reply arrives: never let the 'queued' reply overwrite a newer event.
    if (!useOffice.getState().sources.some(x => x.id === src.id)) useOffice.getState().applyOfficeEvent({ type: 'source.upsert', source: src })
    return src
  } catch (err) {
    const msg = (err as Error).message
    setUpload({ id: s.id, name: file.name, sent, total: file.size, status: cancelled.has(s.id) ? 'cancelled' : 'error',
      error: cancelled.has(s.id) ? 'dibatalkan' : `${msg} — pilih berkas yang sama lagi untuk melanjutkan` }, s.id)
    throw err
  }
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

  // ------------------------------------------------ M6b research cycle
  async getPlans(): Promise<ResearchState | null> {
    if (OFFICE_MODE !== 'bridge') return null
    const res = await fetch('/bridge/plans')
    if (!res.ok) throw new Error(`rencana program: HTTP ${res.status}`)
    const r = await res.json() as ResearchState
    useOffice.setState({ plans: r.plans, research: Object.fromEntries(r.running.map(x => [x.region, x.step])) })
    return r
  },

  async uploadDesignRef(file: File): Promise<SourceRecord> {
    if (file.size > 5 * 1024 * 1024) throw new Error('gambar referensi maksimal 5 MB')
    const contentBase64 = await fileToBase64(file)
    const r = await post<SourceRecord>('/bridge/sources/upload', { filename: file.name, mime: file.type, contentBase64, purpose: 'design' })
    await officeClient.getDesign()
    return r
  },

  async getDesign(): Promise<DesignState | null> {
    if (OFFICE_MODE !== 'bridge') return null
    const r = await fetch('/bridge/design')
    if (!r.ok) return null
    const d = await r.json() as DesignState
    useOffice.setState({ design: d })
    return d
  },

  async setDesignRole(sid: string, role: 'contoh' | 'logo' | null) {
    // show the Bos' choice at once (the socket echo may lag or be down), roll back if the bridge refuses it
    const patch = (r: 'contoh' | 'logo' | null | undefined, by?: string) => useOffice.setState(st => ({
      sources: st.sources.map(x => x.id === sid ? { ...x, designRole: r, designRoleBy: by } : x) }))
    const before = useOffice.getState().sources.find(x => x.id === sid)
    patch(role, 'bos')
    try {
      const d = await post<DesignState>(`/bridge/sources/${encodeURIComponent(sid)}/design-role`, { role }, 'PUT')
      useOffice.setState({ design: d })
    } catch (e) {
      patch(before?.designRole, before?.designRoleBy)
      throw e
    }
  },

  /** cut logo / product photos out of one example design again */
  async extractDesignRef(sid: string) {
    const d = await post<DesignState>(`/bridge/design/refs/${encodeURIComponent(sid)}/extract`, {})
    useOffice.setState({ design: d })
  },
  async editDesignAsset(aid: string, patch: { type?: string; label?: string; delete?: boolean }) {
    const d = await post<DesignState>(`/bridge/design/assets/${encodeURIComponent(aid)}`, patch, 'PUT')
    useOffice.setState({ design: d })
  },

  async learnDesign() {
    const d = await post<DesignState>('/bridge/design/learn', {})
    useOffice.setState({ design: d })
  },

  async regenDesign(cid: string) {
    return post<unknown>(`/bridge/plan-campaigns/${encodeURIComponent(cid)}/design`, {})
  },

  async runAnalyst() {
    const st = await post<AnalystState>('/bridge/problems/run', {})
    useOffice.setState({ analyst: st })
  },

  async googleSetClient(clientId: string, clientSecret: string) {
    useOffice.setState({ google: await post<GoogleState>('/bridge/google/client', { clientId, clientSecret }, 'PUT') })
  },
  async googleConnect() {
    const { url } = await post<{ url: string }>('/bridge/google/auth/start', {})
    window.location.href = url               // Google consent page, then back to the office
  },
  async googleDisconnect() {
    useOffice.setState({ google: await post<GoogleState>('/bridge/google/auth', {}, 'DELETE') })
  },
  async googleConfig(cfg: { rekap?: string; intervalMin?: number; enabled?: boolean }) {
    useOffice.setState({ google: await post<GoogleState>('/bridge/google/config', cfg, 'PUT') })
  },
  async googleSync(full = false) {
    const st = await post<GoogleState>('/bridge/google/sync', { full })
    useOffice.setState({ google: st, googleProgress: st.running ? st.progress ?? null : null })
  },

  async editCompetitors(region: string, add: string[], remove: string[]) {
    const st = await post<CompetitorState>('/bridge/competitors', { region, add, remove }, 'PUT')
    useOffice.setState({ competitors: st })
  },

  async runCompetitorResearch(region: string, force = false) {
    return post<unknown>('/bridge/competitors/research', { region, force })
  },

  /** M8: Bos decision per program in a region report — acc / revisi (with a note) / tolak */
  async decideCasefile(casefileId: string, programId: string, decision: 'acc' | 'revisi' | 'tolak', notes = '') {
    return post<unknown>(`/bridge/casefiles/${encodeURIComponent(casefileId)}/programs/${encodeURIComponent(programId)}/decision`,
      { decision, notes })
  },
  /** M10 Tanya Tim: one question to the whole team (Strategi coordinates) */
  async askTeam(message: string, threadId?: string) {
    return post<TeamThread>('/bridge/team-chat', { message, threadId })
  },
  async proposeFromChat(threadId: string, messageId: string) {
    return post<TeamThread>(`/bridge/team-chat/${encodeURIComponent(threadId)}/messages/${encodeURIComponent(messageId)}/propose`, {})
  },
  /** Lemari Pengaturan (Bos): credentials, gateway, per-agent models — applied live by the bridge. */
  async getControl() {
    const r = await fetch('/bridge/control')
    if (!r.ok) throw new Error(r.status === 403 ? 'hanya Bos' : `HTTP ${r.status}`)
    return r.json() as Promise<ControlView>
  },
  async saveControl(patch: { values?: Record<string, unknown>; agentModels?: Record<string, string> }) {
    return post<ControlView>('/bridge/control', patch, 'PUT')
  },
  async controlModels() {
    return (await fetch('/bridge/control/models')).json() as Promise<{ models: string[]; error: string | null }>
  },
  async controlTest() {
    return (await fetch('/bridge/control/test')).json() as Promise<{
      hermes: { enabled: boolean; reachable: boolean; url: string }; router: { reachable: boolean; models: number; error: string | null } }>
  },
  /** Reset untuk demo (Bos): what would go, then do it (a backup is written first). */
  async resetPreview() {
    const r = await fetch('/bridge/admin/reset')
    if (!r.ok) throw new Error(r.status === 403 ? 'hanya Bos' : `HTTP ${r.status}`)
    return r.json() as Promise<{ counts: Record<string, number>; kept: string[] }>
  },
  async resetOffice(scope: 'kerja' | 'total', restart = true) {
    return post<{ backup: string; removed: Record<string, number> }>('/bridge/admin/reset', { scope, restart })
  },
  async getRoadmap() {
    const r = await fetch('/bridge/roadmap')
    if (!r.ok) throw new Error(`HTTP ${r.status}`)
    return r.json() as Promise<RoadmapState>
  },
  /** Bos: which programs may be proposed — 'promo' (per wilayah, default) or 'semua' */
  async setCasefileFocus(focus: 'promo' | 'semua') {
    const st = await post<CasefilesState>('/bridge/casefiles/focus', { focus }, 'PUT')
    useOffice.setState({ casefiles: st })
  },
  async getProfiles() {
    const r = await fetch('/bridge/profiles')
    if (!r.ok) throw new Error(`HTTP ${r.status}`)
    return r.json() as Promise<unknown>
  },
  async editRegionProfile(region: string, patch: Record<string, unknown>) {
    return post<unknown>(`/bridge/profiles/${encodeURIComponent(region)}`, { patch }, 'PUT')
  },
  async researchRegionProfile(region: string) {
    return post<unknown>('/bridge/profiles/research', { region })
  },

  async decideProgramProposal(id: string, accept: boolean) {
    return post<unknown>(`/bridge/program-proposals/${encodeURIComponent(id)}/decision`, { accept })
  },

  async regenMaterials(id: string, newPicture = false) {
    return post<unknown>(`/bridge/programs/${encodeURIComponent(id)}/materials`, { newPicture })
  },
  async postMaterial(id: string, channel: string, action: 'post' | 'manual' | 'reset', caption?: string) {
    return post<unknown>(`/bridge/programs/${encodeURIComponent(id)}/posts/${channel}`, { action, caption })
  },
  async prepareProgram(id: string) {
    return post<unknown>(`/bridge/programs/${encodeURIComponent(id)}/prepare`, {})
  },
  async setProgramTask(id: string, taskId: string, done: boolean) {
    return post<unknown>(`/bridge/programs/${encodeURIComponent(id)}/tasks/${encodeURIComponent(taskId)}`, { done }, 'PUT')
  },

  async decideProgram(id: string, decision: 'choose' | 'reject', notes = '') {
    return post<unknown>(`/bridge/programs/${encodeURIComponent(id)}/decision`, { decision, notes })
  },

  async setProgramParams(params: Record<string, number>) {
    const st = await post<ProgramsState>('/bridge/programs/params', { params }, 'PUT')
    useOffice.setState({ programs: st })
  },

  /** Bos: { sides: { cogs: { bounds, weight } … }, sehatPct, kurangPct } or { reset: true } */
  async setSickStandard(standard: Record<string, unknown>) {
    const st = await post<AnalystState>('/bridge/standards/sick', { standard }, 'PUT')
    useOffice.setState({ analyst: st })
  },

  async setAnalystRules(rules: Record<string, number>) {
    const st = await post<AnalystState>('/bridge/analyst/rules', { rules }, 'PUT')
    useOffice.setState({ analyst: st })
  },

  async setPdcaStandard(patch: Record<string, number>) {
    const st = await post<PdcaState>('/bridge/pdca/standard', patch, 'PUT')
    useOffice.setState({ pdca: st })
  },

  async evaluatePdca(cid: string) {
    return post<unknown>(`/bridge/plan-campaigns/${encodeURIComponent(cid)}/pdca`, {})
  },

  async decideProposal(id: string, accept: boolean) {
    return post<unknown>(`/bridge/proposals/${encodeURIComponent(id)}/decision`, { accept })
  },

  async decidePlanCampaign(id: string, decision: 'approve' | 'revise' | 'reject', notes: string, price?: number) {
    return post<unknown>(`/bridge/plan-campaigns/${encodeURIComponent(id)}/decision`, { decision, notes, price: price ?? null })
  },

  async runResearch(region: string): Promise<{ started: boolean }> {
    return post<{ started: boolean }>('/bridge/research/run', { region })
  },

  async getHppNeeds(region: string): Promise<{ count: number; items: HppNeed[] }> {
    const r = await fetch(`/bridge/needs/hpp?region=${encodeURIComponent(region)}`)
    if (!r.ok) throw new Error(`kebutuhan HPP: HTTP ${r.status}`)
    return r.json()
  },

  // ------------------------------------------------ M6a-3 readiness gate
  async refreshReadiness(): Promise<Readiness | null> {
    if (OFFICE_MODE !== 'bridge') return null
    const r = await post<Readiness>('/bridge/readiness/refresh', {})
    useOffice.setState({ readiness: r })
    return r
  },

  async assignRegion(region: string, target: { areas?: string[]; outlets?: string[] }): Promise<Readiness> {
    const r = await post<Readiness>('/bridge/readiness/assign', { region, areas: target.areas ?? [], outlets: target.outlets ?? [] }, 'PUT')
    useOffice.setState({ readiness: r })
    return r
  },

  // ------------------------------------------------- M6a-2 archive shelves
  async getShelves(): Promise<ShelfInfo[]> {
    if (OFFICE_MODE !== 'bridge') return []
    const r = await fetch('/bridge/shelves')
    if (!r.ok) throw new Error(`rak arsip: HTTP ${r.status}`)
    return (await r.json() as { shelves: ShelfInfo[] }).shelves
  },

  async getShelf(name: string, opts: { limit?: number; offset?: number; q?: string; region?: string } = {}): Promise<ShelfPage> {
    const qs = new URLSearchParams()
    Object.entries(opts).forEach(([k, v]) => { if (v !== undefined && v !== '') qs.set(k, String(v)) })
    const r = await fetch(`/bridge/shelves/${encodeURIComponent(name)}?${qs}`)
    if (!r.ok) throw new Error(`rak ${name}: HTTP ${r.status}`)
    return r.json() as Promise<ShelfPage>
  },

  async uploadFile(file: File): Promise<SourceRecord> {
    if (OFFICE_MODE === 'bridge') {
      if (BIG_TABLE.test(file.name)) return uploadChunked(file)
      if (file.size > 5 * 1024 * 1024) throw new Error('dokumen/gambar maksimal 5 MB (tabel besar: pakai CSV/XLSX)')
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

  async cancelUpload(uploadId: string): Promise<void> {
    cancelled.add(uploadId)
    if (OFFICE_MODE === 'bridge') await post(`/bridge/uploads/${encodeURIComponent(uploadId)}`, null, 'DELETE').catch(() => undefined)
    setUpload(null, uploadId)
  },

  async ingestControl(id: string, action: 'pause' | 'resume' | 'cancel'): Promise<void> {
    const src = await post<SourceRecord>(`/bridge/sources/${encodeURIComponent(id)}/ingest/${action}`, {})
    useOffice.getState().applyOfficeEvent({ type: 'source.upsert', source: src })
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

export interface SecretValue { set: boolean; hint: string }
export interface ControlView {
  values: Record<string, string | number | boolean | SecretValue>
  changed: string[]
  agentModels: Record<string, string>
  agents: string[]
  prefix: string
  updatedAt?: number
  updatedBy?: string
}
