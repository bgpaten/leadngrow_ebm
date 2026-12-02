import { useMemo, useRef, useState } from 'react'
import * as THREE from 'three'
import { useFrame, type ThreeEvent } from '@react-three/fiber'
import { Html } from '@react-three/drei'
import { ROOMS, WORKSTATIONS, TILESET, TILE_BY_KIND, ROOM_FOR_STAGE, type Room, type TileKind } from '@/game/map'
import { useOffice } from '@/game/store'
import type { DialogState } from '@/game/types'
import { GEO, mat, C } from './materials'
import { gridToWorld, edgeX, edgeZ } from './world'

/* ------------------------------------------------------------------ */
/* Small mesh helpers                                                  */
/* ------------------------------------------------------------------ */

export type V3 = [number, number, number]

/** Box with its BASE at p[1] (so y=0 sits on the floor). */
export function B({ p, s, m, shadow = true }: { p: V3; s: V3; m: THREE.Material; shadow?: boolean }) {
  return (
    <mesh geometry={GEO.box} material={m} position={[p[0], p[1] + s[1] / 2, p[2]]} scale={s}
      castShadow={shadow} receiveShadow />
  )
}

export function Cyl({ p, r, h, m }: { p: V3; r: number; h: number; m: THREE.Material }) {
  return <mesh geometry={GEO.cyl} material={m} position={[p[0], p[1] + h / 2, p[2]]} scale={[r * 2, h, r * 2]} castShadow />
}

const WALL_T = 0.14
const WALL_TALL = 1.9          // M12: real interior walls on the far sides…
const WALL_LOW = 1.0           // …and glass partitions on the near sides, so the inside stays visible
/** Room floor: the room colour toned down into a carpet / wood tone instead of a glowing tint. */
function floorTone(c: string): string {
  const a = new THREE.Color(c), b = new THREE.Color('#1e2530')
  return '#' + b.lerp(a, 0.28).getHexString()
}
export const LABEL_Z: [number, number] = [20, 0] // keep drei <Html> below dialogs (z-index 50)

/* ------------------------------------------------------------------ */
/* Room shell: floor, walls with a door gap, neon trim, label          */
/* ------------------------------------------------------------------ */

type Side = 'back' | 'front' | 'left' | 'right'

function doorSide(r: Room): Side {
  if (r.door.y === r.y) return 'back'
  if (r.door.y === r.y + r.h - 1) return 'front'
  if (r.door.x === r.x) return 'left'
  return 'right'
}

/** One straight wall along a perimeter row/column, split around the door. */
function WallRun({ r, side, trim }: { r: Room; side: Side; trim: THREE.Material }) {
  const horizontal = side === 'back' || side === 'front'
  const tall = side === 'back' || side === 'left' // far sides from the camera
  const h = tall ? WALL_TALL : WALL_LOW
  // Wall centre-line runs through the middle of the perimeter tiles.
  const line = side === 'back' ? edgeZ(r.y) + 0.5
    : side === 'front' ? edgeZ(r.y + r.h) - 0.5
    : side === 'left' ? edgeX(r.x) + 0.5
    : edgeX(r.x + r.w) - 0.5
  const from = horizontal ? edgeX(r.x) + 0.5 : edgeZ(r.y) + 0.5
  const to = horizontal ? edgeX(r.x + r.w) - 0.5 : edgeZ(r.y + r.h) - 0.5

  // Split into segments around the door gap (1 tile wide).
  const segs: [number, number][] = []
  if (doorSide(r) === side) {
    const d = horizontal ? edgeX(r.door.x) + 0.5 : edgeZ(r.door.y) + 0.5
    segs.push([from, d - 0.5], [d + 0.5, to])
  } else segs.push([from, to])

  return (
    <>
      {segs.filter(([a, b]) => b - a > 0.01).map(([a, b], i) => {
        const len = b - a + (i === 0 ? WALL_T / 2 : 0) + (i === segs.length - 1 ? WALL_T / 2 : 0)
        const mid = (a + b) / 2
        const pos: V3 = horizontal ? [mid, 0, line] : [line, 0, mid]
        const size: V3 = horizontal ? [len, h, WALL_T] : [WALL_T, h, len]
        const trimPos: V3 = horizontal ? [mid, h, line] : [line, h, mid]
        const trimSize: V3 = horizontal ? [len, 0.05, WALL_T + 0.02] : [WALL_T + 0.02, 0.05, len]
        const baseSize: V3 = horizontal ? [len, 0.12, WALL_T + 0.02] : [WALL_T + 0.02, 0.12, len]
        return (
          <group key={i}>
            {tall
              ? <B p={pos} s={size} m={mat('#c9d1dc', { rough: 0.9 })} />
              : <>
                  <B p={pos} s={size} m={mat('#a5d8ff', { opacity: 0.18, rough: 0.05, metal: 0.1 })} shadow={false} />
                  <B p={pos} s={baseSize} m={mat('#475569', { metal: 0.5 })} />
                </>}
            <B p={trimPos} s={trimSize} m={tall ? trim : mat('#64748b', { metal: 0.6 })} shadow={false} />
          </group>
        )
      })}
    </>
  )
}

