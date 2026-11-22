import { AnimatePresence, motion } from 'framer-motion'
import { useOffice, AGENT_SEEDS } from '../game/store'
import { hermesClient } from '../services/hermesClient'
import { officeClient, type Decision, type MarginResult } from '../services/officeClient'
import type { CampaignDraft, ScrapeFinding, PdcaResult } from './types'
import { cn } from '@/lib/utils'
import { useState } from 'react'

export function Dialogs() {
  const dialog = useOffice(s => s.dialog)
  const setDialog = useOffice(s => s.setDialog)
  const close = () => setDialog({ kind: null })

  return (
    <AnimatePresence>
      {dialog.kind && (
        <motion.div className="dialog-backdrop"
          initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }}
          onClick={close}>
          <motion.div className="dialog-frame pixel-frame"
            initial={{ scale: 0.9, y: 20, opacity: 0 }} animate={{ scale: 1, y: 0, opacity: 1 }} exit={{ scale: 0.92, y: 10, opacity: 0 }}
            transition={{ type: 'spring', stiffness: 320, damping: 26 }}
            onClick={e => e.stopPropagation()}>
            <button className="dialog-close" onClick={close} aria-label="Tutup">✕</button>
            {dialog.kind === 'approval' && <ApprovalDialog campaignId={dialog.campaignId!} onClose={close} />}
            {dialog.kind === 'character' && <CharacterDialog agentId={dialog.agentId!} />}
            {dialog.kind === 'data-api' && <DataApiDialog initialTab={dialog.tab === 'file' ? 'file' : 'api'} />}
            {dialog.kind === 'data-log' && <DataLogDialog />}
            {dialog.kind === 'calendar' && <CalendarDialog />}
            {dialog.kind === 'strategy' && <StrategyDialog />}
            {dialog.kind === 'margin' && <MarginDialog />}
            {dialog.kind === 'intel' && <IntelDialog />}
            {dialog.kind === 'broadcast' && <BroadcastDialog />}
            {dialog.kind === 'radar' && <RadarDialog />}
            {dialog.kind === 'trigger' && <TriggerDialog />}
          </motion.div>
        </motion.div>
      )}
    </AnimatePresence>
  )
}

function DialogTitle({ children, icon }: { children: React.ReactNode; icon: string }) {
  return <h2 className="dialog-title"><span>{icon}</span> {children}</h2>
}

