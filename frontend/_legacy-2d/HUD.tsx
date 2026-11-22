import { useOffice } from './store'
import { runSimulation } from './simulation'
import { cn } from '@/lib/utils'

export function HUD() {
  const playing = useOffice(s => s.playing)
  const togglePlay = useOffice(s => s.togglePlay)
  const speed = useOffice(s => s.speed)
  const setSpeed = useOffice(s => s.setSpeed)
  const soundOn = useOffice(s => s.soundOn)
  const toggleSound = useOffice(s => s.toggleSound)
  const dayNight = useOffice(s => s.dayNight)
  const toggleDayNight = useOffice(s => s.toggleDayNight)
  const clock = useOffice(s => s.clockMinutes)
  const simRunning = useOffice(s => s.simRunning)
  const split = useOffice(s => s.splitScreen)
  const toggleSplit = useOffice(s => s.toggleSplit)

  const hh = String(Math.floor(clock / 60) % 24).padStart(2, '0')
  const mm = String(clock % 60).padStart(2, '0')
  const isNight = dayNight && (clock >= 18 * 60 || clock < 6 * 60)

  return (
    <>
      {/* Top-left: office name, clock, campaign date — game HUD, not a navbar */}
      <div className="hud hud-top-left pixel-frame">
        <div className="hud-title">🏢 LEAD n GROW OFFICE</div>
        <div className="hud-sub">🕐 {hh}:{mm} · {isNight ? '🌙 Malam' : '☀️ Siang'} · Kampanye Oktober</div>
      </div>

      {/* Top-right: Pause / Play / Speed / toggles */}
      <div className="hud hud-top-right pixel-frame">
        <button className="hud-btn" onClick={togglePlay} title={playing ? 'Jeda' : 'Lanjut'}>{playing ? '⏸' : '▶'}</button>
        {([1, 2, 4] as const).map(s => <button key={s}
          className={cn('hud-btn speed', speed === s && 'active')} onClick={() => setSpeed(s)}>{s}x</button>)}
        <button className={cn('hud-btn', soundOn && 'active')} onClick={toggleSound} title="Suara 8-bit">{soundOn ? '🔊' : '🔇'}</button>
        <button className={cn('hud-btn', dayNight && 'active')} onClick={toggleDayNight} title="Siang/malam">{dayNight ? '🌗' : '☀'}</button>
        <button className={cn('hud-btn', split && 'active')} onClick={toggleSplit} title="Log terminal">{'>_'}</button>
        <button className="hud-btn sim" disabled={simRunning} onClick={runSimulation}>
          {simRunning ? '⏳ JALAN...' : '▶ MULAI SIMULASI'}
        </button>
      </div>

      {/* Controls hint */}
      <div className="hud hud-controls">WASD / klik lantai = jalan · 1–8 = teleport ruang · klik objek/agent = interaksi · scroll = zoom</div>
    </>
  )
}

export function QuestLog() {
  const quests = useOffice(s => s.quests)
  const setDialog = useOffice(s => s.setDialog)
  return (
    <div className="quest-log pixel-frame">
      <div className="quest-header">📜 QUEST LOG <span className="quest-count">{quests.filter(q => q.kind === 'task').length} menunggu Bos</span></div>
      <div className="quest-items">
        {quests.slice(0, 8).map(q => (
          <div key={q.id} className={cn('quest-item', q.kind)}
            onClick={() => q.roomId === 6 && setDialog({ kind: 'approval' })}>
            <span className="quest-icon">{q.kind === 'task' ? '❗' : q.kind === 'warn' ? '⚠' : q.kind === 'success' ? '✅' : '•'}</span>
            <span className="quest-text">{q.text}</span>
            <span className="quest-time">{q.time}</span>
          </div>
        ))}
      </div>
    </div>
  )
}

export function TerminalPanel() {
  const lines = useOffice(s => s.terminal)
  const split = useOffice(s => s.splitScreen)
  const toggleSplit = useOffice(s => s.toggleSplit)
  if (!split) return null
  return (
    <div className="terminal-panel">
      <div className="terminal-header">HERMES ACTIVITY LOG <button onClick={toggleSplit}>✕</button></div>
      <div className="terminal-body">
        {lines.map(l => <div key={l.id} className={cn('terminal-line', l.tone)}><span>{l.time}</span> {l.text}</div>)}
      </div>
    </div>
  )
}

export function SmallScreenGate() {
  return (
    <div className="small-screen-gate">
      <div className="pixel-frame">
        <h2>🖥️ Layar terlalu kecil</h2>
        <p>Virtual office dirancang desktop-first (≥1280px). Perbesar jendela atau gunakan mode kamera terkunci ke Ruang Bos.</p>
        <button className="pixel-btn primary" onClick={() => window.location.reload()}>Kunci Kamera ke Ruang Bos</button>
      </div>
    </div>
  )
}
