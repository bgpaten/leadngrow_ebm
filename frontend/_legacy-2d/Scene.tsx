import { useEffect, useMemo, useRef, useState } from 'react'
import { useOffice, AGENT_SEEDS } from './store'
import {
  MAP_W, MAP_H, ROOMS, TILESET, TILE_BY_KIND,
  ISO_TILE_W, ISO_TILE_H, ISO_WORLD_W, ISO_WORLD_H,
  isoProject, isoUnproject, type Room,
} from './map'
import { aStar } from './pathfinding'
import { cn } from '@/lib/utils'
import { FurnitureItem, AvatarSprite, decorDepth } from './Furniture'

interface SceneProps { onObjectClick: (dialog: string) => void; onAgentClick: (id: string) => void }
interface Transform { x: number; y: number; zoom: number }

const glyph = (id: number) => TILESET[id]?.glyph ?? ''
const tcolor = (id: number) => TILESET[id]?.color ?? '#2dd4bf'

export function Scene({ onObjectClick, onAgentClick }: SceneProps) {
  const viewportRef = useRef<HTMLDivElement>(null)
  const agents = useOffice(s => s.agents)
  const campaigns = useOffice(s => s.campaigns)
  const boss = useOffice(s => s.boss)
  const dialog = useOffice(s => s.dialog)
  const bossPath = useOffice(s => s.bossPath)

  const [view, setView] = useState<Transform>({ x: 40, y: 10, zoom: 0.72 })
  const drag = useRef<{ sx: number; sy: number; ox: number; oy: number } | null>(null)
  const pending = campaigns.filter(c => c.status === 'PAUSED_FOR_HUMAN_VALIDATION').length

  // Center the isometric map in the viewport on first layout (and on resize).
  useEffect(() => {
    const doCenter = (zoom?: number) => {
      const rect = viewportRef.current?.getBoundingClientRect()
      if (!rect || !rect.width) return
      const mid = isoProject(MAP_W / 2, MAP_H / 2)
      const cx = mid.x + ISO_TILE_W / 2
      const cy = mid.y + ISO_TILE_H / 2
      setView(v => {
        const z = zoom ?? v.zoom
        return { x: rect.width / 2 - cx * z, y: rect.height / 2 - cy * z, zoom: z }
      })
    }
    doCenter(0.72)
    window.addEventListener('resize', () => doCenter())
    return () => window.removeEventListener('resize', () => doCenter())
  }, [])

  // All floor tiles, computed once. Isometric diamonds.
  const floors = useMemo(() => {
    const out: { key: string; x: number; y: number; room?: Room }[] = []
    for (let y = 0; y < MAP_H; y++) for (let x = 0; x < MAP_W; x++) {
      const room = ROOMS.find(r => x >= r.x && x < r.x + r.w && y >= r.y && y < r.y + r.h)
      const edge = x === 0 || y === 0 || x === MAP_W - 1 || y === MAP_H - 1
      out.push({ key: `${x}-${y}`, x, y, room: edge ? undefined : room })
    }
    return out
  }, [])

  // Sort drawables back-to-front by logical x+y (painter's algorithm for 2.5D depth).
  const drawables = useMemo(() => {
    type D = { key: string; depth: number; node: React.ReactNode }
    const d: D[] = []
    // Visual-only furniture first (walls/floor props); non-interactive, non-solid.
    for (const room of ROOMS) for (let i = 0; i < (room.decor?.length ?? 0); i++) {
      const item = room.decor![i]
      d.push({
        key: `decor-${room.id}-${i}`, depth: decorDepth(item) - 2,
        node: <FurnitureItem key={`decor-${room.id}-${i}`} item={item} index={i} room={room} />,
      })
    }
    for (const room of ROOMS) for (let i = 0; i < room.interactables.length; i++) {
      const it = room.interactables[i]
      d.push({
        key: `obj-${room.id}-${i}`, depth: it.x + it.y + 0.4,
        node: <SceneObject key={`obj-${room.id}-${i}`} room={room} it={it} onObjectClick={onObjectClick} />,
      })
    }
    for (const c of campaigns) {
      const room = roomForStageTile(c.stage)
      const seed = AGENT_SEEDS.find(a => a.stage === (c.stage <= 4 ? 3 : c.stage))
      const p = room ? room.stand : { x: seed?.home.x ?? 20, y: seed?.home.y ?? 16 }
      d.push({
        key: `camp-${c.id}`, depth: p.x + p.y + 0.6,
        node: (
          <button key={`camp-${c.id}`}
            className={cn('campaign-token', c.status === 'REJECTED' && 'rejected', c.status === 'PAUSED_FOR_HUMAN_VALIDATION' && 'waiting')}
            style={{ ...isoStyle(p.x, p.y, 20, 34) }}
            title={`${c.title} · ${c.status}`}
            onClick={e => { e.stopPropagation(); useOffice.getState().setDialog({ kind: 'approval', campaignId: c.id }) }}>
            <span>🗺️</span>
            {c.status === 'REJECTED' && <span className="seal">DITOLAK</span>}
          </button>
        ),
      })
    }
    for (const a of agents) {
      const seed = AGENT_SEEDS.find(s => s.id === a.id)!
      // Poster sits at the desk chair; render in seated pose.
      const isPoster = a.id === 'poster'
      const renderedState = isPoster ? 'working' : a.state
      d.push({
        key: `agent-${a.id}`, depth: a.pos.x + a.pos.y + 0.8,
        node: (
          <button key={`agent-${a.id}`}
            className={cn('agent-sprite', renderedState === 'walking' && 'walking', renderedState === 'working' && 'working', renderedState === 'waiting' && 'waiting')}
            style={{ ...isoStyle(a.pos.x, a.pos.y, 40, 62), ['--agent-color' as any]: seed.color }}
            title={`${a.name} · ${a.role} · ${isPoster ? 'Mempublikasikan' : a.state}`}
            onClick={e => { e.stopPropagation(); onAgentClick(a.id) }}>
            <span className="agent-figure"><AvatarSprite color={seed.color} face={seed.glyph} state={renderedState} /></span>
            <span className="agent-name">{a.name}</span>
            <span className="agent-status">
              {renderedState === 'working' ? '⌨️' : renderedState === 'thinking' ? '...' : renderedState === 'waiting' ? '⏳' : renderedState === 'walking' ? '🚶' : '💤'}
            </span>
          </button>
        ),
      })
    }
    d.push({
      key: 'boss', depth: boss.x + boss.y + 1,
      node: (
        <div className="boss-sprite" style={{ ...isoStyle(boss.x, boss.y, 44, 64) }} title="Avatar Bos (WASD / klik lantai)">
          <AvatarSprite color="#c026d3" face="👔" state="idle" boss />
          <span className="boss-name">BOS</span>
        </div>
      ),
    })
    d.sort((a, b) => a.depth - b.depth)
    return d
  }, [agents, campaigns, boss, onObjectClick, onAgentClick])

  // Keyboard: WASD moves boss, 1-8 teleport to rooms.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const s = useOffice.getState()
      const map: Record<string, string> = { w: 'up', a: 'left', s: 'down', d: 'right' }
      const dir = map[e.key.toLowerCase()]
      if (dir) {
        const p = { ...s.boss }
        if (dir === 'up') p.y--; else if (dir === 'down') p.y++
        else if (dir === 'left') p.x--; else p.x++
        if (p.x >= 0 && p.y >= 0 && p.x < MAP_W && p.y < MAP_H) s.moveBoss(p)
      }
      const n = parseInt(e.key, 10)
      if (n >= 1 && n <= 8) {
        const room = ROOMS[n - 1]
        if (room) {
          s.moveBoss({ ...room.stand })
          s.setBossPath([])
          s.addQuest({ text: `Teleport → ${room.name}`, kind: 'info', roomId: room.id })
        }
      }
      if (e.key === 'Escape') s.setDialog({ kind: null })
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [])

  // Animate boss along click-path.
  useEffect(() => {
    if (!bossPath.length) return
    let i = 0
    const id = setInterval(() => {
      const s = useOffice.getState()
      if (!s.playing || i >= bossPath.length) { clearInterval(id); s.setBossPath([]); return }
      s.moveBoss(bossPath[i++])
    }, 110)
    return () => clearInterval(id)
  }, [bossPath])

  const onWheel = (e: React.WheelEvent) => {
    e.preventDefault()
    setView(v => ({ ...v, zoom: Math.min(2, Math.max(0.75, v.zoom + (e.deltaY < 0 ? 0.1 : -0.1))) }))
  }
  const onMouseDown = (e: React.MouseEvent) => { drag.current = { sx: e.clientX, sy: e.clientY, ox: view.x, oy: view.y } }
  const onMouseMove = (e: React.MouseEvent) => {
    if (!drag.current) return
    setView(v => ({ ...v, x: drag.current!.ox + (e.clientX - drag.current!.sx), y: drag.current!.oy + (e.clientY - drag.current!.sy) }))
  }
  const endDrag = () => { drag.current = null }

  const clickFloor = (e: React.MouseEvent) => {
    if (drag.current && (Math.abs(e.clientX - drag.current.sx) > 4 || Math.abs(e.clientY - drag.current.sy) > 4)) return
    const rect = viewportRef.current?.getBoundingClientRect()
    if (!rect) return
    const cell = isoUnproject((e.clientX - rect.left - view.x) / view.zoom, (e.clientY - rect.top - view.y) / view.zoom)
    const path = aStar(useOffice.getState().boss, cell)
    if (path.length) useOffice.getState().setBossPath(path)
  }

  return (
    <div ref={viewportRef}
      className="scene-viewport absolute inset-0 overflow-hidden cursor-grab active:cursor-grabbing select-none"
      onWheel={onWheel} onMouseDown={onMouseDown} onMouseMove={onMouseMove}
      onMouseUp={endDrag} onMouseLeave={endDrag} onClick={clickFloor}>
      <div className="scene-world absolute origin-top-left"
        style={{ width: ISO_WORLD_W, height: ISO_WORLD_H, transform: `translate(${view.x}px, ${view.y}px) scale(${view.zoom})` }}>
        {/* Isometric floor diamonds */}
        {floors.map(f => {
          const p = isoProject(f.x, f.y)
          return <div key={f.key} className={cn('iso-tile', f.room && 'room-floor', !f.room && 'corridor-floor')}
            style={{ left: p.x, top: p.y, ['--room-color' as any]: f.room?.color ?? '#1b3a44' }} />
        })}

        {/* Room nameplates float above the room's back corner */}
        {ROOMS.map(room => {
          const p = isoProject(room.x, room.y)
          return (
            <div key={`label-${room.id}`}
              className={cn('room-label-iso', dialog?.campaignId && room.id === 6 && 'room-alert')}
              style={{ left: p.x + 14, top: p.y - 12, ['--room-color' as any]: room.color }}>
              <span className="room-label-name">{room.name}</span>
              <span className="room-label-stage">{room.stage}</span>
              {room.id === 6 && pending > 0 && <span className="siren-badge">{pending}</span>}
            </div>
          )
        })}

        {/* Depth-sorted objects, agents, boss */}
        {drawables.map(d => d.node)}
      </div>
    </div>
  )
}

