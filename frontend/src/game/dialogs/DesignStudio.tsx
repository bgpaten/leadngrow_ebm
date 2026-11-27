import { useRef, useState } from 'react'
import { useOffice } from '../store'
import { officeClient, OFFICE_MODE } from '@/services/officeClient'
import type { PlanCampaign } from '../types'
import { cn } from '@/lib/utils'
import { ProgramMaterialsGallery } from './BroadcastStudio'

/** M6d · Studio Desain: referensi desain perusahaan → gaya yang dipelajari → banner per kampanye. */

export function DesignStudioDialog() {
  const design = useOffice(s => s.design)
  const plans = useOffice(s => s.plans)
  const isBos = useOffice(s => !s.session.authEnabled || s.session.user?.role === 'bos')
  const [busy, setBusy] = useState('')
  const [error, setError] = useState('')
  const fileRef = useRef<HTMLInputElement>(null)
  const run = (label: string, fn: () => Promise<unknown>) => {
    setBusy(label); setError('')
    fn().catch(e => setError((e as Error).message)).finally(() => setBusy(''))
  }
  if (OFFICE_MODE !== 'bridge') {
    return <div className="dialog-body"><h2 className="dialog-title"><span>🎨</span> STUDIO DESAIN</h2>
      <p className="muted">Studio Desain memakai referensi desain di arsip bridge.</p></div>
  }
  const style = design?.style
  const refs = design?.refs ?? []
  const campaigns: PlanCampaign[] = plans.flatMap(p => p.campaigns).filter(c => c.design)
    .sort((a, b) => a.actionDate.localeCompare(b.actionDate))
  const upload = (files: FileList | null) => {
    if (!files?.length) return
    run('upload', async () => {
      for (const f of Array.from(files)) await officeClient.uploadDesignRef(f)
    })
  }
  return (
    <div className="dialog-body design-studio">
      <h2 className="dialog-title"><span>🎨</span> STUDIO DESAIN · Tahap 7</h2>
      <p className="muted" style={{ marginTop: 0 }}>Desainer meniru gaya desain perusahaan dari contoh di arsip (warna diukur dari gambar, tipografi &amp;
        komposisi dibaca AI). Banner feed 1:1 dan story 9:16 dibuat untuk kampanye yang sampai ke Bos. Teks, harga, dan tanggal
        selalu dari data — gambar AI hanya untuk foto/ilustrasi.</p>

      <h4 className="section-title">Referensi desain perusahaan ({refs.length})</h4>
      <div className="ref-grid">
        {refs.map(r => (
          <div key={r.id} className="ref-card">
            <img src={`/bridge/design/refs/${encodeURIComponent(r.id)}`} alt={r.name} />
            <small title={r.name}>{r.name}</small>
            <select className="pixel-input" value={r.role ?? ''} disabled={!isBos || !!busy}
              onChange={e => run('role', () => officeClient.setDesignRole(r.id, (e.target.value || null) as 'contoh' | 'logo' | null))}>
              <option value="contoh">Contoh desain</option><option value="logo">Logo</option><option value="">Bukan referensi</option>
            </select>
          </div>
        ))}
        <button className="ref-card add" disabled={!!busy} onClick={() => fileRef.current?.click()}>
          {busy === 'upload' ? '⏳ Mengunggah…' : '＋ Unggah contoh desain / logo'}
          <small>PNG/JPG/WEBP ≤ 5 MB · nama berisi "logo" otomatis jadi logo</small>
        </button>
        <input ref={fileRef} type="file" accept=".png,.jpg,.jpeg,.webp" multiple hidden onChange={e => { upload(e.target.files); e.target.value = '' }} />
      </div>
      {error && <p className="text-red-400">⚠ {error}</p>}

      <h4 className="section-title">Gaya yang dipelajari</h4>
      {!style?.at ? <p className="muted">Belum dipelajari — unggah minimal satu contoh desain promo.</p>
        : !style.ok ? <p className="muted">⚠ {style.reason}</p> : (
          <div className="style-box">
            <div className="swatches">{(style.palette ?? []).map(p => (
              <span key={p.hex} className="swatch" style={{ background: p.hex }} title={`${p.hex} · ${p.share}%`}><small>{p.hex}</small></span>))}</div>
            <dl>
              {style.summary && <><dt>Ringkasan</dt><dd>{style.summary}</dd></>}
              {style.typography && <><dt>Tipografi</dt><dd>{style.typography}{style.font ? ` (dipakai: ${style.font})` : ''}</dd></>}
              {style.layout && <><dt>Komposisi</dt><dd>{style.layout}</dd></>}
              {style.motifs && <><dt>Motif</dt><dd>{style.motifs}</dd></>}
              {style.imagery && <><dt>Gaya foto</dt><dd>{style.imagery}</dd></>}
              {style.tone && <><dt>Nada</dt><dd>{style.tone}</dd></>}
            </dl>
            <small className="muted">Sumber: {style.source} · {new Date(style.at * 1000).toLocaleString('id-ID', { dateStyle: 'short', timeStyle: 'short' })}</small>
          </div>
        )}
      <button className="pixel-btn small" disabled={!isBos || !!busy || refs.length === 0} onClick={() => run('learn', officeClient.learnDesign)}>
        {busy === 'learn' ? '⏳ Mempelajari…' : '↻ Pelajari ulang gaya'}</button>

      <ProgramMaterialsGallery />

      <h4 className="section-title">Banner kampanye ({campaigns.length})</h4>
      {campaigns.length === 0 && <p className="muted">Banner dibuat otomatis saat kampanye Rencana Program sampai ke Bos (Finance lengkap).</p>}
      {campaigns.map(c => <BannerRow key={c.id} c={c} />)}
    </div>
  )
}

export function BannerRow({ c, compact = false }: { c: PlanCampaign; compact?: boolean }) {
  const isBos = useOffice(s => !s.session.authEnabled || s.session.user?.role === 'bos')
  const [busy, setBusy] = useState(false)
  const d = c.design
  if (!d) return null
  return (
    <div className={cn('banner-row', compact && 'compact')}>
      {!compact && <div><b>{c.name}</b> <small className="muted">· {c.region} · {c.actionDate}</small></div>}
      {d.status === 'menunggu_referensi' ? <p className="muted">🎨 {d.note}</p> : (
        <>
          <div className="banners">
            {d.assets?.map(a => (
              <a key={a.format} href={a.url} target="_blank" rel="noreferrer" className={cn('banner', a.format)}>
                <img src={a.url} alt={`${c.name} ${a.format}`} /><small>{a.format} {a.ratio}</small></a>
            ))}
          </div>
          <small className="muted">{d.source}{d.hero?.error ? ` — gambar AI belum tersedia: ${d.hero.error}` : ''}</small>
          {c.status !== 'disetujui' && c.status !== 'ditolak' && (
            <button className="pixel-btn small" disabled={!isBos || busy}
              onClick={() => { setBusy(true); officeClient.regenDesign(c.id).finally(() => setTimeout(() => setBusy(false), 1500)) }}>
              {busy ? '⏳ Dibuat ulang…' : '🎨 Buat ulang desain'}</button>
          )}
        </>
      )}
    </div>
  )
}
