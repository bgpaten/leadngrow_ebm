import { useEffect, useState } from 'react'
import { useOffice } from '../store'
import { officeClient } from '@/services/officeClient'
import type { RoadmapRegion, RoadmapState } from '../types'
import { cn } from '@/lib/utils'

/**
 * M9 · Rencana Tahunan — a calm month-by-month view per region: the moments that matter there (weighted by the
 * region's profile) and the programs on them. Read-only for the Bos (ACC stays per program in Laporan Wilayah), plus
 * a small correction of the region profile: "this moment is stronger / weaker here".
 */

const tgl = (d: string) => new Date(d + 'T00:00:00').toLocaleDateString('id-ID', { day: 'numeric', month: 'short' })
const PROG: Record<string, string> = {
  disusun: 'disusun tim', diajukan: 'menunggu Bos', dipilih: 'di-ACC', berjalan: 'berjalan', melenceng: 'melenceng',
  tercapai: 'tercapai', 'tidak tercapai': 'tidak tercapai',
}
const MOMENTS: [string, string][] = [['ramadan', 'Ramadan'], ['pasca-lebaran', 'Pasca-Lebaran'], ['iduladha', 'Idul Adha'],
  ['natal', 'Natal'], ['imlek', 'Imlek'], ['tahun-baru', 'Tahun Baru'], ['hut-ri', 'HUT RI'], ['back-to-school', 'Kembali Sekolah'],
  ['12.12', 'Promo 12.12'], ['11.11', 'Promo 11.11']]

export function RoadmapDialog() {
  const [data, setData] = useState<RoadmapState | null>(null)
  const [error, setError] = useState('')
  const [region, setRegion] = useState<string>()
  // refetch only when a program in a report changes status (not on every step of the team's work)
  const key = useOffice(s => (s.casefiles?.casefiles ?? []).map(c => c.programs.map(p => p.id + p.status).join()).join('|'))
  const load = () => officeClient.getRoadmap().then(setData).catch(e => setError((e as Error).message))
  useEffect(() => { void load() }, [key])                 // eslint-disable-line react-hooks/exhaustive-deps

  const cur = data?.regions.find(r => r.region === region) ?? data?.regions[0]
  return (
    <div className="dialog-body rr">
      <h2 className="rr-title">Rencana Tahunan</h2>
      <p className="muted rm-lead">Momen yang penting di tiap wilayah dan program di atasnya. Tim mulai menyiapkan program
        secara otomatis — 60 hari sebelum momen besar, 21 hari sebelum momen kecil. Anda cukup memutuskan di Laporan Wilayah.</p>
      {error && <p className="rr-error">{error}</p>}
      {!data && !error && <p className="muted">Memuat…</p>}
      {data && data.regions.length === 0 && <p className="rr-empty">Belum ada wilayah dengan data penjualan.</p>}
      {data && data.regions.length > 1 && (
        <nav className="rr-tabs">
          {data.regions.map(r => <button key={r.region} className={cn('rr-tab', r.region === cur?.region && 'active')}
            onClick={() => setRegion(r.region)}>{r.region}</button>)}
        </nav>
      )}
      {cur && <RegionPlan r={cur} onChanged={load} />}
    </div>
  )
}

