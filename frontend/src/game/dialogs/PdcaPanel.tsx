import { useState } from 'react'
import { useOffice } from '../store'
import { officeClient } from '@/services/officeClient'
import type { PlanCampaign, PlanPdca } from '../types'
import { cn } from '@/lib/utils'

/** M6e · PDCA nyata: hasil kampanye vs standar §10.5, usulan perombakan, Pola, konektor sosmed. */

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'Mei', 'Jun', 'Jul', 'Agu', 'Sep', 'Okt', 'Nov', 'Des']
const fmtD = (d?: string | null) => {
  if (!d) return '—'
  const [y, m, dd] = d.split('-')
  return `${+dd} ${MONTHS[+m - 1]} ${y}`
}
const rp = (v: number | null | undefined) => (v == null ? '—' : `Rp${Math.round(v).toLocaleString('id-ID')}`)
const pc = (v: number | null | undefined) => (v == null ? '—' : `${v > 0 ? '+' : ''}${v.toLocaleString('id-ID', { maximumFractionDigits: 1 })}%`)
const STD_LABEL: Record<string, string> = {
  regionUpliftPct: 'Omset wilayah naik lebih dari (%)', outletDropPct: 'Resto sakit bila omset turun lebih dari (%)',
  minAchievementPct: 'Resto sakit bila capaian paket di bawah (%)', minCoveragePct: 'Minimal hari data penjualan (%)',
}

export function PdcaPanel() {
  const pdca = useOffice(s => s.pdca)
  const plans = useOffice(s => s.plans)
  const isBos = useOffice(s => !s.session.authEnabled || s.session.user?.role === 'bos')
  const [draft, setDraft] = useState<Record<string, string>>({})
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const run = (fn: () => Promise<unknown>) => { setBusy(true); setError(''); fn().catch(e => setError((e as Error).message)).finally(() => setBusy(false)) }
  const evaluated = plans.flatMap(p => p.campaigns).filter(c => c.pdca).sort((a, b) => b.actionDate.localeCompare(a.actionDate))
  const awaiting = plans.flatMap(p => p.campaigns).filter(c => c.status === 'disetujui' && !c.pdca)
  const proposals = [...(pdca?.proposals ?? [])].sort((a, b) => Number(a.status !== 'open') - Number(b.status !== 'open') || b.createdAt - a.createdAt)
  const std = pdca?.standard

  return (
    <div className="tab-pane pdca-panel">
      <p className="muted" style={{ marginTop: 0 }}>Kampanye yang disetujui dievaluasi otomatis setelah periodenya selesai dan laporan penjualan periode itu
        (plus periode pembanding dengan panjang sama sebelum promo) sudah diunggah. Standar: <b>omset naik dan tidak ada resto sakit</b>.</p>
      {error && <p className="text-red-400">⚠ {error}</p>}

      <h4 className="section-title">Usulan perombakan ({proposals.filter(p => p.status === 'open').length} menunggu Bos)</h4>
      {proposals.length === 0 ? <p className="muted">Belum ada — usulan muncul bila hasil kampanye belum memenuhi standar.</p> : (
        <div className="prop-list">{proposals.map(p => (
          <div key={p.id} className={cn('prop', p.status !== 'open' && 'done')}>
            <div><b>{p.id}</b> <span className="badge badge-warning">{p.kind.replace('_', ' ')}</span> {p.text}</div>
            {p.status === 'open' ? (
              <div className="flex gap-2">
                <button className="pixel-btn small primary" disabled={!isBos || busy} onClick={() => run(() => officeClient.decideProposal(p.id, true))}>✓ Terima &amp; ajukan ulang</button>
                <button className="pixel-btn small" disabled={!isBos || busy} onClick={() => run(() => officeClient.decideProposal(p.id, false))}>✕ Tolak</button>
              </div>
            ) : <small className="muted">{p.status} oleh {p.decidedBy} · {p.decidedAt ? new Date(p.decidedAt * 1000).toLocaleString('id-ID', { dateStyle: 'short', timeStyle: 'short' }) : ''}</small>}
          </div>
        ))}</div>
      )}

      <h4 className="section-title">Hasil kampanye ({evaluated.length})</h4>
      {awaiting.length > 0 && <small className="muted">{awaiting.length} kampanye disetujui menunggu periodenya selesai: {awaiting.map(c => `${c.name} (s.d. ${fmtD(c.endDate)})`).join(' · ')}</small>}
      {evaluated.length === 0 && <p className="muted">Belum ada kampanye yang selesai dievaluasi.</p>}
      {evaluated.map(c => <PdcaCard key={c.id} c={c} />)}

      <h4 className="section-title">Pola promo berhasil ({pdca?.patterns.length ?? 0})</h4>
      {(pdca?.patterns ?? []).length === 0 ? <p className="muted">Belum ada. Kampanye yang berhasil disimpan sebagai pola dan dipakai lagi oleh Strategi pada momen yang sama.</p> : (
        <table className="plan-table"><thead><tr><th>Pola</th><th>Momen</th><th>Wilayah</th><th>Tujuan</th><th>SKU</th><th>Mekanik</th><th>Hasil</th></tr></thead>
          <tbody>{pdca!.patterns.map(p => (
            <tr key={p.id}><td>{p.id}</td><td>{p.moment}</td><td>{p.region}</td><td>{p.objective}</td><td>{p.skus.join(' + ')}</td>
              <td>{p.mechanic} · {rp(p.price)}</td><td>omset {pc(p.result.regionUpliftPct)} · paket {p.result.achievementPct ?? '—'}%</td></tr>))}</tbody></table>
      )}

      <h4 className="section-title">Standar keberhasilan</h4>
      {std && (
        <div className="std-grid">
          {Object.entries(std).map(([k, v]) => (
            <label key={k}>{STD_LABEL[k] ?? k}
              <input className="pixel-input" type="number" disabled={!isBos} value={draft[k] ?? String(v)} onChange={e => setDraft({ ...draft, [k]: e.target.value })} /></label>
          ))}
          <button className="pixel-btn small" disabled={!isBos || busy || Object.keys(draft).length === 0}
            onClick={() => run(async () => { await officeClient.setPdcaStandard(Object.fromEntries(Object.entries(draft).map(([k, v]) => [k, Number(v)]))); setDraft({}) })}>Simpan standar</button>
        </div>
      )}

      <h4 className="section-title">Konektor insight media sosial</h4>
      <ul className="plan-notes">{(pdca?.connectors ?? []).map(c => (
        <li key={c.id}><b>{c.name}</b> — {c.status}{c.rows != null ? ` · ${c.rows} baris${c.dateFrom ? ` (${fmtD(c.dateFrom)} – ${fmtD(c.dateTo)})` : ''}` : ''}{c.note ? ` · ${c.note}` : ''}</li>))}</ul>
      <small className="muted">Insight sosmed ditampilkan sebagai pelengkap, bukan syarat berhasil, sampai API tersedia.</small>
    </div>
  )
}

