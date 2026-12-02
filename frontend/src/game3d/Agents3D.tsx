import { useRef } from 'react'
import * as THREE from 'three'
import { useFrame, type ThreeEvent } from '@react-three/fiber'
import { Html } from '@react-three/drei'
import { useOffice, AGENT_SEEDS } from '@/game/store'
import { useBarista, sipping } from '@/game/barista'
import { DrinkGlass } from './Barista3D'
import { WORKSPOTS, BOSS_SEAT, BOSS_DESK, MEETING_BOSS } from '@/game/map'
import type { AgentActivity, AgentState, Point } from '@/game/types'
import { ACTIVITY_LABEL } from '@/game/leisure'
import { STATE_LABEL, toolLabel } from '@/game/labels'
import { GEO, mat, C } from './materials'
import { gridToWorld } from './world'
import { LABEL_Z } from './Rooms3D'

const STATE_COLOR: Record<AgentState | 'boss', string> = {
  idle: '#64748b', walking: '#2dd4bf', working: '#22c55e', thinking: '#a78bfa', waiting: '#f59e0b', boss: '#d9a441',
}

interface FigureProps {
  color: string
  target: Point
  state: AgentState
  /** Face the desk (-z) when working at home. */
  faceDesk: boolean
  carrying: boolean
  isBoss?: boolean
  label: string
  walking?: boolean
  tool?: string | null
  speech?: string
  activity?: AgentActivity | null
  pace?: 'kerja' | 'santai'
  /** Seated at a desk, typing (the Bos behind the Bos desk). */
  desk?: boolean
  /** Café: colour of the drink the robot barista handed over (it stands on the counter between sips). */
  cup?: string
  onClick?: () => void
}

/**
 * Low-poly chibi that glides between tiles. The store moves agents one tile
 * at a time; we damp the world position toward the target tile every frame
 * and derive walk animation + heading from the actual motion.
 */