/* ---------------- Approval Gate (Tahap 6) ---------------- */
function ApprovalDialog({ campaignId, onClose }: { campaignId: string; onClose: () => void }) {
  const campaigns = useOffice(s => s.campaigns)
  const c = campaigns.find(x => x.id === campaignId)
    ?? campaigns.find(x => x.status === 'PAUSED_FOR_HUMAN_VALIDATION')
  const [note, setNote] = useState('')
  const [stamp, setStamp] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  if (!c) return <div className="dialog-body"><p>Baki persetujuan kosong — belum ada kampanye menunggu TTD.</p></div>
  const paused = c.status === 'PAUSED_FOR_HUMAN_VALIDATION'
  const valid = c.discountPct <= 30 && c.netMarginPct >= 20

  const decide = async (d: Decision) => {
    if (d === 'revise' && !note.trim()) { setError('Wajib isi catatan revisi.'); return }
    setBusy(true); setError('')
    try {
      await officeClient.decide(c.id, d, note.trim())
      setStamp(d === 'approve' ? 'SETUJUI' : d === 'reject' ? 'DITOLAK' : 'REVISI')
      setTimeout(onClose, 700)
    } catch (e) {
      setError((e as Error).message)
    } finally { setBusy(false) }
  }

  return (
    <div className="dialog-body">
      <DialogTitle icon="📜">DOKUMEN PERSETUJUAN · Tahap 6</DialogTitle>
      <div className="paper-sheet">
        <div className="paper-fold" />
        <h3>{c.title}</h3>
        <div className="paper-section"><b>Ringkasan Rencana</b>
          <p>Audience: <b>{c.objective}</b> · Jadwal: <b>{c.scheduleType}</b>{c.schedule && <> · {c.schedule.start} s/d {c.schedule.end} ({c.schedule.anchor})</>}</p>
          {c.strategy && <p><b>{c.strategy.headline}</b>{c.strategy.key_message ? ` — ${c.strategy.key_message}` : ''}
            {c.strategy.cta ? ` · CTA: ${c.strategy.cta}` : ''} <small className="muted">({c.strategy.source})</small></p>}</div>
        <div className="paper-section"><b>Sumber Data Pendukung</b>
          <p>{c.dataSources.join(', ') || '—'}{c.itemsAreSample && <small className="muted"> · inventori sampel</small>}</p></div>
        <div className="paper-section"><b>Kalkulasi Finansial</b>
          <p>Diskon: <span className={cn(!valid && 'text-red-400')}>{c.discountPct}%</span> (batas ≤30%) · Net margin proyeksi: {c.netMarginPct}% (target ~20%)</p>
          {!valid && <p className="text-red-400">⚠ Melebihi batas — tombol SETUJUI dinonaktifkan.</p>}</div>
        <div className="paper-section"><b>Preview Aset Visual</b>
          <div className="asset-preview">{c.assets.length ? c.assets.join(', ') : '🖼️ Aset masih diproses di Studio Desain'}</div></div>
        {c.revisionNotes.length > 0 && <div className="paper-section"><b>Catatan Revisi</b><p>{c.revisionNotes.join(' · ')}</p></div>}
      </div>
      {stamp && <motion.div className={cn('approval-stamp', stamp === 'DITOLAK' && 'reject', stamp === 'REVISI' && 'revise')}
        initial={{ scale: 2.5, rotate: -20, opacity: 0 }} animate={{ scale: 1, rotate: -8, opacity: 1 }}>{stamp}</motion.div>}
      {!paused && <p className="muted mt-2">Status kampanye: <b>{c.status}</b> — tidak sedang menunggu TTD.</p>}
      <div className="stamp-buttons">
        <button className="stamp-btn approve" disabled={!valid || !paused || busy} onClick={() => decide('approve')} title={!valid ? 'Diskon >30% atau margin di bawah target' : ''}>✅ SETUJUI & TTD</button>
        <button className="stamp-btn revise" disabled={!paused || busy} onClick={() => decide('revise')}>📝 MINTA REVISI</button>
        <button className="stamp-btn reject" disabled={!paused || busy} onClick={() => decide('reject')}>❌ TOLAK</button>
      </div>
      {error && <p className="text-red-400 mt-2">⚠ {error}</p>}
      <input className="pixel-input mt-2" placeholder="Catatan revisi (wajib untuk MINTA REVISI)" value={note} onChange={e => setNote(e.target.value)} />
    </div>
  )
}

