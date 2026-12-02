import { useState } from 'react'
import { useOffice } from '../store'
import { officeClient, OFFICE_MODE } from '../../services/officeClient'
import { CompetitorPanel } from './CompetitorPanel'
import { RegionProfiles } from './RegionProfiles'

/** Tahap 2 — Menara Pengamat: market & competitor scan through Hermes web search. */
export function IntelDialog() {
  const [tab, setTab] = useState<'kompetitor' | 'profil'>('kompetitor')
  if (OFFICE_MODE !== 'bridge') return <FreeScan />
  return (
    <div className="dialog-body">
      <h2 className="dialog-title">Menara Pengamat</h2>
      <p className="dialog-lead">Ruang kerja Scout: siapa pesaing di tiap wilayah, dan seperti apa wilayahnya.</p>
      <div className="pixel-tabs">
        <button className={tab === 'kompetitor' ? 'active' : ''} onClick={() => setTab('kompetitor')}>Kompetitor</button>
        <button className={tab === 'profil' ? 'active' : ''} onClick={() => setTab('profil')}>Profil wilayah</button>
      </div>
      {tab === 'kompetitor' ? <CompetitorPanel /> : <RegionProfiles />}
    </div>
  )
}

function FreeScan({ embedded = false }: { embedded?: boolean }) {
  const intel = useOffice(s => s.intel)
  const [query, setQuery] = useState(intel?.query ?? 'promo kopi susu & minuman kemasan')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const scan = async () => {
    setBusy(true); setError('')
    try { await officeClient.intelScan(query, true) } catch (e) { setError((e as Error).message) } finally { setBusy(false) }
  }
  const age = intel ? Math.round((Date.now() / 1000 - intel.at) / 60) : null
  return (
    <div className={embedded ? 'tab-pane' : 'dialog-body'}>
      {!embedded && <h2 className="dialog-title"><span>📡</span> MENARA PENGAMAT · Cek Ombak Eksternal (Tahap 2)</h2>}
      <div className="flex gap-2 items-center mb-2">
        <input className="pixel-input" value={query} onChange={e => setQuery(e.target.value)} maxLength={200} aria-label="Topik scan" />
        <button className="pixel-btn primary" disabled={busy || !query.trim()} onClick={scan}>{busy ? '⏳ Scout mencari…' : '🔍 Scan Web'}</button>
      </div>
      <small className="muted">
        {OFFICE_MODE === 'bridge' ? 'Hermes memakai web_search publik (bukan scraping halaman GoFood/IG yang butuh login). Bisa 30–90 detik. Hasil dipakai Tahap 2 selama 24 jam.'
          : 'Mode mock: hasil contoh.'}
      </small>
      {error && <p className="text-red-400">⚠ {error}</p>}
      {intel && (
        <>
          <div className="intel-summary"><b>Ringkasan</b> <span className="muted">· "{intel.query}" · {age === 0 ? 'baru saja' : `${age} menit lalu`} · {intel.source}</span>
            <p>{intel.summary}</p></div>
          <div className="intel-grid">
            {intel.findings.length === 0 && <p className="muted">Tidak ada temuan dengan sumber yang bisa diverifikasi.</p>}
            {intel.findings.map((f, i) => (
              <div key={i} className="intel-card">
                <b>{f.source} · {f.title}</b><p>{f.detail}</p>
                <small className="muted">{f.date ? `terbit ${f.date}` : 'tanggal terbit tidak diketahui'}</small>{' '}
                {f.url && /^https?:\/\//.test(f.url) && <a href={f.url} target="_blank" rel="noopener noreferrer">sumber ↗</a>}
              </div>
            ))}
          </div>
        </>
      )}
    </div>
  )
}
