import { useOffice, AGENT_SEEDS } from './store'
import { ROOMS } from './map'
import { officeClient, OFFICE_MODE } from '../services/officeClient'
import { cn } from '@/lib/utils'
import { GoogleSyncProgress } from './dialogs/DataCenter'

const STATE_COLOR: Record<string, string> = {
  idle: '#64748b', walking: '#2dd4bf', working: '#22c55e', thinking: '#a78bfa', waiting: '#f59e0b',
}
const TONE_COLOR: Record<string, string> = { ok: '#22c55e', warn: '#f59e0b', err: '#ef4444', info: '#2dd4bf' }
const TONE_LABEL: Record<string, string> = { ok: 'OK', warn: 'WARN', err: 'ERR', info: 'INFO' }

export function TopNav() {
  const setDialog = useOffice(s => s.setDialog)
  const toggleSplit = useOffice(s => s.toggleSplit)
  const split = useOffice(s => s.splitScreen)
  const simRunning = useOffice(s => s.simRunning)
  const clock = useOffice(s => s.clockMinutes)
  const pending = useOffice(s => s.campaigns.filter(c => c.status === 'PAUSED_FOR_HUMAN_VALIDATION').length)
  const link = useOffice(s => s.link)
  const pipelineOpen = useOffice(s => s.pipelineOpen)
  const session = useOffice(s => s.session)
  const health = useOffice(s => s.health)
  const addTerminal = useOffice(s => s.addTerminal)
  const hh = String(Math.floor(clock / 60) % 24).padStart(2, '0')
  const mm = String(clock % 60).padStart(2, '0')

  const tabs: { label: string; onClick: () => void; active?: boolean }[] = [
    { label: 'OFFICE 3D', active: !pipelineOpen, onClick: () => { setDialog({ kind: null }); useOffice.setState({ pipelineOpen: false }) } },
    { label: 'PIPELINE', onClick: () => useOffice.setState(s => ({ pipelineOpen: !s.pipelineOpen })), active: pipelineOpen },
    { label: 'DATA', onClick: () => setDialog({ kind: 'data-api', tab: 'api' }) },
    { label: 'KALENDER', onClick: () => setDialog({ kind: 'calendar' }) },
    { label: 'PEMICU', onClick: () => setDialog({ kind: 'trigger' }) },
    { label: 'PDCA', onClick: () => setDialog({ kind: 'warroom' }) },
    { label: 'LOGS', onClick: () => { if (!split) toggleSplit() } },
  ]

  return (
    <header className="top-nav glass">
      <div className="brand"><span className="brand-mark">L×G</span><span>LEAD n GROW <b>HQ 3D</b></span></div>
      <nav className="top-tabs">
        {tabs.map(t => <button key={t.label} className={cn('top-tab', t.active && 'active')} onClick={t.onClick}>{t.label}</button>)}
      </nav>
      <div className="top-status">
        <span className={cn('top-mode', link)} title={OFFICE_MODE === 'bridge' ? 'leadngrow-bridge (/bridge)' : 'Simulasi lokal tanpa backend'}>
          {link === 'mock' ? '○ MOCK' : link === 'online' ? '● BRIDGE' : link === 'connecting' ? '◌ MENGHUBUNGKAN' : '✕ BRIDGE OFFLINE'}
        </span>
        <span className="top-clock">{hh}:{mm}</span>
        <button className="top-pill" title="Kampanye menunggu persetujuan" onClick={() => setDialog({ kind: 'approval' })}>⚑ {pending} APPROVAL</button>
        <button className="top-sim" disabled={simRunning || link === 'offline'}
          onClick={() => officeClient.runDemo().catch(e => addTerminal(`demo gagal: ${e.message}`, 'err'))}>{simRunning ? 'RUNNING…' : '▶ DEMO 3 JALUR'}</button>
        {health && !health.hermes.reachable && <span className="top-pill warn" title="Gateway Hermes tidak bisa dihubungi — tahap reasoning memakai fallback">⚠ HERMES OFF</span>}
        {(health?.recentErrors?.length ?? 0) > 0 && <span className="top-pill warn" title={health!.recentErrors!.map(e => e.text).join('\n')}>✕ {health!.recentErrors!.length} galat</span>}
        <span className="top-user" title={session.authEnabled ? 'Login aktif' : 'Mode dev: login dimatikan (set BOS_ACCESS_CODE di bridge/.env)'}>
          <span className="top-avatar">{session.user?.role === 'staf' ? '🧑‍💻' : '👔'}</span>
          <span><b>{session.user?.name ?? '—'}</b><small>{session.user?.role === 'staf' ? 'Staf' : 'Bos'}{session.authEnabled ? '' : ' · dev'}</small></span>
          {session.authEnabled && <button className="top-logout" onClick={() => void officeClient.logout()} title="Keluar">⏻</button>}
        </span>
      </div>
    </header>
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
      {gRunning && (
        <button className="hud-sync" title="Buka panel Google Sheets" onClick={() => setDialog({ kind: 'data-api', tab: 'api' })}>
          <span>⟳ Menarik Google Sheets</span><GoogleSyncProgress p={gProg} compact />
        </button>
      )}
      <div className="hud-chip">Klik lantai/WASD jalan · 1–8 teleport · P pipeline · drop berkas ke lantai = upload</div>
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
