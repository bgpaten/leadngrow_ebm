import { useState } from 'react'
import { useOffice } from '../store'
import { officeClient } from '@/services/officeClient'
import type { ProgramItem } from '../types'
import { cn } from '@/lib/utils'

/** Studio Siaran (Tahap 8): the materials of every chosen program, per social channel, ready to post.
 *  No posting API yet → the Posting button stays off with the reason; download + post by hand, then mark it. */

const CH: { id: 'instagram' | 'facebook' | 'tiktok' | 'whatsapp'; label: string; icon: string }[] = [
  { id: 'instagram', label: 'Instagram', icon: '📸' }, { id: 'facebook', label: 'Facebook', icon: '📘' },
  { id: 'tiktok', label: 'TikTok', icon: '🎵' }, { id: 'whatsapp', label: 'WhatsApp', icon: '💬' },
]
const ST_LABEL: Record<string, string> = { draf: 'draf', terposting: '✓ terposting', manual: '✓ diposting manual', error: 'gagal' }
const ACTIVE = ['dipilih', 'berjalan', 'melenceng', 'tercapai', 'tidak tercapai']

function useMaterialPrograms(): ProgramItem[] {
  const progs = useOffice(s => s.programs?.programs)
  return (progs ?? []).filter(p => ACTIVE.includes(p.status) && p.materials?.status === 'siap')
    .sort((a, b) => a.start.localeCompare(b.start))
}

export function BroadcastStudio() {
  const list = useMaterialPrograms()
  const posting = useOffice(s => s.health?.publish?.posting)
  const preparing = useOffice(s => (s.programs?.programs ?? []).filter(p => p.execution?.status === 'menyiapkan').length)
  return (
    <div className="dialog-body broadcast-studio">
      <h2 className="dialog-title"><span>📣</span> STUDIO SIARAN · Tahap 8</h2>
      <div className="bc-head">
        {CH.map(c => {
          const r = posting?.[c.id]
          return <span key={c.id} className={cn('badge', r?.ready ? 'badge-success' : 'sev-info')} title={r?.why ?? 'API posting belum terhubung'}>
            {c.icon} {c.label}: {r?.ready ? 'API siap' : 'API belum terhubung'}</span>
        })}
      </div>
      <p className="muted">Gambar & caption dibuat Desainer saat program dipilih. Selama API posting belum terhubung: <b>unduh gambar → salin caption →
        posting dari akun resmi → tandai "sudah diposting"</b>. Begitu API tersambung, tombol <b>Posting</b> langsung aktif.</p>
      {preparing > 0 && <p className="muted">⏳ {preparing} program sedang disiapkan agent — materinya muncul di sini.</p>}
      {list.length === 0 && <p className="muted">Belum ada materi. Pilih program di Analis → Masalah & usulan; Desainer membuat gambar per sosmed di sini.</p>}
      {list.map(p => <ProgramPosts key={p.id} p={p} posting={posting} />)}
    </div>
  )
}

