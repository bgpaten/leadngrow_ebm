import { useState } from 'react'
import { useOffice, AGENT_SEEDS } from './store'
import { ROLE_LABEL, statusText } from './labels'
import { ROOMS } from './map'
import { officeClient, OFFICE_MODE } from '../services/officeClient'
import { cn } from '@/lib/utils'
import { GoogleSyncProgress } from './dialogs/DataCenter'

const STATE_COLOR: Record<string, string> = {
  idle: '#64748b', walking: '#2dd4bf', working: '#22c55e', thinking: '#a78bfa', waiting: '#f59e0b',
}
const TONE_COLOR: Record<string, string> = { ok: '#22c55e', warn: '#f59e0b', err: '#ef4444', info: '#2dd4bf' }
const TONE_LABEL: Record<string, string> = { ok: 'OK', warn: 'WARN', err: 'ERR', info: 'INFO' }

/**
 * M12 · Top bar kept short: three places (Kantor, Rencana Tahunan, Data), the two things the Bos acts on (Tanya Tim,
 * Baki Bos with its count) and everything technical folded into "Lanjutan".
 */
export function TopNav() {
  const setDialog = useOffice(s => s.setDialog)
  const toggleSplit = useOffice(s => s.toggleSplit)
  const split = useOffice(s => s.splitScreen)
  const sidebar = useOffice(s => s.sidebarOpen)
  const simRunning = useOffice(s => s.simRunning)
  const clock = useOffice(s => s.clockMinutes)
  const pending = useOffice(s => s.campaigns.filter(c => c.status === 'PAUSED_FOR_HUMAN_VALIDATION').length
    + (s.casefiles?.casefiles ?? []).reduce((n, c) => n + (c.status === 'menunggu_bos' ? c.waiting : 0), 0))
  const link = useOffice(s => s.link)
  const pipelineOpen = useOffice(s => s.pipelineOpen)
  const dialog = useOffice(s => s.dialog.kind)
  const session = useOffice(s => s.session)
  const health = useOffice(s => s.health)
  const addTerminal = useOffice(s => s.addTerminal)
  const [menu, setMenu] = useState(false)
  const hh = String(Math.floor(clock / 60) % 24).padStart(2, '0')
  const mm = String(clock % 60).padStart(2, '0')
  const bridge = OFFICE_MODE === 'bridge'
  const errors = health?.recentErrors?.length ?? 0

  const tabs: { label: string; onClick: () => void; active?: boolean }[] = [
    { label: 'Kantor', active: !pipelineOpen && !dialog, onClick: () => { setDialog({ kind: null }); useOffice.setState({ pipelineOpen: false }) } },
    { label: bridge ? 'Rencana Tahunan' : 'Kalender', active: dialog === 'roadmap' || dialog === 'calendar',
      onClick: () => setDialog({ kind: bridge ? 'roadmap' : 'calendar' }) },
    { label: 'Data', active: dialog === 'data-api', onClick: () => setDialog({ kind: 'data-api', tab: 'api' }) },
  ]
  const more: { label: string; hint: string; onClick: () => void; on?: boolean; disabled?: boolean }[] = [
    { label: 'Log aktivitas', hint: 'semua kejadian, baris demi baris', on: split, onClick: toggleSplit },
    { label: 'Daftar agent & ruangan', hint: 'panel kiri', on: sidebar, onClick: () => useOffice.setState(st => ({ sidebarOpen: !st.sidebarOpen })) },
    { label: 'Jadwal otomatis', hint: 'kapan tim bekerja sendiri', onClick: () => setDialog({ kind: 'trigger' }) },
    ...(!bridge ? [
      { label: 'Pipeline kampanye', hint: 'papan 9 tahap (P)', on: pipelineOpen, onClick: () => useOffice.setState(st => ({ pipelineOpen: !st.pipelineOpen })) },
      { label: simRunning ? 'Demo berjalan…' : 'Jalankan demo 3 jalur', hint: 'simulasi contoh', disabled: simRunning || link === 'offline',
        onClick: () => void officeClient.runDemo().catch(e => addTerminal(`demo gagal: ${e.message}`, 'err')) },
    ] : []),
    ...(bridge && (!session.authEnabled || session.user?.role === 'bos')
      ? [{ label: 'Pengaturan', hint: 'kunci API, model tiap agent, gateway', onClick: () => setDialog({ kind: 'settings' }) },
        { label: 'Reset untuk demo', hint: 'mulai dari nol, cadangan dibuat dulu', onClick: () => setDialog({ kind: 'reset' }) }] : []),
  ]

  return (
    <header className="top-nav glass calm">
      <div className="brand"><span className="brand-mark">L×G</span><span>Lead n Grow</span></div>
      <nav className="top-tabs">
        {tabs.map(t => <button key={t.label} className={cn('top-tab', t.active && 'active')} onClick={t.onClick}>{t.label}</button>)}
      </nav>
      <div className="top-status">
        <span className={cn('top-link', link)} title={link === 'online' ? 'Tersambung ke bridge' : link === 'mock' ? 'Simulasi lokal tanpa backend'
          : link === 'connecting' ? 'Menghubungkan…' : 'Bridge tidak tersambung'} />
        <span className="top-clock">{hh}:{mm}</span>
        {bridge && health && !health.hermes.reachable && (
          <span className="top-warn" title="Mesin AI (Hermes) tidak bisa dihubungi — tim memakai data arsip & katalog cadangan">AI mati</span>
        )}
        {errors > 0 && <button className="top-warn" title={health!.recentErrors!.map(e => e.text).join('\n')} onClick={() => { if (!split) toggleSplit() }}>{errors} galat</button>}
        {bridge && <button className="top-action" onClick={() => setDialog({ kind: 'team-chat' })}>💬 Tanya Tim</button>}
        <button className={cn('top-action', pending > 0 && 'hot')} title="Laporan & program yang menunggu keputusan Anda"
          onClick={() => setDialog({ kind: bridge ? 'region-report' : 'approval' })}>
          Baki Bos{pending > 0 && <span className="top-count">{pending}</span>}
        </button>
        <div className="top-more">
          <button className={cn('top-tab', menu && 'active')} onClick={() => setMenu(m => !m)} aria-expanded={menu}>Lanjutan ▾</button>
          {menu && (
            <div className="top-menu" onMouseLeave={() => setMenu(false)}>
              {more.map(m => (
                <button key={m.label} disabled={m.disabled} className={cn(m.on && 'on')} onClick={() => { m.onClick(); setMenu(false) }}>
                  <b>{m.on ? '✓ ' : ''}{m.label}</b><small>{m.hint}</small>
                </button>
              ))}
            </div>
          )}
        </div>
        <span className="top-user" title={session.authEnabled ? 'Login aktif' : 'Mode dev: login dimatikan (set BOS_ACCESS_CODE di bridge/.env)'}>
          <span className="top-avatar">{session.user?.role === 'staf' ? '🧑‍💻' : '👔'}</span>
          <span><b>{session.user?.name ?? '—'}</b><small>{session.user?.role === 'staf' ? 'Staf' : 'Bos'}{session.authEnabled ? '' : ' · dev'}</small></span>
          {session.authEnabled && <button className="top-logout" onClick={() => void officeClient.logout()} title="Keluar">⏻</button>}
        </span>
      </div>
    </header>
  )
}