export function PdcaCard({ c }: { c: PlanCampaign }) {
  const r = c.pdca as PlanPdca
  const isBos = useOffice(s => !s.session.authEnabled || s.session.user?.role === 'bos')
  const [busy, setBusy] = useState(false)
  if (!r) return null
  return (
    <div className={cn('pdca-card', r.status === 'dievaluasi' && (r.success ? 'ok' : 'bad'))}>
      <header>
        <b>{c.name}</b> <small className="muted">· {c.region} · {fmtD(r.period.from)} – {fmtD(r.period.to)} vs {fmtD(r.comparison.from)} – {fmtD(r.comparison.to)}</small>
        <span className={cn('badge push-right', r.status !== 'dievaluasi' ? 'badge-warning' : r.success ? 'badge-success' : 'badge-error')}>
          {r.status !== 'dievaluasi' ? 'Menunggu data' : r.success ? 'BERHASIL' : 'Belum berhasil'}{r.status === 'dievaluasi' && !r.final ? ' (sementara)' : ''}</span>
      </header>
      {r.status !== 'dievaluasi' ? <p className="muted">Butuh {r.missing}.</p> : (
        <>
          <ul className="checks">
            <li className={cn(r.checks!.regionUp ? 'ok' : 'bad')}>Omset wilayah {pc(r.region!.upliftPct)} ({rp(r.region!.avgDailyBefore)} → {rp(r.region!.avgDaily)} per hari)</li>
            <li className={cn(r.checks!.packageTarget ? 'ok' : 'bad')}>Paket promo {r.package!.sold.toLocaleString('id-ID')} terjual · omset {rp(r.package!.omset)} vs target {rp(r.package!.targetOmset)} ({r.package!.achievementPct ?? '—'}%)</li>
            <li className={cn(r.checks!.noSickOutlet ? 'ok' : 'bad')}>Resto sakit: {r.sickOutlets!.length ? r.sickOutlets!.join(', ') : 'tidak ada'}</li>
            <li className={cn(r.checks!.profit ? 'ok' : 'bad')}>Profit paket {r.package!.profitPct ?? '—'}% (terendah disetujui {r.package!.minProfitPct ?? '—'}%)</li>
          </ul>
          <details><summary>Per outlet ({r.outlets!.length}) · atribusi: {r.attribution}</summary>
            <table className="plan-table"><thead><tr><th>Outlet</th><th>Sebelum/hari</th><th>Selama/hari</th><th>Perubahan</th><th>Paket</th><th>Target</th><th>Capaian</th></tr></thead>
              <tbody>{r.outlets!.map(o => (
                <tr key={o.outlet} className={cn(o.sick && 'sick')}><td>{o.sick ? '🤒 ' : ''}{o.outlet}</td><td>{rp(o.avgDailyBefore)}</td><td>{rp(o.avgDaily)}</td>
                  <td>{pc(o.changePct)}</td><td>{o.pkgs}</td><td>{o.targetPkgs}</td><td>{o.achievementPct ?? '—'}%</td></tr>))}</tbody></table>
          </details>
          {r.social!.length > 0 && <small className="muted">Sosmed selama periode: {r.social!.map(s => `${s.platform} ${s.posts} posting · reach ${s.reach ?? '—'} · engagement ${s.engagement ?? '—'}`).join(' | ')}</small>}
        </>
      )}
      {c.status === 'disetujui' && (
        <button className="pixel-btn small" disabled={!isBos || busy} onClick={() => { setBusy(true); officeClient.evaluatePdca(c.id).finally(() => setBusy(false)) }}>↻ Evaluasi sekarang</button>
      )}
    </div>
  )
}