/* ---------------- Character card (RPG style) ---------------- */
function CharacterDialog({ agentId }: { agentId: string }) {
  const a = useOffice(s => s.agents.find(x => x.id === agentId))
  const seed = AGENT_SEEDS.find(s => s.id === agentId)
  if (!a) return null
  return (
    <div className="dialog-body">
      <DialogTitle icon="🧑‍💼">KARTU KARAKTER · {seed?.glyph}</DialogTitle>
      <div className="rpg-card">
        <div className="rpg-avatar" style={{ background: seed?.color }}>{seed?.glyph}</div>
        <div>
          <h3>{a.name}</h3>
          <p className="muted">{a.role} · Tahap {a.stage}</p>
          <p>Status: <b className="capitalize">{a.state}</b></p>
          <p>Tugas: {a.currentCampaignId ?? '—'}</p>
        </div>
      </div>
      <div className="paper-section"><b>Log 5 Aktivitas Terakhir</b>
        <ul className="activity-log">{a.log.length ? a.log.slice(-5).reverse().map((l, i) => <li key={i}>{l}</li>) : <li>Belum ada aktivitas tercatat.</li>}</ul>
      </div>
    </div>
  )
}
/* ---------------- Data & API Center (Tahap 1) ---------------- */
function DataApiDialog({ initialTab }: { initialTab: 'api' | 'file' }) {
  const [tab, setTab] = useState(initialTab)
  const endpoints = useOffice(s => s.endpoints)
  const addEndpoint = useOffice(s => s.addEndpoint)
  const patchEndpoint = useOffice(s => s.patchEndpoint)
  const removeEndpoint = useOffice(s => s.removeEndpoint)
  const addDataSource = useOffice(s => s.addDataSource)
  const addTerminal = useOffice(s => s.addTerminal)
  const addQuest = useOffice(s => s.addQuest)
  const dataSources = useOffice(s => s.dataSources)
  const [url, setUrl] = useState(''), [name, setName] = useState(''), [token, setToken] = useState('')
  const [auth, setAuth] = useState<'bearer' | 'apikey' | 'basic' | 'none'>('bearer')
  const [polling, setPolling] = useState<'hourly' | 'daily' | 'realtime'>('hourly')
  const [busy, setBusy] = useState<string | null>(null)

  const save = () => {
    if (!url || !name) return
    addEndpoint({ id: `ep${Date.now()}`, name, url, authType: auth, tokenMasked: token ? '••••••••' : 'none', polling, status: 'disconnected' })
    addTerminal(`endpoint added  ${name} (${auth}) · token ${token ? 'tersimpan' : 'kosong'}`, 'info')
    setUrl(''); setName(''); setToken('')
  }

  const test = async (id: string) => {
    const e = endpoints.find(x => x.id === id); if (!e) return
    setBusy(id)
    addTerminal(`ingest_api  testing ${e.name} → ${e.url}`, 'info')
    try {
      const res: any = await hermesClient.ingestApi(e.id, e.url)
      patchEndpoint(id, { status: 'connected', rowCount: res.rows, lastSync: new Date().toLocaleTimeString('id-ID'), lastError: undefined })
      addDataSource({ id: `${id}-sync`, type: 'api', name: e.name, status: 'connected', lastSync: new Date().toLocaleTimeString('id-ID'), uploadedBy: 'Bos', detail: `${res.rows} baris` })
      addQuest({ text: `Koneksi ${e.name} aktif · ${res.rows} baris ter-ingest`, kind: 'success', roomId: 1 })
      addTerminal(`ingest_api  OK  ${res.rows} baris dari ${e.name}`, 'ok')
    } catch (err: any) {
      patchEndpoint(id, { status: 'disconnected', lastError: String(err?.message ?? err) })
      addTerminal(`ingest_api  GAGAL  ${e.name}: ${err?.message ?? err}`, 'err')
    } finally { setBusy(null) }
  }

  return (
    <div className="dialog-body">
      <DialogTitle icon="🗄️">PUSAT PENGELOLAAN DATA & API · Tahap 1</DialogTitle>
      <div className="pixel-tabs">
        <button className={cn(tab === 'api' && 'active')} onClick={() => setTab('api')}>TAB 1 · Integrasi API</button>
        <button className={cn(tab === 'file' && 'active')} onClick={() => setTab('file')}>TAB 2 · Upload Berkas</button>
      </div>
      {tab === 'api' ? (
        <div>
          <div className="form-grid">
            <input className="pixel-input" placeholder="Nama koneksi (mis. WMS Cabang)" value={name} onChange={e => setName(e.target.value)} />
            <input className="pixel-input" placeholder="https://api.contoh.com/v1/data" value={url} onChange={e => setUrl(e.target.value)} />
            <input className="pixel-input" type="password" placeholder="Token / API key (disimpan sebagai ••••)" value={token} onChange={e => setToken(e.target.value)} />
            <select className="pixel-input" value={auth} onChange={e => setAuth(e.target.value as any)}>
              <option value="bearer">Bearer Token</option><option value="apikey">API Key</option>
              <option value="basic">Basic Auth</option><option value="none">Tanpa Auth</option>
            </select>
            <select className="pixel-input" value={polling} onChange={e => setPolling(e.target.value as any)}>
              <option value="hourly">Polling per jam</option><option value="daily">Harian</option><option value="realtime">Realtime Webhook</option>
            </select>
          </div>
          <button className="pixel-btn primary" onClick={save} disabled={!url || !name}>＋ Tambah Endpoint</button>
          <div className="led-list">
            {dataSources.map(d => (
              <div key={d.id} className="led-row"><span className={cn('led', d.status === 'connected' || d.status === 'parsed' ? 'green' : 'red')} />
                <b>{d.name}</b><span className="muted">{d.type} · {d.status}</span><span className="muted">{d.lastSync}</span></div>
            ))}
            {endpoints.map(e => (
              <div key={e.id} className="led-row">
                <span className={cn('led', e.status === 'connected' ? 'green' : 'red')} />
                <b>{e.name}</b><span className="muted">{e.polling} · token {e.tokenMasked}</span>
                <span className="muted">{e.rowCount ? `${e.rowCount} baris · ${e.lastSync}` : e.lastError ? e.lastError : 'belum diuji'}</span>
                <button className="pixel-btn small" disabled={busy === e.id} onClick={() => test(e.id)}>{busy === e.id ? '⏳' : '▶ Test & Ingest'}</button>
                <button className="pixel-btn small ghost" onClick={() => removeEndpoint(e.id)} aria-label="Hapus">✕</button>
              </div>
            ))}
          </div>
          <small className="muted">Koneksi aktif otomatis masuk ke data source Tahap 1 · token tidak pernah ditampilkan mentah.</small>
        </div>
      ) : (
        <FileUploadTab />
      )}
    </div>
  )
}

