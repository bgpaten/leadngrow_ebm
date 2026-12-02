import { useState } from 'react'
import { useOffice } from '../store'
import { officeClient } from '@/services/officeClient'
import { cn } from '@/lib/utils'
import { ProgramBoard } from './ProgramExecution'
import { Settings } from './ProblemsPanel'

/**
 * Papan Strategi (M8): what the team is doing, in three calm views.
 *   Sedang disusun   region reports on their way to the Bos (Data → Scout → Strategi + Finance → Desainer)
 *   Program berjalan programs the Bos ACC'd: tasks, progress, update proposals (also opened from the Radar room)
 *   Sinyal           what Data flagged, per region, read-only — decisions happen in the Baki Bos
 *   Atur             thresholds and assumptions (Bos)
 * The pre-M8 views (Rencana Program M6, antrean kampanye, PDCA, kampanye manual) are no longer shown.
 */

/** resto-level signals: programmed only when the Bos asks in Tanya Tim */
const OPS = ['resto_sakit', 'stok_menumpuk', 'target_bulanan']
const SEV: Record<string, string> = { tinggi: 'Tinggi', sedang: 'Sedang', rendah: 'Rendah', info: 'Info' }
const STEP = ['data', 'scout', 'strategi', 'kalkulus', 'desainer']
const STEP_LABEL: Record<string, string> = { data: 'Data', kalender: 'Kalender', scout: 'Scout', strategi: 'Strategi', kalkulus: 'Finance', desainer: 'Desainer' }

export function StrategyBoard({ initial = 'kerja' }: { initial?: 'kerja' | 'program' | 'sinyal' | 'atur' }) {
  const [tab, setTab] = useState(initial)
  const cfs = useOffice(s => s.casefiles?.casefiles ?? [])
  const live = useOffice(s => (s.programs?.programs ?? []).filter(p => ['dipilih', 'berjalan', 'melenceng'].includes(p.status)).length)
  const signals = useOffice(s => (s.analyst?.problems ?? []).filter(p => p.status === 'aktif' && p.severity !== 'info').length)
  const isBos = useOffice(s => !s.session.authEnabled || s.session.user?.role === 'bos')
  const open = cfs.filter(c => c.status !== 'selesai')
  return (
    <div className="dialog-body">
      <h2 className="dialog-title">Papan Strategi</h2>
      <p className="dialog-lead">Apa yang sedang dikerjakan tim. Keputusan tetap di Baki Bos; di sini Anda melihat prosesnya.</p>
      <div className="pixel-tabs">
        <button className={cn(tab === 'kerja' && 'active')} onClick={() => setTab('kerja')}>Sedang disusun{open.length ? ` (${open.length})` : ''}</button>
        <button className={cn(tab === 'program' && 'active')} onClick={() => setTab('program')}>Program berjalan{live ? ` (${live})` : ''}</button>
        <button className={cn(tab === 'sinyal' && 'active')} onClick={() => setTab('sinyal')}>Sinyal dari Data{signals ? ` (${signals})` : ''}</button>
        {isBos && <button className={cn(tab === 'atur' && 'active')} onClick={() => setTab('atur')}>Atur</button>}
      </div>
      {tab === 'kerja' && <InProgress />}
      {tab === 'program' && <ProgramBoard />}
      {tab === 'sinyal' && <Signals />}
      {tab === 'atur' && <><FocusSetting /><Settings isBos={isBos} /></>}
    </div>
  )
}

/** Fokus pengajuan: while resto data is thin, only promo programs per region are proposed. */
function FocusSetting() {
  const focus = useOffice(s => s.casefiles?.focus ?? 'promo')
  const [busy, setBusy] = useState(false)
  const [msg, setMsg] = useState('')
  const pick = (f: 'promo' | 'semua') => {
    if (f === focus) return
    setBusy(true); setMsg('')
    officeClient.setCasefileFocus(f).then(() => setMsg(f === 'promo' ? 'Draf di luar promo ditarik dari Baki Bos; tim menyusun ulang.' : 'Tim akan ikut mengajukan program operasional.'))
      .catch(e => setMsg((e as Error).message)).finally(() => setBusy(false))
  }
  return (
    <div className="card">
      <h4>Program apa yang diajukan ke Bos?</h4>
      <div className="reset-levels">
        <button className={cn('reset-level', focus === 'promo' && 'on')} disabled={busy} onClick={() => pick('promo')}>
          <b>Promo per wilayah</b><span>Otomatis: program promo tiap wilayah dan momen kalender. Resto sakit, stok, dan target per resto hanya diprogramkan bila Anda memintanya di Tanya Tim.</span>
          <small>Disarankan selama data resto belum lengkap</small></button>
        <button className={cn('reset-level', focus === 'semua' && 'on')} disabled={busy} onClick={() => pick('semua')}>
          <b>Semua jenis program</b><span>Termasuk program per resto: resto sakit, efisiensi biaya, kontrol bahan, stok menumpuk.</span>
          <small>Pakai setelah data PnL & stok resto lengkap</small></button>
      </div>
      {msg && <p className="muted">{msg}</p>}
    </div>
  )
}

