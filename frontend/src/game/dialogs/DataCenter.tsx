import { useEffect, useState } from 'react'
import { useOffice } from '../store'
import { officeClient, OFFICE_MODE } from '../../services/officeClient'
import type { GoogleProgress, GoogleState, HppNeed, Objective, RegionReadiness, ScheduleType, SheetClassification, ShelfInfo, ShelfPage, SourceRecord } from '../types'
import { cn } from '@/lib/utils'
import { DataNeedsTable } from './ProblemsPanel'

/**
 * PRD §4.1 — Pusat Pengelolaan Data & API (opened from the Arsip Data room).
 * TAB 1 Integrasi API & Webhook · TAB 2 Upload Berkas Multi-Format · TAB 3 Data Stream Log · TAB 4 Rak Arsip (M6a-2) · TAB 5 Kecukupan data per wilayah + Permintaan Data (M6a-3).
 */

const ACCEPT = '.xlsx,.xlsm,.xls,.csv,.tsv,.pdf,.png,.jpg,.jpeg,.webp,.docx,.txt'
const fmtTime = (t?: number) => (t ? new Date(t * 1000).toLocaleString('id-ID', { dateStyle: 'short', timeStyle: 'short' }) : '—')
const LED: Record<SourceRecord['status'], string> = {
  connected: 'green', parsed: 'green', committed: 'green', untested: 'amber', needs_ocr: 'amber', extracting: 'amber', error: 'red',
  queued: 'amber', parsing: 'amber', paused: 'amber', cancelled: 'red', duplicate: 'amber', design_ref: 'green',
}
const STATUS_LABEL: Record<SourceRecord['status'], string> = {
  connected: 'Aktif', parsed: 'Terparsing', committed: 'Terkirim ke Tahap 1', untested: 'Belum diuji',
  needs_ocr: 'Perlu OCR', extracting: 'OCR berjalan…', error: 'Gagal',
  queued: 'Antre parsing', parsing: 'Parsing…', paused: 'Dijeda', cancelled: 'Dibatalkan', duplicate: 'Duplikat', design_ref: 'Referensi desain',
}

type DcTab = 'api' | 'file' | 'log' | 'rak' | 'ready'
export function DataCenterDialog({ initialTab }: { initialTab: DcTab }) {
  const [tab, setTab] = useState<DcTab>(initialTab)
  return (
    <div className="dialog-body">
      <h2 className="dialog-title"><span>🗄️</span> PUSAT DATA & API · Tahap 1</h2>
      <div className="pixel-tabs">
        <button className={cn(tab === 'api' && 'active')} onClick={() => setTab('api')}>1 · Integrasi API</button>
        <button className={cn(tab === 'file' && 'active')} onClick={() => setTab('file')}>2 · Upload Berkas</button>
        <button className={cn(tab === 'log' && 'active')} onClick={() => setTab('log')}>3 · Data Stream Log</button>
        <button className={cn(tab === 'rak' && 'active')} onClick={() => setTab('rak')}>4 · Rak Arsip</button>
        <ReadyTabButton active={tab === 'ready'} onClick={() => setTab('ready')} />
      </div>
      {OFFICE_MODE === 'mock' && <p className="mock-note">Mode mock: hasil koneksi & parsing adalah contoh. Jalankan bridge untuk data sungguhan.</p>}
      {tab === 'api' && <ApiTab />}
      {tab === 'file' && <UploadTab />}
      {tab === 'log' && <StreamLog />}
      {tab === 'rak' && <ShelvesTab />}
      {tab === 'ready' && <ReadinessTab />}
    </div>
  )
}

/* ------------------------------------------------------------------ API */
const num = (n: number) => n.toLocaleString('id-ID')
const ROW_LABEL: Record<string, string> = {
  stock_snapshot: 'stok opname', stock_move: 'stok masuk/pakai', item_variance: 'selisih bahan', pnl_line: 'rincian biaya',
  outlet_daily: 'omset & TC harian', outlet_channel_daily: 'omset per kanal', product_month: 'produk per bulan',
  outlet_margin: 'margin resto', target_monthly: 'target', pnl_outlet: 'PnL resto', outlet_org: 'struktur ACM/SPV',
}

