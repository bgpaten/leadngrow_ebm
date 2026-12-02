import { useEffect, useRef, useState } from 'react'
import { useOffice, AGENT_SEEDS } from '@/game/store'
import { isWalkable, ROOMS, ROOM_FOR_STAGE, BOSS_SEAT, CONTROL_SPOT, DIALOG_ROOM, MEETING_BOSS, roomAt } from '@/game/map'
import { aStar } from '@/game/pathfinding'
import { Dialogs } from '@/game/Dialogs'
import { TopNav, LeftSidebar, RightPanel, SceneHud, SmallScreenGate, AgentStrip, NowTicker, ProgressCorner } from '@/game/Shell'
import { hermesClient } from '@/services/hermesClient'
import { officeClient, OFFICE_MODE } from '@/services/officeClient'
import { cn } from '@/lib/utils'
import { Scene3D } from './Scene3D'
import { PipelineOverlay } from '@/game/PipelineOverlay'
import { LoginScreen } from '@/game/LoginScreen'
import { startChoreography } from '@/game/choreography'
import { startLeisure } from '@/game/leisure'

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
    const stopLeisure = startLeisure()
    const disconnect = officeClient.connect()
    return () => { stopChoreo(); stopLeisure(); disconnect() }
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

/** Opening a panel walks the Bos to its room: a Bos-room panel sends the Bos to the desk chair, an agent room's panel
 *  (or an agent's card) to that room. The Bos stays there after the panel closes. */
function useBossFollowsPanels() {
  const kind = useOffice(s => s.dialog.kind)
  const agentId = useOffice(s => s.dialog.agentId)
  useEffect(() => {
    if (!kind) return
    const s = useOffice.getState()
    const seed = kind === 'character' ? AGENT_SEEDS.find(a => a.id === agentId) : undefined
    const key = seed ? ROOMS.find(r => r.id === ROOM_FOR_STAGE[seed.stage])?.key : DIALOG_ROOM[kind]
    if (!key) return
    let goal: { x: number; y: number }
    if (key === 'desk') goal = BOSS_SEAT
    else if (key === 'meeting') goal = MEETING_BOSS.tile          // the Bos chair at the head of the round table
    else if (key === 'control') goal = CONTROL_SPOT               // in front of the Lemari Pengaturan
    else {
      const room = ROOMS.find(r => r.key === key)
      if (!room) return
      const here = roomAt(s.boss.x, s.boss.y)
      if (here?.id === room.id && !s.bossPath.length) return          // already in that room
      goal = room.stand
    }
    if (s.boss.x === goal.x && s.boss.y === goal.y) return
    const path = aStar(s.boss, goal)
    if (path.length > 1) s.setBossPath(path.slice(1))
  }, [kind, agentId])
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
  useBossFollowsPanels()
  const narrow = useNarrow()
  const split = useOffice(s => s.splitScreen)
  const sidebar = useOffice(s => s.sidebarOpen)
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
      <div className={cn('app-main-3d', !split && 'no-activity', !sidebar && 'no-sidebar')}>
        {sidebar && <LeftSidebar />}
        <main className="scene-container-3d"
          onDragOver={e => { if (e.dataTransfer.types.includes('Files')) { e.preventDefault(); setDropping(true) } }}
          onDragLeave={e => { if (e.currentTarget === e.target) setDropping(false) }}
          onDrop={onDrop}>
          <Scene3D />
          <PipelineOverlay />
          <SceneHud />
          <AgentStrip />
          <NowTicker />
          <ProgressCorner />
          {dropping && <div className="drop-hint">📄 Lepaskan berkas — Agent Data akan memindainya di Ruang Arsip</div>}
        </main>
        {split && <RightPanel />}
      </div>
      <Dialogs />
    </div>
  )
}

export default OfficeApp3D
