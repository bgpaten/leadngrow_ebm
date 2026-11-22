import { useOffice } from '../store'
import type { Campaign, PdcaMetric } from '../types'
import { cn } from '@/lib/utils'

/** Tahap 9 + PRD §7 KPIs — War Room PDCA. */
export function WarRoomDialog() {
  const campaigns = useOffice(s => s.campaigns)
  const sources = useOffice(s => s.sources)

  // KPI 3: every approved campaign within the financial corridor.
  const approved = campaigns.filter(c => c.signedBy || ['APPROVED', 'LIVE', 'DONE'].includes(c.status))
  const compliant = approved.filter(c => c.discountPct <= 30 && c.netMarginPct >= 20)
  const compliance = approved.length ? Math.round((compliant.length / approved.length) * 100) : null
  // KPI 1: schema extraction accuracy over tabular sources.
  const tabular = sources.filter(s => (s.kind === 'table' || s.type === 'api') && typeof s.schemaAccuracy === 'number' && s.status !== 'untested')
  const accuracy = tabular.length ? Math.round(tabular.reduce((a, s) => a + (s.schemaAccuracy ?? 0), 0) / tabular.length) : null
  const withPdca = campaigns.filter(c => c.pdca?.overall_achievement_pct !== undefined)
  const anyDemo = withPdca.some(c => c.pdca?.demo)

  return (
    <div className="dialog-body wide">
      <h2 className="dialog-title"><span>🛰️</span> WAR ROOM PDCA · Tahap 9</h2>
      <div className="kpi-row">
        <Kpi label="Akurasi ekstraksi skema" value={accuracy === null ? '—' : `${accuracy}%`} ok={accuracy === null ? undefined : accuracy > 95}
          hint={`${tabular.length} sumber tabel/API · target >95%`} />
        <Kpi label="Kepatuhan finansial" value={compliance === null ? '—' : `${compliance}%`} ok={compliance === null ? undefined : compliance === 100}
          hint={`${compliant.length}/${approved.length} kampanye disetujui dalam koridor · target 100%`} />
        <Kpi label="Kampanye selesai" value={String(campaigns.filter(c => c.status === 'DONE').length)}
          hint={`${campaigns.filter(c => c.status === 'REJECTED').length} ditolak · ${campaigns.length} total`} />
        <Kpi label="Rata-rata capaian PDCA" value={withPdca.length ? `${Math.round(withPdca.reduce((a, c) => a + (c.pdca!.overall_achievement_pct ?? 0), 0) / withPdca.length)}%` : '—'}
          hint={anyDemo ? 'angka demo sampai API sosmed/POS tersambung' : 'plan vs actual'} />
      </div>
      {withPdca.length === 0 && <p className="muted">Belum ada kampanye yang sampai Tahap 9.</p>}
      {withPdca.map(c => <PdcaCard key={c.id} c={c} />)}
      <div className="pdca-wheel">🔄 Plan → Do → Check → Act → laporan kembali ke Ruang Arsip sebagai input Tahap 1</div>
    </div>
  )
}

function Kpi({ label, value, hint, ok }: { label: string; value: string; hint: string; ok?: boolean }) {
  return (
    <div className={cn('kpi-card', ok === true && 'ok', ok === false && 'bad')}>
      <small>{label}</small><b>{value}</b><span>{hint}</span>
    </div>
  )
}

const METRICS: [keyof NonNullable<Campaign['pdca']>, string][] = [['views', '👁 Views'], ['engagement', '💬 Interaksi'], ['conversions', '🎯 Konversi'], ['revenue', '💰 Omzet']]

function PdcaCard({ c }: { c: Campaign }) {
  const p = c.pdca!
  return (
    <div className="pdca-card">
      <div className="flex items-center gap-2"><b>{c.title}</b>
        <span className={cn('badge', p.status === 'on_track' ? 'badge-success' : p.status === 'at_risk' ? 'badge-warning' : 'badge-error')}>
          {p.status} · {p.overall_achievement_pct}%</span>
        {p.demo && <span className="warn-chip">demo</span>}</div>
      {METRICS.map(([k, label]) => {
        const m = p[k] as PdcaMetric | undefined
        if (!m || typeof m !== 'object') return null
        const pct = Math.min(140, m.achievement_pct)
        return (
          <div key={String(k)} className="pdca-bar">
            <span>{label}</span>
            <div className="bar"><i style={{ width: `${(pct / 140) * 100}%` }} className={cn(m.achievement_pct >= 90 ? 'ok' : m.achievement_pct >= 70 ? 'mid' : 'bad')} />
              <em style={{ left: `${(100 / 140) * 100}%` }} title="target plan" /></div>
            <span className="muted">{m.actual.toLocaleString('id-ID')} / {m.plan.toLocaleString('id-ID')} ({m.achievement_pct}%)</span>
          </div>
        )
      })}
    </div>
  )
}
