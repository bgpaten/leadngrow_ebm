import { useState } from 'react'
import { useOffice } from '../store'
import { officeClient } from '@/services/officeClient'
import type { Casefile, ProgramItem } from '../types'
import { cn } from '@/lib/utils'

/**
 * M8 · Laporan Wilayah — what the Bos sees. One report per region, already researched, calculated and illustrated by
 * the team. Per program: ACC / Revisi (back to Strategi + Finance with a note) / Tolak. Kept calm on purpose: one
 * region at a time, numbers in plain words, details folded away.
 */

const rp = (v: number | null | undefined) => (v == null ? '—' : `Rp${Math.round(v).toLocaleString('id-ID')}`)
const tgl = (d: string) => new Date(d + 'T00:00:00').toLocaleDateString('id-ID', { day: 'numeric', month: 'short', year: 'numeric' })
const AGENT_LABEL: Record<string, string> = { data: 'Data', scout: 'Scout', strategi: 'Strategi', kalkulus: 'Finance', desainer: 'Desainer', bos: 'Bos' }
const DECIDED: Record<string, { text: string; cls: string }> = {
  dipilih: { text: 'Di-ACC', cls: 'ok' }, berjalan: { text: 'Berjalan', cls: 'ok' }, melenceng: { text: 'Melenceng', cls: 'warn' },
  tercapai: { text: 'Tercapai', cls: 'ok' }, 'tidak tercapai': { text: 'Tidak tercapai', cls: 'warn' },
  ditolak: { text: 'Ditolak', cls: 'muted' }, disusun: { text: 'Sedang direvisi tim', cls: 'busy' },
}

export function RegionReportDialog({ casefileId }: { casefileId?: string }) {
  const all = useOffice(s => s.casefiles?.casefiles ?? [])
  const open = all.filter(c => c.status !== 'selesai')
  const [pick, setPick] = useState<string | undefined>(casefileId)
  const cur = all.find(c => c.id === pick) ?? open.find(c => c.status === 'menunggu_bos') ?? open[0] ?? all[0]

  return (
    <div className="dialog-body rr">
      <h2 className="rr-title">Laporan Wilayah</h2>
      {open.length > 1 && (
        <nav className="rr-tabs">
          {open.map(c => (
            <button key={c.id} className={cn('rr-tab', c.id === cur?.id && 'active')} onClick={() => setPick(c.id)}>
              {c.region}{c.waiting > 0 && <span className="rr-count">{c.waiting}</span>}
            </button>
          ))}
        </nav>
      )}
      {!cur && <p className="rr-empty">Belum ada laporan. Tim akan menyusunnya begitu Data menandai sinyal di suatu wilayah.</p>}
      {cur && <Report cf={cur} />}
    </div>
  )
}

function Report({ cf }: { cf: Casefile }) {
  const preparing = cf.status !== 'menunggu_bos' && cf.status !== 'selesai'
  return (
    <article className="rr-report">
      <header className="rr-head">
        <div>
          <h3>{cf.region}</h3>
          <small className="muted">{cf.status === 'selesai' ? 'Semua program sudah diputuskan' : cf.stageLabel}
            {cf.submittedAt ? ` · diajukan ${new Date(cf.submittedAt * 1000).toLocaleString('id-ID', { dateStyle: 'medium', timeStyle: 'short' })}` : ''}</small>
        </div>
        <Journey cf={cf} />
      </header>

      {preparing && <p className="rr-note">Tim sedang menyusun laporan ini. Anda akan diberi tahu saat siap.</p>}

      {cf.summary && <p className="rr-summary">{cf.summary}</p>}
      {cf.signals.length > 0 && (
        <section className="rr-section">
          <h4>Yang ditemukan Data</h4>
          <ul className="rr-signals">
            {cf.signals.map(s => <li key={s.id}><span className={cn('rr-dot', s.severity)} />{s.title}<small>{s.summary}</small></li>)}
          </ul>
          {(cf.context?.length ?? 0) > 0 && (
            <details className="rr-more"><summary>Resto yang perlu dibantu ({cf.context!.length}) — sasaran promo, bukan program sendiri</summary>
              <p className="muted">Program untuk resto bermasalah hanya dibuat bila Anda memintanya lewat Tanya Tim.</p>
              <ul className="rr-plain">{cf.context!.map(s => (
                <li key={s.id}>{s.title} <small className="muted">— {s.summary}</small>{' '}
                  <button className="pixel-btn small ghost" onClick={() => {
                    useOffice.setState({ chatDraft: `@strategi @finance tolong susun program untuk ${s.title}` })
                    useOffice.getState().setDialog({ kind: 'team-chat' })
                  }}>Minta program</button></li>))}</ul>
            </details>
          )}
          {cf.watch.length > 0 && <small className="muted">{cf.watch.length} sinyal lain tetap dipantau Data dan masuk laporan berikutnya setelah laporan ini diputuskan.</small>}
        </section>
      )}

      <Context cf={cf} />

      {cf.programs.length > 0 && (
        <section className="rr-section">
          <h4>Program yang diajukan</h4>
          <div className="rr-programs">{cf.programs.map(p => <ProgramBlock key={p.id} p={p} cf={cf} />)}</div>
        </section>
      )}

      {cf.updates.length > 0 && <Updates cf={cf} />}

      {(cf.dataRequests?.length ?? 0) > 0 && (
        <details className="rr-section rr-fold">
          <summary>Data yang masih dibutuhkan tim ({cf.dataRequests!.length})</summary>
          <ul className="rr-plain">{cf.dataRequests!.map((d, i) => <li key={i}><b>{d.what}</b> — {d.why}</li>)}</ul>
        </details>
      )}
      {cf.notes && <p className="rr-foot muted">Catatan tim: {cf.notes}</p>}
    </article>
  )
}

