import { useEffect, useState } from 'react'
import { useOffice } from '../store'
import { officeClient, OFFICE_MODE } from '../../services/officeClient'
import type { Objective, ScheduleType, SourceRecord } from '../types'
import { cn } from '@/lib/utils'

/**
 * PRD §4.1 — Pusat Pengelolaan Data & API (opened from the Arsip Data room).
 * TAB 1 Integrasi API & Webhook · TAB 2 Upload Berkas Multi-Format · TAB 3 Data Stream Log.
 */

const ACCEPT = '.xlsx,.xls,.csv,.pdf,.png,.jpg,.jpeg,.webp,.docx,.txt'
const fmtTime = (t?: number) => (t ? new Date(t * 1000).toLocaleString('id-ID', { dateStyle: 'short', timeStyle: 'short' }) : '—')
const LED: Record<SourceRecord['status'], string> = {
  connected: 'green', parsed: 'green', committed: 'green', untested: 'amber', needs_ocr: 'amber', extracting: 'amber', error: 'red',
}
const STATUS_LABEL: Record<SourceRecord['status'], string> = {
  connected: 'Aktif', parsed: 'Terparsing', committed: 'Terkirim ke Tahap 1', untested: 'Belum diuji',
  needs_ocr: 'Perlu OCR', extracting: 'OCR berjalan…', error: 'Terputus',
}

export function DataCenterDialog({ initialTab }: { initialTab: 'api' | 'file' | 'log' }) {
  const [tab, setTab] = useState<'api' | 'file' | 'log'>(initialTab)
  return (
    <div className="dialog-body">
      <h2 className="dialog-title"><span>🗄️</span> PUSAT DATA & API · Tahap 1</h2>
      <div className="pixel-tabs">
        <button className={cn(tab === 'api' && 'active')} onClick={() => setTab('api')}>1 · Integrasi API</button>
        <button className={cn(tab === 'file' && 'active')} onClick={() => setTab('file')}>2 · Upload Berkas</button>
        <button className={cn(tab === 'log' && 'active')} onClick={() => setTab('log')}>3 · Data Stream Log</button>
      </div>
      {OFFICE_MODE === 'mock' && <p className="mock-note">Mode mock: hasil koneksi & parsing adalah contoh. Jalankan bridge untuk data sungguhan.</p>}
      {tab === 'api' && <ApiTab />}
      {tab === 'file' && <UploadTab />}
      {tab === 'log' && <StreamLog />}
    </div>
  )
}

/* ------------------------------------------------------------------ API */
function ApiTab() {
  const sources = useOffice(s => s.sources.filter(x => x.type === 'api'))
  const isBos = useOffice(s => s.session.user?.role !== 'staf')
  const [form, setForm] = useState({ name: '', url: '', authType: 'bearer', token: '', polling: 'hourly' })
  const [busy, setBusy] = useState<string | null>(null)
  const [error, setError] = useState('')
  const set = (k: keyof typeof form) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => setForm(f => ({ ...f, [k]: e.target.value }))

  const add = async () => {
    setError(''); setBusy('add')
    try {
      await officeClient.addApiSource(form)
      setForm(f => ({ ...f, name: '', url: '', token: '' }))
    } catch (e) { setError((e as Error).message) } finally { setBusy(null) }
  }
  const run = async (fn: () => Promise<unknown>, id: string) => {
    setError(''); setBusy(id)
    try { await fn() } catch (e) { setError((e as Error).message) } finally { setBusy(null) }
  }

  return (
    <div>
      <div className="form-grid">
        <input className="pixel-input" placeholder="Nama koneksi (mis. WMS Cabang)" value={form.name} onChange={set('name')} />
        <input className="pixel-input" placeholder="https://api.contoh.com/v1/stok" value={form.url} onChange={set('url')} />
        <select className="pixel-input" value={form.authType} onChange={set('authType')}>
          <option value="bearer">Bearer Token</option><option value="apikey">API Key (X-API-Key)</option>
          <option value="basic">Basic Auth (user:pass)</option><option value="none">Tanpa Auth</option>
        </select>
        <input className="pixel-input" type="password" autoComplete="off" placeholder="Token / key — disimpan di bridge, tampil ••••"
          value={form.token} onChange={set('token')} disabled={form.authType === 'none'} />
        <select className="pixel-input" value={form.polling} onChange={set('polling')}>
          <option value="hourly">Polling per jam</option><option value="daily">Harian</option><option value="realtime">Realtime (webhook)</option>
        </select>
        <button className="pixel-btn primary" onClick={add} disabled={!isBos || !form.name.trim() || !form.url.trim() || busy === 'add'} title={!isBos ? 'Hanya Bos yang mengelola kredensial API' : ''}>＋ Tambah Endpoint</button>
      </div>
      {error && <p className="text-red-400">⚠ {error}</p>}
      <div className="led-list">
        {sources.length === 0 && <p className="muted">Belum ada endpoint. Tambahkan WMS/POS/CRM di atas, lalu "Test & Ingest".</p>}
        {sources.map(s => (
          <div key={s.id} className="led-row wrap">
            <span className={cn('led', LED[s.status])} />
            <b>{s.name}</b>
            <span className="muted">{s.url} · {s.authType} · token {s.tokenMasked} · {s.polling}</span>
            <span className="muted">{s.status === 'connected' ? `${s.rows} baris · skema ${s.schemaAccuracy}% · ${fmtTime(s.lastSync)}`
              : s.status === 'error' ? `✕ ${s.lastError}` : STATUS_LABEL[s.status]}</span>
            <span className="row-actions">
              <button className="pixel-btn small" disabled={busy === s.id} onClick={() => run(() => officeClient.testApiSource(s.id), s.id)}>
                {busy === s.id ? '⏳' : '▶ Test & Ingest'}</button>
              <button className="pixel-btn small" aria-label={`Hapus ${s.name}`} onClick={() => run(() => officeClient.deleteSource(s.id), s.id)}>✕</button>
            </span>
            {s.webhookSecret && (
              <div className="webhook-box">Webhook realtime: <code>POST {location.origin}/bridge/webhooks/{s.id}</code> · header{' '}
                <code>X-Webhook-Secret: {s.webhookSecret}</code></div>
            )}
            {s.status === 'connected' && s.polling !== 'realtime' && (
              <small className="muted full">Polling {s.polling === 'hourly' ? 'per jam' : 'harian'} aktif · berikutnya ±{fmtTime((s.lastSync ?? 0) + (s.polling === 'hourly' ? 3600 : 86400))} · setiap ingest dicek pemicu stok mengendap</small>
            )}
            {s.status === 'connected' && <MappingView s={s} />}
            {s.status === 'connected' && <SendToStage1 s={s} />}
          </div>
        ))}
      </div>
      <small className="muted">Token tidak pernah dikirim balik ke browser. Endpoint "per jam"/"harian" ditarik ulang otomatis oleh bridge; "realtime" memakai webhook.</small>
    </div>
  )
}

