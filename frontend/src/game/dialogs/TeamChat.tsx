import { useEffect, useRef, useState, type ReactNode } from 'react'
import { useOffice, AGENT_SEEDS } from '../store'
import { officeClient } from '@/services/officeClient'
import type { TeamMessage, TeamThread } from '../types'
import { cn } from '@/lib/utils'

/**
 * M10 · Tanya Tim — one chat with the whole team. Strategi coordinates; Data, Scout, Finance, Kalender… join when the
 * question needs them (their avatars move in the office meanwhile). An answer is never a program by itself: the Bos
 * presses "Jadikan usulan" and the idea goes through Scout → Strategi + Finance → Desainer → Laporan Wilayah.
 */

/** @mention chips: who to talk to (the id after @ is what the bridge understands). */
const PEOPLE: { tag: string; id: string; name: string }[] = [
  { tag: 'strategi', id: 'strategi', name: 'Strategi' }, { tag: 'data', id: 'data', name: 'Data' }, { tag: 'scout', id: 'scout', name: 'Scout' },
  { tag: 'finance', id: 'kalkulus', name: 'Finance' }, { tag: 'kalender', id: 'kalender', name: 'Kalender' },
  { tag: 'desainer', id: 'desainer', name: 'Desainer' }, { tag: 'poster', id: 'poster', name: 'Poster' },
  { tag: 'pemantau', id: 'pemantau', name: 'Pemantau' }, { tag: 'semua', id: '', name: 'Semua' },
]
const EXAMPLES = ['@data kenapa omset Sumbar turun bulan ini?', '@scout @strategi promo apa yang cocok untuk Natal di Manado?',
  'Resto mana yang paling perlu dibantu sekarang?', 'Bagaimana hasil program yang sedang berjalan?']

/** Tiny, safe markdown: paragraphs, "- " lists, **bold**, _italic_. No HTML injection. */
function inline(text: string): ReactNode[] {
  return text.split(/(\*\*[^*]+\*\*|_[^_]+_)/g).map((part, i) =>
    part.startsWith('**') && part.endsWith('**') ? <b key={i}>{part.slice(2, -2)}</b>
      : part.startsWith('_') && part.endsWith('_') && part.length > 2 ? <i key={i}>{part.slice(1, -1)}</i> : part)
}
function Markdown({ text }: { text: string }) {
  const blocks: ReactNode[] = []
  let list: string[] = []
  const flush = () => { if (list.length) { blocks.push(<ul key={blocks.length}>{list.map((l, i) => <li key={i}>{inline(l)}</li>)}</ul>); list = [] } }
  for (const line of text.split('\n')) {
    const m = line.match(/^\s*(?:[-*•]|\d+[.)])\s+(.*)$/)
    if (m) { list.push(m[1]); continue }
    flush()
    if (line.trim()) blocks.push(<p key={blocks.length}>{inline(line.replace(/^#+\s*/, ''))}</p>)
  }
  flush()
  return <div className="tc-md">{blocks}</div>
}

export function TeamChatDialog() {
  const threads = useOffice(s => s.teamChat?.threads ?? [])
  const hermes = useOffice(s => s.teamChat?.hermes ?? !!s.health?.hermes.reachable)
  const [tid, setTid] = useState<string | undefined>(threads[0]?.id)
  const [fresh, setFresh] = useState(threads.length === 0)
  const cur = fresh ? undefined : threads.find(t => t.id === tid) ?? threads[0]
  const [text, setText] = useState(() => { const d = useOffice.getState().chatDraft; if (d) useOffice.setState({ chatDraft: null }); return d ?? '' })
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const end = useRef<HTMLDivElement>(null)
  const thinking = cur?.messages.some(m => m.status === 'berpikir')

  useEffect(() => { end.current?.scrollIntoView({ block: 'end' }) }, [cur?.messages.length, cur?.messages[cur.messages.length - 1]?.status])

  const send = (msg = text) => {
    if (!msg.trim()) return
    setBusy(true); setError('')
    officeClient.askTeam(msg, cur?.id)
      .then((th: TeamThread) => { setTid(th.id); setFresh(false); setText('') })
      .catch(e => setError((e as Error).message)).finally(() => setBusy(false))
  }

  return (
    <div className="dialog-body tc">
      <header className="tc-head">
        <div>
          <h2 className="rr-title">Tanya Tim</h2>
          <small className="muted">Ngobrol dengan siapa saja di tim. Yang diajak bicara duduk di meja bulat Ruang Rapat.{!hermes && ' Mesin AI sedang mati — tim hanya bisa menunjukkan data arsip.'}</small>
        </div>
        <div className="tc-threads">
          {threads.length > 0 && (
            <select className="pixel-input" value={cur?.id ?? ''} onChange={e => { setTid(e.target.value); setFresh(false) }}>
              {fresh && <option value="">Percakapan baru</option>}
              {threads.map(t => <option key={t.id} value={t.id}>{t.title}</option>)}
            </select>
          )}
          <button className="pixel-btn ghost" onClick={() => { setFresh(true); setTid(undefined) }}>+ Baru</button>
        </div>
      </header>

      <div className="tc-log">
        {!cur && (
          <div className="tc-empty">
            <p>Tanyakan apa saja tentang masalah dan solusi perusahaan. Contoh:</p>
            <div className="tc-examples">{EXAMPLES.map(x => <button key={x} className="tc-chip" onClick={() => send(x)}>{x}</button>)}</div>
          </div>
        )}
        {cur?.messages.map(m => <Message key={m.id} m={m} thread={cur} onAsk={send} />)}
        <div ref={end} />
      </div>

      {error && <p className="rr-error">{error}</p>}
      <div className="tc-people">
        <small className="muted">Ajak bicara:</small>
        {PEOPLE.map(p => (
          <button key={p.tag} className={cn('tc-chip small', text.toLowerCase().includes(`@${p.tag}`) && 'on')}
            onClick={() => setText(t => (t.toLowerCase().includes(`@${p.tag}`) ? t : `@${p.tag} ${t}`))}>@{p.tag}</button>
        ))}
      </div>
      <form className="tc-input" onSubmit={e => { e.preventDefault(); send() }}>
        <textarea className="pixel-input" rows={2} value={text} placeholder="Tanya apa saja. Pakai @nama untuk bicara dengan agent tertentu, mis. @data @finance… (Enter untuk kirim)"
          onChange={e => setText(e.target.value)}
          onKeyDown={e => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); send() } }} />
        <button className="pixel-btn primary" disabled={busy || thinking || !text.trim()}>{thinking ? 'Tim sedang menjawab…' : 'Kirim'}</button>
      </form>
    </div>
  )
}

