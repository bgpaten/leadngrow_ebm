import { useState } from 'react'
import { useOffice, AGENT_SEEDS } from '../store'
import { officeClient } from '@/services/officeClient'
import type { ProgramItem } from '../types'
import { cn } from '@/lib/utils'
import { TrackingBar } from './ProgramTracking'

/** After the Bos picks a program: the agents' preparation (tasks, budget, brief, team message) and its follow-up. */

const rp = (v: number | null | undefined) => (v == null ? '—' : `Rp${Math.round(v).toLocaleString('id-ID')}`)
const ST: Record<string, string> = { dipilih: 'sev-low', berjalan: 'badge-warning', melenceng: 'badge-error', tercapai: 'badge-success', 'tidak tercapai': 'badge-error' }
const ORDER = ['strategi', 'kalender', 'kalkulus', 'desainer', 'poster', 'pemantau']
const LABEL: Record<string, string> = { strategi: 'Rencana kerja', kalender: 'Jadwal', kalkulus: 'Anggaran', desainer: 'Materi desain', poster: 'Siaran & pesan', pemantau: 'Pengawalan' }
const seed = (id: string) => AGENT_SEEDS.find(a => a.id === id)
const fmtD = (d: string) => new Date(d + 'T00:00:00').toLocaleDateString('id-ID', { day: 'numeric', month: 'short' })

/** Where a chosen program is in its life: preparing → ready (tasks open) → running → result. */
export function phaseOf(p: ProgramItem): { n: number; text: string } {
  const ex = p.execution
  const open = ex?.tasks?.filter(t => !t.done).length ?? 0
  if (p.status === 'tercapai' || p.status === 'tidak tercapai') return { n: 5, text: p.status }
  if (!ex) return { n: 1, text: 'belum disiapkan' }
  if (ex.status === 'menyiapkan') return { n: 2, text: 'agent menyiapkan…' }
  if (p.status === 'berjalan' || p.status === 'melenceng') return { n: 4, text: p.status === 'melenceng' ? 'melenceng — cek usulan' : `berjalan · ${open} tugas terbuka` }
  return { n: 3, text: open ? `siap · ${open} tugas terbuka` : 'siap · semua tugas selesai' }
}