/** Data → Scout → Strategi → Finance → Desainer → Bos, ticked as the team works. */
function Journey({ cf }: { cf: Casefile }) {
  const done = new Set(cf.steps.map(s => s.agent))
  const order = ['data', 'scout', 'strategi', 'kalkulus', 'desainer', 'bos']
  return (
    <ol className="rr-journey">
      {order.map(a => {
        const step = [...cf.steps].reverse().find(s => s.agent === a)
        const ok = a === 'bos' ? cf.status === 'menunggu_bos' || cf.status === 'selesai' : done.has(a)
        return <li key={a} className={cn(ok && 'ok')} title={step?.text}>{AGENT_LABEL[a]}</li>
      })}
    </ol>
  )
}

function Context({ cf }: { cf: Casefile }) {
  const r = cf.research
  const pf = r?.profile
  if (!r) return null
  const comps = r.competitors ?? []
  return (
    <details className="rr-section rr-fold">
      <summary>Konteks wilayah dari Scout
        <small className="muted"> · {pf?.religion ? `mayoritas ${pf.religion} · ` : ''}{comps.length} temuan kompetitor</small></summary>
      {pf && (
        <div className="rr-profile">
          {!pf.researched && <p className="rr-note">Profil wilayah belum berhasil diriset — kekuatan momen memakai rata-rata nasional.</p>}
          {pf.bosNote && <p>Catatan Bos: {pf.bosNote}</p>}
          {pf.topMoments.length > 0 && (
            <>
              <b>Momen terkuat 12 bulan ke depan</b>
              <ul className="rr-plain">
                {pf.topMoments.map(m => (
                  <li key={m.label + m.start}>{m.label} · {tgl(m.start)}
                    {m.factor !== 1 && <span className={cn('rr-factor', m.factor > 1 ? 'up' : 'down')}>{m.factor > 1 ? 'lebih kuat' : 'lebih lemah'} ×{m.factor}</span>}
                    {m.source !== 'umum' && <small className="muted"> ({m.source}{m.reason ? `: ${m.reason}` : ''})</small>}
                  </li>
                ))}
              </ul>
            </>
          )}
          {Object.entries(pf.facts).map(([k, v]) => <p key={k}><b>{k}:</b> {v.join('; ')}</p>)}
        </div>
      )}
      {comps.length > 0 && (
        <>
          <b>Kompetitor</b>
          <ul className="rr-plain">
            {comps.slice(0, 5).map((f, i) => (
              <li key={i}>{f.competitor} — {f.item}{f.price ? ` ${rp(f.price)}` : ''}{f.promo ? ` (${f.promo})` : ''}
                {' '}<a href={f.url} target="_blank" rel="noreferrer">sumber</a></li>
            ))}
          </ul>
        </>
      )}
      {r.competitorError && <p className="muted">Riset kompetitor: {r.competitorError}</p>}
    </details>
  )
}