function ProgramPosts({ p, posting }: { p: ProgramItem; posting?: Record<string, { ready: boolean; why: string }> }) {
  const m = p.materials!
  const isBos = useOffice(s => !s.session.authEnabled || s.session.user?.role === 'bos')
  const [busy, setBusy] = useState('')
  const [error, setError] = useState('')
  const [edit, setEdit] = useState<Record<string, string>>({})
  const [copied, setCopied] = useState('')
  const act = (key: string, fn: () => Promise<unknown>) => { setBusy(key); setError(''); fn().catch(e => setError((e as Error).message)).finally(() => setBusy('')) }
  const done = CH.filter(c => ['terposting', 'manual'].includes(m.posts?.[c.id]?.status ?? '')).length
  return (
    <div className="bc-program">
      <div className="bc-head">
        <b>{p.title}</b><small className="muted">{p.start} – {p.end} · {p.problemTitle}</small>
        <small className="push-right">{done}/{CH.length} kanal terposting</small>
        <button className="pixel-btn small" disabled={!isBos || !!busy} onClick={() => act('regen', () => officeClient.regenMaterials(p.id))}>↻ Susun ulang</button>
      </div>
      <small className="muted">Teks: {m.copy?.source} · {m.picture} · {m.style}</small>
      <div className="bc-channels">
        {CH.map(c => {
          const post = m.posts?.[c.id]
          const imgs = (m.assets ?? []).filter(a => a.channel === c.id)
          const cap = edit[c.id] ?? post?.caption ?? ''
          const ready = posting?.[c.id]?.ready
          return (
            <div key={c.id} className="bc-card">
              <header><b>{c.icon} {c.label}</b><span className={cn('bc-st', post?.status)}>{ST_LABEL[post?.status ?? 'draf']}</span></header>
              <div className="bc-imgs">{imgs.map(a => (
                <a key={a.id} href={a.url} target="_blank" rel="noreferrer" title={`${a.label} · ${a.width}×${a.height}`}><img src={a.url} alt={a.label} /></a>))}</div>
              <textarea className="pixel-input bc-caption" value={cap} onChange={e => setEdit({ ...edit, [c.id]: e.target.value })} />
              <div className="bc-actions">
                <button className="pixel-btn small" onClick={() => { void navigator.clipboard?.writeText(cap); setCopied(c.id); setTimeout(() => setCopied(''), 1500) }}>{copied === c.id ? '✓ tersalin' : '⧉ Caption'}</button>
                {imgs.map(a => <a key={a.id} className="pixel-btn small" href={`${a.url}&dl=1`} download>⬇ {a.label.split(' · ')[1] ?? 'gambar'}</a>)}
              </div>
              <div className="bc-actions">
                <button className="pixel-btn small primary" disabled={!isBos || !ready || !!busy || post?.status === 'terposting'}
                  title={ready ? 'posting sekarang' : posting?.[c.id]?.why ?? 'API posting belum terhubung'}
                  onClick={() => act(c.id, () => officeClient.postMaterial(p.id, c.id, 'post', cap))}>{busy === c.id ? '⏳' : '🚀 Posting'}</button>
                {post?.status === 'draf' || post?.status === 'error'
                  ? <button className="pixel-btn small" disabled={!isBos || !!busy} onClick={() => act(c.id, () => officeClient.postMaterial(p.id, c.id, 'manual'))}>✓ Sudah diposting manual</button>
                  : <button className="pixel-btn small" disabled={!isBos || !!busy} onClick={() => act(c.id, () => officeClient.postMaterial(p.id, c.id, 'reset'))}>↺ Batal tanda</button>}
              </div>
              {post?.detail && <small className="muted">{post.detail}</small>}
            </div>
          )
        })}
      </div>
      {error && <p className="text-red-400">⚠ {error}</p>}
    </div>
  )
}

/** Studio Desain: what each chosen program needs — print materials for the resto first, then the social set. */
export function ProgramMaterialsGallery() {
  const list = useMaterialPrograms()
  const isBos = useOffice(s => !s.session.authEnabled || s.session.user?.role === 'bos')
  const [busy, setBusy] = useState('')
  if (!list.length) return null
  return (
    <>
      <h4 className="section-title">Materi program terpilih ({list.length})</h4>
      <p className="muted">Bahan cetak dipasang di resto (ikut di laporan PDF program); gambar sosmed diposting dari Studio Siaran.</p>
      {list.map(p => {
        const m = p.materials!
        const printed = (m.assets ?? []).filter(a => a.group === 'cetak')
        const social = (m.assets ?? []).filter(a => a.group === 'sosmed')
        return (
          <div key={p.id} className="bc-program">
            <div className="bc-head"><b>{p.title}</b><small className="muted">{p.start} – {p.end} · {m.picture}</small>
              <a className="pixel-btn small push-right" href={`/bridge/reports/program/${encodeURIComponent(p.id)}.pdf`}>⬇ Laporan PDF</a>
              <button className="pixel-btn small" disabled={!isBos || !!busy} title="gambar AI baru (bila penyedia gambar aktif)"
                onClick={() => { setBusy(p.id); officeClient.regenMaterials(p.id, true).finally(() => setTimeout(() => setBusy(''), 1500)) }}>{busy === p.id ? '⏳' : '🎨 Buat ulang'}</button>
            </div>
            {printed.length > 0 && <div className="print-grid">{printed.map(a => (
              <div key={a.id} className="print-card"><a href={a.url} target="_blank" rel="noreferrer"><img src={a.url} alt={a.label} /></a>
                <small><b>{a.label}</b> · {a.width}×{a.height}px</small>
                <a className="pixel-btn small" href={`${a.url}&dl=1`} download>⬇ Unduh untuk cetak</a></div>))}</div>}
            {social.length > 0 && <div className="mat-strip">{social.map(a => (
              <a key={a.id} href={a.url} target="_blank" rel="noreferrer" title={a.label}><img src={a.url} alt={a.label} /></a>))}</div>}
          </div>
        )
      })}
    </>
  )
}
