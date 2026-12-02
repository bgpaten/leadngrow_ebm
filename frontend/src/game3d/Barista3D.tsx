import { useRef, useState } from 'react'
import * as THREE from 'three'
import { useFrame } from '@react-three/fiber'
import { useOffice } from '@/game/store'
import { useBarista, DRINK_COLORS, sipping } from '@/game/barista'
import { DECOR } from '@/game/map'
import { GEO, mat } from './materials'
import { gridToWorld } from './world'

/**
 * Robot barista behind the café counter: a sleek white humanoid with a black glossy face. When an agent sits down at
 * the bar it walks to the espresso machine, brews (≈4 s), walks to that stool and hands the cup over the counter, then
 * stands still. With nobody at the café it simply stands still.
 */

type Mode = 'idle' | 'toMachine' | 'brew' | 'toGuest' | 'hand'

const WALK = 1.1          // world units per second at 1x
const BREW_S = 4
const HAND_S = 1.6

export function Barista3D() {
  const bar = DECOR.find(d => d.kind === 'cafe')
  // agents seated at the bar: "id:seatX" list — re-renders only when someone arrives or leaves
  const guests = useOffice(s => s.agents
    .filter(a => a.activity?.kind === 'cafe' && a.activity.arrived && a.activity.seat)
    .map(a => `${a.id}:${a.activity!.seat!.x}`).join(','))
  const root = useRef<THREE.Group>(null)
  const armL = useRef<THREE.Group>(null)
  const armR = useRef<THREE.Group>(null)
  const foreR = useRef<THREE.Group>(null)
  const head = useRef<THREE.Group>(null)
  const legL = useRef<THREE.Group>(null)
  const legR = useRef<THREE.Group>(null)
  const cup = useRef<THREE.Group>(null)
  const st = useRef<{ mode: Mode; guest: string | null; goal: number; t: number; walk: number; color: string }>({ mode: 'idle', guest: null, goal: 0, t: 0, walk: 0, color: DRINK_COLORS[0] })
  const [orderColor, setOrderColor] = useState(DRINK_COLORS[0])      // the drink being made (re-renders once per order)
  const served = useBarista(s => s.served)

  // world coordinates along the counter
  const w = bar?.w ?? 7
  const midTile = bar ? bar.x + (w - 1) / 2 : 0
  const [homeX, , barZ] = bar ? gridToWorld(midTile, bar.y) : [0, 0, 0]
  const z = barZ + 0.4                               // the aisle between the back bar and the front counter
  const machines = [midTile - 1.6, midTile + 1.2].map(tx => gridToWorld(tx, bar?.y ?? 0)[0])
  const xMin = gridToWorld((bar?.x ?? 0) + 0.2, 0)[0], xMax = gridToWorld((bar?.x ?? 0) + w - 1.2, 0)[0]

  useFrame((_, rawDt) => {
    const g = root.current
    if (!g || !bar) return
    const office = useOffice.getState()
    const dt = office.playing ? Math.min(rawDt, 0.1) * office.speed : 0
    const s = st.current
    const present = new Map(guests ? guests.split(',').map(p => { const [id, x] = p.split(':'); return [id, Number(x)] as const }) : [])
    const { served, serve, forget } = useBarista.getState()
    const gone = Object.keys(served).filter(id => !present.has(id))
    if (gone.length) forget(gone)                       // left the café: next visit is a new order
    if (s.guest && !present.has(s.guest)) { s.guest = null; s.mode = 'idle' }   // the guest left before the drink

    // next order
    if (s.mode === 'idle') {
      const next = [...present.keys()].find(id => !served[id])
      if (next) {
        const gx = gridToWorld(present.get(next)!, 0)[0]
        s.guest = next
        s.color = DRINK_COLORS[Math.floor(Math.random() * DRINK_COLORS.length)]
        setOrderColor(s.color)
        s.goal = machines.reduce((a, b) => (Math.abs(b - gx) < Math.abs(a - gx) ? b : a))
        s.mode = 'toMachine'
      }
    }
    if (s.mode === 'toGuest' && s.guest) s.goal = THREE.MathUtils.clamp(gridToWorld(present.get(s.guest)!, 0)[0], xMin, xMax)

    // walk along the aisle
    let facing = 0                                        // 0 = towards the guests, π = towards the back bar
    let moving = false
    if (s.mode === 'toMachine' || s.mode === 'toGuest') {
      const d = s.goal - g.position.x
      const step = Math.sign(d) * Math.min(Math.abs(d), WALK * dt)
      g.position.x += step
      moving = Math.abs(d) > 0.02
      facing = Math.abs(d) > 0.02 ? (d > 0 ? Math.PI / 2 : -Math.PI / 2) : (s.mode === 'toMachine' ? Math.PI : 0)
      if (!moving) { s.mode = s.mode === 'toMachine' ? 'brew' : 'hand'; s.t = 0 }
    } else if (s.mode === 'brew') {
      facing = Math.PI
      s.t += dt
      if (s.t > BREW_S) { s.mode = 'toGuest'; s.t = 0 }
    } else if (s.mode === 'hand') {
      s.t += dt
      if (s.t > HAND_S * 0.65 && s.guest && !served[s.guest]) serve(s.guest, s.color)
      if (s.t > HAND_S) { s.mode = 'idle'; s.guest = null }
    }
    let d = facing - g.rotation.y
    d = Math.atan2(Math.sin(d), Math.cos(d))
    g.rotation.y += d * (1 - Math.exp(-rawDt * 8))

    // pose
    s.walk += moving ? dt * 7 : 0
    const sw = moving ? Math.sin(s.walk) * 0.45 : 0
    const brewing = s.mode === 'brew'
    const handing = s.mode === 'hand'
    const t = s.t
    if (legL.current) legL.current.rotation.x = sw
    if (legR.current) legR.current.rotation.x = -sw
    if (armL.current) armL.current.rotation.x = brewing ? -1.2 + Math.sin(t * 6) * 0.2 : moving ? -sw * 0.6 : 0
    if (armR.current) armR.current.rotation.x = brewing ? -1.0 + Math.cos(t * 5) * 0.25
      : handing ? -1.45 * Math.min(1, t / (HAND_S * 0.4)) * (t > HAND_S * 0.75 ? Math.max(0, 1 - (t - HAND_S * 0.75) / (HAND_S * 0.25)) : 1)
      : (s.mode === 'toGuest' ? -0.6 : moving ? sw * 0.6 : 0)
    if (foreR.current) foreR.current.rotation.x = s.mode === 'toGuest' ? -0.9 : 0
    if (head.current) head.current.rotation.y = brewing ? Math.sin(t * 1.3) * 0.15 : 0
    if (cup.current) cup.current.visible = (s.mode === 'brew' && t > BREW_S * 0.6) || s.mode === 'toGuest' || (handing && t <= HAND_S * 0.65)
  })

  if (!bar) return null
  const glasses = guests ? guests.split(',').map(p => p.split(':')).filter(([id]) => served[id]) : []
  const shell = mat('#f4f5f7', { rough: 0.25, metal: 0.15 })
  const joint = mat('#16181d', { rough: 0.35, metal: 0.4 })
  const visor = mat('#05070a', { rough: 0.05, metal: 0.6 })
  return (<>
    {glasses.map(([id, x]) => <CounterGlass key={id} x={gridToWorld(Number(x), 0)[0]} z={barZ + 1.12} color={served[id]} />)}
    <group ref={root} position={[homeX, 0, z]}>
      <mesh geometry={GEO.disc} material={mat('#000000', { opacity: 0.25 })} rotation={[-Math.PI / 2, 0, 0]} position={[0, 0.02, 0]} scale={0.6} />
      {/* legs */}
      {[[-0.11, legL], [0.11, legR]].map(([x, ref]) => (
        <group key={x as number} ref={ref as React.RefObject<THREE.Group>} position={[x as number, 0.82, 0]}>
          <mesh geometry={GEO.box} material={shell} position={[0, -0.2, 0]} scale={[0.15, 0.38, 0.17]} castShadow />
          <mesh geometry={GEO.sphere} material={joint} position={[0, -0.42, 0]} scale={0.13} />
          <mesh geometry={GEO.box} material={shell} position={[0, -0.6, 0]} scale={[0.12, 0.34, 0.14]} castShadow />
          <mesh geometry={GEO.box} material={joint} position={[0, -0.8, 0.04]} scale={[0.13, 0.05, 0.24]} />
        </group>
      ))}
      {/* pelvis, waist, chest */}
      <mesh geometry={GEO.box} material={joint} position={[0, 0.86, 0]} scale={[0.34, 0.14, 0.2]} />
      <mesh geometry={GEO.cyl} material={joint} position={[0, 0.98, 0]} scale={[0.2, 0.14, 0.16]} />
      <mesh geometry={GEO.box} material={shell} position={[0, 1.2, 0]} scale={[0.42, 0.34, 0.24]} castShadow />
      <mesh geometry={GEO.sphere} material={shell} position={[0, 1.22, 0.06]} scale={[0.4, 0.3, 0.2]} />
      <mesh geometry={GEO.box} material={joint} position={[0, 1.1, 0.125]} scale={[0.26, 0.015, 0.01]} />
      {/* arms (shoulder pivots) */}
      <group ref={armL} position={[-0.27, 1.32, 0]}>
        <mesh geometry={GEO.sphere} material={joint} scale={0.13} />
        <mesh geometry={GEO.box} material={shell} position={[0, -0.16, 0]} scale={[0.1, 0.28, 0.11]} castShadow />
        <mesh geometry={GEO.sphere} material={joint} position={[0, -0.32, 0]} scale={0.09} />
        <mesh geometry={GEO.box} material={shell} position={[0, -0.46, 0]} scale={[0.085, 0.24, 0.095]} />
        <mesh geometry={GEO.box} material={joint} position={[0, -0.62, 0]} scale={[0.08, 0.1, 0.06]} />
      </group>
      <group ref={armR} position={[0.27, 1.32, 0]}>
        <mesh geometry={GEO.sphere} material={joint} scale={0.13} />
        <mesh geometry={GEO.box} material={shell} position={[0, -0.16, 0]} scale={[0.1, 0.28, 0.11]} castShadow />
        <mesh geometry={GEO.sphere} material={joint} position={[0, -0.32, 0]} scale={0.09} />
        <group ref={foreR} position={[0, -0.32, 0]}>
          <mesh geometry={GEO.box} material={shell} position={[0, -0.14, 0]} scale={[0.085, 0.24, 0.095]} />
          <mesh geometry={GEO.box} material={joint} position={[0, -0.3, 0]} scale={[0.08, 0.1, 0.06]} />
          {/* the drink being served */}
          <group ref={cup} position={[0, -0.42, 0.07]} visible={false}><DrinkGlass color={orderColor} /></group>
        </group>
      </group>
      {/* neck + head: white helmet, black glossy face */}
      <mesh geometry={GEO.cyl} material={joint} position={[0, 1.42, 0]} scale={[0.1, 0.1, 0.1]} />
      <group ref={head} position={[0, 1.6, 0]}>
        <mesh geometry={GEO.sphere} material={shell} scale={[0.27, 0.32, 0.29]} castShadow />
        <mesh geometry={GEO.sphere} material={visor} position={[0, -0.01, 0.045]} scale={[0.24, 0.26, 0.22]} />
      </group>
    </group>
  </>)
}

/** A glass with a coloured drink and a straw (base at y = 0). */
export function DrinkGlass({ color }: { color: string }) {
  return (<>
    <mesh geometry={GEO.cyl} material={mat('#e0f2fe', { opacity: 0.35, rough: 0.05 })} position={[0, 0.08, 0]} scale={[0.15, 0.16, 0.15]} />
    <mesh geometry={GEO.cyl} material={mat(color, { glow: 0.15 })} position={[0, 0.06, 0]} scale={[0.125, 0.11, 0.125]} />
    <mesh geometry={GEO.cyl} material={mat('#f8fafc')} position={[0.025, 0.16, 0]} rotation={[0, 0, -0.25]} scale={[0.015, 0.14, 0.015]} />
  </>)
}

/** The served drink standing on the counter in front of the guest — gone while the guest lifts it for a sip. */
function CounterGlass({ x, z, color }: { x: number; z: number; color: string }) {
  const g = useRef<THREE.Group>(null)
  useFrame(({ clock }) => { if (g.current) g.current.visible = !sipping(clock.elapsedTime) })
  return <group ref={g} position={[x, 1.07, z]}><DrinkGlass color={color} /></group>
}
