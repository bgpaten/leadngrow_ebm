import { useState } from 'react'
import { useOffice } from '../store'
import { officeClient } from '@/services/officeClient'
import type { PlanCampaign, PlanFinance } from '../types'
import { cn } from '@/lib/utils'
import { BannerRow } from './DesignStudio'
import { PdcaCard } from './PdcaPanel'

/** M6c · Antrean persetujuan Bos: per kampanye, urut tanggal aksi terdekat, dengan laporan Finance detail. */

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'Mei', 'Jun', 'Jul', 'Agu', 'Sep', 'Okt', 'Nov', 'Des']
const fmtD = (d?: string | null) => {
  if (!d) return '—'
  const [y, m, dd] = d.split('-')
  return `${+dd} ${MONTHS[+m - 1]} ${y}`
}
const rp = (v: number | null | undefined) => (v == null ? '—' : `Rp${Math.round(v).toLocaleString('id-ID')}`)
const pc = (v: number | null | undefined, d = 1) => (v == null ? '—' : `${v.toLocaleString('id-ID', { maximumFractionDigits: d })}%`)

export const STATUS: Record<string, { label: string; cls: string }> = {
  menunggu_finance: { label: 'Menunggu Finance', cls: 'badge-warning' },
  menunggu_data: { label: 'Menunggu data', cls: 'badge-warning' },
  kembali_ke_strategi: { label: 'Kembali ke Strategi', cls: 'badge-error' },
  menunggu_bos: { label: 'Menunggu Bos', cls: 'st-bos' },
  disetujui: { label: 'Disetujui', cls: 'badge-success' },
  selesai: { label: 'Selesai (PDCA)', cls: 'badge-success' },
  revisi: { label: 'Revisi', cls: 'badge-warning' },
  ditolak: { label: 'Ditolak', cls: 'badge-error' },
}
const DECIDED = new Set(['disetujui', 'revisi', 'ditolak', 'selesai'])
const RANK: Record<string, number> = { menunggu_bos: 0, kembali_ke_strategi: 1, menunggu_data: 2, menunggu_finance: 3, revisi: 4, disetujui: 5, ditolak: 6, selesai: 7 }

export function useQueue(): PlanCampaign[] {
  const plans = useOffice(s => s.plans)
  return plans.flatMap(p => p.campaigns).sort((a, b) =>
    Number(DECIDED.has(a.status)) - Number(DECIDED.has(b.status)) || a.actionDate.localeCompare(b.actionDate) || (RANK[a.status] ?? 9) - (RANK[b.status] ?? 9))
}

export function PlanQueue() {
  const queue = useQueue()
  const [open, setOpen] = useState<string | null>(null)
  const [filter, setFilter] = useState<'open' | 'all'>('open')
  const rows = filter === 'open' ? queue.filter(c => !DECIDED.has(c.status)) : queue
  const waiting = queue.filter(c => c.status === 'menunggu_bos').length
  return (
    <div className="tab-pane">
      <div className="flex items-center gap-2">
        <p className="muted" style={{ margin: 0 }}>Kampanye dari semua Rencana Program, urut tanggal aksi terdekat. <b>{waiting}</b> menunggu keputusan Bos.
          Finance memakai metode perusahaan dari formulir promo di arsip; harga dibulatkan ke Rp500 terdekat dan Bos boleh menyesuaikan.</p>
        <select className="pixel-input push-right" value={filter} onChange={e => setFilter(e.target.value as 'open' | 'all')}>
          <option value="open">Belum diputuskan</option><option value="all">Semua</option>
        </select>
      </div>
      {rows.length === 0 && <p className="muted">Tidak ada kampanye. Rencana Program muncul setelah data wilayah cukup.</p>}
      <div className="queue-list">
        {rows.map(c => (
          <div key={c.id} className={cn('queue-row', open === c.id && 'open')}>
            <button className="queue-head" onClick={() => setOpen(open === c.id ? null : c.id)}>
              <span className="plan-date">{fmtD(c.actionDate)}</span>
              <span className="q-region">{c.region}</span>
              <b className="q-name">{c.name}</b>
              <span className="q-price">{c.finance?.package ? rp(c.finance.package.finalPrice ?? c.finance.package.price) : ''}</span>
              <span className={cn('badge', STATUS[c.status]?.cls)}>{STATUS[c.status]?.label ?? c.status}</span>
            </button>
            {open === c.id && <CampaignReview c={c} />}
          </div>
        ))}
      </div>
    </div>
  )
}