/** Center an entity on a logical cell; return absolute-position style. */
function isoStyle(gridX: number, gridY: number, w: number, h: number): React.CSSProperties {
  const p = isoProject(gridX, gridY)
  return { left: p.x + ISO_TILE_W / 2 - w / 2, top: p.y + ISO_TILE_H / 2 - h + 6, width: w, height: h }
}

function SceneObject({ room, it, onObjectClick }: {
  room: Room; it: Room['interactables'][number]; onObjectClick: (d: string) => void
}) {
  return (
    <button className={cn('scene-object', it.dialog && 'cursor-pointer')}
      style={{ ...isoStyle(it.x, it.y, ISO_TILE_W, 34) }}
      title={it.label}
      onClick={e => {
        e.stopPropagation()
        if (!it.dialog) return
        if (it.dialog === 'approval') {
          const pending = useOffice.getState().campaigns.find(x => x.status === 'PAUSED_FOR_HUMAN_VALIDATION')
            ?? useOffice.getState().campaigns[0]
          if (!pending) {
            useOffice.getState().addQuest({ text: 'Baki persetujuan kosong — belum ada kampanye menunggu TTD.', kind: 'info', roomId: 6 })
            return
          }
          useOffice.getState().setDialog({ kind: 'approval', campaignId: pending.id })
          return
        }
        onObjectClick(it.dialog)
      }}>
      <span className="object-pedestal" />
      <span className="scene-object-glyph" style={{ color: tcolor(TILE_BY_KIND[it.kind]) }}>{glyph(TILE_BY_KIND[it.kind])}</span>
      <span className="object-tooltip">{it.label}</span>
    </button>
  )
}

function roomForStageTile(stage: number) {
  return ROOMS.find(r => r.id === (stage <= 2 ? 1 : stage <= 4 ? 3 : stage === 5 ? 4 : stage === 6 ? 6 : stage === 7 ? 7 : stage === 8 ? 8 : 9))
}