function DoorFrame({ r, trim }: { r: Room; trim: THREE.Material }) {
  const side = doorSide(r)
  const [x, , z] = gridToWorld(r.door.x, r.door.y)
  const horizontal = side === 'back' || side === 'front'
  const h = 1.15
  const post = (o: number): V3 => horizontal ? [x + o, 0, z] : [x, 0, z + o]
  return (
    <group>
      <B p={post(-0.5)} s={[0.08, h, 0.08]} m={trim} shadow={false} />
      <B p={post(0.5)} s={[0.08, h, 0.08]} m={trim} shadow={false} />
      <B p={[x, h, z]} s={horizontal ? [1.08, 0.06, 0.08] : [0.08, 0.06, 1.08]} m={trim} shadow={false} />
    </group>
  )
}

function RoomShell({ r, alert, active }: { r: Room; alert: boolean; active: boolean }) {
  // Per-room trim material so the boss room can pulse on its own.
  const trim = useMemo(() => new THREE.MeshStandardMaterial({
    color: r.color, emissive: new THREE.Color(r.color), emissiveIntensity: 1.4,
  }), [r.color])
  useFrame(({ clock }) => {
    trim.emissiveIntensity = alert ? 1.2 + Math.sin(clock.elapsedTime * 6) * 1.1
      : active ? 1.6 + Math.sin(clock.elapsedTime * 3) * 0.3 : 0.5
    trim.color.set(alert ? '#ff4d4d' : r.color)
    trim.emissive.set(alert ? '#ff4d4d' : r.color)
  })

  const x0 = edgeX(r.x) + 0.5, x1 = edgeX(r.x + r.w) - 0.5
  const z0 = edgeZ(r.y) + 0.5, z1 = edgeZ(r.y + r.h) - 0.5
  const cx = (x0 + x1) / 2, cz = (z0 + z1) / 2

  return (
    <group>
      {/* Floor tinted with the room colour */}
      <mesh geometry={GEO.box} material={mat(floorTone(r.color), { rough: 0.9, glow: active ? 0.08 : 0 })}
        position={[cx, 0.011, cz]} scale={[x1 - x0, 0.02, z1 - z0]} receiveShadow />
      {(['back', 'left', 'front', 'right'] as Side[]).map(s => <WallRun key={s} r={r} side={s} trim={trim} />)}
      <DoorFrame r={r} trim={trim} />
      <Html position={[r.key === 'lounge' ? x0 + 5 : cx, WALL_TALL + 0.9, z0]} center zIndexRange={LABEL_Z} style={{ pointerEvents: 'none' }}>
        <div className={alert ? 'room-tag alert' : 'room-tag'} style={{ ['--room' as string]: r.color }}>
          <b>{r.name}</b><span>{r.stage}</span>
        </div>
      </Html>
    </group>
  )
}

/* ------------------------------------------------------------------ */
/* Interactable props (click -> dialog)                                */
/* ------------------------------------------------------------------ */

