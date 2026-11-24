import { useState } from 'react'
import { useOffice } from '../store'
import { officeClient } from '@/services/officeClient'
import type { DataNeed, Problem } from '../types'
import { cn } from '@/lib/utils'
import { ProgramParams, ProgramsForProblem } from './ProgramCards'
import { FindingsTable } from './CompetitorPanel'
import { ProgramTracking } from './ProgramTracking'

/** M7a · Analis: masalah yang terdeteksi dari data perusahaan, dengan bukti & diagnosis. */

const rp = (v: number | null | undefined) => (v == null ? '—' : `Rp${Math.round(v).toLocaleString('id-ID')}`)
const pc = (v: number | null | undefined) => (v == null ? '—' : `${v > 0 ? '+' : ''}${v.toLocaleString('id-ID', { maximumFractionDigits: 1 })}%`)
const SEV: Record<string, string> = { tinggi: 'badge-error', sedang: 'badge-warning', rendah: 'sev-low', info: 'sev-info' }
const BAND: Record<string, string> = { pagi: 'pagi (<11)', siang: 'siang (11–15)', sore: 'sore (15–18)', malam: 'malam (18+)' }
const RULE_LABEL: Record<string, string> = {
  outletDropPct: 'Outlet: omset turun lebih dari (%)', regionDropPct: 'Wilayah: omset turun lebih dari (%)',
  onlineDropPct: 'Online: turun lebih dari (%)', productGapPct: 'Produk: lebih buruk dari wilayah (poin %)',
  productMinSharePct: 'Produk: pangsa minimal (%)', recentDays: 'Periode terbaru (hari)', baseDays: 'Periode pembanding (hari)',
}

export function ProblemsPanel() {
  const an = useOffice(s => s.analyst)
  const isBos = useOffice(s => !s.session.authEnabled || s.session.user?.role === 'bos')
  const [region, setRegion] = useState('')
  const [showDone, setShowDone] = useState(false)
  const [busy, setBusy] = useState(false)
  const [draft, setDraft] = useState<Record<string, string>>({})
  const [error, setError] = useState('')
  const run = (fn: () => Promise<unknown>) => { setBusy(true); setError(''); fn().catch(e => setError((e as Error).message)).finally(() => setBusy(false)) }
  const all = an?.problems ?? []
  const regions = Array.from(new Set(all.map(p => p.region).filter(Boolean))) as string[]
  const list = all.filter(p => (showDone || p.status === 'aktif') && (!region || p.region === region || !p.region))
  const active = all.filter(p => p.status === 'aktif')
  const count = (sev: string) => active.filter(p => p.severity === sev).length

  return (
    <div className="tab-pane problems-panel">
      <div className="flex items-center gap-2" style={{ flexWrap: 'wrap' }}>
        <p className="muted" style={{ margin: 0 }}>Analis memantau data penjualan setiap ada data baru dan berkala. Setiap masalah punya bukti angka, diagnosis
          penyebabnya, dan 1–3 usulan program dengan target, biaya, proyeksi, dan sumber angkanya.</p>
        <span className="badge badge-error">{count('tinggi')} tinggi</span><span className="badge badge-warning">{count('sedang')} sedang</span>
        <span className="badge sev-low">{count('rendah')} rendah</span><span className="badge sev-info">{count('info')} peluang</span>
      </div>
      <div className="flex items-center gap-2 mt-2" style={{ flexWrap: 'wrap' }}>
        <select className="pixel-input" value={region} onChange={e => setRegion(e.target.value)}>
          <option value="">Semua wilayah</option>{regions.map(r => <option key={r} value={r}>{r}</option>)}
        </select>
        <label className="muted"><input type="checkbox" checked={showDone} onChange={e => setShowDone(e.target.checked)} /> tampilkan yang sudah selesai</label>
        <small className="muted push-right">Analisis terakhir: {an?.lastRun ? new Date(an.lastRun.at * 1000).toLocaleString('id-ID', { dateStyle: 'short', timeStyle: 'short' }) : '—'}</small>
        <button className="pixel-btn small" disabled={!isBos || busy} onClick={() => run(officeClient.runAnalyst)}>↻ Analisis sekarang</button>
      </div>
      {error && <p className="text-red-400">⚠ {error}</p>}
      <ProgramTracking />
      {list.length === 0 && <p className="muted">Belum ada masalah terdeteksi{all.length === 0 ? ' — butuh laporan penjualan minimal ±5 minggu (7 hari terbaru + 28 hari pembanding).' : '.'}</p>}
      <div className="problem-list">{list.map(p => <ProblemCard key={p.id} p={p} />)}</div>

      <SickStandard />
      <ProgramParams />

      <details className="mt-2"><summary>Aturan deteksi (Bos dapat mengubah)</summary>
        <div className="std-grid">
          {Object.entries(an?.rules ?? {}).filter(([k]) => RULE_LABEL[k]).map(([k, v]) => (
            <label key={k}>{RULE_LABEL[k]}
              <input className="pixel-input" type="number" disabled={!isBos} value={draft[k] ?? String(v)} onChange={e => setDraft({ ...draft, [k]: e.target.value })} /></label>
          ))}
          <button className="pixel-btn small" disabled={!isBos || busy || !Object.keys(draft).length}
            onClick={() => run(async () => { await officeClient.setAnalystRules(Object.fromEntries(Object.entries(draft).map(([k, v]) => [k, Number(v)]))); setDraft({}) })}>Simpan & analisis ulang</button>
        </div>
      </details>
    </div>
  )
}

