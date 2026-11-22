import { useRef } from 'react'
import * as THREE from 'three'
import { useFrame, type ThreeEvent } from '@react-three/fiber'
import { Html } from '@react-three/drei'
import { useOffice, AGENT_SEEDS } from '@/game/store'
import { WORKSPOTS } from '@/game/map'
import type { AgentState, Point } from '@/game/types'
import { GEO, mat, C } from './materials'
import { gridToWorld } from './world'
import { LABEL_Z } from './Rooms3D'

const STATE_LABEL: Record<AgentState | 'boss', string> = {
  idle: 'STANDBY', walking: 'TRANSIT', working: 'EXECUTING', thinking: 'THINKING', waiting: 'WAITING', boss: 'BOS',
}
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
  onClick?: () => void
}

/**
 * Low-poly chibi that glides between tiles. The store moves agents one tile
 * at a time; we damp the world position toward the target tile every frame
 * and derive walk animation + heading from the actual motion.
 */
function Figure({ color, target, state, faceDesk, carrying, isBoss, label, walking, tool, speech, onClick }: FigureProps) {
  const root = useRef<THREE.Group>(null)
  const body = useRef<THREE.Group>(null)
  const armL = useRef<THREE.Group>(null)
  const armR = useRef<THREE.Group>(null)
  const legL = useRef<THREE.Group>(null)
  const legR = useRef<THREE.Group>(null)
  const phase = useRef(0)
  const init = useRef(false)

  useFrame((st, dt) => {
    const g = root.current
    if (!g) return
    const [tx, , tz] = gridToWorld(target.x, target.y)
    if (!init.current) { g.position.set(tx, 0, tz); init.current = true }
    const dx = tx - g.position.x, dz = tz - g.position.z
    const dist = Math.hypot(dx, dz)
    const k = 1 - Math.exp(-dt * 10)
    g.position.x += dx * k
    g.position.z += dz * k

    const moving = dist > 0.04
    let heading: number | null = null
    if (moving) heading = Math.atan2(dx, dz)
    else if (faceDesk) heading = Math.PI
    if (heading !== null) {
      let d = heading - g.rotation.y
      d = Math.atan2(Math.sin(d), Math.cos(d))
      g.rotation.y += d * (1 - Math.exp(-dt * 12))
    }

    phase.current += dt * (moving ? 11 : 4)
    const t = st.clock.elapsedTime
    const swing = moving ? Math.sin(phase.current) * 0.7 : 0
    if (legL.current) legL.current.rotation.x = swing
    if (legR.current) legR.current.rotation.x = -swing
    if (armL.current) armL.current.rotation.x = moving ? -swing : state === 'working' ? -1.1 + Math.sin(t * 9) * 0.25 : 0
    if (armR.current) armR.current.rotation.x = moving ? swing : state === 'working' ? -1.1 + Math.cos(t * 9) * 0.25 : carrying ? -0.9 : 0
    if (body.current) {
      body.current.position.y = moving ? Math.abs(Math.sin(phase.current)) * 0.05
        : state === 'thinking' || state === 'waiting' ? Math.sin(t * 2.5) * 0.03 : 0
    }
  })

  const suit = mat(color, { rough: 0.5 })
  const accent = isBoss ? mat('#d9a441', { glow: 0.8, metal: 0.7 }) : mat(color, { glow: 0.6 })
  const skin = mat(C.skin)
  const dark = mat('#1b2130')
  const tagState = isBoss ? 'boss' : walking ? 'walking' : state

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
            <i />{label}<small>{tool && state !== 'idle' && !walking ? tool : STATE_LABEL[tagState]}</small>
          </div>
        </div>
      </Html>
    </group>
  )
}

function AgentFigure({ id }: { id: string }) {
  const agent = useOffice(s => s.agents.find(a => a.id === id))
  const setDialog = useOffice(s => s.setDialog)
  const seed = AGENT_SEEDS.find(s => s.id === id)
  if (!agent || !seed) return null
  const at = (p?: { x: number; y: number }) => !!p && agent.pos.x === p.x && agent.pos.y === p.y
  return (
    <Figure color={seed.color} target={agent.pos} state={agent.state}
      faceDesk={!agent.walking && (at(seed.home) || at(WORKSPOTS[id]))} carrying={Boolean(agent.carrying)}
      label={agent.name} walking={agent.walking} tool={agent.tool} speech={agent.speech} onClick={() => setDialog({ kind: 'character', agentId: id })} />
  )
}

function BossFigure() {
  const boss = useOffice(s => s.boss)
  const walking = useOffice(s => s.bossPath.length > 0)
  return <Figure color="#334155" target={boss} state={walking ? 'walking' : 'idle'} faceDesk={false} carrying={false} isBoss label="Bos" />
}

export function Agents3D() {
  return (
    <group>
      {AGENT_SEEDS.map(s => <AgentFigure key={s.id} id={s.id} />)}
      <BossFigure />
    </group>
  )
}
