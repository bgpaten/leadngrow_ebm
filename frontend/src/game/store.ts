import { create } from 'zustand'
import type { GoogleProgress, AnalystState, CompetitorState, GoogleState, DataNeeds, ProgramsState, CasefilesState, TeamChatState, DesignState, PdcaState, ProgramPlan, Readiness,
  Agent, Campaign, CampaignDraft, DataSource, ApiEndpoint, ParseResult, Point,
  QuestLogItem, TerminalLog, DialogState, WsEvent, ScrapeFinding, PdcaResult, Trigger,
  OfficeEvent, LinkStatus, Fx, SourceRecord, ChatLine, TriggerRules, TriggerLogEntry, IntelScan, Session, BridgeHealth, LocalUpload,
} from './types'
import { ROOMS, getRoom, BOSS_START } from './map'

interface AgentSeed {
  id: string; name: string; role: string; stage: number; home: Point; glyph: string; color: string
}

// 8 agents (the 9th character is the boss avatar, handled separately).
export const AGENT_SEEDS: AgentSeed[] = [
  { id: 'data', name: 'Data', role: 'Data Collector', stage: 1, home: { x: 5, y: 6 }, glyph: '📄', color: '#5aa9e6' },
  { id: 'scout', name: 'Scout', role: 'Market Scout', stage: 2, home: { x: 16, y: 6 }, glyph: '🔭', color: '#3aa7a0' },
  { id: 'strategi', name: 'Strategi', role: 'Strategist', stage: 3, home: { x: 25, y: 6 }, glyph: '📋', color: '#8b6bd6' },
  { id: 'kalender', name: 'Kalender', role: 'Planner', stage: 4, home: { x: 29, y: 6 }, glyph: '📅', color: '#c96f4a' },
  { id: 'kalkulus', name: 'Kalkulus', role: 'Finance Analyst', stage: 5, home: { x: 38, y: 6 }, glyph: '🧮', color: '#d9a441' },
  { id: 'desainer', name: 'Desainer', role: 'Designer', stage: 7, home: { x: 38, y: 17 }, glyph: '🎨', color: '#c56ba8' },
  { id: 'poster', name: 'Poster', role: 'Publisher', stage: 8, home: { x: 5, y: 17 }, glyph: '📣', color: '#4ac2c2' },
  { id: 'pemantau', name: 'Pemantau', role: 'PDCA Monitor', stage: 9, home: { x: 10, y: 28 }, glyph: '📡', color: '#4ac26a' },
]

function makeAgents(): Agent[] {
  return AGENT_SEEDS.map(s => ({
    id: s.id, name: s.name, role: s.role, stage: s.stage,
    state: 'idle', currentCampaignId: null, log: [],
    pos: { ...s.home }, path: [], facing: 'down',
  }))
}

/** What an agent says while a long job runs (bubble over its head). */
const TOOL_SPEECH: Record<string, string> = {
  shelve_archive: 'Merapikan data ke rak arsip…', analyst_scan: 'Menganalisis seluruh data resto…',
  'hermes:ocr': 'Membaca gambar / dokumen (OCR)…', 'hermes:pustakawan': 'Mengenali isi sheet baru…',
  gsheet_sync: 'Menarik data Google Sheets…', parse_file: 'Membaca berkas…', style_learn: 'Mempelajari gaya desain…',
  generate_asset: 'Membuat banner…', siapkan_program: 'Menyiapkan program…', company_method: 'Menghitung harga promo…',
  program_plan: 'Menyusun rencana program…', 'hermes:web_search': 'Mencari info kompetitor…', sales_effective: 'Membaca penjualan…',
}

const now = () => new Date().toLocaleTimeString('id-ID', { hour: '2-digit', minute: '2-digit', second: '2-digit' })