function ProblemCard({ p }: { p: Problem }) {
  const e = p.evidence
  const d = p.diagnosis
  return (
    <div className={cn('problem-card', `sev-${p.severity}`, p.status !== 'aktif' && 'done')}>
      <header>
        <span className={cn('badge', SEV[p.severity])}>{p.severity}</span>
        <b>{p.title}</b>
        {p.relapses > 0 && <span className="badge badge-error">kambuh ×{p.relapses}</span>}
        <small className="muted push-right">{p.kindLabel}{p.region ? ` · ${p.region}` : ''} · sejak {new Date(p.firstSeen * 1000).toLocaleDateString('id-ID')}{p.status !== 'aktif' ? ' · selesai' : ''}</small>
      </header>
      <span>{p.summary}</span>
      {p.kind === 'resto_sakit' && <SickSides p={p} />}
      {p.kind === 'target_bulanan' && (
        <div className="plan-insights">
          <div><small>Sampai {e.to}</small><b>{rp(e.mtd)}</b><small>{e.daysDone} hari · {rp(e.currentDaily)}/hari</small></div>
          <div><small>Proyeksi akhir bulan</small><b>{rp(e.projection)}</b><small>{e.reachPct}% dari target</small></div>
          <div><small>Target {e.month}</small><b>{rp(e.target)}</b><small>{e.scopeType === 'outlet' ? 'outlet' : 'wilayah'} {e.scope}</small></div>
          {e.neededDaily != null && <div><small>Perlu per hari</small><b>{rp(e.neededDaily)}</b><small>{e.daysLeft} hari tersisa</small></div>}
        </div>
      )}
      {p.kind === 'stok_menumpuk' && <StockItems p={p} />}
      {p.kind === 'ancaman_kompetitor' && <FindingsTable rows={e.findings ?? []} />}
      {d?.programDirection && d.programDirection.length > 0 && <small className="muted">Arah program: {d.programDirection.join(' · ')}</small>}
      {d && (d.receipts || d.note || (d.products && d.products.length > 0)) ? (
        <details><summary>Diagnosis{d.mainCause ? ` · penyebab utama: ${d.mainCause}` : ''}</summary>
          {d.note && <p className="muted">{d.note}</p>}
          {d.receipts && d.ticket && (
            <div className="plan-insights">
              <div><small>Transaksi/hari</small><b>{d.receipts.perDay}</b><small>sebelumnya {d.receipts.perDayBefore} · {pc(d.receipts.changePct)}</small></div>
              <div><small>Nilai per transaksi</small><b>{rp(d.ticket.value)}</b><small>sebelumnya {rp(d.ticket.valueBefore)} · {pc(d.ticket.changePct)}</small></div>
              {d.hours && d.hours[0] && <div><small>Jam paling turun</small><b>{BAND[d.hours[0].band] ?? d.hours[0].band}</b><small>{pc(d.hours[0].changePct)}</small></div>}
            </div>
          )}
          {d.channels && d.channels.length > 0 && <small className="muted">Kanal: {d.channels.map(c => `${c.channel} ${pc(c.changePct)} (${rp(c.avgDaily)}/hari)`).join(' · ')}</small>}
          {d.products && d.products.length > 0 && <small className="muted">Produk penyumbang penurunan: {d.products.map(x => `${x.product} −${rp(x.lossPerDay)}/hari`).join(' · ')}</small>}
        </details>
      ) : null}
      <ProgramsForProblem problemId={p.id} />
      <small className="muted">Bukti: {e.recentFrom ? `${e.recentFrom} – ${e.to} vs ${e.baseFrom} – ${e.baseTo}` : e.date ?? ''}{p.impact ? ` · dampak ±${rp(p.impact)}/hari` : ''}</small>
    </div>
  )
}