const ACCEPT = '.xlsx,.xls,.csv,.pdf,.png,.jpg,.jpeg,.webp,.docx,.txt'
function FileUploadTab() {
  const setParseResult = useOffice(s => s.setParseResult)
  const addDataSource = useOffice(s => s.addDataSource)
  const addQuest = useOffice(s => s.addQuest)
  const addTerminal = useOffice(s => s.addTerminal)
  const parseResults = useOffice(s => s.parseResults)
  const dataSources = useOffice(s => s.dataSources)
  const [dragOver, setDragOver] = useState(false)
  const [busyFile, setBusyFile] = useState<string | null>(null)
  const [sent, setSent] = useState<Record<string, boolean>>({})

  const handleFile = async (file: File) => {
    const id = `f${Date.now()}`
    addDataSource({ id, type: 'file', name: file.name, status: 'parsing', lastSync: new Date().toLocaleTimeString(), uploadedBy: 'Bos' })
    setParseResult(id, { fileName: file.name, schema: [], rows: 0, preview: [], status: 'extracting' })
    addQuest({ text: `Berkas masuk scanner: ${file.name}`, kind: 'info', roomId: 1 })
    setBusyFile(id)
    addTerminal(`parse_file  ${file.name} → multimodal parser`, 'info')
    try {
      const res: any = await hermesClient.parseFile(file.name)
      setParseResult(id, {
        fileName: file.name, schema: res.schema, rows: res.rows,
        preview: res.preview ?? [], status: 'done',
      })
      addDataSource({ id: id + 'p', type: 'file', name: file.name, status: 'parsed', lastSync: new Date().toLocaleTimeString(), uploadedBy: 'Bos', detail: `${res.rows} baris` })
      addQuest({ text: `Berkas terparsed: ${file.name} · ${res.rows} baris`, kind: 'success', roomId: 1 })
      addTerminal(`parse_file  OK  ${res.rows} baris  skema: ${res.schema.join(', ')}`, 'ok')
    } catch (err: any) {
      setParseResult(id, { fileName: file.name, schema: [], rows: 0, preview: [], status: 'error' })
      addTerminal(`parse_file  GAGAL  ${err?.message ?? err}`, 'err')
    } finally { setBusyFile(null) }
  }

  const sendToStage1 = async (fileName: string) => {
    const sources = dataSources.filter(d => d.status === 'parsed' || d.status === 'connected').map(d => d.name)
    addQuest({ text: `Data ${fileName} dikirim ke Tahap 1 · pemicu data-inflow aktif`, kind: 'task', roomId: 1 })
    setSent(s => ({ ...s, [fileName]: true }))
    const draft: CampaignDraft = {
      title: fileName,
      objective: 'reactivation',
      scheduleType: 'incidental',
      discountPct: 25,
      dataSources: sources.length ? sources : [fileName],
    }
    try { await officeClient.createCampaign(draft) } catch (e) { addQuest({ text: `Gagal kirim ke Tahap 1: ${(e as Error).message}`, kind: 'warn' }) }
  }

  return (
    <div>
      <label className={cn('dropzone', dragOver && 'over')}
        onDragOver={e => { e.preventDefault(); setDragOver(true) }}
        onDragLeave={() => setDragOver(false)}
        onDrop={e => { e.preventDefault(); setDragOver(false); const f = e.dataTransfer.files[0]; if (f) handleFile(f) }}>
        📄 Klik atau drop berkas ke sini (paper terbang masuk scanner)
        <input type="file" accept={ACCEPT} className="hidden" onChange={e => { const f = e.target.files?.[0]; if (f) handleFile(f) }} />
      </label>
      <div className="format-hint">Format: {ACCEPT.split(',').join(' ')}</div>
      {Object.entries(parseResults).map(([id, r]) => (
        <div key={id} className="parse-card">
          <b>{r.fileName}</b> <span className={cn('badge', r.status === 'done' ? 'badge-success' : r.status === 'error' ? 'badge-error' : 'badge-warning')}>
            {busyFile === id ? 'extracting…' : r.status}</span>
          {r.status === 'done' && <>
            <p>Skema: {r.schema.join(' · ')} · {r.rows} baris</p>
            <pre className="json-preview">{JSON.stringify(r.preview.slice(0, 2), null, 2)}</pre>
            <button className="pixel-btn primary small" disabled={sent[r.fileName]} onClick={() => sendToStage1(r.fileName)}>
              {sent[r.fileName] ? '✓ Terkirim ke Stage 1' : '🚀 Proses & Kirim ke Stage 1'}
            </button>
          </>}
          {r.status === 'error' && <p className="text-red-400">Gagal mem-parsing berkas. Coba format lain.</p>}
        </div>
      ))}
    </div>
  )
}