/** M12 · The team at a glance, along the bottom of the office: who is working on what, who is on a break. */
export function AgentStrip() {
  const agents = useOffice(s => s.agents)
  const setDialog = useOffice(s => s.setDialog)
  const focusOn = useOffice(s => s.focusOn)
  return (
    <div className="agent-strip">
      {agents.map(a => {
        const seed = AGENT_SEEDS.find(x => x.id === a.id)!
        const busy = a.state === 'working' || a.state === 'thinking'
        return (
          <button key={a.id} className={cn('strip-agent', busy && 'busy', a.activity && 'rest')} title={`${a.name} · ${ROLE_LABEL[a.id] ?? a.role}`}
            onClick={() => { focusOn(a.pos); setDialog({ kind: 'character', agentId: a.id }) }}>
            <span className="strip-avatar" style={{ background: seed.color }}>{seed.glyph}</span>
            <span className="strip-meta"><b>{a.name}</b><small>{statusText(a)}</small></span>
          </button>
        )
      })}
    </div>
  )
}

/** M12 · One calm line instead of the scrolling log: the latest thing that happened. Click opens the full log. */
export function NowTicker() {
  const last = useOffice(s => s.terminal[s.terminal.length - 1])
  const toggleSplit = useOffice(s => s.toggleSplit)
  const split = useOffice(s => s.splitScreen)
  if (!last || split) return null
  const text = last.text.replace(/^\S+\s{2,}/, '')          // drop the "analis  " / "bos  " source tag
  return (
    <button className={cn('now-ticker', last.tone)} onClick={toggleSplit} title="Buka log aktivitas">
      <span className="now-dot" /><span className="now-label">Sedang terjadi</span><span className="now-text">{text}</span>
    </button>
  )
}

