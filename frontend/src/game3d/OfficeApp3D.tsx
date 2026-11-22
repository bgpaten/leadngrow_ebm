import { useEffect, useRef, useState } from 'react'
import { useOffice } from '@/game/store'
import { isWalkable, ROOMS } from '@/game/map'
import { Dialogs } from '@/game/Dialogs'
import { TopNav, LeftSidebar, RightPanel, SceneHud, SmallScreenGate } from '@/game/Shell'
import { hermesClient } from '@/services/hermesClient'
import { officeClient, OFFICE_MODE } from '@/services/officeClient'
import { cn } from '@/lib/utils'
import { Scene3D } from './Scene3D'
import { PipelineOverlay } from '@/game/PipelineOverlay'
import { LoginScreen } from '@/game/LoginScreen'
import { startChoreography } from '@/game/choreography'

const MIN_WIDTH = 900

/** Hermes events + socket, office clock and the PRD 6.1 time/stock triggers. */
function useOfficeRuntime(ready: boolean) {
  const clock = useOffice(s => s.clockMinutes)
  const lastTrigger = useRef('')

  useEffect(() => {
    const tick = setInterval(() => useOffice.setState(s => ({ clockMinutes: (s.clockMinutes + 1) % (24 * 60) })), 1000)
    void officeClient.checkSession()
    void officeClient.health()
    const healthTimer = setInterval(() => void officeClient.health(), 30_000)
    return () => { clearInterval(tick); clearInterval(healthTimer) }
  }, [])

  useEffect(() => {
    if (!ready) return
    const stopChoreo = startChoreography()
    const disconnect = officeClient.connect()
    return () => { stopChoreo(); disconnect() }
  }, [ready])

  useEffect(() => {
    const stamp = `${Math.floor(clock / 60)}:${String(clock % 60).padStart(2, '0')}`
    if (lastTrigger.current === stamp || OFFICE_MODE !== 'mock') return // bridge mode: real triggers live in the bridge
    const s = useOffice.getState()
    if (stamp === '8:30') {
      lastTrigger.current = stamp
      s.addQuest({ text: '🔔 Pemicu waktu: 5 hari sebelum gajian — siapkan kampanye gajian.', kind: 'warn', roomId: 3 })
      if (OFFICE_MODE === 'mock') hermesClient.callTool('trigger_engine', { trigger: 'time', date: '25' })
    }
    if (stamp === '17:00') {
      lastTrigger.current = stamp
      s.addQuest({ text: '🛒 Pemicu stok: slow-moving melewati ambang di rak arsip.', kind: 'warn', roomId: 1 })
    }
  }, [clock])
}

/** WASD / 1–8 / Esc, and stepping the boss along a clicked A* path. */
function useBossControls() {
  const bossPath = useOffice(s => s.bossPath)

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const s = useOffice.getState()
      if (e.key === 'Escape') { if (s.dialog.kind) s.setDialog({ kind: null }); else useOffice.setState({ pipelineOpen: false }); return }
      const el = e.target as HTMLElement | null
      if (el && (el.tagName === 'INPUT' || el.tagName === 'TEXTAREA' || el.tagName === 'SELECT' || el.isContentEditable)) return
      if (s.dialog.kind) return // keys belong to the open dialog
      if (e.key.toLowerCase() === 'p') { useOffice.setState({ pipelineOpen: !s.pipelineOpen }); return }
      const dir: Record<string, [number, number]> = { w: [0, -1], a: [-1, 0], s: [0, 1], d: [1, 0] }
      const d = dir[e.key.toLowerCase()]
      if (d) {
        const p = { x: s.boss.x + d[0], y: s.boss.y + d[1] }
        if (isWalkable(p.x, p.y)) { s.setBossPath([]); s.moveBoss(p) }
        return
      }
      const n = parseInt(e.key, 10)
      if (n >= 1 && n <= ROOMS.length) s.teleportBoss(ROOMS[n - 1].id)
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [])

  useEffect(() => {
    if (!bossPath.length) return
    let i = 0
    const id = setInterval(() => {
      const s = useOffice.getState()
      if (s.bossPath !== bossPath) { clearInterval(id); return } // a newer click replaced this path
      if (i >= bossPath.length) { clearInterval(id); s.setBossPath([]); return }
      if (s.playing) s.moveBoss(bossPath[i++])
    }, 140)
    return () => clearInterval(id)
  }, [bossPath])
}

function useNarrow() {
  const [narrow, setNarrow] = useState(() => typeof window !== 'undefined' && window.innerWidth < MIN_WIDTH)
  useEffect(() => {
    const onResize = () => setNarrow(window.innerWidth < MIN_WIDTH)
    window.addEventListener('resize', onResize)
    return () => window.removeEventListener('resize', onResize)
  }, [])
  return narrow
}

export function OfficeApp3D() {
  const session = useOffice(s => s.session)
  const ready = session.checked && (!session.authEnabled || Boolean(session.user))
  useOfficeRuntime(ready)
  useBossControls()
  const narrow = useNarrow()
  const split = useOffice(s => s.splitScreen)
  const [dropping, setDropping] = useState(false)

  if (narrow) return <SmallScreenGate />
  if (!session.checked) return <div className="login-screen"><p className="muted">Menghubungkan ke kantor…</p></div>
  if (!ready) return <LoginScreen />

  // Drop a file anywhere on the office floor -> the Data Center scanner picks it up (PRD 4.1 / 6.1 data-inflow).
  const onDrop = (e: React.DragEvent) => {
    e.preventDefault(); setDropping(false)
    const file = e.dataTransfer.files[0]
    if (!file) return
    useOffice.setState({ pendingUpload: file })
    useOffice.getState().setDialog({ kind: 'data-api', tab: 'file' })
    useOffice.getState().teleportBoss(1)
  }

  return (
    <div className="app-shell-3d">
      <TopNav />
      <div className={cn('app-main-3d', !split && 'no-activity')}>
        <LeftSidebar />
        <main className="scene-container-3d"
          onDragOver={e => { if (e.dataTransfer.types.includes('Files')) { e.preventDefault(); setDropping(true) } }}
          onDragLeave={e => { if (e.currentTarget === e.target) setDropping(false) }}
          onDrop={onDrop}>
          <Scene3D />
          <PipelineOverlay />
          <SceneHud />
          {dropping && <div className="drop-hint">📄 Lepaskan berkas — Agent Data akan memindainya di Ruang Arsip</div>}
        </main>
        {split && <RightPanel />}
      </div>
      <Dialogs />
    </div>
  )
}

export default OfficeApp3D
