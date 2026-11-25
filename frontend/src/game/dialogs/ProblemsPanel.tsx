import { useState } from 'react'
import { useOffice } from '../store'
import { officeClient } from '@/services/officeClient'
import type { DataNeed, HealthRow, HealthStandard, Problem, Zone } from '../types'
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

export const ZONE_LABEL: Record<Zone, string> = { Red: 'Merah', Orange: 'Oranye', Yellow: 'Kuning', Green: 'Hijau', White: 'Putih' }
const STATUS_BADGE: Record<string, string> = { SEHAT: 'badge-success', 'KURANG SEHAT': 'badge-warning', 'TIDAK SEHAT': 'badge-error' }
const SIDE_NAMES = ['Omset/hari', 'COGS', 'Biaya', 'Profit']
const val = (i: number, v: number | null) => (v == null ? '—' : i === 0 ? rp(v) : `${v.toLocaleString('id-ID', { maximumFractionDigits: 2 })}%`)

export function ZoneChip({ z, title }: { z: Zone; title?: string }) {
  return <span className={cn('zone-chip', `zone-${z.toLowerCase()}`)} title={title}>{ZONE_LABEL[z]}</span>
}

export function ProblemsPanel() {
  const an = useOffice(s => s.analyst)
  const isBos = useOffice(s => !s.session.authEnabled || s.session.user?.role === 'bos')
  const [region, setRegion] = useState('')
  const [acm, setAcm] = useState('')
  const [showDone, setShowDone] = useState(false)
  const [busy, setBusy] = useState(false)
  const [draft, setDraft] = useState<Record<string, string>>({})
  const [error, setError] = useState('')
  const run = (fn: () => Promise<unknown>) => { setBusy(true); setError(''); fn().catch(e => setError((e as Error).message)).finally(() => setBusy(false)) }
  const all = an?.problems ?? []
  const regions = Array.from(new Set(all.map(p => p.region).filter(Boolean))) as string[]
  const acms = Array.from(new Set(all.map(p => p.evidence?.acm).filter(Boolean))) as string[]
  const list = all.filter(p => (showDone || p.status === 'aktif') && (!region || p.region === region || !p.region)
    && (!acm || p.evidence?.acm === acm))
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
        {acms.length > 0 && <select className="pixel-input" value={acm} onChange={e => setAcm(e.target.value)}>
          <option value="">Semua ACM</option>{acms.sort().map(a => <option key={a} value={a}>ACM {a}</option>)}
        </select>}
        <label className="muted"><input type="checkbox" checked={showDone} onChange={e => setShowDone(e.target.checked)} /> tampilkan yang sudah selesai</label>
        <small className="muted push-right">Analisis terakhir: {an?.lastRun ? new Date(an.lastRun.at * 1000).toLocaleString('id-ID', { dateStyle: 'short', timeStyle: 'short' }) : '—'}</small>
        <button className="pixel-btn small" disabled={!isBos || busy} onClick={() => run(officeClient.runAnalyst)}>↻ Analisis sekarang</button>
      </div>
      {error && <p className="text-red-400">⚠ {error}</p>}
      <HealthOverview acm={acm} onAcm={setAcm} />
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
      {p.dataGaps && p.dataGaps.length > 0 && <DataGaps gaps={p.dataGaps} />}
      <ProgramsForProblem problemId={p.id} />
      <small className="muted">Bukti: {e.recentFrom ? `${e.recentFrom} – ${e.to} vs ${e.baseFrom} – ${e.baseTo}`
        : p.kind === 'resto_sakit' ? `PnL simulasi ${e.from} – ${e.to}` : e.date ?? e.to ?? ''}{p.impact ? ` · dampak ±${rp(p.impact)}/hari` : ''}</small>
    </div>
  )
}

export function DataGaps({ gaps, title = 'Agar lebih optimal, butuh data' }: { gaps: { need: string; why: string; how: string }[]; title?: string }) {
  return (
    <details className="data-gaps"><summary>💡 {title} ({gaps.length})</summary>
      <ul>{gaps.map(g => <li key={g.need}><b>{g.need}</b> — {g.why}. <small className="muted">Dari: {g.how}</small></li>)}</ul>
    </details>
  )
}