function Figure({ color, target, state, faceDesk, carrying, isBoss, label, walking, tool, speech, activity, pace, desk, cup, onClick }: FigureProps) {
  const root = useRef<THREE.Group>(null)
  const body = useRef<THREE.Group>(null)
  const armL = useRef<THREE.Group>(null)
  const armR = useRef<THREE.Group>(null)
  const legL = useRef<THREE.Group>(null)
  const legR = useRef<THREE.Group>(null)
  const phase = useRef(0)
  const glass = useRef<THREE.Group>(null)
  const init = useRef(false)

  useFrame((st, dt) => {
    const g = root.current
    if (!g) return
    // seated breaks (sofa, bean bag, bar stool): glide from the tile in front onto the seat itself
    const seat = activity?.arrived && !walking && activity.seat ? activity.seat : null
    const [tx, , tz] = seat ? gridToWorld(seat.x, seat.y) : gridToWorld(target.x, target.y)
    if (!init.current) { g.position.set(tx, 0, tz); init.current = true }
    const dx = tx - g.position.x, dz = tz - g.position.z
    const dist = Math.hypot(dx, dz)
    const relaxed = pace === 'santai'
    const k = 1 - Math.exp(-dt * (relaxed ? 3.2 : 10))     // a stroll glides; a task hurries
    g.position.x += dx * k
    g.position.z += dz * k

    const moving = dist > 0.04
    const play = !moving && activity?.arrived ? activity.kind : null
    let heading: number | null = null
    if (moving) heading = Math.atan2(dx, dz)
    else if (play && activity?.face) {
      const [fx, , fz] = gridToWorld(activity.face.x, activity.face.y)
      heading = Math.atan2(fx - g.position.x, fz - g.position.z)
    } else if (faceDesk) heading = Math.PI
    if (heading !== null) {
      let d = heading - g.rotation.y
      d = Math.atan2(Math.sin(d), Math.cos(d))
      g.rotation.y += d * (1 - Math.exp(-dt * 12))
    }

    phase.current += dt * (moving ? (relaxed ? 5 : 12) : 4)
    const t = st.clock.elapsedTime
    const swing = moving ? Math.sin(phase.current) * (relaxed ? 0.4 : 0.75) : 0
    // poses: walking, working at the desk, and the break activities (M11)
    let lL = swing, lR = -swing, aL = 0, aR = 0, by = 0, lean = 0
    if (moving) { aL = -swing; aR = swing; by = Math.abs(Math.sin(phase.current)) * 0.05 }
    else if (play === 'billiard') {                       // bent over the table, cue stroke every few seconds
      const stroke = Math.max(0, Math.sin(t * 1.6)) ** 6
      lean = 0.28; aL = -1.25; aR = -1.05 - stroke * 0.45
    } else if (play === 'pingpong') {                     // ready stance, fast forehand swings, little hops
      aR = -0.9 + Math.sin(t * 7) * 0.8; aL = -0.4; by = Math.abs(Math.sin(t * 7)) * 0.04; lean = 0.12
    } else if (play === 'cafe') {                         // on a bar stool: waits for the robot barista, then sips
      const sip = Boolean(cup) && sipping(t)
      lL = -1.2; lR = -1.2; by = 0.12; aR = sip ? -2.3 : -0.9; aL = -0.8
    } else if (play === 'sofa') {                         // sitting back
      lL = -1.45; lR = -1.45; by = -0.18; lean = -0.22; aL = -0.25; aR = -0.25
    } else if (play && desk) {                            // at the desk: seated, typing, a glance at the papers now and then
      const glance = Math.sin(t * 0.5) > 0.8
      lL = -1.45; lR = -1.45; by = -0.12; lean = glance ? 0.18 : 0.06
      aL = -1.15 + Math.sin(t * 8) * 0.18; aR = -1.15 + Math.cos(t * 8) * 0.18
    } else if (play === 'meeting') {                      // seated at the Bos table; gestures while speaking
      const talk = speech ? Math.sin(t * 3) * 0.35 : 0
      lL = -1.45; lR = -1.45; by = -0.12; aL = -1.0 + talk; aR = -1.0 - talk * 0.6
    } else if (play === 'chat') {                         // hands talking
      aL = -0.5 + Math.sin(t * 2.2) * 0.35; aR = -0.3 + Math.cos(t * 1.7) * 0.3; by = Math.abs(Math.sin(t * 2.2)) * 0.02
    } else if (state === 'working') {
      aL = -1.1 + Math.sin(t * 9) * 0.25; aR = -1.1 + Math.cos(t * 9) * 0.25
    } else {
      aR = carrying ? -0.9 : 0
      by = state === 'thinking' || state === 'waiting' ? Math.sin(t * 2.5) * 0.03 : 0
    }
    if (legL.current) legL.current.rotation.x = lL
    if (legR.current) legR.current.rotation.x = lR
    if (armL.current) armL.current.rotation.x = aL
    if (armR.current) armR.current.rotation.x = aR
    if (body.current) { body.current.position.y = by; body.current.rotation.x = lean }
    if (glass.current) glass.current.visible = play === 'cafe' && Boolean(cup) && sipping(t)   // picked up only to sip
  })

  const suit = mat(color, { rough: 0.5 })
  const accent = isBoss ? mat('#d9a441', { glow: 0.8, metal: 0.7 }) : mat(color, { glow: 0.6 })
  const skin = mat(C.skin)
  const dark = mat('#1b2130')
  const tagState = isBoss ? 'boss' : walking ? 'walking' : state
  const tagText = tool && state !== 'idle' && !walking ? toolLabel(tool)
    : activity && state === 'idle' ? ACTIVITY_LABEL[activity.kind] : STATE_LABEL[tagState]

  const click = onClick && ((e: ThreeEvent<MouseEvent>) => { e.stopPropagation(); if (e.delta <= 6) onClick() })

  return (
    <group ref={root} onClick={click}
      onPointerOver={onClick && (e => { e.stopPropagation(); document.body.style.cursor = 'pointer' })}
      onPointerOut={onClick && (() => { document.body.style.cursor = '' })}>
      <mesh geometry={GEO.disc} material={mat('#000000', { opacity: 0.3 })} rotation={[-Math.PI / 2, 0, 0]} position={[0, 0.02, 0]} scale={0.7} />
      <mesh geometry={GEO.ring} material={mat(STATE_COLOR[tagState], { glow: 1.5 })} rotation={[-Math.PI / 2, 0, 0]} position={[0, 0.03, 0]} scale={0.75} />
      <group ref={body}>
        {/* legs */}
        <group ref={legL} position={[-0.1, 0.38, 0]}>
          <mesh geometry={GEO.box} material={dark} position={[0, -0.18, 0]} scale={[0.12, 0.36, 0.14]} castShadow />
        </group>
        <group ref={legR} position={[0.1, 0.38, 0]}>
          <mesh geometry={GEO.box} material={dark} position={[0, -0.18, 0]} scale={[0.12, 0.36, 0.14]} castShadow />
        </group>
        {/* torso */}
        <mesh geometry={GEO.box} material={suit} position={[0, 0.62, 0]} scale={[0.42, 0.5, 0.28]} castShadow />
        <mesh geometry={GEO.box} material={accent} position={[0, 0.7, 0.145]} scale={[0.08, 0.3, 0.01]} />
        {/* arms */}
        <group ref={armL} position={[-0.27, 0.84, 0]}>
          <mesh geometry={GEO.box} material={suit} position={[0, -0.2, 0]} scale={[0.1, 0.4, 0.12]} castShadow />
        </group>
        <group ref={armR} position={[0.27, 0.84, 0]}>
          <mesh geometry={GEO.box} material={suit} position={[0, -0.2, 0]} scale={[0.1, 0.4, 0.12]} castShadow />
          {carrying && <mesh geometry={GEO.box} material={mat('#f5c542', { glow: 0.5 })} position={[0, -0.42, 0.12]} scale={[0.26, 0.04, 0.34]} />}
          {activity?.arrived && activity.kind === 'billiard' && <mesh geometry={GEO.box} material={mat('#c8a165')} position={[0, -0.45, 0.55]} rotation={[1.45, 0, 0]} scale={[0.03, 1.3, 0.03]} />}
          {activity?.arrived && activity.kind === 'pingpong' && <mesh geometry={GEO.cyl} material={mat('#c0392b')} position={[0, -0.45, 0.08]} rotation={[Math.PI / 2, 0, 0]} scale={[0.16, 0.03, 0.16]} />}
          {cup && <group ref={glass} position={[0, -0.5, 0.06]} visible={false}><DrinkGlass color={cup} /></group>}
        </group>
        {/* head */}
        <mesh geometry={GEO.sphere} material={skin} position={[0, 1.08, 0]} scale={0.5} castShadow />
        <mesh geometry={GEO.halfSphere} material={accent} position={[0, 1.1, -0.01]} scale={0.53} />
        <mesh geometry={GEO.box} material={mat('#0b1220')} position={[-0.08, 1.08, 0.24]} scale={[0.05, 0.07, 0.02]} />
        <mesh geometry={GEO.box} material={mat('#0b1220')} position={[0.08, 1.08, 0.24]} scale={[0.05, 0.07, 0.02]} />
        {isBoss && <mesh geometry={GEO.cyl} material={mat('#ffd34d', { glow: 1.2, metal: 0.8 })} position={[0, 1.42, 0]} scale={[0.3, 0.12, 0.3]} />}
      </group>
      <Html position={[0, 1.75, 0]} center zIndexRange={LABEL_Z} style={{ pointerEvents: 'none' }}>
        <div className="agent-tag-wrap">
          {speech && <div className="agent-speech">{speech}</div>}
          <div className="agent-tag" style={{ ['--st' as string]: STATE_COLOR[tagState] }}>
            <i />{label}<small>{tagText}</small>
          </div>
        </div>
      </Html>
    </group>
  )
}