function InProgress() {
  const cfs = useOffice(s => (s.casefiles?.casefiles ?? []).filter(c => c.status !== 'selesai'))
  const setDialog = useOffice(s => s.setDialog)
  if (!cfs.length) return <p className="empty-note">Tidak ada laporan yang sedang disusun. Tim mulai bekerja saat data baru masuk, saat momen kalender mendekat, atau dari Tanya Tim.</p>
  return (
    <>
      {cfs.map(c => {
        const done = new Set(c.steps.map(s => s.agent))
        const last = c.steps[c.steps.length - 1]
        return (
          <div key={c.id} className="card">
            <div className="card-row">
              <div className="grow">
                <h4>{c.region}</h4>
                <span className="muted">{c.status === 'menunggu_bos' ? `${c.waiting} program menunggu keputusan Anda` : last ? `${STEP_LABEL[last.agent] ?? last.agent}: ${last.text}` : 'Dimulai…'}</span>
              </div>
              <ol className="rr-journey">
                {[...STEP, 'bos'].map(a => <li key={a} className={cn((a === 'bos' ? c.status === 'menunggu_bos' : done.has(a) || (a === 'data' && done.has('kalender'))) && 'ok')}>
                  {a === 'bos' ? 'Bos' : STEP_LABEL[a]}</li>)}
              </ol>
              {c.status === 'menunggu_bos' && <button className="pixel-btn small primary" onClick={() => setDialog({ kind: 'region-report', casefileId: c.id })}>Buka laporan</button>}
            </div>
            <details className="rr-more">
              <summary>{c.signals.length} sinyal · {c.programs.length} program</summary>
              <ul className="rr-plain">{c.signals.map(s => <li key={s.id}>{s.title}</li>)}</ul>
            </details>
          </div>
        )
      })}
    </>
  )
}

function Signals() {
  const probs = useOffice(s => (s.analyst?.problems ?? []).filter(p => p.status === 'aktif' && p.severity !== 'info'))
  const [region, setRegion] = useState('')
  const regions = Array.from(new Set(probs.map(p => p.region ?? 'Tanpa wilayah'))).sort()
  const reg = region || regions[0] || ''
  const list = probs.filter(p => (p.region ?? 'Tanpa wilayah') === reg)
    .sort((a, b) => ['tinggi', 'sedang', 'rendah'].indexOf(a.severity) - ['tinggi', 'sedang', 'rendah'].indexOf(b.severity))
  if (!probs.length) return <p className="empty-note">Belum ada sinyal. Data menandai sinyal setelah data penjualan, PnL, atau stok masuk.</p>
  return (
    <>
      <p className="muted">Yang ditandai Data dari arsip. Sinyal promo per wilayah dan momen kalender otomatis jadi laporan wilayah; resto sakit,
        stok, dan target per resto hanya diprogramkan bila Anda memintanya (tombol "Minta program" atau Tanya Tim).</p>
      <div className="pixel-tabs">{regions.map(r => (
        <button key={r} className={cn(reg === r && 'active')} onClick={() => setRegion(r)}>{r} ({probs.filter(p => (p.region ?? 'Tanpa wilayah') === r).length})</button>))}</div>
      <ul className="rr-signals">
        {list.slice(0, 60).map(p => (
          <li key={p.id}><span className={cn('rr-dot', p.severity)} title={SEV[p.severity]} />{p.title}
            <small>{p.summary}{OPS.includes(p.kind) && <> · <button className="pixel-btn small ghost" onClick={() => {
              useOffice.setState({ chatDraft: `@strategi @finance tolong susun program untuk ${p.title}` })
              useOffice.getState().setDialog({ kind: 'team-chat' })
            }}>Minta program</button></>}</small></li>
        ))}
      </ul>
      {list.length > 60 && <p className="muted">… dan {list.length - 60} sinyal lain.</p>}
    </>
  )
}
