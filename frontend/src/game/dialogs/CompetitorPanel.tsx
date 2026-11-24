import { useState } from 'react'
import { useOffice } from '../store'
import { officeClient } from '@/services/officeClient'
import type { CompetitorFindingRow } from '../types'
import { cn } from '@/lib/utils'

/** M7d · Pantau kompetitor per wilayah: daftar fleksibel, riset saat dibutuhkan, temuan bersumber. */

const rp = (v: number | null | undefined) => (v == null ? '—' : `Rp${Math.round(v).toLocaleString('id-ID')}`)

export function CompetitorPanel() {
  const st = useOffice(s => s.competitors)
  const isBos = useOffice(s => !s.session.authEnabled || s.session.user?.role === 'bos')
  const [region, setRegion] = useState('')
  const [name, setName] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const run = (fn: () => Promise<unknown>) => { setBusy(true); setError(''); fn().catch(e => setError((e as Error).message)).finally(() => setBusy(false)) }
  if (!st) return <p className="muted">Memuat…</p>
  const reg = region || st.regions[0] || ''
  const list = reg ? st.perRegion[reg] ?? [] : st.lists['*'] ?? []
  const r = st.runs[reg]
  const running = st.running.includes(reg)
  const fs = st.findings.filter(f => f.region === reg)
  return (
    <div className="tab-pane">
      <p className="muted" style={{ marginTop: 0 }}>Scout meriset kompetitor per wilayah <b>saat dibutuhkan</b> — otomatis bila Analis menemukan masalah
        tinggi/sedang baru di wilayah itu, atau saat Bos meminta — paling sering sekali sehari per wilayah. Setiap temuan wajib
        punya tautan sumber dan tanggal (≤ 60 hari).{!st.hermes && ' ⚠ Hermes (mesin AI) sedang mati: riset web tidak bisa berjalan.'}</p>
      {st.regions.length === 0 ? <p className="muted">Belum ada wilayah — unggah workbook promo (sheet Target) dulu.</p> : (
        <div className="pixel-tabs">{st.regions.map(x => <button key={x} className={cn(reg === x && 'active')} onClick={() => setRegion(x)}>{x}</button>)}</div>
      )}
      {error && <p className="text-red-400">⚠ {error}</p>}
      {reg && (
        <>
          <h4 className="section-title">Kompetitor dipantau · {reg} ({list.length})</h4>
          <div className="chips">{list.map(c => (
            <span key={c.name} className="chip" title={c.source}>{c.name} <small>· {c.source}</small>
              {isBos && <button aria-label={`Hapus ${c.name}`} onClick={() => run(() => officeClient.editCompetitors(reg, [], [c.name]))}>✕</button>}</span>))}</div>
          <div className="flex gap-2 mt-2">
            <input className="pixel-input" placeholder="Tambah kompetitor (mis. Ayam Geprek Bensu)" value={name} disabled={!isBos} onChange={e => setName(e.target.value)} />
            <button className="pixel-btn small" disabled={!isBos || busy || !name.trim()} onClick={() => run(async () => { await officeClient.editCompetitors(reg, [name], []); setName('') })}>＋ {reg}</button>
            <button className="pixel-btn small" disabled={!isBos || busy || !name.trim()} onClick={() => run(async () => { await officeClient.editCompetitors('*', [name], []); setName('') })}>＋ semua wilayah</button>
          </div>
          <div className="flex items-center gap-2 mt-2">
            <small className="muted">Riset terakhir: {r ? `${new Date(r.at * 1000).toLocaleString('id-ID', { dateStyle: 'short', timeStyle: 'short' })} · ${r.status}${r.found != null ? ` · ${r.found} temuan` : ''}${r.error ? ` · ${r.error}` : ''}${r.reason ? ` · ${r.reason}` : ''}` : 'belum pernah'}</small>
            <button className="pixel-btn small push-right" disabled={!isBos || busy || running || !st.hermes} onClick={() => run(() => officeClient.runCompetitorResearch(reg, true))}>
              {running ? '⏳ Scout meriset…' : '🔍 Riset sekarang'}</button>
          </div>
          <h4 className="section-title">Temuan ({fs.length})</h4>
          {fs.length === 0 ? <p className="muted">Belum ada temuan untuk {reg}.</p> : <FindingsTable rows={fs} />}
        </>
      )}
    </div>
  )
}

export function FindingsTable({ rows }: { rows: CompetitorFindingRow[] }) {
  return (
    <table className="plan-table">
      <thead><tr><th>Kompetitor</th><th>Menu / paket</th><th>Harga</th><th>Promo / program</th><th>Menyaingi</th><th>Tanggal</th><th>Sumber</th></tr></thead>
      <tbody>{rows.map((f, i) => (
        <tr key={i}><td>{f.competitor}</td><td>{f.item}</td><td>{rp(f.price)}</td><td>{f.promo ?? '—'}</td><td>{f.ourProduct ?? '—'}</td><td>{f.date ?? '—'}</td>
          <td><a href={f.url} target="_blank" rel="noreferrer noopener">buka</a></td></tr>))}</tbody>
    </table>
  )
}