export function ExecutionPanel({ p }: { p: ProgramItem }) {
  const isBos = useOffice(s => !s.session.authEnabled || s.session.user?.role === 'bos')
  const [busy, setBusy] = useState(false)
  const [copied, setCopied] = useState(false)
  const [error, setError] = useState('')
  const ex = p.execution
  const act = (fn: () => Promise<unknown>) => { setBusy(true); setError(''); fn().catch(e => setError((e as Error).message)).finally(() => setBusy(false)) }
  if (!ex) {
    return (
      <div className="exec-empty">
        <span>Program ini belum disiapkan agent.</span>
        <button className="pixel-btn small primary" disabled={!isBos || busy} onClick={() => act(() => officeClient.prepareProgram(p.id))}>▶ Siapkan eksekusi</button>
        {error && <small className="text-red-400">⚠ {error}</small>}
      </div>
    )
  }
  const done = new Map(ex.steps.map(s => [s.agent, s]))
  const working = ex.status === 'menyiapkan' ? ORDER.find(a => !done.has(a)) : undefined
  const tasks = ex.tasks ?? []
  const left = tasks.filter(t => !t.done).length
  const copy = () => { void navigator.clipboard?.writeText(ex.message ?? '').then(() => { setCopied(true); setTimeout(() => setCopied(false), 2000) }) }
  return (
    <div className="exec">
      <ol className="exec-steps">{ORDER.map(a => {
        const s = done.get(a)
        const sd = seed(a)
        return (
          <li key={a} className={cn(s && !s.skipped && 'ok', s?.skipped && 'skip', working === a && 'now')} title={s?.text ?? ''}>
            <span className="exec-glyph" style={{ background: sd?.color }}>{sd?.glyph}</span>
            <span><b>{LABEL[a]}</b><small>{working === a ? `${sd?.name} sedang bekerja…` : s ? (s.skipped ? 'tidak perlu' : s.text) : 'menunggu'}</small></span>
          </li>)
      })}</ol>
      {tasks.length > 0 && (
        <div className="exec-section">
          <h5>Tugas di lapangan <small className="muted">{tasks.length - left}/{tasks.length} selesai — centang begitu dikerjakan</small></h5>
          <div className="track-bar"><span className={cn(!left && 'ok')} style={{ width: `${tasks.length ? (tasks.length - left) / tasks.length * 100 : 0}%` }} /></div>
          <ul className="task-list">{tasks.map(t => (
            <li key={t.id} className={cn(t.done && 'done')}>
              <label><input type="checkbox" checked={t.done} disabled={!isBos || busy} onChange={e => act(() => officeClient.setProgramTask(p.id, t.id, e.target.checked))} />
                <span>{t.text}</span></label>
              <small className="muted">{t.pic} · {t.step} · {fmtD(t.due)}{t.done && t.doneBy ? ` · ✓ ${t.doneBy}` : ''}</small>
            </li>))}</ul>
        </div>
      )}
      {!p.materials && ex.status === 'siap' && (
        <div className="exec-empty"><span>Materi desain belum dibuat untuk program ini.</span>
          <button className="pixel-btn small primary" disabled={!isBos || busy} onClick={() => act(() => officeClient.regenMaterials(p.id))}>🎨 Buat materi desain</button></div>
      )}
      {p.materials?.status === 'tidak_perlu' && <small className="muted">🎨 {p.materials.note}</small>}
      {p.materials?.assets && p.materials.assets.length > 0 && (
        <div className="exec-section">
          <h5>Materi desain <small className="muted">{p.materials.picture} · {p.materials.style}</small></h5>
          <div className="mat-strip">{p.materials.assets.map(a => (
            <a key={a.id} href={a.url} target="_blank" rel="noreferrer" title={a.label}><img src={a.url} alt={a.label} /></a>))}</div>
          <div className="flex gap-2">
            <button className="pixel-btn small" onClick={() => useOffice.setState({ dialog: { kind: 'broadcast' } })}>📣 Buka Studio Siaran (posting)</button>
            <button className="pixel-btn small" onClick={() => useOffice.setState({ dialog: { kind: 'design' } })}>🎨 Studio Desain (cetak)</button>
          </div>
        </div>
      )}
      <div className="exec-grid">
        {ex.message && (
          <div className="exec-section">
            <h5>Pesan untuk tim <button className="pixel-btn small" onClick={copy}>{copied ? '✓ tersalin' : '⧉ Salin'}</button></h5>
            <pre className="exec-msg">{ex.message}</pre>
            <small className="muted">Tempel ke WhatsApp ACM/SPV. Sistem tidak mengirim pesan sendiri.</small>
          </div>
        )}
        <div className="exec-side">
          {ex.budget && (
            <div className="exec-section">
              <h5>Anggaran</h5>
              <b>{rp(ex.budget.total)}</b> <small className="muted">{ex.budget.note}</small>
              {ex.budget.items.length > 0 && <ul className="plan-notes">{ex.budget.items.map((c, i) => <li key={i}>{c.item} × {c.qty} = {rp(c.total)}</li>)}</ul>}
              <small className="muted">Manfaat {rp(ex.budget.benefit)} · bersih {rp(ex.budget.net)}{ex.budget.breakEvenDays != null ? ` · balik modal ${ex.budget.breakEvenDays} hari` : ''}</small>
            </div>
          )}
          {ex.brief && (
            <div className="exec-section">
              <h5>Brief materi <small className="muted">jadi sebelum {fmtD(ex.brief.deadline)}</small></h5>
              <div><b>{ex.brief.headline}</b>{ex.brief.where ? ` · ${ex.brief.where}` : ''} · {ex.brief.period}</div>
              <small>{ex.brief.message}</small>
              <ul className="plan-notes">{ex.brief.formats.map(f => <li key={f}>{f}</li>)}</ul>
              <small className="muted">{ex.brief.note}</small>
            </div>
          )}
          {ex.monitor && (
            <div className="exec-section">
              <h5>Pengawalan</h5>
              <small>{ex.monitor.text} Cek pertama {fmtD(ex.monitor.firstCheck)}.</small>
            </div>
          )}
        </div>
      </div>
      {error && <p className="text-red-400">⚠ {error}</p>}
    </div>
  )
}

