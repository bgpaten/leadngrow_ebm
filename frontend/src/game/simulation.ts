import { useOffice } from './store'
import { AGENT_FOR_STAGE } from './map'
import { resetMovement } from './movement'
import { hermesClient, DEMO_BRANCHES } from '../services/hermesClient'
import type { Campaign, CampaignDraft } from './types'

const waitForApproval = (id: string): Promise<'APPROVE' | 'REVISE' | 'REJECT'> =>
  new Promise(resolve => {
    // If the decision was pre-seeded (demo), consume it immediately.
    const queued = pendingDecisions.get(id)
    if (queued) { pendingDecisions.delete(id); resolve(queued); return }
    approvalResolvers.set(id, resolve)
  })
const approvalResolvers = new Map<string, (d: 'APPROVE' | 'REVISE' | 'REJECT') => void>()
const pendingDecisions = new Map<string, 'APPROVE' | 'REVISE' | 'REJECT'>()

export function resolveApproval(id: string, decision: 'APPROVE' | 'REVISE' | 'REJECT') {
  const r = approvalResolvers.get(id)
  if (r) { r(decision); approvalResolvers.delete(id) }
  else pendingDecisions.set(id, decision) // agent hasn't reached the gate yet
}

const stageNames = [
  '', 'Ingesti & Arsip', 'Riset Kompetitor', 'Rumuskan Strategi', 'Penjadwalan',
  'Validasi Margin', 'Approval Pimpinan', 'Buat Materi', 'Publikasi', 'Monitoring PDCA',
]

// Movement is owned by game/choreography.ts (it reacts to the stage/state
// changes below); the simulation only advances state and paces itself.
const pause = async (ms: number) => {
  let left = ms
  while (left > 0) {
    await new Promise(r => setTimeout(r, 100))
    if (useOffice.getState().playing) left -= 100 * useOffice.getState().speed
  }
}

export async function runCampaignFlow(campaign: Campaign) {
  const store = () => useOffice.getState()
  const log = (text: string) => store().addTerminal(text, 'info')

  store().addQuest({ text: `Kampanye baru: ${campaign.title}`, kind: 'info', roomId: 1 })
  store().patchCampaign(campaign.id, { status: 'RUNNING' })

  let stage = 1
  let loop = 0
  while (stage <= 9 && loop++ < 20) {
    const cur = store().campaigns.find(c => c.id === campaign.id)
    if (!cur || cur.status === 'REJECTED' || cur.status === 'DONE') break
    store().patchCampaign(campaign.id, { stage })
    log(`campaign.stageChanged  ${campaign.id} → stage ${stage} (${stageNames[stage]})`)

    // The stage owner "works" on it (the choreography walks it to its workspot).
    const agentId = AGENT_FOR_STAGE[stage] // undefined at stage 6: the human gate
    if (agentId) {
      store().patchAgent(agentId, { currentCampaignId: campaign.id, state: 'working' })
      store().addTerminal(`agent.stateChanged  ${agentId} → working`, 'ok')
    }

    await pause(2600)

    // Business rules.
    if (stage === 5) {
      const invalid = cur.discountPct > 30
      await hermesClient.callTool('calc_margin', { discountPct: cur.discountPct })
      if (invalid) {
        store().patchCampaign(campaign.id, { status: 'REJECTED' })
        store().patchAgent('kalkulus', { state: 'thinking' })
        store().addQuest({ text: `DITOLAK Kalkulus · ${cur.title} — diskon ${cur.discountPct}% > 30%`, kind: 'warn', roomId: 4 })
        store().addTerminal('stamp DITOLAK  discount > 30%  → return to Ruang Strategi', 'err')
        break
      }
      store().addQuest({ text: `Margin OK · ${cur.title} (net ${cur.netMarginPct}%)`, kind: 'success', roomId: 4 })
    }

    if (stage === 6) {
      store().patchCampaign(campaign.id, { status: 'PAUSED_FOR_HUMAN_VALIDATION' })
      store().addQuest({ text: `Menunggu TTD Bos · ${cur.title}`, kind: 'task', roomId: 6 })
      store().addTerminal('campaign.paused  PAUSED_FOR_HUMAN_VALIDATION  → Ruang Bos', 'warn')
      const decision = await waitForApproval(campaign.id)
      if (decision === 'REJECT') {
        store().patchCampaign(campaign.id, { status: 'REJECTED' })
        store().addQuest({ text: `Ditolak Bos · ${cur.title}`, kind: 'warn', roomId: 6 })
        break
      }
      if (decision === 'REVISE') {
        store().patchCampaign(campaign.id, {
          status: 'REVISION',
          revisionNotes: [...cur.revisionNotes, 'Revisi diminta Bos'],
        })
        store().addQuest({ text: `Revisi diminta · ${cur.title} — kembali ke Ruang Strategi`, kind: 'task', roomId: 3 })
        stage = 3 // loop back to strategy, then flows forward again
        // keep the same campaign, but remember a revision happened
        continue
      }
      store().patchCampaign(campaign.id, { status: 'APPROVED' })
      store().addQuest({ text: `Disetujui & ditandatangani · ${cur.title}`, kind: 'success', roomId: 6 })
      store().addTerminal('stamp SETUJUI  tanda tangan + stempel hijau', 'ok')
    }

    if (stage === 8) {
      store().addTerminal('publish  → Facebook · Instagram · TikTok · WhatsApp', 'ok')
    }
    if (stage === 9) {
      store().patchCampaign(campaign.id, { status: 'DONE' })
      store().addQuest({ text: `Selesai · ${cur.title} — laporan kembali ke Ruang Arsip`, kind: 'success', roomId: 9 })
      store().addTerminal('report returned to Ruang Arsip (loop Tahap 9 → 1)', 'ok')
      break
    }
    if (agentId) store().patchAgent(agentId, { state: 'idle', currentCampaignId: null })
    stage++
  }
  store().patchAgent(agentIdSafe(stage), { state: 'idle', currentCampaignId: null })
}