export function LeftSidebar() {
  const agents = useOffice(s => s.agents)
  const setDialog = useOffice(s => s.setDialog)
  const focusOn = useOffice(s => s.focusOn)
  const teleportBoss = useOffice(s => s.teleportBoss)

  return (
    <aside className="side-nav glass">
      <div className="side-section-title">AI AGENTS <span>{agents.length}</span></div>
      <div className="agent-roster">
        {agents.map(a => {
          const seed = AGENT_SEEDS.find(s => s.id === a.id)!
          return (
            <button key={a.id} className="roster-row" title={`${a.name} · ${a.role}`}
              onClick={() => { focusOn(a.pos); setDialog({ kind: 'character', agentId: a.id }) }}>
              <span className="roster-avatar" style={{ background: seed.color }}>{seed.glyph}</span>
              <span className="roster-meta"><b>{a.name}</b><small>{a.role}</small></span>
              <span className="roster-dot" style={{ background: STATE_COLOR[a.state] ?? '#64748b', boxShadow: `0 0 8px ${STATE_COLOR[a.state] ?? '#64748b'}` }} />
            </button>
          )
        })}
      </div>
      <div className="side-section-title">RUANGAN <span>{ROOMS.length}</span></div>
      <div className="room-list">
        {ROOMS.map((r, i) => (
          <button key={r.id} className="room-row" title={r.stage} onClick={() => teleportBoss(r.id)}>
            <span className="room-index">{i + 1}</span><span>{r.name}</span>
          </button>
        ))}
      </div>
      <div className="side-hint">Klik agent untuk kartu karakter · klik ruangan (atau tombol 1–8) untuk teleport Bos & kamera.</div>
    </aside>
  )
}

export function RightPanel() {
  const terminal = useOffice(s => s.terminal)
  const quests = useOffice(s => s.quests)
  const setDialog = useOffice(s => s.setDialog)
  const toggleSplit = useOffice(s => s.toggleSplit)
  const waiting = useOffice(s => s.campaigns.filter(c => c.status === 'PAUSED_FOR_HUMAN_VALIDATION').length)

  return (
    <aside className="side-activity glass">
      <div className="side-section-title">ACTIVITY STREAM <span className="live-dot" />
        <button className="panel-close" onClick={toggleSplit} title="Tutup panel">✕</button>
      </div>
      <div className="terminal-wrap">
        {terminal.slice(-40).map(t => (
          <div key={t.id} className="term-line">
            <span className="term-time">{t.time}</span>
            <span className="term-tag" style={{ color: TONE_COLOR[t.tone ?? 'info'] }}>{TONE_LABEL[t.tone ?? 'info']}</span>
            <span className="term-msg">{t.text}</span>
          </div>
        ))}
      </div>
      <div className="quest-hud">
        <div className="quest-hud-header">QUEST LOG <span className="quest-count">{waiting} menunggu Bos</span></div>
        <div className="quest-hud-list">
          {quests.slice(0, 10).map(q => (
            <button key={q.id} className={cn('quest-item', q.kind)}
              onClick={() => q.roomId === 6 && setDialog({ kind: 'approval' })}>
              <span className="quest-icon">{q.kind === 'success' ? '✅' : q.kind === 'warn' ? '⚠' : q.kind === 'task' ? '⚑' : '•'}</span>
              <span className="quest-text">{q.text}</span>
            </button>
          ))}
        </div>
      </div>
    </aside>
  )
}

