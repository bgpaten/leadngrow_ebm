import { useEffect, useMemo, useState } from 'react'
import { useOffice, AGENT_SEEDS } from '../store'
import { officeClient, type ControlView, type SecretValue } from '@/services/officeClient'
import { cn } from '@/lib/utils'

/** Lemari Pengaturan (Ruang Bos): gateway AI, model tiap agent, kredensial. Disimpan = langsung dipakai, tanpa restart. */

type Tab = 'gateway' | 'models' | 'keys'
type Field = { key: string; label: string; hint?: string; kind: 'text' | 'secret' | 'bool' | 'number' | 'mode' | 'model' }

const GATEWAY: Field[] = [
  { key: 'hermesEnabled', label: 'Mesin AI (Hermes) dipakai', kind: 'bool', hint: 'Mati = tim bekerja dengan data arsip & template saja' },
  { key: 'hermesUrl', label: 'Alamat gateway Hermes', kind: 'text', hint: 'Gateway profil leadngrow, mis. http://127.0.0.1:8081' },
  { key: 'hermesKey', label: 'Kunci gateway (API_SERVER_KEY)', kind: 'secret' },
  { key: 'hermesTimeout', label: 'Batas waktu satu jawaban (detik)', kind: 'number' },
]
const ROUTER: Field[] = [
  { key: 'routerUrl', label: 'Alamat router model', kind: 'text', hint: 'Endpoint OpenAI-compatible untuk baca gambar, riset web & daftar model' },
  { key: 'routerKey', label: 'Kunci router', kind: 'secret' },
  { key: 'visionModel', label: 'Model baca gambar (OCR & potong aset)', kind: 'model' },
  { key: 'searchModel', label: 'Model riset web Scout', kind: 'text', hint: 'Kosong = riset web mati. Model ds/ tidak bisa mencari di internet.' },
]
const KEYS: Field[] = [
  { key: 'imageUrl', label: 'Alamat penyedia gambar AI', kind: 'text', hint: 'Endpoint /images/generations. Kosong = banner tanpa foto AI.' },
  { key: 'imageKey', label: 'Kunci penyedia gambar', kind: 'secret' },
  { key: 'imageModel', label: 'Model gambar', kind: 'text' },
  { key: 'copyAi', label: 'Teks promosi ditulis AI', kind: 'bool', hint: 'Mati = headline & caption dari template' },
  { key: 'publishMode', label: 'Mode posting', kind: 'mode', hint: 'Uji coba = tidak ada yang benar-benar diposting' },
  { key: 'metaPageId', label: 'ID Halaman Facebook', kind: 'text' },
  { key: 'metaPageToken', label: 'Token Halaman Facebook', kind: 'secret' },
]

const isSecret = (v: unknown): v is SecretValue => typeof v === 'object' && v !== null && 'set' in v