function AgentFigure({ id }: { id: string }) {
  const agent = useOffice(s => s.agents.find(a => a.id === id))
  const setDialog = useOffice(s => s.setDialog)
  const cup = useBarista(s => s.served[id])
  const seed = AGENT_SEEDS.find(s => s.id === id)
  if (!agent || !seed) return null
  const at = (p?: { x: number; y: number }) => !!p && agent.pos.x === p.x && agent.pos.y === p.y
  return (
    <Figure color={seed.color} target={agent.pos} state={agent.state}
      faceDesk={!agent.walking && (at(seed.home) || at(WORKSPOTS[id]))} carrying={Boolean(agent.carrying)}
      label={agent.name} walking={agent.walking} tool={agent.tool} speech={agent.speech} activity={agent.activity} pace={agent.pace} cup={cup} onClick={() => setDialog({ kind: 'character', agentId: id })} />
  )
}

/** The Bos: walks where the open panel belongs; behind the Bos desk the Bos sits in the chair and works. */
function BossFigure() {
  const boss = useOffice(s => s.boss)
  const walking = useOffice(s => s.bossPath.length > 0)
  const seated = !walking && boss.x === BOSS_SEAT.x && boss.y === BOSS_SEAT.y
  const chairing = !walking && boss.x === MEETING_BOSS.tile.x && boss.y === MEETING_BOSS.tile.y
  const sit: AgentActivity | null = seated
    ? { kind: 'meeting', face: { x: BOSS_DESK.x, y: BOSS_DESK.y + 2 }, seat: { x: BOSS_SEAT.x, y: BOSS_SEAT.y - 0.05 }, until: 0, arrived: true }
    : chairing    // head of the round table, facing the team
      ? { kind: 'meeting', face: MEETING_BOSS.face, seat: MEETING_BOSS.seat, until: 0, arrived: true }
      : null
  return (<>
    <BossChair />
    <Figure color="#334155" target={boss} state={seated ? 'working' : walking ? 'walking' : 'idle'} faceDesk={false} carrying={false}
      isBoss label="Bos" activity={sit} desk={seated} />
  </>)
}

