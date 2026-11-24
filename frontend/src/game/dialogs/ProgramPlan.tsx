import { useEffect, useState, type ReactNode } from 'react'
import { useOffice } from '../store'
import { officeClient } from '@/services/officeClient'
import type { PlanCampaign, ProgramPlan } from '../types'
import { CampaignReview, PlanQueue, STATUS, useQueue } from './PlanQueue'
import { PdcaPanel } from './PdcaPanel'
import { ProblemsPanel } from './ProblemsPanel'
import { cn } from '@/lib/utils'

/** M6b · Papan Strategi: Rencana Program per wilayah (Scout per produk + kampanye ber-SKU & outlet). */

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'Mei', 'Jun', 'Jul', 'Agu', 'Sep', 'Okt', 'Nov', 'Des']
const fmtD = (d?: string | null) => {
  if (!d) return '—'
  const [y, m, dd] = d.split('-')
  return `${+dd} ${MONTHS[+m - 1]} ${y}`
}
const rp = (v: number | null | undefined) => (v == null ? '—' : `Rp${Math.round(v).toLocaleString('id-ID')}`)
const pctTxt = (v: number | null | undefined) => (v == null ? '—' : `${v > 0 ? '+' : ''}${v.toLocaleString('id-ID')}%`)
const OBJ: Record<string, { label: string; cls: string }> = {
  acquisition: { label: '🎯 Akuisisi', cls: 'obj-acq' },
  bonding: { label: '🤝 Bonding', cls: 'obj-bond' },
  reactivation: { label: '🔄 Reaktivasi', cls: 'obj-react' },
}

