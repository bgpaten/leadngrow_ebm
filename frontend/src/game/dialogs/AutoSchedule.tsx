import { useEffect, useState } from 'react'
import { useOffice } from '../store'
import { officeClient } from '@/services/officeClient'

/**
 * Jadwal otomatis (replaces the old trigger console): when the team works on its own, in plain words, with the few
 * settings the Bos may want to change. The old "campaign on day 20" / "stock trigger" rules belonged to the pre-M8
 * lane and are no longer shown.
 */

const when = (t?: number | null) => (t ? new Date(t * 1000).toLocaleString('id-ID', { dateStyle: 'medium', timeStyle: 'short' }) : 'belum pernah')
const every = (m?: number) => (!m ? '—' : m < 60 ? `${m} menit` : m === 1440 ? 'sehari sekali' : `${m / 60} jam`)

export function AutoScheduleDialog() {
  const g = useOffice(s => s.google)
  const an = useOffice(s => s.analyst)
  const isBos = useOffice(s => !s.session.authEnabled || s.session.user?.role === 'bos')
  const setDialog = useOffice(s => s.setDialog)
  const R = an?.rules ?? {}
  const [big, setBig] = useState(R.momentLeadBig ?? 60)
  const [small, setSmall] = useState(R.momentLeadSmall ?? 21)
  const [busy, setBusy] = useState('')
  const [msg, setMsg] = useState('')
  useEffect(() => { if (R.momentLeadBig) setBig(R.momentLeadBig); if (R.momentLeadSmall) setSmall(R.momentLeadSmall) }, [R.momentLeadBig, R.momentLeadSmall])

  const run = (key: string, fn: () => Promise<unknown>, ok: string) => {
    setBusy(key); setMsg('')
    fn().then(() => setMsg(ok)).catch(e => setMsg((e as Error).message)).finally(() => setBusy(''))
  }
  const dirty = big !== (R.momentLeadBig ?? 60) || small !== (R.momentLeadSmall ?? 21)

  return (
    <div className="dialog-body">
      <h2 className="dialog-title">Jadwal otomatis</h2>
      <p className="dialog-lead">Hal-hal yang dikerjakan tim tanpa perlu disuruh. Hasilnya selalu berakhir di Baki Bos untuk Anda putuskan.</p>

      <div className="card">
        <div className="card-row">
          <div className="grow"><h4>Tarik data Google Sheets</h4>
            <span className="muted">{g?.auth.connected ? `Setiap ${every(g.config.intervalMin)} · terakhir ${when(g.last?.at)}` : 'Google Sheets belum tersambung'}</span></div>
          <button className="pixel-btn small" onClick={() => setDialog({ kind: 'data-api', tab: 'api' })}>Atur di Pusat Data</button>
        </div>
      </div>

      <div className="card">
        <div className="card-row">
          <div className="grow"><h4>Analis membaca data & menandai sinyal</h4>
            <span className="muted">Setiap jam dan setiap kali data baru masuk · terakhir {when(an?.lastRun?.at)}</span></div>
          <button className="pixel-btn small" disabled={!isBos || !!busy} onClick={() => run('scan', officeClient.runAnalyst, 'Analis mulai membaca data.')}>
            {busy === 'scan' ? 'Membaca…' : 'Baca sekarang'}</button>
        </div>
      </div>

      <div className="card">
        <h4>Kalender menyiapkan program momen</h4>
        <p className="muted" style={{ marginTop: 0 }}>Untuk tiap wilayah, sesuai kekuatan momen di sana (Natal kuat di Manado, Ramadan kuat di wilayah mayoritas muslim).</p>
        <div className="card-row">
          <label>Momen besar disiapkan <input className="pixel-input" style={{ width: 70, display: 'inline-block' }} type="number" min={7} max={180}
            value={big} disabled={!isBos} onChange={e => setBig(Number(e.target.value))} /> hari sebelumnya</label>
          <label>Momen kecil <input className="pixel-input" style={{ width: 70, display: 'inline-block' }} type="number" min={7} max={90}
            value={small} disabled={!isBos} onChange={e => setSmall(Number(e.target.value))} /> hari sebelumnya</label>
          <button className="pixel-btn small primary" disabled={!isBos || !dirty || !!busy}
            onClick={() => run('lead', () => officeClient.setAnalystRules({ momentLeadBig: big, momentLeadSmall: small }), 'Tersimpan.')}>Simpan</button>
          <button className="pixel-btn small" onClick={() => setDialog({ kind: 'roadmap' })}>Lihat Rencana Tahunan</button>
        </div>
      </div>

      <div className="card">
        <h4>Yang tidak otomatis</h4>
        <span className="muted">Program untuk resto sakit, stok menumpuk, atau target per resto dibuat hanya atas permintaan Anda di
          Tanya Tim (atau tombol "Minta program" di Papan Strategi dan Laporan Wilayah).</span>
      </div>

      <div className="card">
        <h4>Scout meriset</h4>
        <dl className="kv">
          <dt>Kompetitor</dt><dd>saat laporan wilayah disusun, paling sering sekali sehari per wilayah</dd>
          <dt>Profil wilayah</dt><dd>sekitar 6 bulan sekali per wilayah (agama mayoritas, event lokal, gajian, kanal)</dd>
        </dl>
      </div>

      <div className="card">
        <h4>Radar memantau program berjalan</h4>
        <span className="muted">Setiap kali data baru masuk. Program yang meleset atau bisa ditingkatkan diajukan lagi lewat laporan wilayahnya.</span>
      </div>
      {msg && <p className="muted">{msg}</p>}
    </div>
  )
}