/* --------------------------------------------------------------- Upload */
function UploadTab() {
  const files = useOffice(s => s.sources.filter(x => x.type === 'file').slice().reverse())
  const pending = useOffice(s => s.pendingUpload)
  const addQuest = useOffice(s => s.addQuest)
  const [over, setOver] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  const handle = async (file: File) => {
    setError(''); setBusy(true)
    addQuest({ text: `Berkas masuk scanner: ${file.name}`, kind: 'info', roomId: 1 })
    try { await officeClient.uploadFile(file) } catch (e) { setError((e as Error).message) } finally { setBusy(false) }
  }

  // A file dropped straight onto the 3D office lands here.
  useEffect(() => {
    // Take-and-clear from the store (not the render value) so StrictMode's double effect can't upload twice.
    const file = useOffice.getState().pendingUpload
    if (!file) return
    useOffice.setState({ pendingUpload: null })
    void handle(file)
  }, [pending]) // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <div>
      <label className={cn('dropzone', over && 'over')}
        onDragOver={e => { e.preventDefault(); setOver(true) }} onDragLeave={() => setOver(false)}
        onDrop={e => { e.preventDefault(); setOver(false); const f = e.dataTransfer.files[0]; if (f) void handle(f) }}>
        {busy ? '⏳ Hermes Parser bekerja…' : '📄 Klik atau drop berkas di sini — atau langsung ke lantai kantor 3D'}
        <input type="file" accept={ACCEPT} className="hidden" onChange={e => { const f = e.target.files?.[0]; if (f) void handle(f); e.target.value = '' }} />
      </label>
      <div className="format-hint">Spreadsheet .xlsx .csv · PDF · gambar .jpg .png .webp · dokumen .docx .txt (maks 5 MB)</div>
      {error && <p className="text-red-400">⚠ {error}</p>}
      {files.map(s => (
        <div key={s.id} className="parse-card">
          <div className="flex items-center gap-2">
            <b>{s.name}</b>
            <span className={cn('badge', s.status === 'needs_ocr' ? 'badge-warning' : 'badge-success')}>{STATUS_LABEL[s.status]}</span>
            <span className="muted">{s.bytes ? `${Math.max(1, Math.round(s.bytes / 1024))} KB · ` : ''}oleh {s.uploadedBy} · {fmtTime(s.createdAt)}</span>
            <button className="pixel-btn small push-right" aria-label={`Hapus ${s.name}`}
              onClick={() => officeClient.deleteSource(s.id).catch(e => setError((e as Error).message))}>✕</button>
          </div>
          {s.kind === 'table' && <>
            <p className="muted">{s.rows} baris · {s.itemCount} item siap dihitung · akurasi skema {s.schemaAccuracy}%</p>
            <MappingView s={s} />
            <details><summary>Pratinjau JSON terstruktur</summary>
              <pre className="json-preview">{JSON.stringify((s.preview ?? []).slice(0, 3), null, 2)}</pre></details>
          </>}
          {s.kind === 'text' && <pre className="json-preview">{String((s.preview ?? [''])[0]).slice(0, 400)}</pre>}
          {s.ocr && <span className="badge badge-success">OCR Hermes</span>}
          {s.note && <p className="muted">{s.note}</p>}
          {s.status === 'extracting' && <p className="muted">⏳ Agent Data meminta Hermes membaca berkas (vision/OCR)… bisa 30–90 detik.</p>}
          {s.status === 'needs_ocr' && <OcrButton id={s.id} />}
          <SendToStage1 s={s} />
        </div>
      ))}
    </div>
  )
}

