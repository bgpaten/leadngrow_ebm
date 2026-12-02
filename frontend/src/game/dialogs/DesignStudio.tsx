import { useState } from 'react'
import { useOffice } from '../store'
import { officeClient, OFFICE_MODE } from '@/services/officeClient'
import type { PlanCampaign } from '../types'
import { cn } from '@/lib/utils'
import { ProgramMaterialsGallery } from './BroadcastStudio'

/** M6d · Studio Desain: referensi desain perusahaan → gaya yang dipelajari → banner per kampanye. */

export function DesignStudioDialog() {
  const design = useOffice(s => s.design)
  const programs = useOffice(s => s.programs?.programs)
  const setDialog = useOffice(s => s.setDialog)
  const isBos = useOffice(s => !s.session.authEnabled || s.session.user?.role === 'bos')
  const [busy, setBusy] = useState('')
  const [error, setError] = useState('')
  const desainer = useOffice(s => s.agents.find(a => a.id === 'desainer'))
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
  const drafts = (programs ?? []).filter(p => p.status === 'diajukan' && p.materials?.status === 'siap')
  const learning = desainer?.state === 'working' || desainer?.state === 'thinking'
  const openData = () => setDialog({ kind: 'data-api', tab: 'file' })
  return (
    <div className="dialog-body design-studio">
      <h2 className="dialog-title">Studio Desain</h2>
      <p className="dialog-lead">Desainer meniru gaya desain perusahaan dari gambar yang Anda masukkan di Pusat Data, lalu membuat gambar
        untuk setiap program sebelum diajukan ke Bos. Teks, harga, dan tanggal selalu dari data.</p>

      <h4 className="section-title">Contoh desain & logo dari Pusat Data ({refs.length})</h4>
      {refs.length === 0
        ? <p className="muted">Belum ada gambar. Masukkan flyer, poster, menu, atau logo di <button className="link-btn" onClick={openData}>Pusat Data</button> —
            Desainer langsung mempelajarinya.</p>
        : <div className="ref-grid">
            {refs.map(r => (
              <div key={r.id} className="ref-card">
                <img src={`/bridge/design/refs/${encodeURIComponent(r.id)}`} alt={r.name} />
                <small title={r.name}>{r.role === 'logo' ? 'Logo' : 'Contoh desain'}</small>
              </div>
            ))}
          </div>}
      <p className="muted small">Tambah, ganti peran, atau hapus gambar di <button className="link-btn" onClick={openData}>Pusat Data → Google Sheets & berkas</button>.</p>
      {error && <p className="text-red-400">⚠ {error}</p>}

      <h4 className="section-title">Gaya yang dipelajari</h4>
      {learning && <p className="muted">⏳ Desainer sedang {desainer?.tool === 'asset_extract' ? 'memotong logo & foto produk' : 'mempelajari gaya'} dari contoh… (±1 menit per gambar)</p>}
      {!style?.at ? <p className="muted">{refs.length ? 'Sedang/akan dipelajari otomatis.' : 'Belum dipelajari — masukkan gambar contoh di Pusat Data.'}</p>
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
      <button className="pixel-btn small" disabled={!isBos || !!busy || learning || refs.length === 0} onClick={() => run('learn', officeClient.learnDesign)}>
        {learning ? 'Sedang dipelajari…' : 'Pelajari ulang gaya'}</button>

      <DesignAssets />

      {drafts.length > 0 && <>
        <h4 className="section-title">Draf untuk laporan wilayah ({drafts.length}) · menunggu ACC</h4>
        <div className="mat-strip">{drafts.map(p => {
          const img = p.materials?.assets?.find(a => a.id === 'ig_feed') ?? p.materials?.assets?.[0]
          return img ? <button key={p.id} className="draft-thumb" title={p.title} onClick={() => setDialog({ kind: 'region-report', casefileId: p.casefileId })}>
            <img src={img.url} alt={p.title} /><small>{p.title}</small></button> : null
        })}</div>
      </>}

      <ProgramMaterialsGallery />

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

/** Parts cut out of the example designs (logo, product photos…) — new materials use these instead of an empty layout. */
function DesignAssets() {
  const design = useOffice(s => s.design)
  const isBos = useOffice(s => !s.session.authEnabled || s.session.user?.role === 'bos')
  const [busy, setBusy] = useState('')
  const [error, setError] = useState('')
  const assets = design?.assets ?? []
  const types = design?.assetTypes ?? { logo: 'Logo', produk: 'Foto produk', maskot: 'Maskot / orang', elemen: 'Elemen grafis' }
  const examples = (design?.refs ?? []).filter(r => r.role === 'contoh')
  const run = (key: string, fn: () => Promise<unknown>) => { setBusy(key); setError(''); fn().catch(e => setError((e as Error).message)).finally(() => setBusy('')) }
  return (
    <>
      <h4 className="section-title">Aset dari contoh desain ({assets.length})</h4>
      <p className="muted">Desainer memotong logo, foto produk, dan elemen khas dari setiap contoh desain. Materi berikutnya memakai foto produk
        dan logo ini bila tidak ada gambar AI.{design?.vision === false && ' Model vision belum diatur, jadi hanya file logo yang bisa dipakai.'}</p>
      {assets.length === 0 && <p className="empty-note">Belum ada aset. Potongan dari gambar contoh di Pusat Data muncul di sini otomatis.</p>}
      <div className="asset-grid">
        {assets.map(a => (
          <div key={a.id} className="asset-card">
            <div className="asset-img"><img src={a.url} alt={a.label} /></div>
            <b className="asset-label" title={a.label}>{a.label}</b>
            <div className="card-row">
              <small className="muted">{types[a.type] ?? a.type}</small>
              {isBos && <button className="pixel-btn small ghost push-right" disabled={busy === a.id} title="Buang potongan yang salah"
                onClick={() => run(a.id, () => officeClient.editDesignAsset(a.id, { delete: true }))}>Buang</button>}
            </div>
          </div>
        ))}
      </div>
      {examples.length > 0 && isBos && design?.vision !== false && (
        <button className="pixel-btn small" disabled={!!busy}
          onClick={() => run('recut', async () => { for (const r of examples) await officeClient.extractDesignRef(r.id) })}>
          {busy === 'recut' ? 'Memotong ulang…' : 'Potong ulang semua contoh'}</button>
      )}
      {error && <p className="rr-error">{error}</p>}
    </>
  )
}