function SickSides({ p }: { p: Problem }) {
  const e = p.evidence
  const sides = (e.sides ?? []) as { side: string; label: string; unit: string; value: number | null; zone: Zone; point: number; weight: number
    bad: boolean; missing?: boolean; standard: string }[]
  return (
    <>
      <div className="flex items-center gap-2" style={{ flexWrap: 'wrap' }}>
        <span className={cn('badge', STATUS_BADGE[e.status])}>{e.status} · {e.score}%</span>
        {e.acm && <small className="muted">ACM {e.acm}</small>}{e.spv && <small className="muted">· SPV {e.spv}</small>}
        {e.brand && e.brand !== "D'Besto" && <small className="muted">· {e.brand}</small>}
        <small className="muted">· periode {e.period} ({e.from} – {e.to})</small>
        {e.trend?.length > 1 && <small className="muted push-right">tren: {e.trend.map((t: any) => `${t.period} ${t.score}%`).join(' → ')}</small>}
      </div>
      <table className="plan-table">
        <thead><tr><th>Sisi</th><th>Nilai</th><th>Zona</th><th>Poin × bobot</th><th>Target</th></tr></thead>
        <tbody>{sides.map((s, i) => (
          <tr key={s.side} className={cn(s.bad && 'sick')}><td>{s.label}</td><td>{s.missing ? 'tidak ada' : val(i, s.value)}</td>
            <td><ZoneChip z={s.zone} /></td><td>{s.point} × {s.weight}%</td><td>{s.standard}</td></tr>))}</tbody>
      </table>
      {(e.staleDays ?? 0) >= 3 && <small className="text-red-400">⚠ Input omset terakhir {e.lastInput} — {e.staleDays} hari sebelum resto lain.</small>}
      {e.variance?.length > 0 && (
        <details><summary>Selisih bahan baku (over use){e.cogsStatus ? ` · status COGS ${e.cogsStatus}` : ''} · {rp(-(e.varianceTotal ?? 0))}</summary>
          <table className="plan-table">
            <thead><tr><th>Bahan</th><th>Selisih qty</th><th>Nilai</th></tr></thead>
            <tbody>{e.variance.map((v: any) => <tr key={v.item}><td>{v.item}</td><td>{v.qty?.toLocaleString('id-ID')} {v.unit ?? ''}</td><td>{rp(-v.value)}</td></tr>)}</tbody>
          </table>
        </details>
      )}
      {e.topExpenses?.length > 0 && <small className="muted">Biaya terbesar: {e.topExpenses.map((x: any) => `${x.line.replace(/^Biaya /, '')} ${rp(x.amount)}`).join(' · ')}</small>}
      {e.sheetStatus && e.sheetStatus !== e.status && <small className="text-red-400">Di sheet tertulis {e.sheetStatus} ({e.sheetScore}%) — angkanya menghasilkan {e.status} {e.score}%; mohon dicek.</small>}
    </>
  )
}