export function SettingsDialog() {
  const isBos = useOffice(s => !s.session.authEnabled || s.session.user?.role === 'bos')
  const [view, setView] = useState<ControlView | null>(null)
  const [tab, setTab] = useState<Tab>('models')
  const [draft, setDraft] = useState<Record<string, unknown>>({})
  const [models, setModels] = useState<Record<string, string>>({})
  const [list, setList] = useState<{ models: string[]; error: string | null } | null>(null)
  const [test, setTest] = useState<Awaited<ReturnType<typeof officeClient.controlTest>> | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [saved, setSaved] = useState(false)

  const load = () => officeClient.getControl().then(v => { setView(v); setDraft({}); setModels({}) }).catch(e => setError((e as Error).message))
  useEffect(() => {
    if (!isBos) return
    void load()
    officeClient.controlModels().then(setList).catch(() => setList({ models: [], error: 'daftar model tidak bisa dimuat' }))
  }, [isBos])

  const dirty = Object.keys(draft).length + Object.keys(models).length > 0
  const value = (k: string) => (k in draft ? draft[k] : view?.values[k])
  const choices = useMemo(() => {
    const all = new Set(list?.models ?? [])
    for (const m of Object.values(view?.agentModels ?? {})) if (m) all.add(m)
    const v = view?.values.visionModel
    if (typeof v === 'string' && v) all.add(v)
    return [...all].sort()
  }, [list, view])

  const save = () => {
    setBusy(true); setError(''); setSaved(false)
    officeClient.saveControl({ values: draft, agentModels: models })
      .then(v => { setView(v); setDraft({}); setModels({}); setSaved(true); setTest(null) })
      .catch(e => setError((e as Error).message)).finally(() => setBusy(false))
  }
  const runTest = () => { setTest(null); officeClient.controlTest().then(setTest).catch(e => setError((e as Error).message)) }

  if (!isBos) return <div className="dialog-body rr"><h2 className="rr-title">Lemari Pengaturan</h2><p className="rr-empty">Hanya Bos yang bisa membuka pengaturan.</p></div>
  if (!view) return <div className="dialog-body rr"><h2 className="rr-title">Lemari Pengaturan</h2><p className="rr-empty">{error || 'Membuka lemari…'}</p></div>

  const set = (k: string, v: unknown) => { setSaved(false); setDraft(d => ({ ...d, [k]: v })) }
  const row = (f: Field) => {
    const v = value(f.key)
    const changed = f.key in draft
    let input
    if (f.kind === 'bool') {
      input = <label className="st-switch"><input type="checkbox" checked={Boolean(v)} onChange={e => set(f.key, e.target.checked)} /><span>{v ? 'Nyala' : 'Mati'}</span></label>
    } else if (f.kind === 'mode') {
      input = (
        <select value={String(v)} onChange={e => set(f.key, e.target.value)}>
          <option value="mock">Uji coba (tidak memposting)</option><option value="live">Sungguhan (posting ke Facebook)</option>
        </select>)
    } else if (f.kind === 'model') {
      input = (
        <select value={String(v ?? '')} onChange={e => set(f.key, e.target.value)}>
          <option value="">— tidak ada —</option>
          {choices.map(m => <option key={m} value={m}>{m}</option>)}
        </select>)
    } else if (f.kind === 'secret') {
      const sv = view.values[f.key] as SecretValue
      const typed = typeof draft[f.key] === 'string' ? String(draft[f.key]) : ''
      const cleared = draft[f.key] === ''
      input = (
        <div className="st-secret">
          <input type="password" autoComplete="new-password" value={typed}
            placeholder={cleared ? 'akan dihapus saat disimpan' : sv?.set ? `tersimpan (${sv.hint}) — ketik untuk mengganti` : 'belum diisi'}
            onChange={e => { const t = e.target.value; setSaved(false); setDraft(d => { const n = { ...d }; if (t) n[f.key] = t; else delete n[f.key]; return n }) }} />
          {sv?.set && !cleared && <button className="link-btn" onClick={() => set(f.key, '')}>Hapus</button>}
          {cleared && <button className="link-btn" onClick={() => setDraft(d => { const n = { ...d }; delete n[f.key]; return n })}>Batal</button>}
        </div>)
    } else {
      input = <input type={f.kind === 'number' ? 'number' : 'text'} value={String(v ?? '')}
        onChange={e => set(f.key, f.kind === 'number' ? Number(e.target.value) : e.target.value)} />
    }
    return (
      <div key={f.key} className={cn('st-row', changed && 'changed')}>
        <div className="st-label"><b>{f.label}</b>{f.hint && <span className="muted small">{f.hint}</span>}</div>
        <div className="st-input">{input}</div>
      </div>
    )
  }

  return (
    <div className="dialog-body rr settings">
      <h2 className="rr-title">Lemari Pengaturan</h2>
      <p className="muted">Perubahan langsung dipakai tim setelah disimpan — tidak perlu menyalakan ulang bridge. Kunci rahasia tidak pernah
        ditampilkan lagi; cukup ketik yang baru untuk mengganti.</p>

      <div className="st-tabs">
        {([['models', 'Model tiap agent'], ['gateway', 'Gateway & router'], ['keys', 'Kredensial lain']] as [Tab, string][]).map(([k, l]) => (
          <button key={k} className={cn('st-tab', tab === k && 'on')} onClick={() => setTab(k)}>{l}</button>
        ))}
      </div>

      {tab === 'models' && (
        <div className="st-section">
          <p className="muted small">Model yang dipakai setiap agent saat berpikir lewat Hermes. Hanya model <b>{view.prefix}</b> dari router.
            “Bawaan profil” = model yang diatur di profil Hermes leadngrow.
            {list?.error && <> Daftar model belum bisa dimuat: {list.error}.</>}</p>
          {AGENT_SEEDS.map(a => {
            const cur = a.id in models ? models[a.id] : view.agentModels[a.id] ?? ''
            return (
              <div key={a.id} className={cn('st-row', a.id in models && 'changed')}>
                <div className="st-label"><b><span className="st-dot" style={{ background: a.color }} />{a.glyph} {a.name}</b><span className="muted small">{a.role}</span></div>
                <div className="st-input">
                  <select aria-label={`Model ${a.name}`} value={cur} onChange={e => { setSaved(false); setModels(m => ({ ...m, [a.id]: e.target.value })) }}>
                    <option value="">Bawaan profil Hermes</option>
                    {choices.map(m => <option key={m} value={m}>{m}</option>)}
                  </select>
                </div>
              </div>
            )
          })}
        </div>
      )}
      {tab === 'gateway' && (
        <div className="st-section">
          {GATEWAY.map(row)}
          <h3 className="st-sub">Router model</h3>
          {ROUTER.map(row)}
          <div className="rr-actions">
            <button className="pixel-btn ghost" onClick={runTest} disabled={dirty} title={dirty ? 'Simpan dulu, lalu uji' : ''}>Uji sambungan</button>
            {test && (
              <span className="st-test">
                <span className={test.hermes.reachable ? 'ok' : 'bad'}>Hermes {test.hermes.reachable ? 'tersambung' : test.hermes.enabled ? 'tidak menjawab' : 'dimatikan'}</span>
                <span className={test.router.reachable ? 'ok' : 'bad'}>Router {test.router.reachable ? `tersambung · ${test.router.models} model ${view.prefix}` : test.router.error}</span>
              </span>
            )}
          </div>
        </div>
      )}
      {tab === 'keys' && <div className="st-section">{KEYS.map(row)}</div>}

      {error && <p className="rr-note bad">{error}</p>}
      <div className="rr-actions st-foot">
        <span className="muted small">{saved ? 'Tersimpan dan sudah dipakai.' : view.updatedAt
          ? `Terakhir diubah ${view.updatedBy ?? 'Bos'} · ${new Date(view.updatedAt * 1000).toLocaleString('id-ID')}` : 'Masih memakai nilai dari bridge/.env'}</span>
        <button className="pixel-btn ghost" disabled={!dirty || busy} onClick={() => { setDraft({}); setModels({}) }}>Batalkan</button>
        <button className="pixel-btn primary" disabled={!dirty || busy} onClick={save}>{busy ? 'Menyimpan…' : 'Simpan'}</button>
      </div>
    </div>
  )
}
