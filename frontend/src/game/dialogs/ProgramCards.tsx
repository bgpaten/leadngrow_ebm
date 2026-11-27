import { useState } from 'react'
import { useOffice } from '../store'
import { officeClient } from '@/services/officeClient'
import type { ProgramItem } from '../types'
import { cn } from '@/lib/utils'
import { FindingsTable } from './CompetitorPanel'
import { DataGaps } from './ProblemsPanel'
import { TrackingBar } from './ProgramTracking'
import { phaseOf } from './ProgramExecution'

/** M7c · Program alternatives for one problem: goal, actions, cost, projection, feasibility, sources. */

const rp = (v: number | null | undefined) => (v == null ? '—' : `Rp${Math.round(v).toLocaleString('id-ID')}`)
const ST: Record<string, string> = { berjalan: 'badge-warning', melenceng: 'badge-error', tercapai: 'badge-success', 'tidak tercapai': 'badge-error', usulan: 'badge-warning', dipilih: 'badge-success', 'tidak dipilih': 'sev-info', ditolak: 'badge-error', kedaluwarsa: 'sev-info' }
const srcCls = (s: string) => (s.startsWith('arsip') ? 'src-arsip' : s.startsWith('pola') ? 'src-pola' : s.startsWith('diubah') ? 'src-bos' : 'src-asumsi')

/** problemId -> its programs, built once per programs list (not once per card on every store change). */
const BY_PROBLEM = new WeakMap<ProgramItem[], Map<string, ProgramItem[]>>()
const NONE: ProgramItem[] = []
export function programsOf(all: ProgramItem[] | undefined, problemId: string): ProgramItem[] {
  if (!all) return NONE
  let idx = BY_PROBLEM.get(all)
  if (!idx) {
    idx = new Map()
    for (const p of all) {
      const l = idx.get(p.problemId)
      if (l) l.push(p); else idx.set(p.problemId, [p])
    }
    BY_PROBLEM.set(all, idx)
  }
  return idx.get(problemId) ?? NONE
}

export function ProgramsForProblem({ problemId, defaultOpen = false }: { problemId: string; defaultOpen?: boolean }) {
  const progs = useOffice(s => programsOf(s.programs?.programs, problemId))   // stable reference -> no re-render
  const chosen = progs.find(p => ['dipilih', 'berjalan', 'melenceng', 'tercapai'].includes(p.status))
  const [open, setOpen] = useState(defaultOpen && !chosen)                   // cards are drawn only when opened
  if (progs.length === 0) return null
  return (
    <>
    {chosen && (
      <div className="chosen-banner">
        <span>✓ Program dipilih: <b>{chosen.title}</b> — {phaseOf(chosen).text}</span>
        <button className="pixel-btn small primary" onClick={() => useOffice.setState({ analisTab: 'program' })}>Lihat persiapan & tugas →</button>
      </div>
    )}
    <details className="program-block" open={open} onToggle={e => setOpen((e.target as HTMLDetailsElement).open)}>
      <summary>{chosen ? `Lihat semua alternatif (${progs.length})` : `Usulan program (${progs.length} alternatif) — bandingkan lalu pilih satu`}</summary>
      {open && <div className="program-grid">{progs.map(p => <ProgramCard key={p.id} p={p} />)}</div>}
    </details>
    </>
  )
}