function HealthOverview({ acm, onAcm }: { acm: string; onAcm: (a: string) => void }) {
  const an = useOffice(s => s.analyst)
  const [q, setQ] = useState('')
  const h = an?.health
  if (!h) return null
  const rows = (an?.healthRows ?? []).filter((r: HealthRow) => (!acm || r.acm === acm) && (!q || r.outlet.toLowerCase().includes(q.toLowerCase())))
  const pct = (n: number) => (h.total ? Math.round(n / h.total * 100) : 0)
  return (
    <details className="mt-2 health-overview" open>
      <summary>Kesehatan resto (PnL simulasi {h.periods.join(', ')}) — {h.total} resto · rata-rata capaian {h.avgScore}%</summary>
      <div className="plan-insights">
        <div><small>Tidak sehat (&lt; {an!.sickStandard.kurangPct}%)</small><b className="text-red-400">{h.tidak}</b><small>{pct(h.tidak)}%</small></div>
        <div><small>Kurang sehat</small><b style={{ color: '#fbbf24' }}>{h.kurang}</b><small>{pct(h.kurang)}%</small></div>
        <div><small>Sehat (≥ {an!.sickStandard.sehatPct}%)</small><b style={{ color: '#4ade80' }}>{h.sehat}</b><small>{pct(h.sehat)}%</small></div>
        {h.brands.length > 1 && <div><small>Brand</small><b>{h.brands.length}</b><small>{h.brands.join(', ')}</small></div>}
      </div>
      <table className="plan-table">
        <thead><tr><th>ACM</th><th>Resto</th><th>Tidak sehat</th><th>Kurang sehat</th><th>Sehat</th><th>Rata-rata capaian</th></tr></thead>
        <tbody>{h.byAcm.map(a => (
          <tr key={a.acm} className={cn('clickable', acm === a.acm && 'selected')} onClick={() => onAcm(acm === a.acm ? '' : a.acm)}>
            <td><b>{a.acm}</b></td><td>{a.total}</td><td>{a.tidak}</td><td>{a.kurang}</td><td>{a.sehat}</td><td>{a.avgScore}%</td></tr>))}</tbody>
      </table>
      <small className="muted">Klik ACM untuk menyaring masalah & daftar resto. Urutan: rata-rata capaian terendah dulu.</small>
      {h.mismatch.length > 0 && <small className="text-red-400">Status di sheet berbeda dengan hitungan standar: {h.mismatch.map(m => `${m.outlet} (sheet ${m.sheet}, hitung ${m.computed} ${m.score}%)`).join(' · ')}</small>}
      <details><summary>Semua resto ({rows.length}{acm ? ` · ACM ${acm}` : ''})</summary>
        <input className="pixel-input" placeholder="cari resto…" value={q} onChange={e => setQ(e.target.value)} />
        <table className="plan-table health-table">
          <thead><tr><th>Resto</th><th>ACM / SPV</th>{SIDE_NAMES.map(n => <th key={n}>{n}</th>)}<th>Capaian</th><th>Status</th></tr></thead>
          <tbody>{rows.map(r => (
            <tr key={r.key}><td>{r.outlet}{r.region ? <small className="muted"> · {r.region}</small> : null}
              {(r.staleDays ?? 0) >= 3 && <small className="text-red-400" title={`input omset terakhir ${r.lastInput}`}> · ⚠ input {r.staleDays} hr lalu</small>}</td><td>{r.acm ?? '—'} / {r.spv ?? '—'}</td>
              {r.zones.map((z, i) => <td key={i}><ZoneChip z={z} title={val(i, r.values[i])} /> <small>{val(i, r.values[i])}</small></td>)}
              <td>{r.score}%</td><td><span className={cn('badge', STATUS_BADGE[r.status])}>{r.status}</span></td></tr>))}</tbody>
        </table>
      </details>
    </details>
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

const OP_TEXT: Record<string, string> = { le: '≤', ge: '≥', gt: '>' }
const LAST_TEXT: Record<string, string> = { le: '>', ge: '<', gt: '≤' }

function SickStandard() {
  const an = useOffice(s => s.analyst)
  const isBos = useOffice(s => !s.session.authEnabled || s.session.user?.role === 'bos')
  const [draft, setDraft] = useState<Record<string, string>>({})
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const std = an?.sickStandard as HealthStandard | undefined
  if (!std?.sides) return null
  const v = (k: string, cur: number) => draft[k] ?? String(cur)
  const set = (k: string, x: string) => setDraft({ ...draft, [k]: x })
  const save = () => {
    const sides: Record<string, { bounds: number[]; weight: number }> = {}
    for (const [k, s] of Object.entries(std.sides)) {
      sides[k] = { bounds: s.bounds.map((b, i) => Number(v(`${k}.${i}`, b))), weight: Number(v(`${k}.w`, s.weight)) }
    }
    setBusy(true); setError('')
    officeClient.setSickStandard({ sides, sehatPct: Number(v('sehat', std.sehatPct)), kurangPct: Number(v('kurang', std.kurangPct)) })
      .then(() => setDraft({})).catch(e => setError((e as Error).message)).finally(() => setBusy(false))
  }
  const zones: Zone[] = ['Red', 'Orange', 'Yellow', 'Green', 'White']
  return (
    <details className="mt-2"><summary>Standar resto sehat — {std.source}</summary>
      <p className="muted">Setiap sisi masuk zona → poin (Merah 1 … Putih 5) × bobot; capaian = Σ(bobot × poin) ÷ 5.
        SEHAT ≥ {std.sehatPct}%, KURANG SEHAT ≥ {std.kurangPct}%, di bawahnya TIDAK SEHAT. Omset dalam Rupiah per hari, sisi lain % dari omset.</p>
      <table className="plan-table std-table">
        <thead><tr><th>Sisi</th>{zones.map(z => <th key={z}><ZoneChip z={z} /></th>)}<th>Bobot %</th></tr></thead>
        <tbody>{Object.entries(std.sides).map(([k, s]) => (
          <tr key={k}><td>{s.label}</td>
            {s.bounds.map((b, i) => <td key={i}>{OP_TEXT[s.op]} <input className="pixel-input" type="number" disabled={!isBos} value={v(`${k}.${i}`, b)} onChange={e => set(`${k}.${i}`, e.target.value)} /></td>)}
            <td>{LAST_TEXT[s.op]} {v(`${k}.3`, s.bounds[3])}</td>
            <td><input className="pixel-input" type="number" disabled={!isBos} value={v(`${k}.w`, s.weight)} onChange={e => set(`${k}.w`, e.target.value)} /></td></tr>))}</tbody>
      </table>
      <div className="std-grid">
        <label>SEHAT bila capaian ≥ (%)<input className="pixel-input" type="number" disabled={!isBos} value={v('sehat', std.sehatPct)} onChange={e => set('sehat', e.target.value)} /></label>
        <label>KURANG SEHAT bila capaian ≥ (%)<input className="pixel-input" type="number" disabled={!isBos} value={v('kurang', std.kurangPct)} onChange={e => set('kurang', e.target.value)} /></label>
        <button className="pixel-btn small" disabled={!isBos || busy || !Object.keys(draft).length} onClick={save}>Simpan & analisis ulang</button>
        {an?.sickStandardChanged && <button className="pixel-btn small" disabled={!isBos || busy}
          onClick={() => { setBusy(true); officeClient.setSickStandard({ reset: true }).finally(() => { setBusy(false); setDraft({}) }) }}>Kembalikan ke standar perusahaan</button>}
      </div>
      {error && <p className="text-red-400">⚠ {error}</p>}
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