function PropShape({ kind, accent, room }: { kind: TileKind; accent: string; room: string }) {
  const dark = mat(C.dark)
  const metal = mat(C.metal, { metal: 0.6, rough: 0.4 })
  const glow = mat(accent, { glow: 1.6 })
  const glowRoom = mat(room, { glow: 1.2 })
  switch (kind) {
    case 'server': case 'rack':
      return (<>
        <B p={[0, 0, 0]} s={[0.8, 1.6, 0.6]} m={dark} />
        {[0.3, 0.6, 0.9, 1.2].map(y => <B key={y} p={[0, y, 0.31]} s={[0.6, 0.06, 0.02]} m={glowRoom} shadow={false} />)}
      </>)
    case 'scanner': case 'printer':
      return (<>
        <B p={[0, 0, 0]} s={[0.9, 0.7, 0.6]} m={metal} />
        <B p={[0, 0.7, 0]} s={[0.8, 0.05, 0.5]} m={glow} shadow={false} />
      </>)
    case 'inbox':
      return (<>
        <B p={[0, 0, 0]} s={[0.9, 0.75, 0.6]} m={mat(C.wood)} />
        <B p={[0, 0.75, 0]} s={[0.6, 0.12, 0.45]} m={mat(C.paper)} />
        <B p={[0, 0.87, 0]} s={[0.62, 0.02, 0.47]} m={glow} shadow={false} />
      </>)
    case 'shelf':
      return (<>
        <B p={[0, 0, 0]} s={[0.9, 1.4, 0.4]} m={mat(C.wood)} />
        {[0.35, 0.75, 1.1].map(y => <B key={y} p={[0, y, 0.05]} s={[0.75, 0.22, 0.32]} m={mat(C.paper)} />)}
      </>)
    case 'monitor': case 'logboard': case 'board':
      return (<>
        <B p={[-0.35, 0, 0]} s={[0.06, 0.8, 0.06]} m={metal} />
        <B p={[0.35, 0, 0]} s={[0.06, 0.8, 0.06]} m={metal} />
        <B p={[0, 0.7, 0]} s={[1.0, 0.65, 0.07]} m={dark} />
        <B p={[0, 0.75, 0.04]} s={[0.9, 0.55, 0.01]} m={kind === 'board' ? mat('#e9eef2', { glow: 0.25 }) : glow} shadow={false} />
      </>)
    case 'calendar':
      return (<>
        <B p={[0, 0, 0]} s={[0.06, 0.9, 0.06]} m={metal} />
        <B p={[0, 0.85, 0]} s={[1.0, 0.75, 0.06]} m={mat(C.paper)} />
        {Array.from({ length: 12 }, (_, i) => (
          <B key={i} p={[-0.33 + (i % 4) * 0.22, 0.92 + Math.floor(i / 4) * 0.2, 0.035]} s={[0.16, 0.14, 0.01]}
            m={i === 4 || i === 9 ? mat('#ef4444', { glow: 1 }) : i === 7 ? mat('#22c55e', { glow: 1 }) : mat(accent, { glow: 0.5 })} shadow={false} />
        ))}
      </>)
    case 'vault':
      return (<>
        <B p={[0, 0, 0]} s={[0.95, 1.2, 0.85]} m={mat('#3a4150', { metal: 0.8, rough: 0.3 })} />
        <mesh geometry={GEO.cyl} material={glowRoom} position={[0, 0.6, 0.45]} rotation={[Math.PI / 2, 0, 0]} scale={[0.4, 0.06, 0.4]} />
      </>)
    case 'gauge':
      return (<>
        <Cyl p={[0, 0, 0]} r={0.12} h={0.8} m={metal} />
        <mesh geometry={GEO.ring} material={glow} position={[0, 1.15, 0]} scale={0.8} />
        <mesh geometry={GEO.disc} material={dark} position={[0, 1.15, -0.01]} scale={0.8} />
      </>)
    case 'desk':
      return (<>
        <B p={[0, 0.72, 0]} s={[1.6, 0.08, 0.85]} m={mat(C.wood, { rough: 0.5 })} />
        <B p={[-0.7, 0, 0]} s={[0.1, 0.72, 0.75]} m={dark} />
        <B p={[0.7, 0, 0]} s={[0.1, 0.72, 0.75]} m={dark} />
        <B p={[0.3, 0.8, -0.15]} s={[0.5, 0.32, 0.04]} m={glowRoom} />
        <B p={[-0.35, 0.8, 0.1]} s={[0.35, 0.03, 0.45]} m={mat(C.paper)} />
      </>)
    case 'easel':
      return (<>
        <B p={[0, 0, 0]} s={[0.06, 1.1, 0.06]} m={mat(C.wood)} />
        <mesh geometry={GEO.box} material={glow} position={[0, 1.0, 0.05]} rotation={[-0.15, 0, 0]} scale={[0.85, 0.65, 0.04]} castShadow />
      </>)
    case 'antenna_fb': case 'antenna_ig': case 'antenna_tt': case 'antenna_wa':
      return (<>
        <B p={[0, 0, 0]} s={[0.6, 0.6, 0.5]} m={dark} />
        <Cyl p={[0, 0.6, 0]} r={0.04} h={0.7} m={metal} />
        <mesh geometry={GEO.sphere} material={glow} position={[0, 1.38, 0]} scale={0.24} />
        <B p={[0, 0.35, 0.26]} s={[0.4, 0.18, 0.01]} m={glow} shadow={false} />
      </>)
    case 'control':
      return (<>
        {/* Lemari Pengaturan: a dark steel cabinet with a lit control screen (keys · models · gateway) */}
        <B p={[0, 0, 0]} s={[0.9, 1.9, 0.55]} m={mat('#1f2937', { metal: 0.5, rough: 0.35 })} />
        <B p={[0, 1.9, 0]} s={[0.95, 0.05, 0.6]} m={mat(room, { glow: 1.4 })} shadow={false} />
        <B p={[0, 1.05, 0.28]} s={[0.72, 0.62, 0.02]} m={mat('#0b1220', { glow: 0.2 })} shadow={false} />
        {['#fbbf24', '#38bdf8', '#4ade80'].map((c, i) => (
          <group key={c}>
            <B p={[-0.24, 1.45 - i * 0.18, 0.3]} s={[0.08, 0.08, 0.01]} m={mat(c, { glow: 2 })} shadow={false} />
            <B p={[0.07, 1.46 - i * 0.18, 0.3]} s={[0.42, 0.03, 0.01]} m={mat('#e5e7eb', { glow: 0.7 })} shadow={false} />
          </group>
        ))}
        {[0.25, 0.5, 0.75].map(y => <B key={y} p={[0, y, 0.28]} s={[0.78, 0.18, 0.02]} m={mat('#374151', { metal: 0.6, rough: 0.3 })} shadow={false} />)}
        {[0.25, 0.5, 0.75].map(y => <B key={'h' + y} p={[0.3, y + 0.04, 0.3]} s={[0.12, 0.03, 0.02]} m={mat('#9ca3af', { metal: 0.9 })} shadow={false} />)}
        <mesh geometry={GEO.sphere} material={mat('#22c55e', { glow: 2.5 })} position={[0.34, 1.78, 0.29]} scale={0.035} />
      </>)
    case 'radar':
      return <RadarTable accent={accent} />
    case 'pdca':
      return <PdcaWheel accent={accent} />
    default:
      return <B p={[0, 0, 0]} s={[0.8, 0.8, 0.8]} m={metal} />
  }
}