/* ---------------- Data log ---------------- */
function DataLogDialog() {
  const ds = useOffice(s => s.dataSources)
  return <div className="dialog-body"><DialogTitle icon="📖">PAPAN LOG ALIRAN DATA</DialogTitle>
    <div className="led-list">{ds.map(d => <div key={d.id} className="led-row">
      <span className={cn('led', d.status === 'connected' || d.status === 'parsed' ? 'green' : 'amber')} />
      <b>{d.name}</b><span className="muted">{d.status}</span><span className="muted">{d.lastSync}</span><span className="muted">oleh {d.uploadedBy}</span>
    </div>)}</div>
  </div>
}

/* ---------------- Calendar (agenda book) ---------------- */
const HOLIDAYS: Record<number, string> = { 1: 'Tahun Baru', 8: 'Hari Wanita', 17: 'HUT RI', 25: 'Natal' }
function CalendarDialog() {
  const months = ['Jan','Feb','Mar','Apr','Mei','Jun','Jul','Agu','Sep','Okt','Nov','Des']
  const [m, setM] = useState(7)
  return <div className="dialog-body"><DialogTitle icon="📅">KALENDER AGENDA · Pemicu Waktu</DialogTitle>
    <div className="agenda-book">
      <div className="agenda-month">{months[m]} <button onClick={() => setM((m + 11) % 12)}>◀</button><button onClick={() => setM((m + 1) % 12)}>▶</button></div>
      <div className="agenda-note">🔔 Tanggal gajian: 25 {months[m]} · 5 hari sebelum: {20} {months[m]}</div>
      <div className="agenda-note">🎌 Libur nasional: {HOLIDAYS[m + 1] ?? '—'}</div>
      <div className="agenda-grid">{Array.from({ length: 28 }, (_, i) => <div key={i}
        className={cn('agenda-day', [0, 24].includes(i) && 'holiday', i === 19 && 'payday')}>{i + 1}</div>)}</div>
    </div>
  </div>
}

/* ---------------- Strategy board ---------------- */
function StrategyDialog() {
  const set = useOffice(s => s.setDialog)
  const addTerminal = useOffice(s => s.addTerminal)
  const [title, setTitle] = useState('Kampanye Reaktivasi Bulanan')
  const [objective, setObjective] = useState<'acquisition' | 'bonding' | 'reactivation'>('reactivation')
  const [scheduleType, setScheduleType] = useState<'annual' | 'incidental'>('incidental')
  const [discount, setDiscount] = useState(25)
  const [running, setRunning] = useState(false)

  const generate = async () => {
    if (!title.trim()) return
    setRunning(true)
    try {
      set({ kind: null })
      await officeClient.createCampaign({ title, objective, scheduleType, discountPct: discount, dataSources: [] })
    } catch (e) {
      addTerminal(`generate_campaign gagal: ${(e as Error).message}`, 'err')
    } finally { setRunning(false) }
  }

  return <div className="dialog-body"><DialogTitle icon="📋">PAPAN TULIS STRATEGI · Tahap 3-4</DialogTitle>
    <p>Tujuan program (pilih stiker):</p>
    <div className="sticker-row">
      {(['acquisition', 'bonding', 'reactivation'] as const).map(o => <button key={o}
        className={cn('sticker', objective === o && 'active')} onClick={() => setObjective(o)}>
        {o === 'acquisition' ? '🎯 Akuisisi' : o === 'bonding' ? '🤝 Bonding' : '🔄 Reaktivasi'}</button>)}
    </div>
    <div className="form-grid mt-2">
      <input className="pixel-input" placeholder="Nama kampanye" value={title} onChange={e => setTitle(e.target.value)} />
      <select className="pixel-input" value={scheduleType} onChange={e => setScheduleType(e.target.value as any)}>
        <option value="annual">Jadwal tahunan</option><option value="incidental">Insidental</option>
      </select>
      <label className="slider-label">Diskon: <b>{discount}%</b>
        <input className="pixel-range" type="range" min="0" max="60" value={discount} onChange={e => setDiscount(+e.target.value)} /></label>
    </div>
    <div className="mt-2 flex gap-2">
      <button className="pixel-btn" onClick={() => set({ kind: 'calendar' })}>📅 Lihat Kalender</button>
      <button className="pixel-btn primary" disabled={running || !title.trim()} onClick={generate}>
        {running ? '⏳ Agent bekerja…' : '🚀 Generate & Jalankan (Tahap 3→9)'}</button>
    </div>
  </div>
}