/** Floating controls over the 3D canvas. */
export function SceneHud() {
  const playing = useOffice(s => s.playing)
  const togglePlay = useOffice(s => s.togglePlay)
  const speed = useOffice(s => s.speed)
  const setSpeed = useOffice(s => s.setSpeed)
  const split = useOffice(s => s.splitScreen)
  const toggleSplit = useOffice(s => s.toggleSplit)
  const followBoss = useOffice(s => s.followBoss)
  const bloom = useOffice(s => s.bloom)
  const gRunning = useOffice(s => !!s.google?.running)
  const gProg = useOffice(s => s.googleProgress)
  const setDialog = useOffice(s => s.setDialog)
  return (
    <div className="scene-hud">

      <div className="hud-controls">
        <button onClick={togglePlay} title={playing ? 'Jeda' : 'Lanjut'}>{playing ? '⏸' : '▶'}</button>
        {([1, 2, 4] as const).map(s => <button key={s} className={speed === s ? 'active' : ''} onClick={() => setSpeed(s)}>{s}x</button>)}
        <button className={followBoss ? 'active' : ''} title="Kamera mengikuti Bos"
          onClick={() => useOffice.setState({ followBoss: !followBoss })}>🎯 Ikuti Bos</button>
        <button title="Kembali ke tampilan isometrik awal"
          onClick={() => useOffice.setState(s => ({ followBoss: false, cameraReset: s.cameraReset + 1 }))}>⟲</button>
        <button className={bloom ? 'active' : ''} title="Efek glow neon (bloom)"
          onClick={() => useOffice.setState({ bloom: !bloom })}>✦</button>
        <button className={split ? 'active' : ''} onClick={toggleSplit} title="Activity stream">&gt;_</button>
      </div>
    </div>
  )
}

export function SmallScreenGate() {
  return (
    <div className="small-screen-gate">
      <div className="pixel-frame">
        <h2>🖥️ Layar terlalu kecil</h2>
        <p>Virtual office dirancang desktop-first (≥900px). Perbesar jendela browser untuk masuk ke kantor.</p>
      </div>
    </div>
  )
}

/** Everything that is still loading (Google pull, uploads, files being read, OCR) — one calm stack, top-left. */
export function ProgressCorner() {
  const gRunning = useOffice(s => !!s.google?.running)
  const gProg = useOffice(s => s.googleProgress)
  const uploads = useOffice(s => Object.values(s.uploads).filter(u => u.status === 'uploading' || u.status === 'finishing'))
  const busy = useOffice(s => s.sources.filter(x => ['queued', 'parsing', 'extracting'].includes(x.status)))
  const setDialog = useOffice(s => s.setDialog)
  if (!gRunning && !uploads.length && !busy.length) return null
  return (
    <div className="progress-corner">
      {gRunning && (
        <button className="pc-item" title="Buka Pusat Data" onClick={() => setDialog({ kind: 'data-api', tab: 'api' })}>
          <b>Menarik Google Sheets</b><GoogleSyncProgress p={gProg} compact />
        </button>
      )}
      {uploads.map(u => (
        <button key={u.id} className="pc-item" onClick={() => setDialog({ kind: 'data-api', tab: 'file' })}>
          <b>Mengunggah {u.name}</b>
          <div className="gs-bar"><span style={{ width: `${u.total ? Math.round(u.sent / u.total * 100) : 0}%` }} /></div>
        </button>
      ))}
      {busy.slice(0, 3).map(s => (
        <button key={s.id} className="pc-item" onClick={() => setDialog({ kind: 'data-api', tab: 'file' })}>
          <b>{s.status === 'extracting' ? 'Membaca gambar' : s.status === 'queued' ? 'Antre dibaca' : 'Membaca berkas'}: {s.name}</b>
          {s.progress?.bytesTotal ? <div className="gs-bar"><span style={{ width: `${Math.round(s.progress.bytesDone / s.progress.bytesTotal * 100)}%` }} /></div>
            : <div className="gs-bar indeterminate"><span /></div>}
        </button>
      ))}
      {busy.length > 3 && <small className="muted">+{busy.length - 3} berkas lagi</small>}
    </div>
  )
}