function ProgramBlock({ p, cf }: { p: ProgramItem; cf: Casefile }) {
  const isBos = useOffice(s => !s.session.authEnabled || s.session.user?.role === 'bos')
  const [mode, setMode] = useState<'idle' | 'revisi'>('idle')
  const [notes, setNotes] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const img = p.materials?.assets?.find(a => a.id === 'ig_feed') ?? p.materials?.assets?.[0]
  const pr = p.projection
  const decided = DECIDED[p.status]

  const decide = (d: 'acc' | 'revisi' | 'tolak') => {
    setBusy(true); setError('')
    officeClient.decideCasefile(cf.id, p.id, d, notes)
      .then(() => { setMode('idle'); setNotes('') })
      .catch(e => setError((e as Error).message))
      .finally(() => setBusy(false))
  }

  return (
    <div className={cn('rr-program', decided && 'decided')}>
      <div className="rr-visual">
        {img ? <img src={img.url} alt={`Materi ${p.title}`} loading="lazy" />
          : <div className="rr-noimg">{p.materials?.status === 'tidak_perlu' ? 'Tidak butuh materi visual' : 'Gambar sedang dibuat…'}</div>}
      </div>
      <div className="rr-body">
        <div className="rr-ptitle">
          <h5>{p.title}</h5>
          {decided && <span className={cn('rr-chip', decided.cls)}>{decided.text}</span>}
          {p.replaces && <span className="rr-chip busy">versi baru program yang sudah jalan</span>}
        </div>
        {p.idea && <p>{p.idea}</p>}
        <dl className="rr-facts">
          <div><dt>Tujuan</dt><dd>{p.goal.text || '—'}</dd></div>
          <div><dt>Periode</dt><dd>{tgl(p.start)} – {tgl(p.end)} ({p.durationDays} hari)</dd></div>
          <div><dt>Biaya</dt><dd>{rp(p.cost.total)}{(p.missingData?.length ?? 0) > 0 && <span className="rr-warn"> + {p.missingData!.length} pos belum ada harganya</span>}</dd></div>
          <div><dt>Perkiraan manfaat bersih</dt><dd className={pr.net >= 0 ? 'pos' : 'neg'}>{rp(pr.net)}{pr.breakEvenDays ? ` · balik modal ±${pr.breakEvenDays} hari` : ''}</dd></div>
        </dl>
        <div className="rr-downloads">
          <a className="pixel-btn small" href={`/bridge/reports/program/${encodeURIComponent(p.id)}.pdf`} target="_blank" rel="noreferrer">Unduh PDF pengajuan</a>
          <a className="pixel-btn small ghost" href={`/bridge/reports/program/${encodeURIComponent(p.id)}.xlsx`}>Excel</a>
        </div>
        <details className="rr-more">
          <summary>Langkah kerja, alasan & sumber angka</summary>
          {p.why && <p><b>Kenapa:</b> {p.why}</p>}
          <ol>{p.actions.map((a, i) => <li key={i}>{a}</li>)}</ol>
          <table className="rr-cost">
            <tbody>
              {p.cost.items.map((c, i) => (
                <tr key={i} className={cn(c.missing && 'missing')}>
                  <td>{c.item} × {c.qty}</td><td>{c.unitPrice == null ? 'belum ada data' : rp(c.total)}</td><td className="muted">{c.source}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <ul className="rr-plain">{p.assumptions.map((a, i) => <li key={i}>{a.text} <small className="muted">({a.source})</small></li>)}</ul>
          {(p.alternatives?.length ?? 0) > 0 && <p className="muted">Alternatif yang dipertimbangkan: {p.alternatives!.map(a => a.title).join('; ')}</p>}
          {(p.revisions?.length ?? 0) > 0 && <p className="muted">Riwayat revisi: {p.revisions!.map(r => `"${r.notes}"`).join(' → ')}</p>}
        </details>
        {p.status === 'diajukan' && (
          mode === 'revisi' ? (
            <div className="rr-revise">
              <textarea className="pixel-input" rows={3} autoFocus value={notes} onChange={e => setNotes(e.target.value)}
                placeholder="Apa yang perlu diubah? Mis. biaya terlalu besar, ganti jadi promo GoFood, mulai setelah gajian…" />
              <div className="rr-actions">
                <button className="pixel-btn" disabled={busy} onClick={() => setMode('idle')}>Batal</button>
                <button className="pixel-btn primary" disabled={!isBos || busy || !notes.trim()} onClick={() => decide('revisi')}>Kirim ke Strategi + Finance</button>
              </div>
            </div>
          ) : (
            <div className="rr-actions">
              <button className="pixel-btn primary" disabled={!isBos || busy} onClick={() => decide('acc')}>✓ ACC</button>
              <button className="pixel-btn" disabled={!isBos || busy} onClick={() => setMode('revisi')}>✎ Revisi</button>
              <button className="pixel-btn ghost" disabled={!isBos || busy} onClick={() => decide('tolak')}>Tolak</button>
            </div>
          )
        )}
        {!isBos && p.status === 'diajukan' && <small className="muted">Hanya Bos yang bisa memutuskan.</small>}
        {error && <p className="rr-error">{error}</p>}
      </div>
    </div>
  )
}

function Updates({ cf }: { cf: Casefile }) {
  const isBos = useOffice(s => !s.session.authEnabled || s.session.user?.role === 'bos')
  const [busy, setBusy] = useState(false)
  const go = (id: string, accept: boolean) => {
    setBusy(true)
    officeClient.decideProgramProposal(id, accept).finally(() => setBusy(false))
  }
  return (
    <section className="rr-section">
      <h4>Usulan pembaruan program berjalan</h4>
      {cf.updates.map(u => (
        <div key={u.id} className="rr-update">
          <p>{u.text}</p>
          <div className="rr-actions">
            <button className="pixel-btn primary" disabled={!isBos || busy || u.action === 'susun_ulang'} onClick={() => go(u.id, true)}>Terima</button>
            <button className="pixel-btn ghost" disabled={!isBos || busy} onClick={() => go(u.id, false)}>Tolak</button>
          </div>
        </div>
      ))}
    </section>
  )
}