function RadarTable({ accent }: { accent: string }) {
  const sweep = useRef<THREE.Mesh>(null)
  useFrame((_, dt) => { if (sweep.current) sweep.current.rotation.z -= dt * 1.5 })
  return (<>
    <Cyl p={[0, 0, 0]} r={0.45} h={0.75} m={mat(C.dark)} />
    <mesh geometry={GEO.disc} material={mat('#06210f', { glow: 0.4 })} position={[0, 0.76, 0]} rotation={[-Math.PI / 2, 0, 0]} scale={0.85} />
    <mesh geometry={GEO.ring} material={mat(accent, { glow: 1.5 })} position={[0, 0.77, 0]} rotation={[-Math.PI / 2, 0, 0]} scale={0.85} />
    <mesh ref={sweep} geometry={GEO.box} material={mat(accent, { glow: 2 })} position={[0, 0.78, 0]} rotation={[-Math.PI / 2, 0, 0]} scale={[0.02, 0.4, 0.01]} />
  </>)
}

function PdcaWheel({ accent }: { accent: string }) {
  const wheel = useRef<THREE.Group>(null)
  useFrame((_, dt) => { if (wheel.current) wheel.current.rotation.z += dt * 0.6 })
  const q = ['#38bdf8', '#22c55e', '#f59e0b', '#c026d3']
  return (<>
    <Cyl p={[0, 0, 0]} r={0.1} h={0.7} m={mat(C.metal)} />
    <group ref={wheel} position={[0, 1.1, 0]}>
      <mesh geometry={GEO.torus} material={mat(accent, { glow: 1.4 })} />
      {q.map((c, i) => (
        <mesh key={c} geometry={GEO.sphere} material={mat(c, { glow: 1.6 })} scale={0.14}
          position={[Math.cos(i * Math.PI / 2) * 0.4, Math.sin(i * Math.PI / 2) * 0.4, 0]} />
      ))}
    </group>
  </>)
}