function Message({ m, thread, onAsk }: { m: TeamMessage; thread: TeamThread; onAsk: (q: string) => void }) {
  const isBos = useOffice(s => !s.session.authEnabled || s.session.user?.role === 'bos')
  const setDialog = useOffice(s => s.setDialog)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  if (m.role === 'user') return <div className="tc-msg me"><div className="tc-bubble">{m.text}</div><small className="muted">{m.by}</small></div>

  const propose = () => {
    setBusy(true); setError('')
    officeClient.proposeFromChat(thread.id, m.id).catch(e => setError((e as Error).message)).finally(() => setBusy(false))
  }
  return (
    <div className="tc-msg team">
      {m.status === 'selesai' && (m.replies?.length ?? 0) > 0 ? m.replies!.map((r, i) => (
        <div key={i} className="tc-reply">
          <div className="tc-who"><span className="tc-face" style={{ background: AGENT_SEEDS.find(a => a.id === r.agent)?.color }}>{AGENT_SEEDS.find(a => a.id === r.agent)?.glyph}</span>{r.name}</div>
          <div className="tc-bubble"><Markdown text={r.text} /></div>
        </div>
      )) : (
        <>
          <div className="tc-who">{(m.agents ?? ['Strategi']).join(' · ')}{m.status === 'berpikir' ? ' · menuju Ruang Rapat' : ''}</div>
          <div className={cn('tc-bubble', m.status === 'gagal' && 'err')}>
            {m.status === 'berpikir' ? <span className="tc-typing">Sedang menyiapkan jawaban<span>…</span></span> : <Markdown text={m.text} />}
          </div>
        </>
      )}
      <div className="tc-extra">
        {(m.missingData?.length ?? 0) > 0 && <p className="tc-missing">Data yang dibutuhkan: {m.missingData!.join('; ')}</p>}
        {(m.sources?.length ?? 0) > 0 && (
          <details className="tc-src"><summary>Sumber ({m.sources!.length})</summary>
            <ul>{m.sources!.map(s => <li key={s}>{s.startsWith('http') ? <a href={s} target="_blank" rel="noreferrer">{s}</a> : s}</li>)}</ul>
          </details>
        )}
      </div>
      {m.proposal && m.status === 'selesai' && (
        <div className="tc-proposal">
          <div><b>{(m.proposal.signalIds?.length ?? 0) > 0 ? 'Permintaan program:' : 'Ide program:'}</b> {m.proposal.title}{m.proposal.region ? ` · ${m.proposal.region}` : ''}
            {m.proposal.idea && <small className="muted"> — {m.proposal.idea}</small>}</div>
          {m.proposed
            ? <button className="pixel-btn ghost" onClick={() => setDialog({ kind: 'region-report' })}>Sudah dikirim ke tim — lihat di Baki Bos</button>
            : <button className="pixel-btn primary" disabled={!isBos || busy || !m.proposal.region} onClick={propose}
                title={isBos ? 'Tim akan meriset, menghitung, dan membuat gambarnya, lalu mengajukannya ke Anda' : 'Hanya Bos'}>
                {(m.proposal.signalIds?.length ?? 0) > 0 ? 'Minta tim menyusun program ini' : 'Jadikan usulan'}</button>}
          {error && <small className="rr-error">{error}</small>}
        </div>
      )}
      {(m.followUps?.length ?? 0) > 0 && (
        <div className="tc-examples">{m.followUps!.map(q => <button key={q} className="tc-chip" onClick={() => onAsk(q)}>{q}</button>)}</div>
      )}
    </div>
  )
}