export function ProgramPlanDialog({ manual, initialView = 'plan' }: { manual?: ReactNode; initialView?: 'problems' | 'plan' | 'queue' | 'pdca' }) {
  const [view, setView] = useState<'problems' | 'plan' | 'queue' | 'pdca'>(initialView)
  const activeProblems = useOffice(s => (s.analyst?.problems ?? []).filter(p => p.status === 'aktif' && p.severity !== 'info').length)
  const openProps = useOffice(s => (s.pdca?.proposals ?? []).filter(p => p.status === 'open').length)
  const waiting = useQueue().filter(c => c.status === 'menunggu_bos').length
  const plans = useOffice(s => s.plans)
  const running = useOffice(s => s.research)
  const regions = useOffice(s => s.readiness?.regions ?? [])
  const isBos = useOffice(s => !s.session.authEnabled || s.session.user?.role === 'bos')
  const setDialog = useOffice(s => s.setDialog)
  const names = Array.from(new Set([...regions.map(r => r.region), ...plans.map(p => p.region)])).sort()
  const [sel, setSel] = useState<string>('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  useEffect(() => { officeClient.getPlans().catch(() => undefined) }, [])
  const region = sel || plans[0]?.region || names[0] || ''
  const plan = plans.find(p => p.region === region)
  const rs = regions.find(r => r.region === region)
  const step = running[region]

  const run = () => {
    setBusy(true); setError('')
    officeClient.runResearch(region).catch(e => setError((e as Error).message)).finally(() => setBusy(false))
  }

  return (
    <div className="dialog-body plan-dialog">
      <h2 className="dialog-title"><span>{view === 'problems' ? '🩺' : view === 'plan' ? '📋' : view === 'queue' ? '🗂' : '📈'}</span> {view === 'problems' ? 'ANALIS · Masalah dari data perusahaan' : view === 'plan' ? 'PAPAN STRATEGI · Rencana Program' : view === 'queue' ? 'BAKI PERSETUJUAN BOS · per kampanye' : 'WAR ROOM · PDCA Rencana Program'}</h2>
      <div className="pixel-tabs">
        <button className={cn(view === 'problems' && 'active')} onClick={() => setView('problems')}>Masalah{activeProblems ? ` (${activeProblems})` : ''}</button>
        <button className={cn(view === 'plan' && 'active')} onClick={() => setView('plan')}>Rencana per wilayah</button>
        <button className={cn(view === 'queue' && 'active')} onClick={() => setView('queue')}>Antrean Bos{waiting ? ` (${waiting})` : ''}</button>
        <button className={cn(view === 'pdca' && 'active')} onClick={() => setView('pdca')}>PDCA &amp; Pola{openProps ? ` (${openProps})` : ''}</button>
      </div>
      {view === 'problems' ? <ProblemsPanel /> : view === 'pdca' ? <PdcaPanel /> : view === 'queue' ? <PlanQueue /> : <>
      <p className="muted" style={{ marginTop: 0 }}>Siklus riset berjalan per wilayah begitu datanya cukup: Data menganalisis penjualan → Scout meriset
        kompetitor per produk → Strategi menyusun kampanye ber-SKU &amp; outlet untuk horizon 3–12 bulan. Kampanye lalu menunggu Finance.</p>

      {names.length === 0 ? (
        <p className="muted">Belum ada wilayah. Unggah workbook promo (sheet Target/COGS) dan laporan penjualan di Pusat Data.</p>
      ) : (
        <div className="pixel-tabs">
          {names.map(n => {
            const r = regions.find(x => x.region === n)
            const p = plans.find(x => x.region === n)
            const tag = running[n] ? '⏳' : p ? (p.stale ? '⚠' : '✓') : r?.ready ? '•' : '…'
            return <button key={n} className={cn(region === n && 'active')} onClick={() => setSel(n)}>{tag} {n}</button>
          })}
        </div>
      )}
      {error && <p className="text-red-400">⚠ {error}</p>}

      {region && (
        <div className="tab-pane">
          {step && <div className="plan-running">⏳ Riset {region}: <b>{step}</b>…</div>}
          {!plan && !step && (rs?.ready ? (
            <div className="plan-empty">
              <p>Data {region} sudah cukup ({rs.salesDays} hari, horizon {rs.horizonMonths} bln) tetapi belum ada rencana.</p>
              <button className="pixel-btn primary" disabled={!isBos || busy} onClick={run}>🔎 Mulai riset {region}</button>
            </div>
          ) : (
            <div className="plan-empty">
              <p>Data {region} belum cukup untuk riset{rs ? ` — penjualan ${rs.salesDays} dari 90 hari` : ''}. Siklus mulai otomatis
                begitu syaratnya terpenuhi.</p>
              <button className="pixel-btn small" onClick={() => setDialog({ kind: 'data-api', tab: 'ready' })}>Lihat Kecukupan data →</button>
            </div>
          ))}
          {plan && <PlanView plan={plan} canReplan={isBos && !step && !busy && !!rs?.ready} onReplan={run} />}
        </div>
      )}

      {manual && (
        <details className="plan-manual">
          <summary>Kampanye manual (alur lama, di luar Rencana Program)</summary>
          {manual}
        </details>
      )}
      </>}
    </div>
  )
}

function PlanView({ plan, canReplan, onReplan }: { plan: ProgramPlan; canReplan: boolean; onReplan: () => void }) {
  const ins = plan.insights
  const online = ins.channels.filter(c => c.online).reduce((a, c) => a + c.share, 0)
  return (
    <>
      <div className="plan-head">
        <div>
          <b>{plan.id}</b> · {fmtD(plan.window.start)} – {fmtD(plan.window.end)} · horizon <b>{plan.basis.horizonMonths} bln</b> ·{' '}
          {plan.campaigns.length} kampanye
          <small className="muted"> · dasar: penjualan {fmtD(plan.basis.salesFrom)} – {fmtD(plan.basis.salesTo)} ({plan.basis.salesDays} hari,{' '}
            {plan.basis.outlets} outlet, {plan.basis.menu} menu) · {plan.trigger === 'auto' ? 'otomatis' : 'disusun ulang Bos'}{' '}
            {new Date(plan.createdAt * 1000).toLocaleString('id-ID', { dateStyle: 'short', timeStyle: 'short' })}</small>
        </div>
        {plan.stale && <span className="badge badge-warning">Ada data penjualan baru</span>}
        <button className="pixel-btn small push-right" disabled={!canReplan} onClick={onReplan}>↻ Susun ulang</button>
      </div>
      {plan.notes.length > 0 && <ul className="plan-notes">{plan.notes.map(n => <li key={n}>{n}</li>)}</ul>}

      <div className="plan-insights">
        <div><small>Omset</small><b>{rp(ins.totalSales)}</b><small>{rp(ins.avgDaily)}/hari</small></div>
        <div><small>Tren 30 hari</small><b className={cn((ins.trend30Pct ?? 0) < 0 ? 'neg' : 'pos')}>{pctTxt(ins.trend30Pct)}</b><small>vs 30 hari sebelumnya</small></div>
        <div><small>Hari terkuat</small><b>{ins.bestDay?.day ?? '—'}</b><small>terlemah {ins.worstDay?.day ?? '—'}</small></div>
        <div><small>Kanal online</small><b>{online.toLocaleString('id-ID', { maximumFractionDigits: 1 })}%</b>
          <small>{ins.channels.slice(0, 3).map(c => `${c.channel} ${c.share}%`).join(' · ')}</small></div>
      </div>

      <h4 className="section-title">Kampanye (urut tanggal aksi)</h4>
      {plan.campaigns.length === 0 && <p className="muted">Tidak ada kampanye — lihat catatan di atas.</p>}
      <div className="plan-campaigns">{plan.campaigns.map(c => <CampaignCard key={c.id} c={c} />)}</div>

      {(plan.skipped.length > 0 || plan.runningPromos.length > 0) && (
        <details><summary>Promo berjalan ({plan.runningPromos.length}) & momen yang dilewati ({plan.skipped.length})</summary>
          <ul className="plan-notes">
            {plan.runningPromos.map(p => <li key={p.id}>Berjalan: <b>{p.title}</b> {fmtD(p.start)} – {fmtD(p.end)}</li>)}
            {plan.skipped.map(s => <li key={s.moment + s.date}>{s.moment} ({fmtD(s.date)}): {s.reason}</li>)}
          </ul>
        </details>
      )}

      <details><summary>Riset Scout · {plan.scout.products.length} produk prioritas ({plan.scout.source})</summary>
        {plan.scout.note && <p className="muted">{plan.scout.note}</p>}
        {plan.scout.products.map(p => (
          <div key={p.product} className="scout-row">
            <div><b>{p.product}</b> <small className="muted">· {p.why} · rata-rata {rp(p.avgPrice)}{p.cached ? ' · dari arsip' : ''}</small></div>
            {p.findings.length === 0 ? <small className="muted">Belum ada temuan kompetitor.</small> : (
              <ul>{p.findings.map((f, i) => (
                <li key={i}>{f.competitor} — {f.item}{f.price ? ` ${rp(f.price)}` : ''}{f.promo ? ` · ${f.promo}` : ''}{' '}
                  <a href={f.url} target="_blank" rel="noreferrer noopener">sumber</a>{f.date ? ` · ${f.date}` : ''}</li>))}</ul>
            )}
          </div>
        ))}
      </details>

      <details><summary>Produk teratas wilayah ({plan.topProducts.length})</summary>
        <table className="plan-table"><thead><tr><th>Produk</th><th>Kategori</th><th>Porsi</th><th>Omset</th><th>Pangsa</th><th>Tren</th><th>Harga/HPP</th></tr></thead>
          <tbody>{plan.topProducts.map(p => (
            <tr key={p.product}><td>{p.product}</td><td>{p.category ?? '—'}</td><td>{p.qty.toLocaleString('id-ID')}</td><td>{rp(p.sales)}</td>
              <td>{p.share}%</td><td>{pctTxt(p.trendPct)}</td><td>{p.hasPrice ? '✓' : p.priceCandidate ? `? ${p.priceCandidate}` : '—'}</td></tr>))}</tbody></table>
      </details>
    </>
  )
}

function CampaignCard({ c }: { c: PlanCampaign }) {
  const o = OBJ[c.objective]
  const st = STATUS[c.status] ?? { label: c.status, cls: 'badge-warning' }
  const price = c.finance?.package ? (c.finance.package.finalPrice ?? c.finance.package.price) : null
  return (
    <div className="plan-card">
      <header>
        <span className="plan-date">{fmtD(c.actionDate)}<small> – {fmtD(c.endDate)}</small></span>
        <span className={cn('badge', o.cls)}>{o.label}</span>
        <span className={cn('badge push-right', st.cls)}>{st.label}{price ? ` · Rp${price.toLocaleString('id-ID')}` : ''}</span>
      </header>
      <b className="plan-name">{c.name}</b>
      {c.hook && <i className="muted">“{c.hook}”</i>}
      <small className="muted">Momen: {c.moment}{c.estimate ? ' (tanggal perkiraan)' : ''} · {c.outlets.mode === 'all' ? `semua ${c.outlets.count} outlet` : `fokus ${c.outlets.count} outlet`} · {c.channels.join(', ')}</small>
      <div className="plan-skus">{c.skus.map(s => (
        <span key={s.product} className={cn('sku', !s.hasPrice && 'noprice')} title={`${s.evidence.qty.toLocaleString('id-ID')} porsi · ${rp(s.evidence.sales)} · ${s.evidence.outlets} outlet`}>
          {s.product}<small> · {s.role}{s.hasPrice ? '' : s.priceCandidate ? ` · harga? mirip ${s.priceCandidate}` : ' · harga belum ada'}</small></span>))}</div>
      <details><summary>Finance &amp; keputusan</summary><CampaignReview c={c} /></details>
    </div>
  )
}