function RegionPlan({ r, onChanged }: { r: RoadmapRegion; onChanged: () => void }) {
  const setDialog = useOffice(s => s.setDialog)
  return (
    <article className="rr-report">
      <header className="rr-head">
        <div>
          <h3>{r.region}</h3>
          <small className="muted">{r.months} bulan ke depan · {tgl(r.from)} – {tgl(r.to)}
            {r.religion ? ` · mayoritas ${r.religion}` : ''}{r.profileStatus !== 'selesai' ? ' · profil wilayah belum diriset' : ''}</small>
        </div>
      </header>
      {r.dataRequest && <p className="rr-note"><b>Butuh data:</b> {r.dataRequest.what} — {r.dataRequest.why}.</p>}
      <ol className="rm-months">
        {r.columns.map(c => (
          <li key={c.key} className={cn((c.moments.length || c.programs.length) ? '' : 'quiet')}>
            <h5>{c.label}</h5>
            {c.moments.length === 0 && c.programs.length === 0 && <small className="muted">—</small>}
            {c.moments.map(m => (
              <div key={m.label + m.start} className={cn('rm-moment', m.big && 'big')}>
                <b>{m.label}</b> <small className="muted">{tgl(m.start)}{m.estimate ? ' (perkiraan)' : ''}</small>
                {m.factor !== 1 && <span className={cn('rr-factor', m.factor > 1 ? 'up' : 'down')}>{m.factor > 1 ? 'lebih kuat' : 'lebih lemah'} di sini</span>}
                <small className="rm-prep">disiapkan mulai {tgl(m.prepFrom)}{m.source !== 'umum' ? ` · ${m.source}` : ''}</small>
              </div>
            ))}
            {c.programs.map(p => (
              <button key={p.id} className="rm-program" onClick={() => setDialog({ kind: 'region-report', casefileId: p.casefileId })}>
                {p.title}<small>{PROG[p.status] ?? p.status} · {tgl(p.start)} – {tgl(p.end)}</small>
              </button>
            ))}
          </li>
        ))}
      </ol>
      <p className="muted">Kekuatan momen mengikuti profil wilayah. <button className="pixel-btn small" onClick={() => setDialog({ kind: 'intel' })}>Lihat & koreksi profil {r.region}</button></p>
    </article>
  )
}

/** Bos knows the region best: "Natal is stronger here", "Ramadan is weaker here" — wins over web research. */
export function ProfileCorrection({ region, onChanged }: { region: string; onChanged: () => void }) {
  const isBos = useOffice(s => !s.session.authEnabled || s.session.user?.role === 'bos')
  const [kind, setKind] = useState('natal')
  const [level, setLevel] = useState('1.5')
  const [busy, setBusy] = useState(false)
  const [msg, setMsg] = useState('')
  const save = (factor: number | null) => {
    setBusy(true); setMsg('')
    officeClient.editRegionProfile(region, { factors: { [kind]: factor } })
      .then(() => { setMsg(factor == null ? 'Koreksi dihapus.' : 'Tersimpan. Tim memakai koreksi ini mulai pemindaian berikutnya.'); onChanged() })
      .catch(e => setMsg((e as Error).message)).finally(() => setBusy(false))
  }
  const research = () => {
    setBusy(true); setMsg('')
    officeClient.researchRegionProfile(region).then(() => setMsg('Scout mulai meriset profil wilayah ini.'))
      .catch(e => setMsg((e as Error).message)).finally(() => setBusy(false))
  }
  return (
    <details className="rr-section rr-fold">
      <summary>Koreksi profil wilayah</summary>
      <p className="muted">Anda paling kenal wilayah ini. Koreksi Anda mengalahkan riset web dan rata-rata nasional.</p>
      <div className="rm-correct">
        <select className="pixel-input" value={kind} onChange={e => setKind(e.target.value)}>
          {MOMENTS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
        </select>
        <select className="pixel-input" value={level} onChange={e => setLevel(e.target.value)}>
          <option value="0.4">jauh lebih lemah di sini</option><option value="0.7">lebih lemah di sini</option>
          <option value="1.5">lebih kuat di sini</option><option value="2">jauh lebih kuat di sini</option>
        </select>
        <button className="pixel-btn primary" disabled={!isBos || busy} onClick={() => save(Number(level))}>Simpan</button>
        <button className="pixel-btn ghost" disabled={!isBos || busy} onClick={() => save(null)}>Hapus koreksi</button>
        <button className="pixel-btn ghost" disabled={!isBos || busy} onClick={research}>Riset ulang profil</button>
      </div>
      {msg && <p className="muted">{msg}</p>}
    </details>
  )
}
