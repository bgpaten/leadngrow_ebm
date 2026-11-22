import { useEffect, useRef, useState } from 'react'
import { useOffice } from '@/game/store'
import { isWalkable, ROOMS } from '@/game/map'
import { Dialogs } from '@/game/Dialogs'
import { TopNav, LeftSidebar, RightPanel, SceneHud, SmallScreenGate } from '@/game/Shell'
import { hermesClient, onHermesEvent } from '@/services/hermesClient'
import { cn } from '@/lib/utils'
import { Scene3D } from './Scene3D'

const MIN_WIDTH = 900

/** Hermes events + socket, office clock and the PRD 6.1 time/stock triggers. */
function useOfficeRuntime() {
  const applyEvent = useOffice(s => s.applyEvent)
  const clock = useOffice(s => s.clockMinutes)
  const lastTrigger = useRef('')

  useEffect(() => {
    const unsubEvent = onHermesEvent(applyEvent)
    const unsubSocket = hermesClient.connectSocket()
    const tick = setInterval(() => useOffice.setState(s => ({ clockMinutes: (s.clockMinutes + 1) % (24 * 60) })), 1000)
    return () => { unsubEvent(); unsubSocket(); clearInterval(tick) }
  }, [applyEvent])

  useEffect(() => {
    const stamp = `${Math.floor(clock / 60)}:${String(clock % 60).padStart(2, '0')}`
    if (lastTrigger.current === stamp) return
    const s = useOffice.getState()
    if (stamp === '8:30') {
      lastTrigger.current = stamp
      s.addQuest({ text: '🔔 Pemicu waktu: 5 hari sebelum gajian — siapkan kampanye gajian.', kind: 'warn', roomId: 3 })
      hermesClient.callTool('trigger_engine', { trigger: 'time', date: '25' })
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
      const el = e.target as HTMLElement | null
      if (el && (el.tagName === 'INPUT' || el.tagName === 'TEXTAREA' || el.tagName === 'SELECT' || el.isContentEditable)) return
      const s = useOffice.getState()
      if (e.key === 'Escape') { s.setDialog({ kind: null }); return }
      if (s.dialog.kind) return // keys belong to the open dialog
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
  useOfficeRuntime()
  useBossControls()
  const narrow = useNarrow()
  const split = useOffice(s => s.splitScreen)

  if (narrow) return <SmallScreenGate />

  return (
    <div className="app-shell-3d">
      <TopNav />
      <div className={cn('app-main-3d', !split && 'no-activity')}>
        <LeftSidebar />
        <main className="scene-container-3d">
          <Scene3D />
          <SceneHud />
        </main>
        {split && <RightPanel />}
      </div>
      <Dialogs />
    </div>
  )
}

export default OfficeApp3D
