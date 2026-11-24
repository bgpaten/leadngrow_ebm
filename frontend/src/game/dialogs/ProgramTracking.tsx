import { useState } from 'react'
import { useOffice } from '../store'
import { officeClient } from '@/services/officeClient'
import type { ProgramItem } from '../types'
import { cn } from '@/lib/utils'

/** M7f · Pengawalan program terpilih: progres vs tujuan, usulan pembaruan, pola program yang berhasil. */

const ST: Record<string, string> = { dipilih: 'sev-low', berjalan: 'badge-warning', melenceng: 'badge-error', tercapai: 'badge-success', 'tidak tercapai': 'badge-error' }
const TRACKED = ['dipilih', 'berjalan', 'melenceng', 'tercapai', 'tidak tercapai']
const fmt = (v: number | null | undefined, unit?: string) => (v == null ? '—' : unit === '%' ? `${v}%` : `Rp${Math.round(v).toLocaleString('id-ID')}`)

export function TrackingBar({ p }: { p: ProgramItem }) {
  const t = p.tracking
  if (!t) return p.status === 'dipilih' ? <small className="muted">Dimulai {p.start}; dipantau otomatis begitu datanya masuk.</small> : null
  const pct = Math.max(0, Math.min(100, t.progressPct ?? 0))
  return (
    <div className="track">
      <div className="track-bar"><span className={cn(p.status === 'melenceng' && 'bad', p.status === 'tercapai' && 'ok')} style={{ width: `${pct}%` }} /></div>
      <small className="muted">
        {t.progressPct != null ? `progres ${t.progressPct}%` : ''}{t.actual != null ? ` · sekarang ${fmt(t.actual, t.unit)}` : ''}
        {t.target != null ? ` · tujuan ${fmt(t.target, t.unit)}` : ''}{t.dataTo ? ` · data s.d. ${t.dataTo}` : ''}{t.note ? ` · ${t.note}` : ''}
      </small>
    </div>
  )
}

export function ProgramTracking() {
  const st = useOffice(s => s.programs)
  const isBos = useOffice(s => !s.session.authEnabled || s.session.user?.role === 'bos')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  if (!st) return null
  const running = st.programs.filter(p => TRACKED.includes(p.status))
  const open = (st.proposals ?? []).filter(p => p.status === 'open')
  const decide = (id: string, accept: boolean) => {
    setBusy(true); setError('')
    officeClient.decideProgramProposal(id, accept).catch(e => setError((e as Error).message)).finally(() => setBusy(false))
  }
  if (!running.length && !open.length && !(st.patterns ?? []).length) return null
  return (
    <div className="tracking-block">
      {open.length > 0 && (
        <>
          <h4 className="section-title">Usulan pembaruan program ({open.length})</h4>
          <div className="prop-list">{open.map(p => (
            <div key={p.id} className="prop">
              <div><b>{p.id}</b> <span className="badge badge-warning">{p.reason}</span> {p.text}</div>
              <div className="flex gap-2">
                <button className="pixel-btn small primary" disabled={!isBos || busy || p.action === 'susun_ulang'} onClick={() => decide(p.id, true)}>✓ Terima</button>
                <button className="pixel-btn small" disabled={!isBos || busy} onClick={() => decide(p.id, false)}>✕ Tolak</button>
              </div>
            </div>))}</div>
        </>
      )}
      {error && <p className="text-red-400">⚠ {error}</p>}
      {running.length > 0 && (
        <>
          <h4 className="section-title">Program terpilih & pengawalannya ({running.length})</h4>
          <div className="run-list">{running.map(p => (
            <div key={p.id} className="run-row">
              <div className="flex items-center gap-2"><span className={cn('badge', ST[p.status])}>{p.status}</span><b>{p.title}</b>
                <small className="muted push-right">{p.start} – {p.end} · {p.goal.text}</small></div>
              <TrackingBar p={p} />
            </div>))}</div>
        </>
      )}
      {(st.patterns ?? []).length > 0 && (
        <details><summary>Pola program yang berhasil ({st.patterns!.length}) — dipakai menggantikan asumsi</summary>
          <table className="plan-table"><thead><tr><th>Program</th><th>Jenis</th><th>Wilayah</th><th>Kenaikan nyata</th><th>Biaya</th><th>Kambuh</th></tr></thead>
            <tbody>{st.patterns!.map(x => (
              <tr key={x.id}><td>{x.title}</td><td>{x.kindLabel}</td><td>{x.region ?? '—'}</td><td>{x.upliftPct != null ? `${x.upliftPct}%` : '—'}</td>
                <td>{fmt(x.cost)}</td><td>{x.relapses}</td></tr>))}</tbody></table>
        </details>
      )}
    </div>
  )
}
