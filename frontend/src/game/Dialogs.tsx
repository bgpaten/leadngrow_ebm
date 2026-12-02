import { AnimatePresence, motion } from 'framer-motion'
import { useOffice, AGENT_SEEDS } from '../game/store'
import { hermesClient } from '../services/hermesClient'
import { officeClient, type MarginResult } from '../services/officeClient'
import { ApprovalDialog } from './dialogs/Approval'
import { DataCenterDialog } from './dialogs/DataCenter'
import { CalendarDialog } from './dialogs/Calendar'
import { WarRoomDialog } from './dialogs/WarRoom'
import { CharacterDialog } from './dialogs/Character'
import { TriggerDialog } from './dialogs/Triggers'
import { IntelDialog } from './dialogs/Intel'
import { ProgramPlanDialog } from './dialogs/ProgramPlan'
import { BroadcastStudio } from './dialogs/BroadcastStudio'
import { DesignStudioDialog } from './dialogs/DesignStudio'
import { RegionReportDialog } from './dialogs/RegionReport'
import { RoadmapDialog } from './dialogs/Roadmap'
import { TeamChatDialog } from './dialogs/TeamChat'
import { ResetDemoDialog } from './dialogs/ResetDemo'
import { SettingsDialog } from './dialogs/Settings'
import { AutoScheduleDialog } from './dialogs/AutoSchedule'
import { StrategyBoard } from './dialogs/StrategyBoard'
import { OFFICE_MODE } from '../services/officeClient'
import type { CampaignDraft, ScrapeFinding, PdcaResult } from './types'
import { cn } from '@/lib/utils'
import { useState } from 'react'

export function Dialogs() {
  const dialog = useOffice(s => s.dialog)
  const setDialog = useOffice(s => s.setDialog)
  const close = () => setDialog({ kind: null })
  const oldWaiting = useOffice(s => s.campaigns.some(c => c.status === 'PAUSED_FOR_HUMAN_VALIDATION'))

  return (
    <AnimatePresence>
      {dialog.kind && (
        <motion.div className="dialog-backdrop"
          initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }}
          onClick={close}>
          <motion.div className={cn('dialog-frame pixel-frame', ['data-api', 'data-log', 'radar', 'warroom', 'approval', 'trigger', 'intel', 'region-report', 'roadmap', 'team-chat', 'settings', ...(OFFICE_MODE === 'bridge' ? ['strategy', 'plan-queue', 'design', 'broadcast', 'calendar'] : [])].includes(dialog.kind ?? '') && 'wide')}
            initial={{ scale: 0.9, y: 20, opacity: 0 }} animate={{ scale: 1, y: 0, opacity: 1 }} exit={{ scale: 0.92, y: 10, opacity: 0 }}
            transition={{ type: 'spring', stiffness: 320, damping: 26 }}
            onClick={e => e.stopPropagation()}>
            <button className="dialog-close" onClick={close} aria-label="Tutup">✕</button>
            {/* M8: the Bos desk holds the region reports (Laporan Wilayah); the old per-campaign signature sheet is
                only shown when an old-flow campaign is really waiting, or outside the bridge */}
            {dialog.kind === 'approval' && (OFFICE_MODE === 'bridge' && !oldWaiting
              ? <RegionReportDialog />
              : <ApprovalDialog campaignId={dialog.campaignId} onClose={close} />)}
            {dialog.kind === 'character' && <CharacterDialog agentId={dialog.agentId!} />}
            {dialog.kind === 'data-api' && <DataCenterDialog initialTab={dialog.tab ?? 'api'} />}
            {dialog.kind === 'data-log' && <DataCenterDialog initialTab="log" />}
            {dialog.kind === 'calendar' && (OFFICE_MODE === 'bridge' ? <RoadmapDialog /> : <CalendarDialog />)}
            {dialog.kind === 'roadmap' && <RoadmapDialog />}
            {dialog.kind === 'team-chat' && <TeamChatDialog />}
            {dialog.kind === 'reset' && <ResetDemoDialog />}
            {dialog.kind === 'settings' && <SettingsDialog />}
            {dialog.kind === 'strategy' && <StrategyDialog />}
            {dialog.kind === 'design' && <DesignStudioDialog />}
            {dialog.kind === 'plan-queue' && (OFFICE_MODE === 'bridge' ? <RegionReportDialog /> : <ApprovalDialog campaignId={dialog.campaignId} onClose={close} />)}
            {dialog.kind === 'region-report' && <RegionReportDialog casefileId={dialog.casefileId} />}
            {dialog.kind === 'margin' && <MarginDialog />}
            {dialog.kind === 'intel' && <IntelDialog />}
            {dialog.kind === 'broadcast' && <BroadcastDialog />}
            {(dialog.kind === 'radar' || dialog.kind === 'warroom') && (OFFICE_MODE === 'bridge' ? <StrategyBoard initial="program" /> : <WarRoomDialog />)}
            {dialog.kind === 'trigger' && (OFFICE_MODE === 'bridge' ? <AutoScheduleDialog /> : <TriggerDialog />)}
          </motion.div>
        </motion.div>
      )}
    </AnimatePresence>
  )
}

function DialogTitle({ children, icon }: { children: React.ReactNode; icon: string }) {
  return <h2 className="dialog-title"><span>{icon}</span> {children}</h2>
}

