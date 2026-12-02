import { useEffect, useState } from 'react'
import { useOffice } from '../store'
import { officeClient } from '@/services/officeClient'
import { cn } from '@/lib/utils'

/** Reset untuk demo (Bos only): back to zero, with a backup first. Settings & the Google connection always stay. */

const LEVELS = {
  kerja: {
    title: 'Reset hasil kerja tim',
    text: 'Sinyal, laporan wilayah, program & materinya, chat Tanya Tim, profil wilayah, dan riset kompetitor dihapus. '
      + 'Arsip data tetap ada, jadi tim bisa langsung bekerja lagi dari nol dengan data yang sama.',
    best: 'Cocok untuk demo berulang',
  },
  total: {
    title: 'Reset total',
    text: 'Semua yang di atas, ditambah arsip data dikosongkan: rak, unggahan, dan hasil tarikan Google Sheets. '
      + 'Sambungan Google tetap tersimpan, jadi tarikan berikutnya mengisi arsip dari awal.',
    best: 'Kantor benar-benar kosong',
  },
} as const

export function ResetDemoDialog() {
  const isBos = useOffice(s => !s.session.authEnabled || s.session.user?.role === 'bos')
  const [counts, setCounts] = useState<Record<string, number> | null>(null)
  const [scope, setScope] = useState<'kerja' | 'total'>('kerja')
  const [restart, setRestart] = useState(true)
  const [confirm, setConfirm] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [done, setDone] = useState<string | null>(null)

  useEffect(() => { officeClient.resetPreview().then(r => setCounts(r.counts)).catch(e => setError((e as Error).message)) }, [])

  const go = () => {
    setBusy(true); setError('')
    officeClient.resetOffice(scope, restart)
      .then(r => { setDone(r.backup); setTimeout(() => window.location.reload(), 1800) })
      .catch(e => setError((e as Error).message)).finally(() => setBusy(false))
  }

  if (!isBos) return <div className="dialog-body rr"><h2 className="rr-title">Reset untuk demo</h2><p className="rr-empty">Hanya Bos yang bisa mereset kantor.</p></div>
  return (
    <div className="dialog-body rr reset">
      <h2 className="rr-title">Reset untuk demo</h2>
      <p className="muted">Pengaturan Anda (aturan analis, asumsi program, standar resto sehat, daftar kompetitor, wilayah outlet),
        gaya desain, dan sambungan Google selalu disimpan. Sebelum menghapus, seluruh database disalin dulu sebagai cadangan.</p>

      {counts && (
        <div className="reset-counts">
          <span><b>{counts.masalah}</b> sinyal</span><span><b>{counts.laporanWilayah}</b> laporan wilayah</span>
          <span><b>{counts.program}</b> program</span><span><b>{counts.sumberData}</b> sumber data</span>
          <span><b>{counts.barisArsip.toLocaleString('id-ID')}</b> baris arsip</span>
        </div>
      )}

      <div className="reset-levels">
        {(['kerja', 'total'] as const).map(k => (
          <button key={k} className={cn('reset-level', scope === k && 'on')} onClick={() => { setScope(k); setConfirm(false) }}>
            <b>{LEVELS[k].title}</b><span>{LEVELS[k].text}</span><small>{LEVELS[k].best}</small>
          </button>
        ))}
      </div>

      {scope === 'kerja' && (
        <label className="reset-check"><input type="checkbox" checked={restart} onChange={e => setRestart(e.target.checked)} />
          Tim langsung mulai bekerja lagi setelah reset</label>
      )}

      {done ? <p className="rr-note">Selesai. Cadangan tersimpan sebagai <b>{done}</b> di folder bridge/data/backups. Kantor dimuat ulang…</p>
        : !confirm
          ? <div className="rr-actions"><button className="pixel-btn primary" onClick={() => setConfirm(true)}>Lanjut</button></div>
          : (
            <div className="reset-confirm">
              <p>Yakin <b>{LEVELS[scope].title.toLowerCase()}</b>? Data yang dihapus hanya bisa kembali dari cadangan.</p>
              <div className="rr-actions">
                <button className="pixel-btn ghost" disabled={busy} onClick={() => setConfirm(false)}>Batal</button>
                <button className="pixel-btn danger" disabled={busy} onClick={go}>{busy ? 'Mereset…' : 'Ya, reset sekarang'}</button>
              </div>
            </div>
          )}
      {error && <p className="rr-error">{error}</p>}
    </div>
  )
}