export function CampaignReview({ c }: { c: PlanCampaign }) {
  const isBos = useOffice(s => !s.session.authEnabled || s.session.user?.role === 'bos')
  const f = c.finance
  const [price, setPrice] = useState<string>(String(f?.package?.price ?? ''))
  const [notes, setNotes] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const decide = (d: 'approve' | 'revise' | 'reject') => {
    setBusy(true); setError('')
    const p = Number(price)
    officeClient.decidePlanCampaign(c.id, d, notes, d === 'approve' && p && p !== f?.package?.price ? p : undefined)
      .catch(e => setError((e as Error).message)).finally(() => setBusy(false))
  }
  return (
    <div className="review">
      <small className="muted">{c.moment}{c.estimate ? ' (tanggal perkiraan)' : ''} · {fmtD(c.actionDate)} – {fmtD(c.endDate)} ·{' '}
        {c.outlets.mode === 'all' ? `semua ${c.outlets.count} outlet` : `fokus ${c.outlets.count} outlet`} · {c.channels.join(', ')}</small>
      {c.hook && <i className="muted">“{c.hook}”</i>}
      {!f ? <p className="muted">Finance belum menghitung kampanye ini.</p> : <FinanceReport f={f} />}
      {c.design ? <BannerRow c={c} compact /> : c.status === 'menunggu_bos' && <small className="muted">🎨 Desainer sedang menyiapkan banner…</small>}
      {f?.package && (
        <div className="report-links">
          <a className="pixel-btn small" href={`/bridge/reports/campaign/${encodeURIComponent(c.id)}.pdf`}>⬇ PDF</a>
          <a className="pixel-btn small" href={`/bridge/reports/campaign/${encodeURIComponent(c.id)}.xlsx`}>⬇ Excel (Promo · Target · Budget)</a>
          <small className="muted">formulir pengajuan promo, format perusahaan</small>
        </div>
      )}
      {(c.pdca || c.status === 'disetujui') && <PdcaCard c={c} />}
      <details><summary>Alasan Strategi</summary><ul className="plan-notes">{c.rationale.map((r, i) => <li key={i}>{r}</li>)}</ul></details>
      {c.decision && (
        <p className="decision-note">Keputusan <b>{STATUS[c.status]?.label}</b> oleh {c.decision.by} · {new Date(c.decision.at * 1000).toLocaleString('id-ID', { dateStyle: 'short', timeStyle: 'short' })}
          {c.decision.finalPrice != null && c.decision.finalPrice !== c.decision.financePrice && <> · harga {rp(c.decision.finalPrice)} (Finance {rp(c.decision.financePrice)})</>}
          {c.decision.notes && <> · “{c.decision.notes}”</>}</p>
      )}
      {!DECIDED.has(c.status) && (
        <div className="decide-row">
          {c.status === 'menunggu_bos' && (
            <label>Harga promo final
              <input className="pixel-input" type="number" step={500} min={0} value={price} disabled={!isBos} onChange={e => setPrice(e.target.value)} /></label>
          )}
          <input className="pixel-input" placeholder="Catatan (wajib untuk revisi)" value={notes} disabled={!isBos} onChange={e => setNotes(e.target.value)} />
          {c.status === 'menunggu_bos' && <button className="pixel-btn primary small" disabled={!isBos || busy} onClick={() => decide('approve')}>✓ Setujui</button>}
          <button className="pixel-btn small" disabled={!isBos || busy || !notes.trim()} onClick={() => decide('revise')}>↺ Revisi</button>
          <button className="pixel-btn small" disabled={!isBos || busy} onClick={() => decide('reject')}>✕ Tolak</button>
          {!isBos && <small className="muted">Hanya Bos yang bisa memutuskan.</small>}
        </div>
      )}
      {error && <p className="text-red-400">⚠ {error}</p>}
    </div>
  )
}