export interface OfficeState {
  agents: Agent[]
  campaigns: Campaign[]
  dataSources: DataSource[]
  endpoints: ApiEndpoint[]
  parseResults: Record<string, ParseResult>
  scrapeFindings: ScrapeFinding[]
  pdcaResults: PdcaResult[]
  triggers: Trigger[]
  quests: QuestLogItem[]
  terminal: TerminalLog[]
  dialog: DialogState
  boss: Point
  bossPath: Point[]
  speed: 1 | 2 | 4
  playing: boolean
  simRunning: boolean
  splitScreen: boolean
  /** M12: agents & rooms list (left) is hidden by default; the avatar strip replaces it */
  sidebarOpen: boolean
  soundOn: boolean
  reducedMotion: boolean
  /** Tile the 3D camera should glide to (bumped `seq` re-triggers the same tile). */
  cameraFocus: { x: number; y: number; seq: number } | null
  clockMinutes: number
  /** Connection to leadngrow-bridge ('mock' = local simulation only). */
  link: LinkStatus
  session: Session
  health: BridgeHealth | null
  /** Data Center sources (API endpoints + uploads), mirrored from the bridge. */
  sources: SourceRecord[]
  /** Files currently being uploaded from this browser */
  uploads: Record<string, LocalUpload>
  triggerRules: TriggerRules | null
  triggerHistory: TriggerLogEntry[]
  intel: IntelScan | null
  readiness: Readiness | null
  plans: ProgramPlan[]
  design: DesignState | null
  pdca: PdcaState | null
  analyst: AnalystState | null
  needs: DataNeeds | null
  programs: ProgramsState | null
  casefiles: CasefilesState | null
  teamChat: TeamChatState | null
  /** M10: who sits at the Bos meeting table for Tanya Tim (game/leisure.ts seats them) */
  meeting: { agents: string[]; until: number; seq: number } | null
  /** text waiting in the Tanya Tim box ("Minta program" buttons fill it) */
  chatDraft: string | null
  competitors: CompetitorState | null
  google: GoogleState | null
  googleProgress: GoogleProgress | null
  /** Analis dialog: which section is open (set from anywhere, e.g. after picking a program) */
  analisTab: 'ringkasan' | 'masalah' | 'program' | 'atur'
  /** last program folder hand-over between two agents (the choreography walks it) */
  handoff: { from: string; to: string; at: number } | null
  /** an agent asked the archive for data (Data brings it, or the agent walks there) */
  archiveFetch: { agentId: string; what: string; at: number } | null
  research: Record<string, string>      // region -> current step of a running research cycle
  chats: Record<string, ChatLine[]>
  pipelineOpen: boolean
  /** File dropped onto the 3D scene, picked up by the Data Center upload tab. */
  pendingUpload: File | null
  fx: Fx[]
  /** Camera follows the Bos avatar when true. */
  followBoss: boolean
  /** Bumped to snap the camera back to the default isometric view. */
  cameraReset: number
  bloom: boolean
  dayNight: boolean

  setDialog: (d: DialogState) => void
  setSpeed: (s: 1 | 2 | 4) => void
  togglePlay: () => void
  toggleSplit: () => void
  toggleSound: () => void
  toggleDayNight: () => void
  focusOn: (p: Point) => void
  addFx: (fx: Omit<Fx, 'id'>) => void
  addChat: (agentId: string, line: ChatLine) => void
  teleportBoss: (roomId: number) => void
  moveBoss: (p: Point) => void
  setBossPath: (p: Point[]) => void
  addQuest: (q: Omit<QuestLogItem, 'id' | 'time'>) => void
  addTerminal: (text: string, tone?: TerminalLog['tone']) => void
  applyEvent: (e: WsEvent) => void
  applyOfficeEvent: (e: OfficeEvent) => void
  patchAgent: (id: string, patch: Partial<Agent>) => void
  patchCampaign: (id: string, patch: Partial<Campaign>) => void
  addEndpoint: (e: ApiEndpoint) => void
  patchEndpoint: (id: string, patch: Partial<ApiEndpoint>) => void
  removeEndpoint: (id: string) => void
  addDataSource: (d: DataSource) => void
  setParseResult: (id: string, r: ParseResult) => void
  setScrapeFindings: (f: ScrapeFinding[]) => void
  addPdcaResult: (r: PdcaResult) => void
  addTrigger: (t: Trigger) => void
  createCampaign: (d: CampaignDraft) => Campaign
  reset: () => void
}

