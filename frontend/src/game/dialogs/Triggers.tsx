import { useEffect, useState } from 'react'
import { useOffice } from '../store'
import { officeClient, OFFICE_MODE } from '../../services/officeClient'
import type { Objective, TriggerRules } from '../types'
import { cn } from '@/lib/utils'

/** PRD §6.1 — trigger console (Papan Log Aliran Data in the archive room). */
export function TriggerDialog() {
  const rules = useOffice(s => s.triggerRules)
  const isBos = useOffice(s => s.session.user?.role !== 'staf')
  const history = useOffice(s => s.triggerHistory)
  const [draft, setDraft] = useState<TriggerRules | null>(rules)
  const [busy, setBusy] = useState<string | null>(null)
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null)
  useEffect(() => { if (rules && !draft) setDraft(rules) }, [rules, draft])

  const set = <K extends keyof TriggerRules>(k: K, patch: Partial<TriggerRules[K]>) =>
    setDraft(d => (d ? { ...d, [k]: { ...d[k], ...patch } } : d))
  const run = async (id: string, fn: () => Promise<string>) => {
    setBusy(id); setMsg(null)
    try { setMsg({ ok: true, text: await fn() }) } catch (e) { setMsg({ ok: false, text: (e as Error).message }) } finally { setBusy(null) }
  }
  const save = () => run('save', async () => { await officeClient.updateTriggers(draft!); return 'Aturan pemicu disimpan.' })
  const fire = (k: 'time' | 'inventory') => run(k, async () => `${await officeClient.fireTrigger(k)} kampanye dibuat.`)
  const dirty = JSON.stringify(draft) !== JSON.stringify(rules)

  return (
    <div className="dialog-body">
      <h2 className="dialog-title"><span>⚡</span> KONSOL PEMICU OTOMATIS · PRD 6.1</h2>
      {OFFICE_MODE === 'mock' && <p className="mock-note">Mode mock: aturan hanya bisa diubah lewat bridge. Tombol "Picu" membuat kampanye simulasi.</p>}
      {!draft ? <p className="muted">Memuat aturan dari bridge…</p> : (
        <div className="trigger-grid">
          <Rule title="📥 Data masuk (data-inflow)" on={draft.dataInflow.enabled} toggle={v => set('dataInflow', { enabled: v })}
            desc="Berkas tabel (atau hasil OCR) yang punya kolom stok & HPP langsung dikirim ke Tahap 1.">
            <Num label="Diskon" suffix="%" v={draft.dataInflow.discountPct} on={v => set('dataInflow', { discountPct: v })} />
            <Obj v={draft.dataInflow.objective} on={v => set('dataInflow', { objective: v })} />
          </Rule>
          <Rule title="📦 Stok mengendap (inventory)" on={draft.inventory.enabled} toggle={v => set('inventory', { enabled: v })}
            desc="Setiap ingest API (polling/webhook/test): SKU yang lama tak terjual DAN stoknya besar → kampanye clearance khusus SKU itu, maks 1×/sumber/hari.">
            <Num label="Idle ≥" suffix="hari" v={draft.inventory.minDaysIdle} on={v => set('inventory', { minDaysIdle: v })} />
            <Num label="Stok ≥" suffix="unit" v={draft.inventory.minStock} on={v => set('inventory', { minStock: v })} />
            <Num label="Diskon" suffix="%" v={draft.inventory.discountPct} on={v => set('inventory', { discountPct: v })} />
            <button className="pixel-btn small" disabled={busy === 'inventory'} onClick={() => fire('inventory')}>{busy === 'inventory' ? '⏳' : '⚡ Picu sekarang'}</button>
          </Rule>
          <Rule title="⏰ Waktu (time)" on={draft.time.enabled} toggle={v => set('time', { enabled: v })}
            desc="Sebulan sekali pada tanggal & jam WIB ini (default tgl 20 = 5 hari sebelum gajian), kampanye tahunan dibuat dari data terbaru.">
            <Num label="Tanggal" v={draft.time.dayOfMonth} min={1} max={28} on={v => set('time', { dayOfMonth: v })} />
            <Num label="Jam" v={draft.time.hour} min={0} max={23} on={v => set('time', { hour: v })} />
            <Num label="Menit" v={draft.time.minute} min={0} max={59} on={v => set('time', { minute: v })} />
            <Num label="Diskon" suffix="%" v={draft.time.discountPct} on={v => set('time', { discountPct: v })} />
            <button className="pixel-btn small" disabled={busy === 'time'} onClick={() => fire('time')}>{busy === 'time' ? '⏳' : '⚡ Picu sekarang'}</button>
          </Rule>
          <Rule title="🔁 Polling API" on={draft.polling.enabled} toggle={v => set('polling', { enabled: v })}
            desc="Endpoint 'per jam' / 'harian' ditarik ulang otomatis oleh bridge; 'realtime' menerima webhook." />
        </div>
      )}
      <div className="flex gap-2 mt-2 items-center">
        <button className="pixel-btn primary" disabled={!dirty || busy === 'save' || OFFICE_MODE === 'mock' || !isBos} title={!isBos ? 'Hanya Bos' : ''} onClick={save}>💾 Simpan aturan</button>
        {msg && <span className={msg.ok ? 'ok-note' : 'text-red-400'}>{msg.ok ? '✓' : '⚠'} {msg.text}</span>}
      </div>
      <div className="led-list">
        <b className="muted">Riwayat pemicu</b>
        {history.length === 0 && <p className="muted">Belum ada pemicu yang aktif.</p>}
        {history.slice(0, 12).map((h, i) => (
          <div key={i} className="led-row"><span className={cn('led', h.kind === 'time' ? 'amber' : 'green')} />
            <b>{h.kind === 'data' ? '📥' : h.kind === 'inventory' ? '📦' : '⏰'} {h.label}</b>
            <span className="muted">{h.detail}{h.campaignId ? ` · ${h.campaignId}` : ''}</span>
            <span className="muted">{new Date(h.at * 1000).toLocaleString('id-ID', { dateStyle: 'short', timeStyle: 'short' })}</span></div>
        ))}
      </div>
    </div>
  )
}

function Rule({ title, desc, on, toggle, children }: { title: string; desc: string; on: boolean; toggle: (v: boolean) => void; children?: React.ReactNode }) {
  return (
    <div className={cn('rule-card', !on && 'off')}>
      <label className="rule-head"><input type="checkbox" checked={on} onChange={e => toggle(e.target.checked)} /> <b>{title}</b></label>
      <p className="muted">{desc}</p>
      {children && <div className="rule-fields">{children}</div>}
    </div>
  )
}

function Num({ label, v, on, suffix, min = 0, max = 100000 }: { label: string; v: number; on: (v: number) => void; suffix?: string; min?: number; max?: number }) {
  return (
    <label className="num-field">{label}
      <input className="pixel-input" type="number" value={v} min={min} max={max} onChange={e => on(Number(e.target.value))} />{suffix}
    </label>
  )
}

function Obj({ v, on }: { v: Objective; on: (v: Objective) => void }) {
  return (
    <select className="pixel-input" value={v} onChange={e => on(e.target.value as Objective)} aria-label="Tujuan kampanye">
      <option value="reactivation">Reaktivasi</option><option value="acquisition">Akuisisi</option><option value="bonding">Bonding</option>
    </select>
  )
}