function agentIdSafe(stage: number) { return AGENT_FOR_STAGE[stage] ?? 'pemantau' }

/**
 * Buat kampanye dari input nyata pengguna (PRD 4.1 / 6.1 data-inflow trigger),
 * lalu jalankan alur 9 tahap. Dipanggil dialog Strategy setelah user isi form.
 */
export async function startCampaignFromInput(draft: CampaignDraft) {
  const store = useOffice.getState()
  const c = store.createCampaign(draft)
  store.addTerminal(`data-inflow  kampanye ${c.id} dibuat dari input pengguna`, 'ok')
  store.addTrigger({ id: `tr${Date.now()}`, type: 'data', label: inputLabel(draft), firedAt: new Date().toLocaleTimeString('id-ID') })
  await hermesClient.callTool('trigger_engine', { type: 'data', campaignId: c.id })
  // Auto-decision: campaign user → approve at gate by default (Bos bisa campur tangan).
  const flow = runCampaignFlow(c)
  const feed = setInterval(() => {
    const cur = useOffice.getState().campaigns.find(x => x.id === c.id)
    if (cur?.status === 'PAUSED_FOR_HUMAN_VALIDATION') {
      // Default: setujui otomatis supaya alur user tidak menggantung.
      // Bos tetap bisa menyela lewat dialog Approval Gate kapan saja.
      resolveApproval(c.id, 'APPROVE')
    }
  }, 200)
  await flow
  clearInterval(feed)
  return c
}

function inputLabel(d: CampaignDraft) { return `${d.objective} · ${d.title}` }

/** Start the 90s demo with all three branches (pass / reject / revise). */
export async function runSimulation() {
  const s = useOffice.getState()
  if (s.simRunning) return
  resetMovement()
  s.reset()
  useOffice.getState().setDialog({ kind: null })
  useOffice.setState({ simRunning: true })
  useOffice.getState().addTerminal('=== SIMULASI DEMO MULAI (3 jalur) ===', 'ok')

  for (const branch of DEMO_BRANCHES) {
    const c: Campaign = {
      id: `CMP-${branch.path.toUpperCase()}`,
      title: branch.title,
      objective: branch.path === 'pass' ? 'reactivation' : branch.path === 'reject' ? 'bonding' : 'acquisition',
      scheduleType: branch.path === 'revise' ? 'annual' : 'incidental',
      stage: 1, status: 'RUNNING', discountPct: branch.discountPct,
      netMarginPct: branch.discountPct > 30 ? 12 : 21,
      dataSources: ['WMS Inventory', 'POS Sales'], assets: [], revisionNotes: [],
      path: branch.path,
    }
    useOffice.setState(st => ({ campaigns: [...st.campaigns, c] }))
    if (branch.path === 'revise' || branch.path === 'pass') {
      const flow = runCampaignFlow(c)
      let visits = 0
      const feed = setInterval(() => {
        // Feed a decision whenever the campaign is waiting at the boss desk.
        const cur = useOffice.getState().campaigns.find(x => x.id === c.id)
        if (cur?.status === 'PAUSED_FOR_HUMAN_VALIDATION') {
          // revise: first gate visit -> REVISE, subsequent -> APPROVE
          const decision = branch.path === 'revise' && visits++ === 0 ? 'REVISE' : 'APPROVE'
          resolveApproval(c.id, decision)
        }
      }, 200)
      await flow
      clearInterval(feed)
    } else {
      await runCampaignFlow(c) // reject handled at stage 5, no approval needed
    }
    await new Promise(r => setTimeout(r, 400 / useOffice.getState().speed))
  }
  useOffice.getState().addTerminal('=== SIMULASI DEMO SELESAI ===', 'ok')
  useOffice.setState({ simRunning: false })
  useOffice.getState().addQuest({ text: 'Simulasi selesai: 1 lolos · 1 ditolak · 1 direvisi lalu disetujui.', kind: 'success' })
}