/* ---------------- Margin gauge ---------------- */
function MarginDialog() {
  const [disc, setDisc] = useState(25)
  const [res, setRes] = useState<MarginResult | null>(null)
  const [checked, setChecked] = useState(0)
  const check = async () => { setChecked(disc); setRes(await officeClient.calcMargin(disc)) }
  return <div className="dialog-body"><DialogTitle icon="💰">METERAN MARGIN · Tahap 5</DialogTitle>
    <div className="gauge">
      <div className="gauge-face"><div className="gauge-needle" style={{ transform: `rotate(${-60 + disc * 3.6}deg)` }} /></div>
      <div className="gauge-labels"><span>0%</span><span className="limit">BATAS 30%</span><span>100%</span></div>
    </div>
    <label className="slider-label">Diskon: <b className={cn(disc > 30 && 'text-red-400')}>{disc}%</b></label>
    <input className="pixel-range" type="range" min="0" max="60" value={disc} onChange={e => setDisc(+e.target.value)} />
    <button className="pixel-btn primary" onClick={check}>Cek Kelayakan</button>
    {res && <div className={cn('gauge-result', res.valid ? 'ok' : 'bad')}>
      {res.valid ? `✅ LOLOS · net margin ${res.netMarginPct}% (target ~20%)`
        : `❌ DITOLAK · ${res.reason ?? (checked > 30 ? `diskon ${checked}% > 30%` : `net margin ${res.netMarginPct}% di bawah target`)}`}
      {res.sampleData && <small className="muted"> · dihitung atas inventori sampel</small>}
    </div>}
    <small className="muted">Hasil dari tool Hermes <code>calc_margin</code> · batas diskon ≤30%, target net margin ~20%.</small>
  </div>
}

/* ---------------- Intel ---------------- */
function IntelDialog() {
  const findings = useOffice(s => s.scrapeFindings)
  const setFindings = useOffice(s => s.setScrapeFindings)
  const addQuest = useOffice(s => s.addQuest)
  const [loading, setLoading] = useState(false)
  const [platform, setPlatform] = useState('all')
  const scan = async () => {
    setLoading(true)
    const res: any = await hermesClient.scrape(platform)
    const items: ScrapeFinding[] = res.findings ?? []
    setFindings(items)
    addQuest({ text: `Scan eksternal selesai · ${items.length} temuan (${platform})`, kind: 'info', roomId: 2 })
    setLoading(false)
  }
  return <div className="dialog-body"><DialogTitle icon="📡">MENARA PENGAMAT · Tahap 2</DialogTitle>
    <div className="flex gap-2 items-center mb-2">
      <select className="pixel-input" value={platform} onChange={e => setPlatform(e.target.value)}>
        <option value="all">Semua sumber</option><option value="gofood">GoFood</option>
        <option value="instagram">Instagram</option><option value="tiktok">TikTok</option>
      </select>
      <button className="pixel-btn primary" disabled={loading} onClick={scan}>{loading ? '⏳ Memindai…' : '🔍 Scan Sekarang'}</button>
    </div>
    <div className="intel-grid">
      {findings.length === 0 && <p className="muted">Belum ada temuan. Klik Scan Sekarang untuk memanggil tool scraper Hermes.</p>}
      {findings.map((f, i) => <div key={i} className="intel-card">📡 <b>{f.source} · {f.title}</b><p>{f.detail}</p></div>)}
    </div>
  </div>
}