/* ---------------- Strategy board ---------------- */
function StrategyDialog() {
  const view = useOffice(s => s.dialog.view)
  if (OFFICE_MODE === 'bridge') return <StrategyBoard initial={view === 'problems' ? 'sinyal' : 'kerja'} />
  return <ManualCampaignForm />
}

function ManualCampaignForm({ embedded = false }: { embedded?: boolean }) {
  const set = useOffice(s => s.setDialog)
  const addTerminal = useOffice(s => s.addTerminal)
  const [title, setTitle] = useState('Kampanye Reaktivasi Bulanan')
  const [objective, setObjective] = useState<'acquisition' | 'bonding' | 'reactivation'>('reactivation')
  const [scheduleType, setScheduleType] = useState<'annual' | 'incidental'>('incidental')
  const [discount, setDiscount] = useState(25)
  const [running, setRunning] = useState(false)

  const generate = async () => {
    if (!title.trim()) return
    setRunning(true)
    try {
      set({ kind: null })
      await officeClient.createCampaign({ title, objective, scheduleType, discountPct: discount, dataSources: [] })
    } catch (e) {
      addTerminal(`generate_campaign gagal: ${(e as Error).message}`, 'err')
    } finally { setRunning(false) }
  }

  return <div className={embedded ? '' : 'dialog-body'}>{!embedded && <DialogTitle icon="📋">PAPAN TULIS STRATEGI · Tahap 3-4</DialogTitle>}
    <p>Tujuan program (pilih stiker):</p>
    <div className="sticker-row">
      {(['acquisition', 'bonding', 'reactivation'] as const).map(o => <button key={o}
        className={cn('sticker', objective === o && 'active')} onClick={() => setObjective(o)}>
        {o === 'acquisition' ? '🎯 Akuisisi' : o === 'bonding' ? '🤝 Bonding' : '🔄 Reaktivasi'}</button>)}
    </div>
    <div className="form-grid mt-2">
      <input className="pixel-input" placeholder="Nama kampanye" value={title} onChange={e => setTitle(e.target.value)} />
      <select className="pixel-input" value={scheduleType} onChange={e => setScheduleType(e.target.value as any)}>
        <option value="annual">Jadwal tahunan</option><option value="incidental">Insidental</option>
      </select>
      <label className="slider-label">Diskon: <b>{discount}%</b>
        <input className="pixel-range" type="range" min="0" max="60" value={discount} onChange={e => setDiscount(+e.target.value)} /></label>
    </div>
    <div className="mt-2 flex gap-2">
      <button className="pixel-btn" onClick={() => set({ kind: 'calendar' })}>📅 Lihat Kalender</button>
      <button className="pixel-btn primary" disabled={running || !title.trim()} onClick={generate}>
        {running ? '⏳ Agent bekerja…' : '🚀 Generate & Jalankan (Tahap 3→9)'}</button>
    </div>
  </div>
}

/* ---------------- Margin gauge ---------------- */
function MarginDialog() {
  const [disc, setDisc] = useState(25)
  const [res, setRes] = useState<MarginResult | null>(null)
  const [checked, setChecked] = useState(0)
  const check = async () => { setChecked(disc); setRes(await officeClient.calcMargin(disc)) }
  return <div className="dialog-body"><DialogTitle icon="💰">METERAN MARGIN · Tahap 5</DialogTitle>
    <div className="gauge">
      <div className="gauge-face"><div className="gauge-needle" style={{ transform: `rotate(${-60 + disc * 3.6}deg)` }} /></div>
      <div className="gauge-labels"><span>0%</span><span className="limit">BATAS 30%</span><span>100%</span></div>
    </div>
    <label className="slider-label">Diskon: <b className={cn(disc > 30 && 'text-red-400')}>{disc}%</b></label>
    <input className="pixel-range" type="range" min="0" max="60" value={disc} onChange={e => setDisc(+e.target.value)} />
    <button className="pixel-btn primary" onClick={check}>Cek Kelayakan</button>
    {res && <div className={cn('gauge-result', res.valid ? 'ok' : 'bad')}>
      {res.valid ? `✅ LOLOS · net margin ${res.netMarginPct}% (target ~20%)`
        : `❌ DITOLAK · ${res.reason ?? (checked > 30 ? `diskon ${checked}% > 30%` : `net margin ${res.netMarginPct}% di bawah target`)}`}
      {res.sampleData && <small className="muted"> · dihitung atas inventori sampel</small>}
    </div>}
    <small className="muted">Hasil dari tool Hermes <code>calc_margin</code> · batas diskon ≤30%, target net margin ~20%.</small>
  </div>
}

/* ---------------- Broadcast ---------------- */
function BroadcastDialog() {
  if (OFFICE_MODE === 'bridge') return <BroadcastStudio />
  return <div className="dialog-body"><DialogTitle icon="📣">STUDIO SIARAN · Tahap 8</DialogTitle>
    <div className="channel-row">
      {['Facebook','Instagram','TikTok','WhatsApp'].map(c => <div key={c} className="channel-card">📶 {c}</div>)}
    </div>
    <p>Saat publish, konten terbang keluar dari antena sebagai partikel ✨</p>
  </div>
}