function FinanceReport({ f }: { f: PlanFinance }) {
  const pkg = f.package
  const m = f.method
  return (
    <div className="fin-report">
      {f.missing.length > 0 && (
        <div className="fin-missing"><b>Finance berhenti — data kurang:</b>
          <ul>{f.missing.map((x, i) => <li key={i}>{x.text}{x.candidate ? ` (kandidat nama di COGS: ${x.candidate} — perlu konfirmasi)` : ''}</li>)}</ul>
          <small className="muted">Isi lewat Pusat Data → Kecukupan → Kebutuhan HPP &amp; harga. Finance menghitung ulang otomatis begitu data masuk.</small>
        </div>
      )}
      {f.warnings.map((w, i) => <p key={i} className="fin-warn">⚠ {w}</p>)}
      {m?.cutPct != null && (
        <small className="muted">Metode perusahaan: potongan <b>{pc(m.cutPct)}</b> dari margin (diukur dari {m.cutAgree}/{m.cutSamples} item formulir) ·
          dicek ulang ke {m.packagesMatched}/{m.packagesChecked} paket formulir · pembulatan {m.rounding} · profit terendah disetujui {pc(m.minProfitPct)}</small>
      )}
      {pkg && (
        <>
          <table className="plan-table">
            <thead><tr><th>Item</th><th>Harga inc PB1</th><th>Harga ex PB1</th><th>HPP</th><th>Margin</th><th>Potongan</th><th>Setelah potongan</th><th>Profit item</th></tr></thead>
            <tbody>{pkg.items.map(i => (
              <tr key={i.name}><td>{i.name}</td><td>{rp(i.priceInc)}</td><td>{rp(i.priceEx)}</td><td>{rp(i.hpp)}</td><td>{rp(i.margin)}</td>
                <td>{rp(i.slashing)}</td><td>{rp(i.priceAfter)}</td><td>{pc(i.profitPct)}</td></tr>))}</tbody>
          </table>
          <div className="plan-insights">
            <div><small>Harga normal</small><b>{rp(pkg.normalPrice)}</b><small>Σ harga resto</small></div>
            <div><small>Hitungan in PB1</small><b>{rp(pkg.inTax)}</b><small>Σ setelah potongan × 1,1</small></div>
            <div><small>Harga promo Finance</small><b>{rp(pkg.price)}</b><small>Rp500 terdekat ({pkg.roundingDelta >= 0 ? '+' : ''}{rp(pkg.roundingDelta)})</small></div>
            <div><small>Profit paket</small><b>{pc(pkg.profitPct)}</b><small>hemat pelanggan {pc(pkg.savingPct)}</small></div>
            {pkg.finalPrice != null && <div><small>Harga final Bos</small><b>{rp(pkg.finalPrice)}</b><small>profit {pc(pkg.finalProfitPct)}</small></div>}
          </div>
          <small className="muted">Sumber harga/HPP: {pkg.sources.map(s => `${s.product} ← ${s.source}`).join(' · ')}</small>
        </>
      )}
      {f.targets && (
        <details open><summary>Target per outlet · {f.targets.outlets.length} outlet · target {pc(f.targets.targetPct)} · omset 30 hari {rp(f.targets.omset30)} · profit 30 hari {rp(f.targets.finalProfit30 ?? f.targets.profit30)}</summary>
          <small className="muted">Rata-rata omset harian = penjualan {fmtD(f.targets.from)} – {fmtD(f.targets.to)} ÷ jumlah hari data per outlet.
            {f.targets.sheetDivisor ? ` (Sheet Target wilayah memakai pembagi ${f.targets.sheetDivisor} hari.)` : ''}</small>
          <table className="plan-table">
            <thead><tr><th>Outlet</th><th>Hari</th><th>Rata-rata/hari</th><th>Target omset/hari</th><th>Target paket/hari</th><th>Profit/hari</th></tr></thead>
            <tbody>{f.targets.outlets.slice(0, 60).map(o => (
              <tr key={o.outlet}><td>{o.outlet}</td><td>{o.days}</td><td>{rp(o.avgDaily)}</td><td>{rp(o.targetOmset)}</td>
                <td>{(o.finalPkgs ?? o.targetPkgs)?.toLocaleString('id-ID', { maximumFractionDigits: 2 }) ?? '—'}</td><td>{rp(o.finalProfit ?? o.profit)}</td></tr>))}</tbody>
          </table>
        </details>
      )}
      {f.budget && (
        <details><summary>Budget media · {rp(f.budget.total)} · sisa terhadap profit 30 hari {rp(f.budget.vsProfit30)}</summary>
          <small className="muted">Dari budget formulir terakhir wilayah ini ({f.budget.fromPromo}).</small>
          <table className="plan-table"><thead><tr><th>Item</th><th>Jml</th><th>Harga</th><th>Total</th><th>Sumber</th></tr></thead>
            <tbody>{f.budget.items.map((b, i) => <tr key={i}><td>{b.item}</td><td>{b.qty ?? '—'}</td><td>{rp(b.price)}</td><td>{rp(b.total)}</td><td>{b.source}</td></tr>)}</tbody></table>
        </details>
      )}
    </div>
  )
}