/** Tab "Program berjalan": every chosen program as a row you open, with the update proposals on top. */
export function ProgramBoard() {
  const st = useOffice(s => s.programs)
  const isBos = useOffice(s => !s.session.authEnabled || s.session.user?.role === 'bos')
  const [openId, setOpenId] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  if (!st) return null
  const chosen = st.programs.filter(p => ['dipilih', 'berjalan', 'melenceng', 'tercapai', 'tidak tercapai'].includes(p.status))
    .sort((a, b) => phaseOf(a).n - phaseOf(b).n || a.start.localeCompare(b.start))
  const props = (st.proposals ?? []).filter(p => p.status === 'open')
  const cur = openId ?? chosen.find(p => phaseOf(p).n < 5)?.id ?? null
  return (
    <div className="program-board">
      {props.length > 0 && (
        <div className="exec-section warn">
          <h5>⚠ Usulan pembaruan menunggu Bos ({props.length})</h5>
          {props.map(x => (
            <div key={x.id} className="prop"><span><span className="badge badge-warning">{x.reason}</span> {x.text}</span>
              <span className="flex gap-2">
                <button className="pixel-btn small primary" disabled={!isBos || busy || x.action === 'susun_ulang'} onClick={() => { setBusy(true); officeClient.decideProgramProposal(x.id, true).finally(() => setBusy(false)) }}>✓ Terima</button>
                <button className="pixel-btn small" disabled={!isBos || busy} onClick={() => { setBusy(true); officeClient.decideProgramProposal(x.id, false).finally(() => setBusy(false)) }}>✕ Tolak</button>
              </span></div>))}
        </div>
      )}
      {chosen.length === 0 && <p className="empty-note">Belum ada program berjalan. Program muncul di sini setelah Anda ACC di Baki Bos; tim langsung menyiapkan tugas dan materinya.</p>}
      {chosen.map(p => {
        const ph = phaseOf(p)
        return (
          <div key={p.id} className={cn('run-card', cur === p.id && 'open')}>
            <button className="run-head" onClick={() => setOpenId(cur === p.id ? '' : p.id)}>
              <span className={cn('badge', ST[p.status])}>{p.status}</span>
              <b>{p.title}</b>
              <small className="muted">{p.problemTitle}</small>
              <span className="phase-dots" title={ph.text}>{[1, 2, 3, 4, 5].map(n => <i key={n} className={cn(n <= ph.n && 'on')} />)}</span>
              <small className="push-right">{ph.text} · {fmtD(p.start)} – {fmtD(p.end)}</small>
            </button>
            {cur === p.id && (
              <div className="run-body">
                <div><b>Tujuan:</b> {p.goal.text}</div>
                <TrackingBar p={p} />
                <ExecutionPanel p={p} />
              </div>
            )}
          </div>)
      })}
      {(st.patterns ?? []).length > 0 && (
        <details><summary>Pola program yang berhasil ({st.patterns!.length}) — dipakai menggantikan asumsi</summary>
          <table className="plan-table"><thead><tr><th>Program</th><th>Jenis</th><th>Wilayah</th><th>Kenaikan nyata</th><th>Biaya</th><th>Kambuh</th></tr></thead>
            <tbody>{st.patterns!.map(x => (
              <tr key={x.id}><td>{x.title}</td><td>{x.kindLabel}</td><td>{x.region ?? '—'}</td><td>{x.upliftPct != null ? `${x.upliftPct}%` : '—'}</td>
                <td>{rp(x.cost)}</td><td>{x.relapses}</td></tr>))}</tbody></table>
        </details>
      )}
    </div>
  )
}