/* ---------------- Broadcast ---------------- */
function BroadcastDialog() {
  return <div className="dialog-body"><DialogTitle icon="📣">STUDIO SIARAN · Tahap 8</DialogTitle>
    <div className="channel-row">
      {['Facebook','Instagram','TikTok','WhatsApp'].map(c => <div key={c} className="channel-card">📶 {c}</div>)}
    </div>
    <p>Saat publish, konten terbang keluar dari antena sebagai partikel ✨</p>
  </div>
}

/* ---------------- Radar PDCA ---------------- */
function RadarDialog() {
  const campaigns = useOffice(s => s.campaigns)
  const results = useOffice(s => s.pdcaResults)
  const addResult = useOffice(s => s.addPdcaResult)
  const [loading, setLoading] = useState(false)
  const measure = async () => {
    setLoading(true)
    const targets = campaigns.length ? campaigns : [{ id: 'CMP-DEMO' }]
    for (const c of targets) {
      const res: any = await hermesClient.pdcaMetrics(c.id)
      addResult({ campaignId: c.id, views: res.views, comments: res.comments, conversions: res.conversions, roiPct: res.roiPct } as PdcaResult)
    }
    setLoading(false)
  }
  return <div className="dialog-body"><DialogTitle icon="🛰️">WAR ROOM PDCA · Tahap 9</DialogTitle>
    <div className="radar-screen"><div className="radar-sweep" /><span>VIEWS · KOMENTAR · KONVERSI</span></div>
    <div className="pdca-wheel">🔄 Plan → Do → Check → Act → (kembali ke Arsip)</div>
    <button className="pixel-btn primary" disabled={loading} onClick={measure}>{loading ? '⏳ Mengukur…' : '📊 Ambil Metrik (pdca_metrics)'}</button>
    <div className="led-list">{results.map((r, i) => <div key={i} className="led-row">
      <b>{r.campaignId}</b><span className="muted">👁 {r.views} · 💬 {r.comments} · 🎯 {r.conversions}</span>
      <span className="muted">ROI {r.roiPct}%</span></div>)}</div>
    <div className="led-list">{campaigns.map(c => <div key={c.id} className="led-row"><b>{c.title}</b><span className="muted">{c.status} · stage {c.stage}</span></div>)}</div>
  </div>
}

/* ---------------- Trigger console ---------------- */
function TriggerDialog() {
  const triggers = useOffice(s => s.triggers)
  const addTrigger = useOffice(s => s.addTrigger)
  const addQuest = useOffice(s => s.addQuest)
  const addTerminal = useOffice(s => s.addTerminal)
  const [type, setType] = useState<'time' | 'inventory' | 'data'>('time')
  const [label, setLabel] = useState('')
  const [loading, setLoading] = useState(false)
  const fire = async () => {
    const name = label.trim() || (type === 'time' ? 'Pemicu waktu: gajian' : type === 'inventory' ? 'Pemicu stok menipis' : 'Pemicu data masuk')
    setLoading(true)
    await hermesClient.fireTrigger(name)
    addTrigger({ id: `tr${Date.now()}`, type, label: name, firedAt: new Date().toLocaleTimeString('id-ID') })
    addQuest({ text: `Trigger dipicu manual: ${name}`, kind: 'task', roomId: 1 })
    addTerminal(`trigger_engine  FIRE  ${type} · ${name}`, 'ok')
    setLoading(false)
    setLabel('')
  }
  return <div className="dialog-body"><DialogTitle icon="⚡">KONSOL PENCUAT · Pemicu Otomatis</DialogTitle>
    <p>PRD 6.1 — tiga jenis pemicu: waktu, stok, dan aliran data.</p>
    <div className="sticker-row">
      {(['time', 'inventory', 'data'] as const).map(t => <button key={t}
        className={cn('sticker', type === t && 'active')} onClick={() => setType(t)}>
        {t === 'time' ? '⏰ Waktu' : t === 'inventory' ? '📦 Stok' : '📥 Data'}</button>)}
    </div>
    <input className="pixel-input mt-2" placeholder="Label pemicu (opsional)" value={label} onChange={e => setLabel(e.target.value)} />
    <button className="pixel-btn primary mt-2" disabled={loading} onClick={fire}>{loading ? '⏳ Memicu…' : '⚡ Picu Sekarang (trigger_engine)'}</button>
    <div className="led-list">{triggers.map(t => <div key={t.id} className="led-row">
      <b>⚡ {t.label}</b><span className="muted">{t.type} · {t.firedAt}</span></div>)}</div>
  </div>
}
