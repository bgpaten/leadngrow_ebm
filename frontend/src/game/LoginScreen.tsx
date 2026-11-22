import { useState } from 'react'
import { officeClient } from '../services/officeClient'

/** Shown when the bridge has BOS_ACCESS_CODE / STAFF_ACCESS_CODE set and there is no session. */
export function LoginScreen() {
  const [name, setName] = useState('')
  const [code, setCode] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const submit = async (e: React.FormEvent) => {
    e.preventDefault()
    setBusy(true); setError('')
    try { await officeClient.login(name.trim(), code) } catch (err) { setError((err as Error).message) } finally { setBusy(false) }
  }
  return (
    <div className="login-screen">
      <form className="login-card pixel-frame" onSubmit={submit}>
        <div className="brand"><span className="brand-mark">L×G</span><span>LEAD n GROW <b>HQ 3D</b></span></div>
        <p className="muted">Masuk ke kantor virtual. Kode akses Bos membuka tanda tangan di Approval Gate; kode staf untuk operasional.</p>
        <label>Nama<input className="pixel-input" value={name} onChange={e => setName(e.target.value)} autoComplete="name" required maxLength={60} /></label>
        <label>Kode akses<input className="pixel-input" type="password" value={code} onChange={e => setCode(e.target.value)} autoComplete="current-password" required /></label>
        {error && <p className="text-red-400">⚠ {error}</p>}
        <button className="pixel-btn primary" disabled={busy || !name.trim() || !code}>{busy ? '⏳' : 'Masuk'}</button>
      </form>
    </div>
  )
}