function ProgramCard({ p }: { p: ProgramItem }) {
  const isBos = useOffice(s => !s.session.authEnabled || s.session.user?.role === 'bos')
  const [notes, setNotes] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const pr = p.projection
  const decide = (d: 'choose' | 'reject') => {
    setBusy(true); setError('')
    officeClient.decideProgram(p.id, d, notes)
      .then(() => { if (d === 'choose') useOffice.setState({ analisTab: 'program' }) })   // next step: the agents prepare it
      .catch(e => setError((e as Error).message)).finally(() => setBusy(false))
  }
  return (
    <div className={cn('program-card', !p.feasible && 'risky', p.status === 'dipilih' && 'chosen')}>
      <header>
        <span className="rank">#{p.rank}</span><b>{p.kindLabel}</b>
        <span className={cn('badge push-right', ST[p.status])}>{p.status}</span>
      </header>
      <small className="muted">{p.start} – {p.end} ({p.durationDays} hari)</small>
      <div><b>Tujuan:</b> {p.goal.text}</div>
      {p.tracking && <TrackingBar p={p} />}
      <ul className="plan-notes">{p.actions.map((a, i) => <li key={i}>{a}</li>)}</ul>
      <div className="plan-insights">
        {pr.extraOmset > 0 && <div><small>Tambahan omset</small><b>{rp(pr.extraOmset)}</b><small>margin {pr.marginPct}%</small></div>}
        <div><small>Manfaat</small><b>{rp(pr.benefit)}</b><small>{pr.saving ? `hemat ${rp(pr.saving)}` : `laba kotor ${rp(pr.extraGrossProfit)}`}</small></div>
        <div><small>Biaya</small><b>{rp(p.cost.total)}</b><small>{p.cost.items.length} pos</small></div>
        <div><small>Bersih</small><b className={cn(pr.net < 0 ? 'neg' : 'pos')}>{rp(pr.net)}</b>
          <small>{pr.roiPct != null ? `ROI ${pr.roiPct}%` : ''}{pr.breakEvenDays != null ? ` · balik modal ${pr.breakEvenDays} hari` : ''}</small></div>
      </div>
      {p.flags.length > 0 && <p className="fin-warn">⚠ {p.flags.join(' · ')}</p>}
      {p.competitors && p.competitors.length > 0 && (
        <details><summary>Konteks kompetitor ({p.competitors.length})</summary><FindingsTable rows={p.competitors} /></details>
      )}
      <details><summary>Rincian biaya & asumsi</summary>
        {p.cost.items.length > 0 && (
          <table className="plan-table"><thead><tr><th>Pos biaya</th><th>Jml</th><th>Harga</th><th>Total</th><th>Sumber</th></tr></thead>
            <tbody>{p.cost.items.map((c, i) => <tr key={i}><td>{c.item}</td><td>{c.qty}</td><td>{rp(c.unitPrice)}</td><td>{rp(c.total)}</td>
              <td><span className={cn('src', srcCls(c.source))}>{c.source}</span></td></tr>)}</tbody></table>
        )}
        <ul className="plan-notes">{p.assumptions.map((a, i) => <li key={i}>{a.text} <span className={cn('src', srcCls(a.source))}>{a.source}</span></li>)}</ul>
      </details>
      {p.dataGaps && p.dataGaps.length > 0 && <DataGaps gaps={p.dataGaps} title="Angka asumsi — lebih tepat dengan data" />}
      {p.status === 'usulan' && (
        <div className="decide-row">
          <input className="pixel-input" placeholder="Catatan (opsional)" value={notes} disabled={!isBos} onChange={e => setNotes(e.target.value)} />
          <button className="pixel-btn small primary" disabled={!isBos || busy} onClick={() => decide('choose')}>✓ Pilih program ini</button>
          <button className="pixel-btn small" disabled={!isBos || busy} onClick={() => decide('reject')}>✕ Tolak</button>
        </div>
      )}
      <div className="report-links">
        <a className="pixel-btn small" href={`/bridge/reports/program/${encodeURIComponent(p.id)}.pdf`}>⬇ PDF</a>
        <a className="pixel-btn small" href={`/bridge/reports/program/${encodeURIComponent(p.id)}.xlsx`}>⬇ Excel</a>
        <small className="muted">formulir pengajuan program</small>
      </div>
      {p.decision && <small className="muted">{p.status} oleh {p.decision.by}{p.decision.notes ? ` — “${p.decision.notes}”` : ''}</small>}
      {error && <p className="text-red-400">⚠ {error}</p>}
    </div>
  )
}

export function ProgramParams() {
  const st = useOffice(s => s.programs)
  const isBos = useOffice(s => !s.session.authEnabled || s.session.user?.role === 'bos')
  const [draft, setDraft] = useState<Record<string, string>>({})
  const [busy, setBusy] = useState(false)
  if (!st) return null
  return (
    <details className="mt-2"><summary>Asumsi perhitungan program (dipakai bila data perusahaan belum ada)</summary>
      <p className="muted">Angka bertanda <span className="src src-arsip">arsip</span> diambil dari data perusahaan; <span className="src src-asumsi">asumsi</span> dari
        nilai di bawah ini. Setelah ada hasil program nyata (Pola), angka asumsi diganti hasil itu.</p>
      <div className="std-grid">
        {Object.entries(st.paramLabels).map(([k, label]) => (
          <label key={k}>{label}
            <input className="pixel-input" type="number" disabled={!isBos} value={draft[k] ?? String(st.params[k])} onChange={e => setDraft({ ...draft, [k]: e.target.value })} /></label>
        ))}
        <button className="pixel-btn small" disabled={!isBos || busy || !Object.keys(draft).length}
          onClick={() => { setBusy(true); officeClient.setProgramParams(Object.fromEntries(Object.entries(draft).map(([k, v]) => [k, Number(v)]))).finally(() => { setBusy(false); setDraft({}) }) }}>
          Simpan & hitung ulang</button>
      </div>
    </details>
  )
}