function Interactable({ it, room }: { it: Room['interactables'][number]; room: Room }) {
  const [hover, setHover] = useState(false)
  const setDialog = useOffice(s => s.setDialog)
  const addQuest = useOffice(s => s.addQuest)
  const accent = TILESET[TILE_BY_KIND[it.kind]].color
  const clickable = Boolean(it.dialog)

  const onClick = (e: ThreeEvent<MouseEvent>) => {
    e.stopPropagation()
    if (e.delta > 6) return // it was a camera drag
    if (it.dialog) setDialog({ kind: it.dialog as DialogState['kind'], tab: 'api' })
    else addQuest({ text: `${it.label} — belum ada aksi di M0.`, kind: 'info', roomId: room.id })
  }

  return (
    <group position={gridToWorld(it.x, it.y)} scale={hover ? 1.06 : 1}
      onClick={onClick}
      onPointerOver={e => { e.stopPropagation(); setHover(true); document.body.style.cursor = 'pointer' }}
      onPointerOut={() => { setHover(false); document.body.style.cursor = '' }}>
      <PropShape kind={it.kind} accent={accent} room={room.color} />
      {hover && (
        <Html position={[0, 1.9, 0]} center zIndexRange={LABEL_Z} style={{ pointerEvents: 'none' }}>
          <div className="prop-tip">{it.label}{clickable ? <em>klik untuk buka</em> : null}</div>
        </Html>
      )}
      {/* T4 has no room of its own — label the calendar corner explicitly. */}
      {it.kind === 'calendar' && !hover && (
        <Html position={[0, 2.0, 0]} center zIndexRange={LABEL_Z} style={{ pointerEvents: 'none' }}>
          <div className="prop-tip sub">RENCANA TAHUNAN</div>
        </Html>
      )}
    </group>
  )
}

/* ------------------------------------------------------------------ */
/* Agent workstations (desk + monitor + chair)                         */
/* ------------------------------------------------------------------ */

function Workstation({ x, y, color }: { x: number; y: number; color: string }) {
  return (
    <group position={gridToWorld(x, y)}>
      <B p={[0, 0.7, 0]} s={[0.95, 0.06, 0.6]} m={mat(C.wood, { rough: 0.5 })} />
      <B p={[-0.42, 0, 0]} s={[0.06, 0.7, 0.55]} m={mat(C.dark)} />
      <B p={[0.42, 0, 0]} s={[0.06, 0.7, 0.55]} m={mat(C.dark)} />
      <B p={[0, 0.76, -0.15]} s={[0.55, 0.36, 0.04]} m={mat(C.dark)} />
      <B p={[0, 0.79, -0.125]} s={[0.48, 0.29, 0.01]} m={mat(color, { glow: 1.3 })} shadow={false} />
      <B p={[0, 0.76, 0.12]} s={[0.4, 0.02, 0.14]} m={mat(C.metal)} />
    </group>
  )
}

/* ------------------------------------------------------------------ */

export function Rooms3D({ agentColor }: { agentColor: Record<string, string> }) {
  const pending = useOffice(s => s.campaigns.some(c => c.status === 'PAUSED_FOR_HUMAN_VALIDATION'))
  // A room glows while one of its agents is working/thinking.
  const activeRooms = useOffice(s => s.agents
    .filter(a => a.state === 'working' || a.state === 'thinking')
    .map(a => ROOM_FOR_STAGE[a.stage]).join(','))
  return (
    <group>
      {ROOMS.map(r => (
        <group key={r.id}>
          <RoomShell r={r} alert={r.key === 'boss' && pending} active={activeRooms.split(',').includes(String(r.id))} />
          {r.interactables.map(it => <Interactable key={`${it.x},${it.y}`} it={it} room={r} />)}
        </group>
      ))}
      {WORKSTATIONS.map(w => <Workstation key={w.agentId} x={w.x} y={w.y} color={agentColor[w.agentId] ?? '#2dd4bf'} />)}
    </group>
  )
}