/** Live progress of a Google pull: phase, bar, current file, time left. */
export function GoogleSyncProgress({ p, compact = false }: { p: GoogleProgress | null; compact?: boolean }) {
  const [, tick] = useState(0)
  useEffect(() => { const t = setInterval(() => tick(x => x + 1), 1000); return () => clearInterval(t) }, [])
  if (!p) return <div className="gs-progress"><div className="gs-bar indeterminate"><span /></div><small>Memulai…</small></div>
  const elapsed = Math.max(0, Date.now() / 1000 - p.startedAt)
  const pct = p.total ? Math.min(100, Math.round(p.done / p.total * 100)) : null
  const left = p.phase === 'files' && p.total ? Math.ceil((p.total - p.done) / Math.max(1, p.perMinute)) : null
  const mmss = (s: number) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, '0')}`
  const step = { rekap: 1, files: 2, dash: 3, analysis: 4 }[p.phase]
  return (
    <div className={cn('gs-progress', compact && 'compact')}>
      <div className="gs-head">
        <b>Tahap {step}/4 · {p.label}</b>
        {p.total > 0 && <span>{num(p.done)} / {num(p.total)}{pct !== null ? ` (${pct}%)` : ''}</span>}
        <span className="push-right muted">{mmss(elapsed)}{left !== null && left > 0 ? ` · sisa ±${left} menit` : ''}</span>
      </div>
      <div className={cn('gs-bar', pct === null && 'indeterminate')}><span style={pct !== null ? { width: `${pct}%` } : undefined} /></div>
      {!compact && <small className="muted">{p.item ? `Sedang: ${p.item}` : ' '}
        {p.phase === 'files' ? ' · file yang tidak berubah sejak tarikan terakhir dilewati; batas Google ±50 file per menit' : ''}
        {p.phase === 'analysis' ? ' · setelah ini daftar masalah & usulan program diperbarui' : ''}</small>}
    </div>
  )
}

function GoogleResult({ last }: { last: NonNullable<GoogleState['last']> }) {
  const setDialog = useOffice(s => s.setDialog)
  const a = last.analysis
  return (
    <div className="gs-result">
      <small className={cn('muted', last.error && 'text-red-400')}>
        Tarikan terakhir: {fmtTime(last.at)} ({last.reason}){last.rekap?.title ? ` · ${last.rekap.title}` : ''}
        {last.error ? ` · gagal: ${last.error}` : ` · ${last.read} file resto dibaca ulang, ${last.skipped} tidak berubah (sudah ada di arsip), ${last.failed} gagal${last.seconds ? ` · ${Math.round(last.seconds)} dtk` : ''}`}
      </small>
      {last.dashboards && last.dashboards.length > 0 && (
        <small className="muted">Dashboard: {last.dashboards.map(d => `${d.title.replace(/ 20\d\d.*$/, '')} — ${d.error ? 'gagal' : d.skipped ? 'dilewati' : d.read ? `${d.read} tab baru` : 'tidak berubah'}`).join(' · ')}</small>
      )}
      {last.archive && (
        <small>Isi arsip dari Google Sheets: <b>{num(last.archive.files)} file resto</b>
          {Object.entries(last.archive.rows).filter(([, v]) => v > 0).map(([k, v]) => ` · ${ROW_LABEL[k] ?? k} ${num(v)}`).join('')}</small>
      )}
      {a && (
        <div className="gs-analysis">
          <b>Hasil Analis:</b>
          {a.health && <span> {a.health.total} resto dinilai — <b className="text-red-400">{a.health.tidak} tidak sehat</b>, {a.health.kurang} kurang sehat, {a.health.sehat} sehat.</span>}
          <span> {num(a.problems)} masalah aktif ({a.byKind.map(k => `${k.label.toLowerCase()} ${k.count}`).join(', ')}) · {num(a.programs)} usulan program menunggu dipilih Bos.</span>
          <button className="pixel-btn small" onClick={() => setDialog({ kind: 'strategy', view: 'problems' })}>Lihat masalah →</button>
          <button className="pixel-btn small" onClick={() => setDialog({ kind: 'strategy', view: 'plan' })}>Pilih program →</button>
        </div>
      )}
    </div>
  )
}

function GooglePanel() {
  const g = useOffice(s => s.google)
  const prog = useOffice(s => s.googleProgress)
  const isBos = useOffice(s => s.session.user?.role !== 'staf')
  const [client, setClient] = useState({ id: '', secret: '' })
  const [rekap, setRekap] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const run = (fn: () => Promise<unknown>) => { setBusy(true); setError(''); fn().catch(e => setError((e as Error).message)).finally(() => setBusy(false)) }
  if (!g) return null
  const last = g.last
  return (
    <div className="google-panel">
      <div className="flex items-center gap-2" style={{ flexWrap: 'wrap' }}>
        <b>Google Sheets (hanya baca)</b>
        <span className={cn('led', g.auth.connected ? 'green' : 'amber')} />
        <small className="muted">{g.auth.connected ? `terhubung sebagai ${g.auth.email ?? 'akun Google'}` : g.auth.configured ? 'belum login' : 'OAuth client belum diisi'}</small>
        {g.auth.connected && isBos && <button className="pixel-btn small push-right" disabled={busy} onClick={() => run(officeClient.googleDisconnect)}>Putuskan</button>}
      </div>
      <p className="muted">Rekap & file PnL simulasi tiap resto ditarik berkala langsung dari Google Sheets — izin yang diminta hanya
        <b> membaca spreadsheet</b> (Google menolak setiap perubahan). File resto dibaca ulang bila tanggal update-nya di rekap berubah.</p>
      {!g.auth.configured && isBos && (
        <div className="form-grid">
          <input className="pixel-input" placeholder="Client ID (….apps.googleusercontent.com)" value={client.id} onChange={e => setClient({ ...client, id: e.target.value })} />
          <input className="pixel-input" type="password" placeholder="Client secret" value={client.secret} onChange={e => setClient({ ...client, secret: e.target.value })} />
          <button className="pixel-btn small" disabled={busy || !client.id || !client.secret} onClick={() => run(() => officeClient.googleSetClient(client.id, client.secret))}>Simpan OAuth client</button>
          <small className="muted">Buat di Google Cloud Console → APIs & Services → Credentials → OAuth client ID → tipe <b>Desktop app</b>; aktifkan Google Sheets API. Langkah lengkap: Panduan Pengguna §Google Sheets.</small>
        </div>
      )}
      {g.auth.configured && !g.auth.connected && isBos && (
        <button className="pixel-btn" disabled={busy} onClick={() => run(officeClient.googleConnect)}>Hubungkan Google (hanya baca)</button>
      )}
      {g.auth.connected && (
        <>
          <div className="form-grid">
            <input className="pixel-input" placeholder={g.config.rekapId ? `rekap: …${g.config.rekapId.slice(-10)}` : 'Link "REKAP SIMULASI ALL RESTO"'}
              value={rekap} onChange={e => setRekap(e.target.value)} disabled={!isBos} />
            <button className="pixel-btn small" disabled={!isBos || busy || !rekap} onClick={() => run(async () => { await officeClient.googleConfig({ rekap }); setRekap('') })}>Simpan link rekap</button>
            <label className="muted">Tarik setiap
              <select className="pixel-input" value={g.config.intervalMin} disabled={!isBos} onChange={e => run(() => officeClient.googleConfig({ intervalMin: Number(e.target.value) }))}>
                {[30, 60, 120, 240, 1440].map(m => <option key={m} value={m}>{m < 60 ? `${m} menit` : m === 1440 ? '1 hari' : `${m / 60} jam`}</option>)}
              </select></label>
            <button className="pixel-btn small" disabled={!isBos || busy || g.running || !g.config.rekapId} onClick={() => run(() => officeClient.googleSync(false))}>{g.running ? 'Menarik…' : '↻ Tarik sekarang'}</button>
            <button className="pixel-btn small" disabled={!isBos || busy || g.running || !g.config.rekapId} onClick={() => run(() => officeClient.googleSync(true))} title="baca ulang semua file resto">Tarik semua</button>
          </div>
          {g.running && <GoogleSyncProgress p={prog} />}
          {!g.running && last && <GoogleResult last={last} />}
          {!g.running && g.config.enabled && last && <small className="muted">Tarikan otomatis berikutnya ±{fmtTime(last.at + g.config.intervalMin * 60)}; Analis langsung menghitung ulang setiap selesai tarik.</small>}
          {g.filesFailed.length > 0 && <details><summary className="text-red-400">{g.filesFailed.length} file gagal dibaca</summary>
            <ul>{g.filesFailed.map(f => <li key={f.name}><small>{f.name}: {f.error}</small></li>)}</ul></details>}
        </>
      )}
      {error && <p className="text-red-400">⚠ {error}</p>}
    </div>
  )
}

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
      <GooglePanel />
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
  const uploads = useOffice(s => Object.values(s.uploads))
  const pending = useOffice(s => s.pendingUpload)
  const addQuest = useOffice(s => s.addQuest)
  const [over, setOver] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  const handle = async (file: File) => handleMany([file])
  /** Several files: uploaded one after another (each parsed & shelved by the Data agent as it arrives). */
  const handleMany = async (list: File[]) => {
    setError(''); setBusy(true)
    const errs: string[] = []
    for (const file of list) {
      addQuest({ text: `Berkas masuk scanner: ${file.name}`, kind: 'info', roomId: 1 })
      try { await officeClient.uploadFile(file) } catch (e) { errs.push(`${file.name}: ${(e as Error).message}`) }
    }
    setBusy(false)
    if (errs.length) setError(errs.join(' · '))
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
        onDrop={e => { e.preventDefault(); setOver(false); const fs = Array.from(e.dataTransfer.files); if (fs.length) void handleMany(fs) }}>
        {busy ? '⏳ Mengunggah… berkas berikutnya menyusul otomatis' : '📄 Klik atau drop berkas di sini (boleh banyak sekaligus) — atau langsung ke lantai kantor 3D'}
        <input type="file" accept={ACCEPT} multiple className="hidden" onChange={e => { const fs = Array.from(e.target.files ?? []); if (fs.length) void handleMany(fs); e.target.value = '' }} />
      </label>
      <div className="format-hint">Tabel .csv .xlsx .xls .tsv .txt hingga 1 GB (diunggah bertahap, bisa dilanjutkan) · PDF / gambar / .docx maks 5 MB</div>
      {uploads.map(u => (
        <div key={u.id} className="parse-card">
          <div className="flex items-center gap-2"><b>{u.name}</b>
            <span className={cn('badge', u.status === 'error' || u.status === 'cancelled' ? 'badge-error' : 'badge-warning')}>
              {u.status === 'finishing' ? 'Memverifikasi…' : u.status === 'error' ? 'Terhenti' : u.status === 'cancelled' ? 'Dibatalkan' : 'Mengunggah'}</span>
            {u.status === 'uploading' && <button className="pixel-btn small push-right" onClick={() => void officeClient.cancelUpload(u.id)}>Batal</button>}
            {(u.status === 'error' || u.status === 'cancelled') && <button className="pixel-btn small push-right" onClick={() => void officeClient.cancelUpload(u.id)}>Tutup</button>}
          </div>
          <Progress done={u.sent} total={u.total} label={`${mb(u.sent)} / ${mb(u.total)}`} />
          {u.error && <small className={u.status === 'uploading' ? 'muted' : 'text-red-400'}>{u.error}</small>}
        </div>
      ))}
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
          {s.kind === 'table' && s.big && s.schemaAccuracy == null && s.status === 'parsed' && <>
            <p className="muted">{(s.rows ?? 0).toLocaleString('id-ID')} baris tersimpan · {s.columns?.length ?? 0} kolom</p>
            <div className="mapping-row">{(s.columns ?? []).map(c => <span key={c} className="map-chip">{c}</span>)}</div>
            <details><summary>Pratinjau 3 baris</summary>
              <pre className="json-preview">{JSON.stringify((s.preview ?? []).slice(0, 3), null, 2)}</pre></details>
          </>}
          {s.kind === 'table' && s.schemaAccuracy != null && !(s.classification ?? []).some(c => Object.keys(c.shelves).length > 0) && <>
            <p className="muted">{s.rows} baris · {s.itemCount} item siap dihitung · akurasi skema {s.schemaAccuracy}%</p>
            <MappingView s={s} />
            <details><summary>Pratinjau JSON terstruktur</summary>
              <pre className="json-preview">{JSON.stringify((s.preview ?? []).slice(0, 3), null, 2)}</pre></details>
          </>}
          {s.kind === 'text' && <pre className="json-preview">{String((s.preview ?? [''])[0]).slice(0, 400)}</pre>}
          {s.big && <IngestStatus s={s} />}
          {s.classification && s.classification.length > 0 && <ClassificationView s={s} />}
          {!s.classification && s.sheets && s.sheets.length > 1 && s.status === 'parsed' && (
            <details><summary>{s.sheets.length} sheet</summary>
              <div className="sheet-list">{s.sheets.map(sh => <span key={sh.name} className="map-chip">{sh.name} · {sh.rows.toLocaleString('id-ID')} baris</span>)}</div>
            </details>
          )}
          {s.ocr && <span className="badge badge-success">OCR Hermes</span>}
          {s.note && <p className="muted">{s.note}</p>}
          {s.status === 'extracting' && <p className="muted">⏳ Agent Data meminta Hermes membaca berkas (vision/OCR)… bisa 30–90 detik.</p>}
          {s.status === 'needs_ocr' && <OcrButton id={s.id} />}
          {/\.(png|jpe?g|webp)$/i.test(s.name) && (
            <div className="flex items-center gap-2">
              <small className="muted">{s.designRole ? `🎨 Dipakai Desainer sebagai ${s.designRole === 'logo' ? 'logo' : 'contoh desain'}` : 'Gambar promo / desain? Jadikan referensi gaya untuk Desainer:'}</small>
              {!s.designRole && <button className="pixel-btn small" onClick={() => officeClient.setDesignRole(s.id, 'contoh').catch(e => setError((e as Error).message))}>🎨 Contoh desain</button>}
              {!s.designRole && <button className="pixel-btn small" onClick={() => officeClient.setDesignRole(s.id, 'logo').catch(e => setError((e as Error).message))}>Logo</button>}
              {s.designRole && <button className="pixel-btn small" onClick={() => officeClient.setDesignRole(s.id, null).catch(e => setError((e as Error).message))}>Batal</button>}
            </div>
          )}
          {!(s.big && s.schemaAccuracy == null) && !['queued', 'parsing', 'paused', 'cancelled', 'duplicate', 'error'].includes(s.status)
            && !(s.classification ?? []).some(c => Object.keys(c.shelves).length > 0) && !s.designRole && (s.itemCount ?? 0) > 0 && <SendToStage1 s={s} />}
        </div>
      ))}
    </div>
  )
}

const KIND_LABEL: Record<SheetClassification['type'], string> = {
  sales: 'Laporan penjualan', cogs: 'COGS · resep & harga', promo_form: 'Formulir promo', promo_target: 'Target outlet',
  promo_budget: 'Budget media', unknown: 'Belum dirak', error: 'Gagal dirak', skip: 'Lembar bantu · dilewati',
  menu_price: 'Daftar harga menu', hpp_list: 'Daftar HPP', pnl: 'Laba rugi (PnL)', target: 'Target omset',
  stock_snapshot: 'Stok', stock_move: 'Mutasi stok', area_cover: 'Area cover ACM/SPV', social_insight: 'Insight sosmed',
}

/** How each sheet of an upload was recognised and which shelves it filled (M6a-2). */
function ClassificationView({ s }: { s: SourceRecord }) {
  const cls = s.classification ?? []
  const warnings = s.warnings ?? []
  const filed = Object.values(s.shelfSummary ?? {}).reduce((a, n) => a + n, 0)
  return (
    <details open={warnings.length > 0 && warnings.length <= 4}>
      <summary>Dirapikan ke rak · {cls.length} sheet · {filed.toLocaleString('id-ID')} entri{warnings.length ? ` · ${warnings.length} catatan` : ''}</summary>
      <div className="sheet-list">
        {cls.map(c => (
          <span key={c.sheet} className={cn('map-chip', c.type === 'unknown' || c.type === 'error' ? 'bad' : c.type === 'skip' ? '' : 'ok')}
            title={[Object.entries(c.shelves).map(([k, n]) => `${k}: ${n}`).join(', ') || 'tidak ada entri', c.ai?.reason].filter(Boolean).join(' · ')}>
            {c.ai?.by === 'agent' && !c.ai.rejected ? '🤖 ' : ''}{c.sheet.trim()} · {KIND_LABEL[c.type] ?? c.type}{c.region ? ` · ${c.region}` : ''}
            {Object.keys(c.shelves).length > 0 ? ` · ${Object.values(c.shelves).reduce((a, n) => a + n, 0).toLocaleString('id-ID')} entri` : ''}
            {c.coverage ? ` · ${c.coverage.dateFrom} → ${c.coverage.dateTo} (${c.coverage.days} hari, ${c.coverage.outlets} outlet)` : ''}
          </span>
        ))}
      </div>
      {cls.filter(c => c.ai?.by === 'agent').map(c => (
        <small key={c.sheet} className="muted ai-note">🤖 Agent: "{c.sheet.trim()}" {c.ai!.rejected ? `diusulkan sebagai ${KIND_LABEL[c.ai!.proposed as SheetClassification['type']] ?? c.ai!.proposed}, ditolak pemeriksaan` : `dikenali sebagai ${KIND_LABEL[c.type] ?? c.type}`}
          {c.ai!.reason ? ` — ${c.ai!.reason}` : ''}{c.ai!.aliases && Object.keys(c.ai!.aliases).length ? ` · kolom: ${Object.entries(c.ai!.aliases).map(([a, b]) => `${a}→${b}`).join(', ')}` : ''}</small>
      ))}
      {warnings.length > 0 && <ul className="shelf-warnings">{warnings.map((w, i) => <li key={i}>{w}</li>)}</ul>}
    </details>
  )
}

/* --------------------------------------------------- Kecukupan data (M6a-3) */
function ReadyTabButton({ active, onClick }: { active: boolean; onClick: () => void }) {
  const open = useOffice(s => (s.readiness?.requests ?? []).filter(r => r.status === 'open').length)
  return <button className={cn(active && 'active')} onClick={onClick}>5 · Kecukupan{open ? ` (${open})` : ''}</button>
}

const fmtDay = (d: string | null) => (d ? new Date(`${d}T00:00:00`).toLocaleDateString('id-ID', { day: 'numeric', month: 'short', year: 'numeric' }) : '—')

const rpx = (v: number) => `Rp${Math.round(v).toLocaleString('id-ID')}`

/** Menu terjual tanpa HPP/harga di wilayahnya: daftar + template CSV untuk diisi lalu diunggah kembali. */
function HppNeeds({ regions }: { regions: RegionReadiness[] }) {
  const withNeeds = regions.filter(r => (r.menuMissingHpp ?? 0) > 0)
  const [sel, setSel] = useState('')
  const [items, setItems] = useState<HppNeed[] | null>(null)
  const region = sel || withNeeds[0]?.region || ''
  const missing = withNeeds.find(r => r.region === region)?.menuMissingHpp
  useEffect(() => {
    if (!region) return
    setItems(null)
    officeClient.getHppNeeds(region).then(r => setItems(r.items)).catch(() => setItems([]))
  }, [region, missing])
  if (withNeeds.length === 0) return null
  const total = withNeeds.reduce((a, r) => a + (r.menuMissingHpp ?? 0), 0)
  return (
    <>
      <h4 className="section-title">Kebutuhan HPP &amp; harga ({total} menu)</h4>
      <p className="muted">Menu yang terjual tetapi belum punya HPP &amp; harga dengan nama yang sama di wilayahnya. Finance (M6c) butuh
        data ini. Unduh daftarnya, isi kolom <b>HPP</b> dan <b>Harga Resto Inc PB1</b>, lalu unggah kembali di tab Upload Berkas —
        baris yang terisi langsung masuk rak harga &amp; HPP. Kolom <i>Kandidat</i> hanya saran nama mirip di sheet COGS
        (mis. varian Hot/Level), tidak dipakai otomatis.</p>
      <div className="flex items-center gap-2" style={{ flexWrap: 'wrap' }}>
        {withNeeds.map(r => (
          <button key={r.region} className={cn('pixel-btn small', region === r.region && 'primary')} onClick={() => setSel(r.region)}>
            {r.region} · {r.menuMissingHpp}/{r.menuSold}</button>))}
        <a className="pixel-btn small push-right" href={`/bridge/needs/hpp.csv?region=${encodeURIComponent(region)}`}>⬇ Template {region}</a>
        <a className="pixel-btn small" href="/bridge/needs/hpp.csv">⬇ Semua wilayah</a>
      </div>
      {items === null ? <p className="muted">Memuat…</p> : (
        <table className="plan-table">
          <thead><tr><th>Produk</th><th>Kategori</th><th>Porsi</th><th>Omset</th><th>Kandidat nama di COGS</th></tr></thead>
          <tbody>{items.slice(0, 25).map(i => (
            <tr key={i.product}><td>{i.inPlan && <span title="dipakai di Rencana Program">📋 </span>}{i.product}</td><td>{i.category ?? '—'}</td>
              <td>{i.qty.toLocaleString('id-ID')}</td><td>{rpx(i.sales)}</td><td>{i.candidate ?? '—'}</td></tr>))}</tbody>
        </table>
      )}
      {items && items.length > 25 && <small className="muted">… {items.length - 25} menu lagi di template.</small>}
    </>
  )
}

function PlanLink({ region }: { region: string }) {
  const plan = useOffice(s => s.plans.find(p => p.region === region))
  const step = useOffice(s => s.research[region])
  const setDialog = useOffice(s => s.setDialog)
  return (
    <button className="pixel-btn small" onClick={() => setDialog({ kind: 'strategy' })}>
      {step ? `⏳ Riset: ${step}` : plan ? `📋 Rencana Program · ${plan.campaigns.length} kampanye →` : '📋 Papan Strategi →'}
    </button>
  )
}

function RegionCard({ r }: { r: RegionReadiness }) {
  return (
    <div className={cn('ready-card', r.ready && 'ok')}>
      <header>
        <b>{r.region}</b>
        <span className={cn('badge', r.ready ? 'badge-success' : 'badge-warning')}>{r.ready ? `Siap · horizon ${r.horizonMonths} bln` : 'Belum cukup'}</span>
      </header>
      {r.checks.map(c => (
        <div key={c.key} className={cn('ready-check', !c.blocking && 'soft')}>
          <span>{c.ok ? '✅' : c.blocking ? '❌' : '⏳'}</span>
          <span className="lbl">{c.label}{c.blocking ? '' : ' (nanti)'}</span>
          <span className="det">{c.detail}</span>
        </div>
      ))}
      {!r.ready && r.salesDays > 0 && <Progress done={r.salesDays} total={90} label={`${r.salesDays} / 90 hari penjualan`} />}
      {r.ready && <PlanLink region={r.region} />}
      {r.targetPct != null && <small className="muted">Target promo {r.targetPct.toLocaleString('id-ID', { maximumFractionDigits: 1 })}% · pembagi {r.daysDivisor ?? '—'} hari</small>}
    </div>
  )
}

function ReadinessTab() {
  const rd = useOffice(s => s.readiness)
  const isBos = useOffice(s => !s.session.authEnabled || s.session.user?.role === 'bos')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [pick, setPick] = useState<Record<string, string>>({})
  if (OFFICE_MODE !== 'bridge') return <p className="muted">Kecukupan data dihitung bridge dari rak arsip.</p>
  if (!rd || !rd.regions) return <p className="muted">Belum ada evaluasi — unggah workbook promo (COGS/Target) dan laporan penjualan.</p>
  const open = rd.requests.filter(r => r.status === 'open')
  const done = rd.requests.filter(r => r.status === 'done')
  const regions = rd.regions.map(r => r.region)
  const byArea = rd.unassigned.outlets.reduce<Record<string, string[]>>((a, o) => {
    (a[o.area ?? '(tanpa area)'] ??= []).push(o.outlet); return a
  }, {})
  const run = (fn: () => Promise<unknown>) => { setBusy(true); setError(''); fn().catch(e => setError((e as Error).message)).finally(() => setBusy(false)) }

  return (
    <div className="tab-pane">
      <div className="flex items-center gap-2">
        <p className="muted" style={{ margin: 0 }}>Siklus riset per wilayah mulai otomatis bila data master lengkap <b>dan</b> penjualan ≥ 3 bulan
          ({rd.minDays} hari). Upload tidak lagi langsung membuat kampanye.</p>
        <button className="pixel-btn small push-right" disabled={busy} onClick={() => run(officeClient.refreshReadiness)}>↻ Cek ulang</button>
      </div>
      <small className="muted">Dievaluasi {fmtTime(rd.evaluatedAt)} · penjualan di arsip: {fmtDay(rd.salesFrom)} – {fmtDay(rd.salesTo)}</small>
      {error && <p className="text-red-400">⚠ {error}</p>}

      <DataNeedsTable />

      <h4 className="section-title">Permintaan Data ({open.length})</h4>
      {open.length === 0 ? <p className="muted">{rd.regions.length > 0 && rd.regions.every(r => r.ready)
        ? 'Tidak ada — semua wilayah sudah cukup datanya.' : 'Tidak ada permintaan terbuka.'}</p> : (
        <ul className="req-list">{open.map(r => <li key={r.id}>{r.text}</li>)}</ul>
      )}
      {done.length > 0 && (
        <details><summary>{done.length} permintaan sudah terpenuhi</summary>
          <ul className="req-list">{done.map(r => <li key={r.id} className="done">{r.text} <small>· {fmtTime(r.doneAt ?? undefined)}</small></li>)}</ul>
        </details>
      )}

      {rd.regions.length === 0
        ? <p className="muted">Belum ada wilayah — wilayah dikenali dari sheet Target (daftar outlet per wilayah).</p>
        : <div className="ready-grid">{rd.regions.map(r => <RegionCard key={r.region} r={r} />)}</div>}

      <HppNeeds regions={rd.regions} />

      {rd.unassigned.count > 0 && (
        <>
          <h4 className="section-title">Outlet penjualan tanpa wilayah ({rd.unassigned.count})</h4>
          <p className="muted">Outlet ini ada di laporan penjualan tetapi tidak ada di sheet Target mana pun, jadi belum dihitung ke wilayah
            mana pun. Sistem tidak menebak — tetapkan wilayahnya per area.</p>
          {Object.entries(byArea).map(([area, outlets]) => (
            <div key={area} className="assign-row">
              <div><b>{area}</b> <small>· {outlets.length} outlet: {outlets.slice(0, 4).join(', ')}{outlets.length > 4 ? '…' : ''}</small></div>
              <select className="pixel-input" value={pick[area] ?? ''} disabled={!isBos}
                onChange={e => setPick({ ...pick, [area]: e.target.value })}>
                <option value="">— wilayah —</option>
                {regions.map(r => <option key={r} value={r}>{r}</option>)}
              </select>
              <button className="pixel-btn small" disabled={!isBos || busy || !pick[area] || area === '(tanpa area)'}
                onClick={() => run(() => officeClient.assignRegion(pick[area], { areas: [area] }))}>Tetapkan</button>
            </div>
          ))}
          {!isBos && <small className="muted">Hanya Bos yang bisa menetapkan wilayah.</small>}
        </>
      )}
      {Object.keys(rd.assignments.areas).length > 0 && (
        <details><summary>Penetapan wilayah per area ({Object.keys(rd.assignments.areas).length})</summary>
          {Object.entries(rd.assignments.areas).map(([area, region]) => (
            <div key={area} className="assign-row">
              <div><b>{area}</b> → {region}</div><span />
              <button className="pixel-btn small" disabled={!isBos || busy}
                onClick={() => run(() => officeClient.assignRegion('', { areas: [area] }))}>Lepas</button>
            </div>
          ))}
        </details>
      )}
    </div>
  )
}

/* ------------------------------------------------------------- Rak Arsip */
const HIDDEN_COLS = new Set(['source_id', 'sheet', 'row_no', 'promo_id', 'updated_at'])
const PAGE = 50

function cellText(col: string, v: unknown): string {
  if (v == null) return '—'
  if (col === 'items' || col === 'approvers' || col === 'media') {
    try {
      const arr = JSON.parse(String(v)) as unknown[]
      return arr.map(x => (typeof x === 'string' ? x : (x as { name?: string }).name ?? '')).filter(Boolean).join(', ')
    } catch { return String(v) }
  }
  if (typeof v === 'number') {
    if (col.endsWith('_pct')) return `${v.toLocaleString('id-ID', { maximumFractionDigits: 1 })}%`
    return v.toLocaleString('id-ID', { maximumFractionDigits: Math.abs(v) < 10 ? 2 : 0 })
  }
  return String(v)
}

function ShelvesTab() {
  const sources = useOffice(s => s.sources)
  const stamp = sources.map(s => `${s.id}:${s.shelvedAt ?? ''}`).join('|')
  const [shelves, setShelves] = useState<ShelfInfo[]>([])
  const [open, setOpen] = useState('')
  const [page, setPage] = useState<ShelfPage | null>(null)
  const [q, setQ] = useState('')
  const [region, setRegion] = useState('')
  const [offset, setOffset] = useState(0)
  const [error, setError] = useState('')

  useEffect(() => {
    officeClient.getShelves().then(setShelves).catch(e => setError((e as Error).message))
  }, [stamp])
  useEffect(() => {
    if (!open) { setPage(null); return }
    const t = setTimeout(() => {
      officeClient.getShelf(open, { limit: PAGE, offset, q, region }).then(setPage).catch(e => setError((e as Error).message))
    }, 200)
    return () => clearTimeout(t)
  }, [open, offset, q, region, stamp])

  if (OFFICE_MODE !== 'bridge') return <p className="muted">Rak arsip terisi otomatis dari berkas yang diunggah ke bridge.</p>
  const groups = ['Master', 'Promo', 'Penjualan']
  const cols = (page?.columns ?? []).filter(c => !HIDDEN_COLS.has(c))
  return (
    <div className="tab-pane">
      <p className="muted">Setiap berkas dikenali per sheet lalu dirapikan ke rak berlabel, lengkap dengan asal (sheet · baris).
        Sheet yang belum dikenali tidak ditebak — dilaporkan di kartu berkas.</p>
      {error && <p className="text-red-400">⚠ {error}</p>}
      {groups.map(g => (
        <div key={g} className="shelf-group">
          <h4>{g}</h4>
          <div className="shelf-grid">
            {shelves.filter(s => s.label.startsWith(g)).map(s => (
              <button key={s.name} className={cn('shelf-card', open === s.name && 'active', !s.rows && 'empty')}
                onClick={() => { setOpen(open === s.name ? '' : s.name); setOffset(0); setQ(''); setRegion('') }}>
                <span>{s.label.split(' · ')[1]}</span>
                <b>{s.rows.toLocaleString('id-ID')}</b>
                {s.dateFrom && <small>{s.dateFrom} → {s.dateTo} · {s.days} hari · {s.outlets} outlet</small>}
              </button>
            ))}
          </div>
        </div>
      ))}
      {open && page && (
        <div className="shelf-browser">
          <div className="flex items-center gap-2">
            <b>{page.label}</b>
            <span className="muted">{page.total.toLocaleString('id-ID')} entri</span>
            <input className="pixel-input push-right" style={{ width: 180 }} placeholder="Cari…" value={q} onChange={e => { setQ(e.target.value); setOffset(0) }} />
            {page.columns.includes('region') && (
              <input className="pixel-input" style={{ width: 110 }} placeholder="Wilayah" value={region}
                onChange={e => { setRegion(e.target.value); setOffset(0) }} />
            )}
          </div>
          <div className="shelf-table-wrap">
            <table className="shelf-table">
              <thead><tr>{cols.map(c => <th key={c}>{c}</th>)}{page.columns.includes('sheet') && <th>asal</th>}</tr></thead>
              <tbody>
                {page.rows.map((r, i) => (
                  <tr key={i}>
                    {cols.map(c => <td key={c} title={String(r[c] ?? '')}>{cellText(c, r[c])}</td>)}
                    {page.columns.includes('sheet') && <td className="muted">{String(r.sheet ?? '').trim()}{r.row_no ? ` · b${String(r.row_no)}` : ''}</td>}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="flex items-center gap-2">
            <button className="pixel-btn small" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - PAGE))}>‹</button>
            <span className="muted">{page.total ? offset + 1 : 0}–{Math.min(offset + PAGE, page.total)} dari {page.total.toLocaleString('id-ID')}</span>
            <button className="pixel-btn small" disabled={offset + PAGE >= page.total} onClick={() => setOffset(offset + PAGE)}>›</button>
          </div>
        </div>
      )}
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

const mb = (b: number) => `${(b / 1024 / 1024).toFixed(1)} MB`
const fmtEta = (sec: number | null | undefined) => sec == null ? '' : sec < 60 ? `${sec} dtk` : `${Math.round(sec / 60)} mnt`

function Progress({ done, total, label }: { done: number; total: number; label: string }) {
  const pct = total > 0 ? Math.min(100, Math.round((done / total) * 100)) : 0
  return (
    <div className="progress" role="progressbar" aria-valuenow={pct} aria-valuemin={0} aria-valuemax={100}>
      <i style={{ width: `${pct}%` }} /><span>{pct}% · {label}</span>
    </div>
  )
}

/** Background parse progress + pause / resume / cancel for big files. */
function IngestStatus({ s }: { s: SourceRecord }) {
  const [busy, setBusy] = useState(false)
  const p = s.progress
  const act = async (a: 'pause' | 'resume' | 'cancel') => { setBusy(true); try { await officeClient.ingestControl(s.id, a) } finally { setBusy(false) } }
  if (s.status === 'duplicate') return <p className="muted">{s.note}</p>
  if (!p || !['queued', 'parsing', 'paused', 'error'].includes(s.status)) return null
  return (
    <div className="ingest">
      <Progress done={p.bytesDone} total={p.bytesTotal} label={`${p.rowsDone.toLocaleString('id-ID')} baris${p.rate ? ` · ${p.rate.toLocaleString('id-ID')} baris/dtk` : ''}${s.status === 'parsing' && p.etaSec ? ` · sisa ±${fmtEta(p.etaSec)}` : ''}`} />
      <div className="flex gap-2">
        {s.status === 'parsing' && <button className="pixel-btn small" disabled={busy} onClick={() => act('pause')}>⏸ Jeda</button>}
        {(s.status === 'paused' || s.status === 'error') && <button className="pixel-btn small" disabled={busy} onClick={() => act('resume')}>▶ Lanjut</button>}
        {s.status !== 'error' && <button className="pixel-btn small" disabled={busy} onClick={() => act('cancel')}>✕ Batalkan</button>}
        {s.status === 'queued' && <small className="muted">menunggu giliran — berkas diproses satu per satu di latar belakang</small>}
      </div>
      {s.status === 'error' && <small className="text-red-400">{s.lastError}</small>}
    </div>
  )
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
    <button className="pixel-btn primary small" disabled={blocked}
      title={blocked ? 'Kolom stok/HPP tidak ditemukan' : 'Buat kampanye cuci gudang langsung dari daftar stok di berkas ini (jalur lama, tanpa Analis)'}
      onClick={() => setOpen(true)}>🚀 Buat kampanye dari stok ini</button>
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