/** Executive chair behind the Bos desk (high back on the wall side, so the Bos faces the room). */
function BossChair() {
  const [x, , z] = gridToWorld(BOSS_SEAT.x, BOSS_SEAT.y)
  const leather = mat('#1f2937', { rough: 0.45 })
  const metal = mat(C.metal, { metal: 0.7 })
  return (
    <group position={[x, 0, z - 0.1]}>
      <mesh geometry={GEO.cyl} material={metal} position={[0, 0.02, 0]} scale={[0.5, 0.04, 0.5]} />
      <mesh geometry={GEO.cyl} material={metal} position={[0, 0.22, 0]} scale={[0.08, 0.4, 0.08]} />
      <mesh geometry={GEO.box} material={leather} position={[0, 0.44, 0]} scale={[0.55, 0.1, 0.5]} castShadow />
      <mesh geometry={GEO.box} material={leather} position={[0, 0.85, -0.25]} scale={[0.55, 0.8, 0.1]} castShadow />
      <mesh geometry={GEO.box} material={mat('#d9a441', { metal: 0.6 })} position={[0, 1.26, -0.25]} scale={[0.5, 0.04, 0.11]} />
    </group>
  )
}

/** A ping-pong ball flying between two agents who are both at the table. */
function PingPongBall() {
  const ref = useRef<THREE.Mesh>(null)
  const players = useOffice(s => s.agents.filter(a => a.activity?.kind === 'pingpong' && a.activity.arrived && !a.walking)
    .map(a => a.pos.x + ',' + a.pos.y).join('|'))
  useFrame(st => {
    const m = ref.current
    if (!m) return
    const ps = players.split('|').filter(Boolean).map(p => p.split(',').map(Number))
    m.visible = ps.length === 2
    if (ps.length !== 2) return
    const [a, b] = ps.map(([x, y]) => gridToWorld(x, y))
    const t = (st.clock.elapsedTime * 0.9) % 2
    const k = t < 1 ? t : 2 - t                     // there and back
    m.position.set(a[0] + (b[0] - a[0]) * k, 0.95 + Math.sin(k * Math.PI) * 0.45, a[2] + (b[2] - a[2]) * k)
  })
  return <mesh ref={ref} geometry={GEO.sphere} material={mat('#f5c542', { glow: 0.8 })} scale={0.12} visible={false} />
}

export function Agents3D() {
  return (
    <group>
      {AGENT_SEEDS.map(s => <AgentFigure key={s.id} id={s.id} />)}
      <BossFigure />
      <PingPongBall />
    </group>
  )
}