export const useOffice = create<OfficeState>((set, get) => ({
  agents: makeAgents(),
  campaigns: [],
  dataSources: [
    { id: 'ds-wms', type: 'api', name: 'WMS Inventory', status: 'connected', lastSync: now(), uploadedBy: 'system' },
    { id: 'ds-sales', type: 'api', name: 'POS Sales', status: 'connected', lastSync: now(), uploadedBy: 'system' },
  ],
  endpoints: [],
  parseResults: {},
  scrapeFindings: [],
  pdcaResults: [],
  triggers: [],
  quests: [
    { id: 'q0', text: 'Selamat datang di kantor. Klik agent atau objek untuk berinteraksi.', time: now(), kind: 'info' },
  ],
  terminal: [{ id: 't0', time: now(), text: 'Office client siap · menunggu event', tone: 'ok' }],
  dialog: { kind: null },
  boss: { ...BOSS_START },
  bossPath: [],
  speed: 1,
  playing: true,
  simRunning: false,
  splitScreen: false,          // M12: the activity log is opt-in; the ticker shows the latest line
  sidebarOpen: false,          // M12: the avatar strip replaces the agents & rooms list
  soundOn: false,
  reducedMotion: typeof window !== 'undefined' && window.matchMedia?.('(prefers-reduced-motion: reduce)').matches,
  cameraFocus: null,
  clockMinutes: 8 * 60 + 30,
  link: 'mock',
  session: { checked: false, authEnabled: false, user: null },
  health: null,
  sources: [],
  uploads: {},
  triggerRules: null,
  triggerHistory: [],
  intel: null,
  readiness: null,
  plans: [],
  design: null,
  pdca: null,
  analyst: null,
  needs: null,
  programs: null,
  casefiles: null,
  teamChat: null,
  meeting: null,
  chatDraft: null,
  competitors: null,
  google: null,
  googleProgress: null,
  analisTab: 'ringkasan',
  handoff: null,
  archiveFetch: null,
  research: {},
  chats: {},
  pipelineOpen: false,
  pendingUpload: null,
  fx: [],
  followBoss: false,
  cameraReset: 0,
  bloom: false,                // M12: calm by default; the neon glow is a toggle
  dayNight: true,

  setDialog: d => set({ dialog: d }),
  setSpeed: s => set({ speed: s }),
  togglePlay: () => set(s => ({ playing: !s.playing })),
  toggleSplit: () => set(s => ({ splitScreen: !s.splitScreen })),
  toggleSound: () => set(s => ({ soundOn: !s.soundOn })),
  toggleDayNight: () => set(s => ({ dayNight: !s.dayNight })),
  addChat: (agentId, line) => set(s => ({ chats: { ...s.chats, [agentId]: [...(s.chats[agentId] ?? []), line].slice(-40) } })),
  addFx: fx => {
    const id = `fx${Date.now()}${Math.random()}`
    set(s => ({ fx: [...s.fx, { ...fx, id }].slice(-6) }))
    setTimeout(() => set(s => ({ fx: s.fx.filter(f => f.id !== id) })), 2600)
  },
  focusOn: p => set(s => ({ cameraFocus: { x: p.x, y: p.y, seq: (s.cameraFocus?.seq ?? 0) + 1 } })),
  teleportBoss: roomId => {
    const room = getRoom(roomId)
    set({ boss: { ...room.stand }, bossPath: [] })
    get().focusOn(room.stand)
    get().addQuest({ text: `Teleport → ${room.name}`, kind: 'info', roomId: room.id })
  },
  moveBoss: p => set({ boss: p }),
  setBossPath: p => set({ bossPath: p }),
  addQuest: q => set(s => ({ quests: [{ ...q, id: `q${Date.now()}${Math.random()}`, time: now() }, ...s.quests].slice(0, 40) })),
  addTerminal: (text, tone = 'info') => set(s => ({
    terminal: [...s.terminal, { id: `t${Date.now()}${Math.random()}`, time: now(), text, tone }].slice(-200),
  })),
  applyEvent: e => {
    const s = get()
    switch (e.type) {
      case 'agent.moved': s.patchAgent(e.agentId, { pos: e.pos, state: 'walking' }); break
      case 'agent.stateChanged': s.patchAgent(e.agentId, { state: e.state }); break
      case 'campaign.stageChanged': s.patchCampaign(e.campaignId, { stage: e.stage }); break
      case 'campaign.paused': s.patchCampaign(e.campaignId, { status: 'PAUSED_FOR_HUMAN_VALIDATION' }); break
      case 'data.ingested': s.addTerminal(`data.ingested  ${e.source}`, 'ok'); break
      case 'trigger.fired': {
        s.addTerminal(`trigger.fired  ${e.trigger}`, 'warn')
        s.addQuest({ text: `Pemicu aktif: ${e.trigger}`, kind: 'warn' })
        break
      }
    }
  },
  applyOfficeEvent: e => {
    const s = get()
    const agentName = (id: string) => s.agents.find(a => a.id === id)?.name ?? id
    switch (e.type) {
      case 'snapshot': {
        const firstLoad = s.campaigns.length === 0 && !s.terminal.some(t => t.text.startsWith('bridge snapshot'))
        set(st => ({
          campaigns: e.campaigns,
          sources: e.sources ?? st.sources,
          triggerRules: e.triggers?.rules ?? st.triggerRules,
          triggerHistory: e.triggers?.history ?? st.triggerHistory,
          intel: e.intel ?? st.intel,
          readiness: e.readiness && 'regions' in e.readiness ? e.readiness as Readiness : st.readiness,
          plans: e.research?.plans ?? st.plans,
          design: e.design ?? st.design,
          pdca: e.pdca ?? st.pdca,
          analyst: e.analyst ?? st.analyst,
          needs: e.needs ?? st.needs,
          programs: e.programs ?? st.programs,
          casefiles: e.casefiles ?? st.casefiles,
          teamChat: e.teamChat ?? st.teamChat,
          competitors: e.competitors ?? st.competitors,
          google: e.google ?? st.google,
          googleProgress: e.google ? (e.google.running ? e.google.progress ?? null : null) : st.googleProgress,
          research: e.research ? Object.fromEntries(e.research.running.map(r => [r.region, r.step])) : st.research,
          agents: st.agents.map(a => {
            const live = e.agents[a.id]
            return live ? { ...a, state: live.state, currentCampaignId: live.campaignId, tool: live.tool } : a
          }),
        }))
        const logs = e.events.filter((x): x is Extract<OfficeEvent, { type: 'log' }> => x.type === 'log')
        if (firstLoad) logs.slice(-15).forEach(l => s.addTerminal(l.text, l.tone)) // reconnects don't replay
        s.addTerminal(`bridge snapshot · ${e.campaigns.length} kampanye`, 'ok')
        break
      }
      case 'readiness.updated': {
        refreshNeeds()
        const prev = s.readiness
        const wasOpen = new Set((prev?.requests ?? []).filter(r => r.status === 'open').map(r => r.id))
        const wasReady = new Set((prev?.regions ?? []).filter(r => r.ready).map(r => r.region))
        set({ readiness: e.readiness })
        if (prev) {
          e.readiness.requests.filter(r => r.status === 'open' && !wasOpen.has(r.id))
            .forEach(r => s.addQuest({ text: `Permintaan data · ${r.text}`, kind: 'task', roomId: 1 }))
          e.readiness.regions.filter(r => r.ready && !wasReady.has(r.region))
            .forEach(r => s.addQuest({ text: `Data ${r.region} cukup — siklus riset siap (horizon ${r.horizonMonths} bln)`, kind: 'success', roomId: 1 }))
        }
        break
      }
      case 'plan.updated': {
        const prev = s.plans.find(p => p.id === e.plan.id)
        set(st => ({ plans: [...st.plans.filter(p => p.region !== e.plan.region), e.plan].sort((a, b) => a.region.localeCompare(b.region)) }))
        if (!prev) {
          s.addQuest({ text: `Rencana Program ${e.plan.region}: ${e.plan.campaigns.length} kampanye (${e.plan.basis.horizonMonths} bln)`, kind: 'success', roomId: 3 })
        }
        const before = new Set((prev?.campaigns ?? []).filter(c => c.status === 'menunggu_bos').map(c => c.id))
        const fresh = e.plan.campaigns.filter(c => c.status === 'menunggu_bos' && !before.has(c.id))
        if (fresh.length) s.addQuest({ text: `${fresh.length} kampanye ${e.plan.region} menunggu persetujuan Bos (aksi terdekat ${fresh[0].actionDate})`, kind: 'task', roomId: 6 })
        break
      }
      case 'competitors.updated':
        set({ competitors: e.competitors })
        break
      case 'google.sync': {
        const g = get().google
        const wasRunning = !!g?.running
        set({ google: e.state ?? (g ? { ...g, running: e.running } : g),
          googleProgress: e.running ? e.progress ?? get().googleProgress : null })
        const a = e.state?.last
        if (!e.running && wasRunning && a) {
          get().addQuest(a.error ? { text: `Tarikan Google Sheets gagal: ${a.error}`, kind: 'warn', roomId: 1 }
            : { text: `Tarikan Google Sheets selesai${a.analysis ? ` — Analis menemukan ${a.analysis.problems} masalah & ${a.analysis.programs} usulan program` : ''}`, kind: 'success', roomId: 1 })
        }
        break
      }
      case 'programs.updated':
        set({ programs: e.programs })
        break
      case 'program.execution': {
        const st = get().programs
        if (st) set({ programs: { ...st, programs: st.programs.map(p => p.id === e.programId ? { ...p, execution: e.execution } : p) } })
        const p = st?.programs.find(x => x.id === e.programId)
        if (e.execution.status === 'siap' && p?.execution?.status === 'menyiapkan') {
          s.addQuest({ text: `Program siap dijalankan: ${p?.title ?? e.programId} — kirim pesan ke tim & centang tugasnya`, kind: 'task' })
        }
        break
      }
      case 'program.materials': {
        const st = get().programs
        if (st) set({ programs: { ...st, programs: st.programs.map(p => p.id === e.programId ? { ...p, materials: e.materials } : p) } })
        break
      }
      case 'casefile.updated': {
        const cur = get().casefiles ?? { casefiles: [], running: [], stages: {} }
        const was = cur.casefiles.find(c => c.id === e.casefile.id)
        const list = was ? cur.casefiles.map(c => c.id === e.casefile.id ? e.casefile : c) : [e.casefile, ...cur.casefiles]
        set({ casefiles: { ...cur, casefiles: list } })
        if (e.casefile.status === 'menunggu_bos' && was?.status !== 'menunggu_bos')
          s.addQuest({ text: `Laporan wilayah ${e.casefile.region} siap — ${e.casefile.waiting} program menunggu keputusan Bos`, kind: 'task', roomId: 6 })
        break
      }
      case 'office.reset':
        // another screen reset the office: reload so every panel starts from the empty state
        s.addTerminal(`kantor direset oleh ${e.by}`, 'warn')
        setTimeout(() => window.location.reload(), 1500)
        break
      case 'meeting.update':
        set(st => ({ meeting: { agents: e.agents, until: Date.now() + e.seconds * 1000, seq: (st.meeting?.seq ?? 0) + 1 } }))
        break
      case 'meeting.say':
        s.patchAgent(e.agentId, { speech: e.text, speechStatus: true })
        setTimeout(() => {
          const a = get().agents.find(x => x.id === e.agentId)
          if (a?.speech === e.text) get().patchAgent(e.agentId, { speech: undefined })
        }, 9000)
        break
      case 'teamchat.updated': {
        const cur = get().teamChat ?? { threads: [], hermes: false }
        const rest = cur.threads.filter(t => t.id !== e.thread.id)
        set({ teamChat: { ...cur, threads: [e.thread, ...rest] } })
        break
      }
      case 'archive.fetch':
        set({ archiveFetch: { agentId: e.agentId, what: e.what, at: Date.now() } })
        s.addTerminal(`arsip  ${e.agentId} meminta ${e.what}`, 'info')
        break
      case 'agent.handoff':
        set({ handoff: { from: e.from, to: e.to, at: Date.now() } })
        break
      case 'problems.updated': {
        const before = new Set((s.analyst?.problems ?? []).filter(p => p.status === 'aktif').map(p => p.id))
        set({ analyst: e.analyst })
        if (s.analyst) {
          e.analyst.problems.filter(p => p.status === 'aktif' && !before.has(p.id) && (p.severity === 'tinggi' || p.severity === 'sedang'))
            .slice(0, 5).forEach(p => s.addQuest({ text: `Masalah ${p.severity}: ${p.title}`, kind: 'warn', roomId: 1 }))
        }
        refreshNeeds()
        break
      }
      case 'pdca.updated': {
        const before = new Set((s.pdca?.proposals ?? []).map(p => p.id))
        const pats = new Set((s.pdca?.patterns ?? []).map(p => p.id))
        set({ pdca: e.pdca })
        if (s.pdca) {
          e.pdca.proposals.filter(p => p.status === 'open' && !before.has(p.id))
            .forEach(p => s.addQuest({ text: `Usulan perombakan ${p.region}: ${p.text}`, kind: 'task', roomId: 6 }))
          e.pdca.patterns.filter(p => !pats.has(p.id))
            .forEach(p => s.addQuest({ text: `Pola berhasil disimpan: ${p.moment} ${p.region}`, kind: 'success', roomId: 9 }))
        }
        break
      }
      case 'design.updated':
        set(st => ({ design: { refs: st.design?.refs ?? [], needsRefs: st.design?.needsRefs ?? false, style: e.style } }))
        officeClient_refreshDesign()
        break
      case 'research.status':
        set(st => {
          const research = { ...st.research }
          if (e.running && e.step) research[e.region] = e.step
          else delete research[e.region]
          return { research }
        })
        break
      case 'campaign.upsert':
        set(st => {
          const i = st.campaigns.findIndex(c => c.id === e.campaign.id)
          const campaigns = [...st.campaigns]
          if (i >= 0) campaigns[i] = e.campaign; else campaigns.push(e.campaign)
          return { campaigns }
        })
        break
      case 'campaign.paused':
        s.addQuest({ text: `Menunggu TTD Bos · ${e.title}`, kind: 'task', roomId: 6 })
        break
      case 'campaign.decided': {
        const title = s.campaigns.find(c => c.id === e.campaignId)?.title ?? e.campaignId
        const label = e.decision === 'approve' ? 'Disetujui & TTD' : e.decision === 'revise' ? 'Revisi diminta' : 'Ditolak'
        s.addQuest({ text: `${label} · ${title}${e.notes ? ` — ${e.notes}` : ''}`, kind: e.decision === 'approve' ? 'success' : 'warn', roomId: 6 })
        break
      }
      case 'agent.task': {
        const prev = s.agents.find(a => a.id === e.agentId)
        s.patchAgent(e.agentId, {
          state: e.state, currentCampaignId: e.campaignId, tool: e.tool,
          ...(e.state === 'idle' ? { speech: undefined } : {}),
          ...(e.tool && TOOL_SPEECH[e.tool] && e.state !== 'idle' ? { speech: TOOL_SPEECH[e.tool] } : {}),
          ...(e.tool && e.tool !== prev?.tool ? { log: [...(prev?.log ?? []), `${e.tool} · ${e.campaignId ?? ''}`].slice(-20) } : {}),
        })
        break
      }
      case 'agent.message': {
        const prev = s.agents.find(a => a.id === e.agentId)
        // Hermes often streams JSON for the strategy stage: show it as plain words.
        const raw = (prev?.speechStatus ? '' : prev?.speech ?? '') + e.text   // a break / status bubble is not part of the stream
        const speech = raw.replace(/"[A-Za-z_]+"\s*:/g, ' ').replace(/[{}[\]"`]/g, '').replace(/\s+/g, ' ').trim().slice(-160)
        s.patchAgent(e.agentId, { speech, state: 'thinking', speechStatus: false })
        break
      }
      case 'tool.result':
        s.addTerminal(`${agentName(e.agentId)} · ${e.tool}  ${e.ok ? '✓' : '✗'}  ${e.summary}`, e.ok ? 'ok' : 'err')
        if (!e.ok) s.addQuest({ text: `DITOLAK tahap ${e.stage} · ${e.summary}`, kind: 'warn' })
        break
      case 'run.error':
        s.addTerminal(`run.error ${e.campaignId ?? ''} ${e.message}`, 'warn')
        s.addQuest({ text: `⚠ Galat ${e.campaignId ?? ''}: ${e.message.slice(0, 120)}`, kind: 'warn' })
        break
      case 'log':
        s.addTerminal(e.text, e.tone)
        break
      case 'source.upsert':
        set(st => {
          const i = st.sources.findIndex(x => x.id === e.source.id)
          const sources = [...st.sources]
          if (i >= 0) sources[i] = e.source; else sources.push(e.source)
          return { sources }
        })
        break
      case 'source.progress': {
        set(st => ({ sources: st.sources.map(x => x.id === e.sourceId ? { ...x, status: e.status, progress: e.progress } : x) }))
        // The Data agent "talks" while it parses: file name + progress above its head.
        const src = s.sources.find(x => x.id === e.sourceId)
        const p = e.progress
        if (e.status === 'parsing' && p) {
          const pct = p.bytesTotal ? Math.floor((p.bytesDone / p.bytesTotal) * 100) : null
          s.patchAgent('data', { state: 'working', tool: 'parse_file',
            speech: `Parsing ${src?.name ?? 'berkas'}${pct != null ? ` · ${pct}%` : ''} · ${p.rowsDone.toLocaleString('id-ID')} baris` })
        } else if (e.status !== 'parsing') {
          s.patchAgent('data', { speech: undefined })
        }
        break
      }
      case 'source.deleted':
        set(st => ({ sources: st.sources.filter(x => x.id !== e.sourceId) }))
        break
      case 'data.ingested':
        s.addQuest({ text: `Data masuk dari ${e.source}`, kind: 'success', roomId: 1 })
        break
      case 'trigger.fired':
        s.addQuest({ text: `Pemicu aktif: ${e.trigger}`, kind: 'warn', roomId: 1 })
        if (e.kind) set(st => ({ triggerHistory: [{ kind: e.kind!, label: e.trigger, campaignId: e.campaignId, detail: e.detail, at: Date.now() / 1000 }, ...st.triggerHistory].slice(0, 50) }))
        break
      case 'triggers.updated':
        set({ triggerRules: e.rules })
        break
      case 'intel.updated':
        set({ intel: e.intel })
        break
    }
  },
  patchAgent: (id, patch) => set(s => ({ agents: s.agents.map(a => a.id === id ? { ...a, ...patch } : a) })),
  patchCampaign: (id, patch) => set(s => ({ campaigns: s.campaigns.map(c => c.id === id ? { ...c, ...patch } : c) })),
  addEndpoint: e => set(s => ({ endpoints: [...s.endpoints, e] })),
  patchEndpoint: (id, patch) => set(s => ({ endpoints: s.endpoints.map(e => e.id === id ? { ...e, ...patch } : e) })),
  removeEndpoint: id => set(s => ({ endpoints: s.endpoints.filter(e => e.id !== id) })),
  addDataSource: d => set(s => ({ dataSources: [...s.dataSources, d] })),
  setParseResult: (id, r) => set(s => ({ parseResults: { ...s.parseResults, [id]: r } })),
  setScrapeFindings: f => set({ scrapeFindings: f }),
  addPdcaResult: r => set(s => ({ pdcaResults: [...s.pdcaResults, r] })),
  addTrigger: t => set(s => ({ triggers: [t, ...s.triggers].slice(0, 50) })),
  createCampaign: d => {
    const c: Campaign = {
      id: `CMP-${Date.now().toString(36).toUpperCase()}`,
      title: d.title, objective: d.objective, scheduleType: d.scheduleType,
      stage: 1, status: 'RUNNING', discountPct: d.discountPct,
      netMarginPct: d.discountPct > 30 ? 12 : 21,
      dataSources: d.dataSources, assets: [], revisionNotes: [],
      path: 'pass',
    }
    set(s => ({ campaigns: [...s.campaigns, c] }))
    return c
  },
  reset: () => set({
    agents: makeAgents(), campaigns: [], simRunning: false, dialog: { kind: null },
    boss: { ...BOSS_START }, bossPath: [], quests: [], terminal: [], clockMinutes: 8 * 60 + 30,
  }),
}))

export const roomForStage = (stage: number) => getRoom(stage <= 2 ? 1 : stage <= 4 ? 3 : stage === 5 ? 4 : stage === 6 ? 6 : stage === 7 ? 7 : stage === 8 ? 8 : 9)
export const allRooms = ROOMS

/** design.updated carries only the style; refetch refs lazily (avoids an import cycle with officeClient). */
function officeClient_refreshDesign() {
  fetch('/bridge/design').then(r => (r.ok ? r.json() : null)).then(d => { if (d) useOffice.setState({ design: d }) }).catch(() => undefined)
}

/** The data-needs list is computed by the bridge from the archive; refetch it whenever the archive changes. */
let needsTimer: ReturnType<typeof setTimeout> | undefined
function refreshNeeds() {
  clearTimeout(needsTimer)
  needsTimer = setTimeout(() => {
    fetch('/bridge/needs').then(r => (r.ok ? r.json() : null)).then(n => { if (n) useOffice.setState({ needs: n }) }).catch(() => undefined)
  }, 500)
}
