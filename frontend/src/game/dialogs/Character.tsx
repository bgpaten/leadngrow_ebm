import { useEffect, useRef, useState } from 'react'
import { useOffice, AGENT_SEEDS } from '../store'
import { officeClient, OFFICE_MODE } from '../../services/officeClient'
import { cn } from '@/lib/utils'

/** Agent card + Claw3D-style chat (bridge -> Hermes, one session per agent). */
export function CharacterDialog({ agentId }: { agentId: string }) {
  const a = useOffice(s => s.agents.find(x => x.id === agentId))
  const seed = AGENT_SEEDS.find(s => s.id === agentId)
  const [tab, setTab] = useState<'profile' | 'chat'>('profile')
  if (!a || !seed) return null
  return (
    <div className="dialog-body">
      <h2 className="dialog-title"><span>{seed.glyph}</span> {a.name.toUpperCase()} · {a.role}</h2>
      <div className="pixel-tabs">
        <button className={cn(tab === 'profile' && 'active')} onClick={() => setTab('profile')}>Profil</button>
        <button className={cn(tab === 'chat' && 'active')} onClick={() => setTab('chat')}>💬 Chat</button>
      </div>
      {tab === 'profile' ? (
        <>
          <div className="rpg-card">
            <div className="rpg-avatar" style={{ background: seed.color }}>{seed.glyph}</div>
            <div>
              <h3>{a.name}</h3>
              <p className="muted">{a.role} · Tahap {a.stage}</p>
              <p>Status: <b className="capitalize">{a.walking ? 'berjalan' : a.state}</b>{a.tool ? ` · ${a.tool}` : ''}</p>
              <p>Tugas: {a.currentCampaignId ?? '—'}</p>
            </div>
          </div>
          <div className="paper-section"><b>Aktivitas terakhir</b>
            <ul className="activity-log">{a.log.length ? a.log.slice(-6).reverse().map((l, i) => <li key={i}>{l}</li>) : <li>Belum ada aktivitas tercatat.</li>}</ul>
          </div>
        </>
      ) : <Chat agentId={agentId} name={a.name} />}
    </div>
  )
}

function Chat({ agentId, name }: { agentId: string; name: string }) {
  const lines = useOffice(s => s.chats[agentId] ?? [])
  const addChat = useOffice(s => s.addChat)
  const [text, setText] = useState('')
  const [busy, setBusy] = useState(false)
  const end = useRef<HTMLDivElement>(null)
  useEffect(() => { end.current?.scrollIntoView({ block: 'end' }) }, [lines.length, busy])

  const send = async () => {
    const msg = text.trim()
    if (!msg || busy) return
    setText(''); setBusy(true)
    addChat(agentId, { role: 'bos', text: msg })
    try {
      addChat(agentId, { role: 'agent', text: await officeClient.chat(agentId, msg) })
    } catch (e) {
      addChat(agentId, { role: 'system', text: `Gagal: ${(e as Error).message}` })
    } finally { setBusy(false) }
  }

  return (
    <div className="chat">
      <div className="chat-log">
        {lines.length === 0 && <p className="muted">Tanya {name} soal kampanye yang sedang ia kerjakan.{OFFICE_MODE === 'bridge' ? ' Jawaban lewat Hermes (±10 detik).' : ''}</p>}
        {lines.map((l, i) => <div key={i} className={cn('chat-line', l.role)}><b>{l.role === 'bos' ? 'Bos' : l.role === 'agent' ? name : 'Sistem'}</b>{l.text}</div>)}
        {busy && <div className="chat-line agent typing"><b>{name}</b>sedang berpikir…</div>}
        <div ref={end} />
      </div>
      <div className="chat-input">
        <input className="pixel-input" value={text} onChange={e => setText(e.target.value)} maxLength={1000}
          onKeyDown={e => { if (e.key === 'Enter') void send() }} placeholder={`Pesan untuk ${name}…`} aria-label={`Pesan untuk ${name}`} />
        <button className="pixel-btn primary" disabled={busy || !text.trim()} onClick={() => void send()}>Kirim</button>
      </div>
    </div>
  )
}
