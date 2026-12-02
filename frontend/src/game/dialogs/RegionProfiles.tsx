import { useEffect, useState } from 'react'
import { useOffice } from '../store'
import { officeClient } from '@/services/officeClient'
import { cn } from '@/lib/utils'
import { ProfileCorrection } from './Roadmap'

/** Menara Pengamat · Profil wilayah: what Scout found about each region (with sources) and the Bos corrections. */

interface Fact { fact: string; url: string }
interface Profile {
  region: string; status?: string; researchedAt?: number; error?: string | null
  religion?: { majority: string; note: string; url: string | null } | null
  payday?: { day: number; note: string; url: string | null } | null
  localEvents?: { name: string; month: number; day: number | null; strength: number; note: string; url?: string; source?: string }[]
  factors: Record<string, { value: number; source: string; reason: string }>
  override?: { religion?: string | null; note?: string | null; factors?: Record<string, number> }
  [section: string]: unknown
}
interface ProfilesState { profiles: Record<string, Profile>; moments: Record<string, string>; sections: Record<string, string>; running: string[]; hermes: boolean }

const MONTH = ['Jan', 'Feb', 'Mar', 'Apr', 'Mei', 'Jun', 'Jul', 'Agu', 'Sep', 'Okt', 'Nov', 'Des']

export function RegionProfiles() {
  const [st, setSt] = useState<ProfilesState | null>(null)
  const [region, setRegion] = useState('')
  const [msg, setMsg] = useState('')
  const isBos = useOffice(s => !s.session.authEnabled || s.session.user?.role === 'bos')
  const load = () => officeClient.getProfiles().then(x => setSt(x as ProfilesState)).catch(e => setMsg((e as Error).message))
  useEffect(() => { void load() }, [])
  if (!st) return <p className="muted">{msg || 'Memuat…'}</p>
  const names = Object.keys(st.profiles)
  const reg = region || names[0]
  const p = reg ? st.profiles[reg] : null
  const running = st.running.includes(reg)
  const strong = p ? Object.entries(p.factors).filter(([, f]) => f.value !== 1).sort((a, b) => b[1].value - a[1].value) : []
  const sections = p ? Object.entries(st.sections).filter(([k]) => Array.isArray(p[k]) && (p[k] as Fact[]).length) : []

  return (
    <div>
      <p className="dialog-lead">Scout meriset setiap wilayah: agama mayoritas, event lokal, tanggal gajian, ekonomi, cuaca, kanal yang dipakai warga.
        Dari sini kekuatan tiap momen promo berbeda per wilayah.{!st.hermes && ' Mesin AI sedang mati, jadi riset web belum bisa berjalan.'}</p>
      {names.length === 0 ? <p className="empty-note">Belum ada wilayah. Masukkan data penjualan di Pusat Data dulu.</p> : (
        <div className="pixel-tabs">{names.map(n => <button key={n} className={cn(reg === n && 'active')} onClick={() => setRegion(n)}>{n}</button>)}</div>
      )}
      {p && (
        <>
          <div className="card">
            <div className="card-row">
              <div className="grow">
                <h4>{reg}{(p.override?.religion || p.religion?.majority) ? ` · mayoritas ${p.override?.religion || p.religion?.majority}` : ''}</h4>
                <span className="muted">{p.researchedAt ? `Diriset ${new Date(p.researchedAt * 1000).toLocaleDateString('id-ID', { dateStyle: 'medium' })}`
                  : p.status === 'gagal' || p.status === 'tidak tersedia' ? `Riset belum berhasil: ${p.error ?? p.status}` : 'Belum diriset'}
                  {p.religion?.note ? ` · ${p.religion.note}` : ''}</span>
              </div>
              <button className="pixel-btn small" disabled={!isBos || running || !st.hermes}
                onClick={() => officeClient.researchRegionProfile(reg).then(() => { setMsg('Scout mulai meriset wilayah ini.'); setTimeout(load, 1500) })
                  .catch(e => setMsg((e as Error).message))}>{running ? 'Scout meriset…' : 'Riset sekarang'}</button>
            </div>
          </div>

          <h4 className="section-title">Kekuatan momen di {reg}</h4>
          {strong.length === 0 ? <p className="muted">Semua momen memakai kekuatan rata-rata nasional.</p> : (
            <div className="chips">{strong.map(([k, f]) => (
              <span key={k} className="chip" title={f.reason}>{st.moments[k] ?? k} <b className={f.value > 1 ? 'pos' : 'neg'}>×{f.value}</b> <small>· {f.source}</small></span>
            ))}</div>
          )}

          {(p.localEvents?.length ?? 0) > 0 && <>
            <h4 className="section-title">Event lokal</h4>
            <ul className="rr-plain">{p.localEvents!.map(e => (
              <li key={e.name}><b>{e.name}</b> · {e.day ? `${e.day} ` : ''}{MONTH[e.month - 1]}{e.note ? ` — ${e.note}` : ''}
                {e.url && <> · <a href={e.url} target="_blank" rel="noreferrer">sumber</a></>}</li>))}</ul>
          </>}

          {(sections.length > 0 || p.payday) && <>
            <h4 className="section-title">Temuan Scout</h4>
            <div className="grid-2">
              {p.payday && <div className="card"><h4>Gajian</h4>tanggal {p.payday.day}{p.payday.note ? ` · ${p.payday.note}` : ''}</div>}
              {sections.map(([k, label]) => (
                <div key={k} className="card"><h4>{label}</h4>
                  <ul className="rr-plain">{(p[k] as Fact[]).map(f => <li key={f.fact}>{f.fact} <a href={f.url} target="_blank" rel="noreferrer">sumber</a></li>)}</ul>
                </div>
              ))}
            </div>
          </>}

          <ProfileCorrection region={reg} onChanged={load} />
        </>
      )}
      {msg && <p className="muted">{msg}</p>}
    </div>
  )
}
