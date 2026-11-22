import { useEffect, useState } from 'react'
import { Scene } from './Scene'
import { Dialogs } from './Dialogs'
import { SmallScreenGate } from './HUD'
import { TopNav, LeftSidebar, RightPanel } from './Shell'
import { useOffice } from './store'
import { hermesClient, onHermesEvent } from '../services/hermesClient'

export function OfficeApp() {
  const setDialog = useOffice(s => s.setDialog)
  const applyEvent = useOffice(s => s.applyEvent)
  const clock = useOffice(s => s.clockMinutes)
  const playing = useOffice(s => s.playing)
  const togglePlay = useOffice(s => s.togglePlay)
  const speed = useOffice(s => s.speed)
  const setSpeed = useOffice(s => s.setSpeed)
  const split = useOffice(s => s.splitScreen)
  const toggleSplit = useOffice(s => s.toggleSplit)
  const quests = useOffice(s => s.quests)
  const [narrow, setNarrow] = useState(typeof window !== 'undefined' && window.innerWidth < 900)

  useEffect(() => {
    const onResize = () => setNarrow(window.innerWidth < 900)
    window.addEventListener('resize', onResize)
    const unsubEvent = onHermesEvent(applyEvent)
    const unsubSocket = hermesClient.connectSocket()
    const tick = setInterval(() => useOffice.setState(s => ({ clockMinutes: (s.clockMinutes + 1) % (24 * 60) })), 1000)
    return () => { window.removeEventListener('resize', onResize); unsubEvent(); unsubSocket(); clearInterval(tick) }
  }, [applyEvent])

  useEffect(() => {
    const stamp = `${Math.floor(clock / 60)}:${String(clock % 60).padStart(2, '0')}`
    const store: any = useOffice.getState()
    if (store.__lastTrigger === stamp) return
    if (stamp === '8:30') {
      useOffice.setState({ __lastTrigger: stamp } as any)
      useOffice.getState().addQuest({ text: '🔔 Pemicu waktu: 5 hari sebelum gajian — siapkan campaign gajian.', kind: 'warn', roomId: 3 })
      hermesClient.callTool('trigger_engine', { trigger: 'time', date: '25' })
    }
    if (stamp === '17:00') {
      useOffice.setState({ __lastTrigger: stamp } as any)
      useOffice.getState().addQuest({ text: '🛒 Pemicu stok: slow-moving melewati ambang di rak arsip.', kind: 'warn', roomId: 1 })
    }
  }, [clock])

  if (narrow) return <SmallScreenGate />

  const openTasks = quests.filter(q => q.kind === 'task').length

  return (
    <div className={clock >= 18 * 60 || clock < 6 * 60 ? 'office-root night' : 'office-root'}>
      <TopNav />
      <div className="app-body">
        <LeftSidebar />
        <main className="scene-stage">
          <Scene
            onObjectClick={kind => setDialog({ kind: kind as any, tab: 'api' })}
            onAgentClick={id => setDialog({ kind: 'character', agentId: id })}
          />
          <div className="scene-hud">
            <div className="hud-chip">WASD / klik lantai = jalan · 1–8 teleport · scroll zoom</div>
            <div className="hud-controls">
              <button onClick={togglePlay} title={playing ? 'Jeda' : 'Lanjut'}>{playing ? '⏸' : '▶'}</button>
              {([1, 2, 4] as const).map(s => <button key={s} className={speed === s ? 'active' : ''} onClick={() => setSpeed(s)}>{s}x</button>)}
              <button className={split ? 'active' : ''} onClick={toggleSplit} title="Activity stream">&gt;_</button>
            </div>
          </div>
          <div className="quest-hud" onClick={() => openTasks > 0 && setDialog({ kind: 'approval' })}>
            <span className="quest-hud-label">QUEST LOG</span>
            <span className="quest-hud-count">{openTasks} menunggu Bos</span>
            <span className="quest-hud-latest">{quests[0]?.text ?? 'Kantor siap.'}</span>
          </div>
        </main>
        <RightPanel />
      </div>
      <Dialogs />
    </div>
  )
}