function SickSides({ p }: { p: Problem }) {
  const sides = (p.evidence.sides ?? []) as { side: string; label: string; value: number; pct?: number; bad: boolean; detail: string; standard: string }[]
  return (
    <table className="plan-table">
      <thead><tr><th>Sisi</th><th>Nilai {p.evidence.period}</th><th>Keterangan</th><th>Standar</th><th></th></tr></thead>
      <tbody>{sides.map(s => (
        <tr key={s.side} className={cn(s.bad && 'sick')}><td>{s.label}</td><td>{rp(s.value)}</td><td>{s.detail}</td><td>{s.standard}</td><td>{s.bad ? '✖' : '✔'}</td></tr>))}</tbody>
    </table>
  )
}

function StockItems({ p }: { p: Problem }) {
  const e = p.evidence
  const rows = [...(e.expiring ?? []).map((x: any) => ({ ...x, why: `kedaluwarsa ${x.expiry} (${x.daysToExpiry} hari)` })),
    ...(e.items ?? []).map((x: any) => ({ ...x, why: x.daysOfSupply != null ? `persediaan ${x.daysOfSupply} hari (batas ${e.limitDays})` : 'tidak bergerak' }))]
  return (
    <table className="plan-table">
      <thead><tr><th>Item</th><th>Qty</th><th>Nilai</th><th>Pemakaian/hari</th><th>Masalah</th></tr></thead>
      <tbody>{rows.map((x: any) => (
        <tr key={x.item}><td>{x.item}</td><td>{x.qty} {x.unit ?? ''}</td><td>{rp(x.value)}</td>
          <td>{x.usagePerDay ?? '—'}{x.basis ? ` (${x.basis})` : ''}</td><td>{x.why}</td></tr>))}</tbody>
    </table>
  )
}

function SickStandard() {
  const an = useOffice(s => s.analyst)
  const isBos = useOffice(s => !s.session.authEnabled || s.session.user?.role === 'bos')
  const [draft, setDraft] = useState<Record<string, string>>({})
  const [busy, setBusy] = useState(false)
  if (!an?.sickStandard) return null
  return (
    <details className="mt-2"><summary>Standar resto sakit (4 sisi) — {an.sickStandardOfficial ? 'ditetapkan Bos' : 'SEMENTARA, belum ditetapkan perusahaan'}</summary>
      <div className="std-grid">
        {Object.entries(an.sickStandard).map(([k, v]) => (
          <label key={k}>{an.sickLabels?.[k] ?? k}
            <input className="pixel-input" type="number" disabled={!isBos} value={draft[k] ?? String(v)} onChange={ev => setDraft({ ...draft, [k]: ev.target.value })} /></label>
        ))}
        <button className="pixel-btn small" disabled={!isBos || busy}
          onClick={() => { setBusy(true); officeClient.setSickStandard(Object.fromEntries(Object.entries({ ...Object.fromEntries(Object.entries(an.sickStandard).map(([k, v]) => [k, String(v)])), ...draft }).map(([k, v]) => [k, Number(v)]))).finally(() => { setBusy(false); setDraft({}) }) }}>
          Tetapkan sebagai standar perusahaan</button>
      </div>
    </details>
  )
}

export function DataNeedsTable() {
  const needs = useOffice(s => s.needs)
  if (!needs) return null
  const STAT: Record<DataNeed['status'], string> = { ada: 'badge-success', sebagian: 'badge-warning', belum: 'badge-error' }
  return (
    <>
      <div className="flex items-center gap-2">
        <h4 className="section-title">Data yang dibutuhkan sistem ({needs.open} belum lengkap · {needs.openA} prioritas A)</h4>
        <a className="pixel-btn small push-right" href="/bridge/needs.csv">⬇ Unduh daftar (Excel/CSV)</a>
      </div>
      <p className="muted">Daftar ini bisa diteruskan ke tim. Statusnya dihitung otomatis dari arsip — begitu datanya diunggah, baris berubah hijau.
        A = untuk mendeteksi masalah · B = untuk merancang & menghitung program · C = untuk laporan & materi.</p>
      <table className="plan-table needs-table">
        <thead><tr><th>#</th><th>Data</th><th>Prio</th><th>Status</th><th>Kondisi sekarang</th><th>Untuk</th><th>Bentuk yang diminta</th></tr></thead>
        <tbody>{needs.items.map(i => (
          <tr key={i.key}><td>{i.no}</td><td><b>{i.label}</b></td><td>{i.priority}</td><td><span className={cn('badge', STAT[i.status])}>{i.status}</span></td>
            <td>{i.detail}</td><td>{i.unlocks}</td><td>{i.how}{i.template && <> <a href={i.template}>⬇ template</a></>}</td></tr>))}</tbody>
      </table>
    </>
  )
}