function OcrButton({ id }: { id: string }) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const go = async () => {
    setBusy(true); setError('')
    try { await officeClient.extractSource(id) } catch (e) { setError((e as Error).message) } finally { setBusy(false) }
  }
  return <span><button className="pixel-btn small" disabled={busy} onClick={go}>{busy ? '⏳ OCR…' : '🔎 Ekstrak dengan Hermes (OCR)'}</button>
    {error && <small className="text-red-400"> ⚠ {error}</small>}</span>
}

/** Which source column became which item field — the "smart header" result. */
function MappingView({ s }: { s: SourceRecord }) {
  if (!s.mapping && !s.missing) return null
  const fields: [string, string][] = [['sku', 'SKU'], ['name', 'Nama'], ['stock', 'Stok'], ['unit_cost', 'HPP'], ['current_price', 'Harga'], ['days_idle', 'Hari idle']]
  return (
    <div className="mapping-row">
      {fields.map(([k, label]) => (
        <span key={k} className={cn('map-chip', s.mapping?.[k] ? 'ok' : s.missing?.includes(k) ? 'bad' : '')}>
          {label}: {s.mapping?.[k] ?? '—'}
        </span>
      ))}
    </div>
  )
}

/** "Proses & Kirim ke Stage 1 (Backlog Data)" — the data-inflow trigger. */
function SendToStage1({ s }: { s: SourceRecord }) {
  const [open, setOpen] = useState(false)
  const [title, setTitle] = useState(s.name.replace(/\.[a-z0-9]+$/i, ''))
  const [objective, setObjective] = useState<Objective>('reactivation')
  const [scheduleType, setScheduleType] = useState<ScheduleType>('incidental')
  const [discount, setDiscount] = useState(25)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  if (s.status === 'committed') return <p className="ok-note">✓ Terkirim ke Tahap 1 {s.campaignId ? `· ${s.campaignId}` : ''}</p>
  const blocked = s.kind === 'table' && !s.itemCount
  if (!open) return (
    <button className="pixel-btn primary small" disabled={blocked} title={blocked ? 'Kolom stok/HPP tidak ditemukan' : ''}
      onClick={() => setOpen(true)}>🚀 Proses & Kirim ke Stage 1</button>
  )
  const send = async () => {
    setBusy(true); setError('')
    try { await officeClient.commitSource(s.id, { title, objective, scheduleType, discountPct: discount }); setOpen(false) }
    catch (e) { setError((e as Error).message) } finally { setBusy(false) }
  }
  return (
    <div className="commit-form">
      <input className="pixel-input" value={title} onChange={e => setTitle(e.target.value)} placeholder="Nama kampanye" />
      <select className="pixel-input" value={objective} onChange={e => setObjective(e.target.value as Objective)}>
        <option value="reactivation">🔄 Reaktivasi</option><option value="acquisition">🎯 Akuisisi</option><option value="bonding">🤝 Bonding</option>
      </select>
      <select className="pixel-input" value={scheduleType} onChange={e => setScheduleType(e.target.value as ScheduleType)}>
        <option value="incidental">Insidental</option><option value="annual">Tahunan</option>
      </select>
      <label className="slider-label">Diskon usulan <b className={cn(discount > 30 && 'text-red-400')}>{discount}%</b>
        <input className="pixel-range" type="range" min={0} max={50} value={discount} onChange={e => setDiscount(+e.target.value)} /></label>
      {s.kind !== 'table' && s.type === 'file' && <small className="muted">Berkas ini belum diekstrak (OCR di M4) — kalkulasi memakai inventori sampel dan ditandai di kartu approval.</small>}
      <div className="flex gap-2">
        <button className="pixel-btn primary small" disabled={busy || !title.trim()} onClick={send}>{busy ? '⏳' : 'Kirim'}</button>
        <button className="pixel-btn small" onClick={() => setOpen(false)}>Batal</button>
      </div>
      {error && <p className="text-red-400">⚠ {error}</p>}
    </div>
  )
}

/* ------------------------------------------------------------ Stream log */
function StreamLog() {
  const sources = useOffice(s => s.sources.slice().sort((a, b) => (b.lastSync ?? b.createdAt) - (a.lastSync ?? a.createdAt)))
  return (
    <div className="led-list">
      {sources.length === 0 && <p className="muted">Belum ada aliran data.</p>}
      {sources.map(s => (
        <div key={s.id} className="led-row">
          <span className={cn('led', LED[s.status])} />
          <b>{s.type === 'api' ? '🔌' : '📄'} {s.name}</b>
          <span className="muted">{STATUS_LABEL[s.status]}{s.rows ? ` · ${s.rows} baris` : ''}</span>
          <span className="muted">{fmtTime(s.lastSync ?? s.createdAt)} · oleh {s.uploadedBy}</span>
        </div>
      ))}
    </div>
  )
}
