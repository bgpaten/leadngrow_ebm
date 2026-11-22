import { useState } from 'react'
import { useOffice } from '../store'
import { cn } from '@/lib/utils'

/**
 * Tahap 4 — wall calendar: Jan–Dec with paydays (25th, and the H-5 trigger),
 * fixed-date national holidays, and the schedule of every campaign.
 *
 * Moving holidays (Idul Fitri, Idul Adha, Imlek, Nyepi, Waisak, ...) change every
 * year and must come from the official SKB 3 Menteri list — they are not
 * hard-coded here.
 */
const FIXED_HOLIDAYS: Record<string, string> = {
  '01-01': 'Tahun Baru Masehi', '05-01': 'Hari Buruh', '06-01': 'Hari Lahir Pancasila',
  '08-17': 'HUT Kemerdekaan RI', '12-25': 'Hari Raya Natal',
}
const MONTHS = ['Januari', 'Februari', 'Maret', 'April', 'Mei', 'Juni', 'Juli', 'Agustus', 'September', 'Oktober', 'November', 'Desember']
const DOW = ['Sen', 'Sel', 'Rab', 'Kam', 'Jum', 'Sab', 'Min']
const iso = (y: number, m: number, d: number) => `${y}-${String(m + 1).padStart(2, '0')}-${String(d).padStart(2, '0')}`

export function CalendarDialog() {
  const today = new Date()
  const [year, setYear] = useState(today.getFullYear())
  const [month, setMonth] = useState(today.getMonth())
  const campaigns = useOffice(s => s.campaigns.filter(c => c.schedule))

  const days = new Date(year, month + 1, 0).getDate()
  const offset = (new Date(year, month, 1).getDay() + 6) % 7 // Monday-first
  const step = (d: number) => {
    const m = month + d
    setMonth((m + 12) % 12)
    if (m < 0) setYear(y => y - 1)
    if (m > 11) setYear(y => y + 1)
  }
  const onDay = (d: number) => {
    const key = iso(year, month, d)
    return campaigns.filter(c => c.schedule!.start <= key && key <= c.schedule!.end)
  }
  const monthHolidays = Object.entries(FIXED_HOLIDAYS).filter(([k]) => Number(k.slice(0, 2)) === month + 1)

  return (
    <div className="dialog-body">
      <h2 className="dialog-title"><span>📅</span> KALENDER PROGRAM · Tahap 4</h2>
      <div className="agenda-book">
        <div className="agenda-month">
          <button onClick={() => step(-1)} aria-label="Bulan sebelumnya">◀</button>
          <span>{MONTHS[month]} {year}</span>
          <button onClick={() => step(1)} aria-label="Bulan berikutnya">▶</button>
        </div>
        <div className="agenda-note">💰 Gajian tgl 25 · 🔔 pemicu waktu H-5 (tgl 20) untuk kampanye tahunan</div>
        <div className="agenda-note">🎌 {monthHolidays.length ? monthHolidays.map(([k, v]) => `${Number(k.slice(3))} ${v}`).join(' · ') : 'Tidak ada libur bertanggal tetap bulan ini'}</div>
        <div className="agenda-grid">
          {DOW.map(d => <div key={d} className="agenda-dow">{d}</div>)}
          {Array.from({ length: offset }, (_, i) => <div key={`e${i}`} />)}
          {Array.from({ length: days }, (_, i) => {
            const d = i + 1
            const key = `${String(month + 1).padStart(2, '0')}-${String(d).padStart(2, '0')}`
            const list = onDay(d)
            const isToday = year === today.getFullYear() && month === today.getMonth() && d === today.getDate()
            return (
              <div key={d} title={[FIXED_HOLIDAYS[key], d === 25 && 'Gajian', d === 20 && 'H-5 gajian', ...list.map(c => c.title)].filter(Boolean).join(' · ')}
                className={cn('agenda-day', FIXED_HOLIDAYS[key] && 'holiday', d === 25 && 'payday', d === 20 && 'trigger', list.length > 0 && 'has-campaign', isToday && 'today')}>
                {d}{list.length > 0 && <i>{list.length}</i>}
              </div>
            )
          })}
        </div>
      </div>
      <div className="led-list">
        {campaigns.length === 0 && <p className="muted">Belum ada kampanye terjadwal — jadwal dibuat agent Kalender di Tahap 4.</p>}
        {campaigns.map(c => (
          <div key={c.id} className="led-row"><span className={cn('led', c.status === 'REJECTED' ? 'red' : c.status === 'PAUSED_FOR_HUMAN_VALIDATION' ? 'amber' : 'green')} /><b>{c.title}</b>
            <span className="muted">{c.schedule!.start} → {c.schedule!.end} · {c.schedule!.anchor}</span><span className="muted">{c.status}</span></div>
        ))}
      </div>
      <small className="muted">Libur bergerak (Idul Fitri, Imlek, Nyepi, dll.) belum dimuat — perlu daftar resmi SKB 3 Menteri tahun berjalan.</small>
    </div>
  )
}
