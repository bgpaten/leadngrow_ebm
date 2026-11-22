import { useEffect, useRef, useState } from 'react'
import { motion } from 'framer-motion'
import { useOffice } from '../store'
import { officeClient, type Decision } from '../../services/officeClient'
import type { Campaign } from '../types'
import { cn } from '@/lib/utils'

const MAX_DISCOUNT = 30
const TARGET_MARGIN = 20
const OBJ: Record<string, string> = { acquisition: 'Akuisisi pelanggan baru', bonding: 'Bonding / loyalitas', reactivation: 'Reaktivasi pelanggan lama' }

/** PRD §4.3 — Approval Gate card on the Bos desk, with an e-signature pad. */
export function ApprovalDialog({ campaignId, onClose }: { campaignId?: string; onClose: () => void }) {
  const waiting = useOffice(s => s.campaigns.filter(c => c.status === 'PAUSED_FOR_HUMAN_VALIDATION'))
  const all = useOffice(s => s.campaigns)
  const [selected, setSelected] = useState(campaignId ?? waiting[0]?.id)
  const c = all.find(x => x.id === selected) ?? waiting[0]

  if (!c) return (
    <div className="dialog-body">
      <h2 className="dialog-title"><span>📜</span> BAKI PERSETUJUAN · Tahap 6</h2>
      <p>Baki kosong — belum ada kampanye yang menunggu tanda tangan.</p>
    </div>
  )
  return (
    <div className="dialog-body">
      <h2 className="dialog-title"><span>📜</span> DOKUMEN PERSETUJUAN · Tahap 6</h2>
      {waiting.length > 1 && (
        <div className="pixel-tabs wrap">
          {waiting.map(w => <button key={w.id} className={cn(w.id === c.id && 'active')} onClick={() => setSelected(w.id)}>{w.title.slice(0, 28)}</button>)}
        </div>
      )}
      <Sheet key={c.id} c={c} onClose={onClose} />
    </div>
  )
}

function Sheet({ c, onClose }: { c: Campaign; onClose: () => void }) {
  const session = useOffice(s => s.session)
  const isBos = session.user?.role !== 'staf'
  const [note, setNote] = useState('')
  const [signer, setSigner] = useState(session.authEnabled ? session.user?.name ?? '' : c.signedBy ?? 'Bos')
  const [signature, setSignature] = useState<string | null>(null)
  const [stamp, setStamp] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const paused = c.status === 'PAUSED_FOR_HUMAN_VALIDATION'
  const discountOk = c.discountPct <= MAX_DISCOUNT
  const marginOk = c.netMarginPct >= TARGET_MARGIN
  const valid = discountOk && marginOk

  const decide = async (d: Decision) => {
    if (d === 'revise' && !note.trim()) { setError('Catatan revisi wajib diisi.'); return }
    if (d === 'approve' && !signature) { setError('Bubuhkan tanda tangan di kotak TTD sebelum menyetujui.'); return }
    if (d === 'approve' && !signer.trim()) { setError('Isi nama penandatangan.'); return }
    setBusy(true); setError('')
    try {
      await officeClient.decide(c.id, d, note.trim(), signer.trim(), d === 'approve' ? signature ?? undefined : undefined)
      setStamp(d === 'approve' ? 'DISETUJUI' : d === 'reject' ? 'DITOLAK' : 'REVISI')
      setTimeout(onClose, 900)
    } catch (e) { setError((e as Error).message) } finally { setBusy(false) }
  }

  return (
    <>
      <div className="paper-sheet">
        <div className="paper-fold" />
        <h3>{c.title} <small className="muted">· {c.id}</small></h3>
        <div className="paper-section"><b>Ringkasan Rencana Kampanye</b>
          <p>Target audiens: <b>{OBJ[c.objective] ?? c.objective}</b> · Jenis jadwal: <b>{c.scheduleType === 'annual' ? 'Tahunan' : 'Insidental'}</b>
            {c.schedule && <> · {c.schedule.start} s/d {c.schedule.end} ({c.schedule.anchor})</>}</p>
          {c.strategy && <p>“{c.strategy.headline}”{c.strategy.key_message ? ` — ${c.strategy.key_message}` : ''}
            {c.strategy.channels?.length ? ` · Kanal: ${c.strategy.channels.join(', ')}` : ''}{c.strategy.cta ? ` · CTA: ${c.strategy.cta}` : ''}
            <small className="muted"> ({c.strategy.source === 'hermes' ? 'disusun Hermes' : 'template'})</small></p>}
        </div>
        <div className="paper-section"><b>Sumber Data Pendukung</b>
          <p>{c.dataSources.join(' · ') || '—'}{c.itemsAreSample && <span className="warn-chip">angka dari inventori sampel</span>}</p></div>
        <div className="paper-section"><b>Kalkulasi Finansial</b>
          <p>Diskon diajukan: <span className={cn('fin-badge', discountOk ? 'ok' : 'bad')}>{c.discountPct}%</span> (maks {MAX_DISCOUNT}%) ·
            Proyeksi net margin: <span className={cn('fin-badge', marginOk ? 'ok' : 'bad')}>{c.netMarginPct}%</span> (target ~{TARGET_MARGIN}%)</p>
          {!valid && <p className="text-red-400">⚠ Di luar koridor finansial — tombol SETUJUI dinonaktifkan.</p>}</div>
        <div className="paper-section"><b>Preview Aset Visual</b>
          <div className="asset-preview">{c.assets.length ? c.assets.join(' · ') : '🖼️ Draf aset dibuat Studio Desain setelah disetujui (Tahap 7)'}</div></div>
        {c.revisionNotes.length > 0 && <div className="paper-section"><b>Riwayat Catatan Revisi</b><p>{c.revisionNotes.join(' · ')}</p></div>}
        {c.signedBy && c.signature && <div className="paper-section"><b>Ditandatangani</b>
          <p>{c.signedBy} · {c.signedAt ? new Date(c.signedAt * 1000).toLocaleString('id-ID') : ''}</p>
          <img className="sig-img" src={c.signature} alt={`Tanda tangan ${c.signedBy}`} /></div>}
        {paused && isBos && (
          <div className="paper-section"><b>Tanda Tangan Elektronik Pimpinan</b>
            <div className="sig-row">
              <input className="pixel-input light" value={signer} onChange={e => setSigner(e.target.value)} placeholder="Nama penandatangan" aria-label="Nama penandatangan"
                readOnly={session.authEnabled} title={session.authEnabled ? 'Diisi otomatis dari akun yang login' : ''} />
              <SignaturePad onChange={setSignature} />
            </div>
          </div>
        )}
      </div>
      {stamp && <motion.div className={cn('approval-stamp', stamp === 'DITOLAK' && 'reject', stamp === 'REVISI' && 'revise')}
        initial={{ scale: 2.5, rotate: -20, opacity: 0 }} animate={{ scale: 1, rotate: -8, opacity: 1 }}>{stamp}</motion.div>}
      {!paused && <p className="muted mt-2">Status kampanye: <b>{c.status}</b> — tidak sedang menunggu TTD.</p>}
      {paused && !isBos && <p className="mock-note">Anda login sebagai staf — hanya Bos yang dapat menyetujui, merevisi, atau menolak.</p>}
      {paused && isBos && <>
        <textarea className="pixel-input mt-2" rows={2} placeholder="Catatan revisi (wajib untuk MINTA REVISI)" value={note} onChange={e => setNote(e.target.value)} />
        <div className="stamp-buttons">
          <button className="stamp-btn approve" disabled={!valid || busy} onClick={() => decide('approve')}
            title={!valid ? 'Diskon >30% atau margin di bawah target' : ''}>✅ SETUJUI & TTD</button>
          <button className="stamp-btn revise" disabled={busy} onClick={() => decide('revise')}>📝 MINTA REVISI</button>
          <button className="stamp-btn reject" disabled={busy} onClick={() => decide('reject')}>❌ TOLAK</button>
        </div>
      </>}
      {error && <p className="text-red-400 mt-2">⚠ {error}</p>}
    </>
  )
}

/** Pointer-based signature pad -> PNG data URL. */
function SignaturePad({ onChange }: { onChange: (dataUrl: string | null) => void }) {
  const ref = useRef<HTMLCanvasElement>(null)
  const drawing = useRef(false)
  const dirty = useRef(false)

  useEffect(() => {
    const ctx = ref.current?.getContext('2d')
    if (!ctx) return
    ctx.lineWidth = 2.2; ctx.lineCap = 'round'; ctx.lineJoin = 'round'; ctx.strokeStyle = '#1e3a8a'
  }, [])

  const pos = (e: React.PointerEvent<HTMLCanvasElement>) => {
    const r = e.currentTarget.getBoundingClientRect()
    return { x: (e.clientX - r.left) * (e.currentTarget.width / r.width), y: (e.clientY - r.top) * (e.currentTarget.height / r.height) }
  }
  const down = (e: React.PointerEvent<HTMLCanvasElement>) => {
    const ctx = e.currentTarget.getContext('2d')!
    e.currentTarget.setPointerCapture(e.pointerId)
    drawing.current = true
    const p = pos(e); ctx.beginPath(); ctx.moveTo(p.x, p.y)
  }
  const move = (e: React.PointerEvent<HTMLCanvasElement>) => {
    if (!drawing.current) return
    const ctx = e.currentTarget.getContext('2d')!
    const p = pos(e); ctx.lineTo(p.x, p.y); ctx.stroke()
    dirty.current = true
  }
  const up = (e: React.PointerEvent<HTMLCanvasElement>) => {
    drawing.current = false
    if (dirty.current) onChange(e.currentTarget.toDataURL('image/png'))
  }
  const clear = () => {
    const c = ref.current!; c.getContext('2d')!.clearRect(0, 0, c.width, c.height)
    dirty.current = false; onChange(null)
  }
  return (
    <div className="sig-pad">
      <canvas ref={ref} width={320} height={90} aria-label="Area tanda tangan"
        onPointerDown={down} onPointerMove={move} onPointerUp={up} onPointerLeave={up} />
      <button type="button" className="pixel-btn small" onClick={clear}>Hapus</button>
    </div>
  )
}
