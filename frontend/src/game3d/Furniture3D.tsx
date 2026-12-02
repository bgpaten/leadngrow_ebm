import { useRef } from 'react'
import * as THREE from 'three'
import { useFrame } from '@react-three/fiber'
import { GEO, mat, C } from './materials'
import { B, Cyl } from './Rooms3D'

/**
 * M12 · Furniture for a real office: the lounge (café, billiard, ping-pong, TV corner) and the Bos room
 * (bookshelf, meeting table, guest chairs). Every piece is drawn on its own tile footprint: the group origin is the
 * centre of the first tile, x grows east (w tiles), z grows south (h tiles) — the same as map.ts DECOR.
 */

const centre = (w: number, h: number): [number, number, number] => [(w - 1) / 2, 0, (h - 1) / 2]

/* ------------------------------------------------------------------ games */

export function Billiard({ w, h, color }: { w: number; h: number; color: string }) {
  const felt = mat(color, { rough: 0.95 })
  const rail = mat('#5a3a22', { rough: 0.45 })
  const balls = ['#f5c542', '#e05c5c', '#3b82f6', '#a855f7', '#22c55e', '#f97316', '#111827']
  const L = w - 0.35, D = h - 0.6                       // playing surface (long side east-west)
  return (
    <group position={centre(w, h)}>
      {[[-L / 2 + 0.3, -D / 2 + 0.2], [L / 2 - 0.3, -D / 2 + 0.2], [-L / 2 + 0.3, D / 2 - 0.2], [L / 2 - 0.3, D / 2 - 0.2]].map(([x, z], i) => (
        <B key={i} p={[x, 0, z]} s={[0.22, 0.66, 0.22]} m={rail} />
      ))}
      <B p={[0, 0.66, 0]} s={[L, 0.14, D]} m={rail} />
      <B p={[0, 0.8, 0]} s={[L - 0.3, 0.03, D - 0.3]} m={felt} shadow={false} />
      {[-1, 1].map(sd => (
        <group key={sd}>
          <B p={[sd * (L / 2 - 0.08), 0.8, 0]} s={[0.16, 0.1, D]} m={rail} />
          <B p={[0, 0.8, sd * (D / 2 - 0.08)]} s={[L, 0.1, 0.16]} m={rail} />
        </group>
      ))}
      {/* pockets */}
      {[-1, 0, 1].flatMap(px => [-1, 1].map(pz => (
        <mesh key={`${px}${pz}`} geometry={GEO.cyl} material={mat('#0b0f17')} position={[px * (L / 2 - 0.2), 0.83, pz * (D / 2 - 0.2)]} scale={[0.14, 0.01, 0.14]} />
      )))}
      {/* racked triangle + cue ball */}
      {balls.map((c, i) => {
        const row = i < 1 ? 0 : i < 3 ? 1 : i < 6 ? 2 : 3
        const k = i - [0, 1, 3, 6][row]
        return <mesh key={c} geometry={GEO.sphere} material={mat(c, { rough: 0.3 })} castShadow
          position={[-0.9 - row * 0.15, 0.89, (k - row / 2) * 0.16]} scale={0.14} />
      })}
      <mesh geometry={GEO.sphere} material={mat('#ffffff', { rough: 0.25 })} position={[0.9, 0.89, 0]} scale={0.14} castShadow />
      {/* low pendant lamp over the table */}
      <B p={[0, 2.35, 0]} s={[L * 0.7, 0.08, 0.32]} m={mat('#1f2937')} shadow={false} />
      <B p={[0, 2.3, 0]} s={[L * 0.66, 0.03, 0.26]} m={mat('#fef3c7', { glow: 1.4 })} shadow={false} />
      {[-1, 1].map(s => <B key={s} p={[s * L * 0.3, 2.43, 0]} s={[0.02, 0.5, 0.02]} m={mat(C.metal)} shadow={false} />)}
    </group>
  )
}

export function PingPong({ w, h, color }: { w: number; h: number; color: string }) {
  const top = mat(color, { rough: 0.55 })
  const white = mat('#f1f5f9', { glow: 0.15 })
  const L = w - 0.5, D = h - 0.9                        // long side east-west, players stand at the ends
  return (
    <group position={centre(w, h)}>
      {[[-L / 2 + 0.35, -D / 2 + 0.2], [L / 2 - 0.35, -D / 2 + 0.2], [-L / 2 + 0.35, D / 2 - 0.2], [L / 2 - 0.35, D / 2 - 0.2]].map(([x, z], i) => (
        <B key={i} p={[x, 0, z]} s={[0.08, 0.72, 0.08]} m={mat(C.metal)} />
      ))}
      <B p={[0, 0.72, 0]} s={[L, 0.05, D]} m={top} />
      {/* white edge lines + centre line running along the table */}
      {[-1, 1].map(s => <B key={s} p={[0, 0.775, s * (D / 2 - 0.03)]} s={[L, 0.004, 0.04]} m={white} shadow={false} />)}
      {[-1, 1].map(s => <B key={s} p={[s * (L / 2 - 0.03), 0.775, 0]} s={[0.04, 0.004, D]} m={white} shadow={false} />)}
      <B p={[0, 0.775, 0]} s={[L, 0.004, 0.02]} m={white} shadow={false} />
      {/* the net: across the middle of the table (north–south), low and horizontal on the table top */}
      <B p={[0, 0.775, 0]} s={[0.03, 0.16, D + 0.12]} m={mat('#e2e8f0', { opacity: 0.6 })} shadow={false} />
      <B p={[0, 0.935, 0]} s={[0.04, 0.025, D + 0.12]} m={mat('#ffffff')} shadow={false} />
      {[-1, 1].map(s => <B key={s} p={[0, 0.72, s * (D / 2 + 0.06)]} s={[0.05, 0.24, 0.05]} m={mat(C.metal)} shadow={false} />)}
    </group>
  )
}

/* ------------------------------------------------------------------ café */

function PendantLamp({ p, c = '#fde68a' }: { p: [number, number, number]; c?: string }) {
  return (<>
    <B p={[p[0], p[1] + 0.3, p[2]]} s={[0.02, 0.7, 0.02]} m={mat('#111827')} shadow={false} />
    <mesh geometry={GEO.halfSphere} material={mat('#1f2937', { metal: 0.6 })} position={[p[0], p[1] + 0.3, p[2]]} rotation={[Math.PI, 0, 0]} scale={0.34} />
    <mesh geometry={GEO.sphere} material={mat(c, { glow: 2.2 })} position={[p[0], p[1] + 0.22, p[2]]} scale={0.14} />
  </>)
}

/** A proper coffee bar: back shelf with lit bottles & cups, neon sign, espresso machines, pastry case, menu
 *  boards, wooden counter with a marble top, pendant lamps, and a plant at each end. */
export function Cafe({ w, color }: { w: number; h: number; color: string }) {
  const wood = mat(color, { rough: 0.55 })
  const marble = mat('#e7e5e4', { rough: 0.25, metal: 0.05 })
  const W = w - 0.1
  const bottles = ['#f59e0b', '#22c55e', '#ef4444', '#38bdf8', '#a855f7', '#fbbf24']
  return (
    <group position={[(w - 1) / 2, 0, 0]}>
      {/* back bar (row 0) */}
      <B p={[0, 0, -0.2]} s={[W, 0.9, 0.5]} m={mat('#3f2a1a')} />
      <B p={[0, 0.9, -0.2]} s={[W, 0.05, 0.52]} m={marble} />
      {[1.35, 1.8].map(y => <B key={y} p={[0, y, -0.38]} s={[W - 0.4, 0.05, 0.28]} m={mat('#6b4423')} shadow={false} />)}
      {Array.from({ length: 12 }, (_, i) => (
        <Cyl key={i} p={[-W / 2 + 0.5 + i * ((W - 1) / 11), i % 2 ? 1.85 : 1.4, -0.38]} r={0.05} h={0.26}
          m={mat(bottles[i % bottles.length], { glow: 0.7, opacity: 0.85 })} />
      ))}
      <B p={[0, 1.3, -0.47]} s={[W - 0.3, 0.9, 0.04]} m={mat('#1c1917')} shadow={false} />
      {/* neon sign + menu boards */}
      <B p={[0, 2.45, -0.45]} s={[2.8, 0.42, 0.06]} m={mat('#1c1917')} shadow={false} />
      <B p={[0, 2.55, -0.41]} s={[2.4, 0.08, 0.02]} m={mat('#fb7185', { glow: 2.4 })} shadow={false} />
      <B p={[0, 2.42, -0.41]} s={[1.6, 0.05, 0.02]} m={mat('#fde68a', { glow: 2 })} shadow={false} />
      {[-1, 1].map(s => (
        <group key={s}>
          <B p={[s * (W / 2 - 0.9), 2.05, -0.45]} s={[1.2, 0.75, 0.05]} m={mat('#111827')} shadow={false} />
          {[0, 1, 2, 3].map(i => <B key={i} p={[s * (W / 2 - 0.9), 2.3 - i * 0.16, -0.42]} s={[0.9 - (i % 2) * 0.25, 0.03, 0.01]} m={mat('#e5e7eb', { glow: 0.6 })} shadow={false} />)}
        </group>
      ))}
      {/* espresso machines on the back bar */}
      {[-1.6, 1.2].map((x, i) => (
        <group key={i} position={[x, 0.95, -0.2]}>
          <B p={[0, 0, 0]} s={[0.8, 0.5, 0.42]} m={mat('#9ca3af', { metal: 0.85, rough: 0.2 })} />
          <B p={[0, 0.5, 0]} s={[0.7, 0.06, 0.36]} m={mat('#111827')} />
          <B p={[0, 0.3, 0.22]} s={[0.5, 0.08, 0.02]} m={mat('#38bdf8', { glow: 1.6 })} shadow={false} />
          {[-0.2, 0.2].map(dx => <Cyl key={dx} p={[dx, -0.02, 0.22]} r={0.05} h={0.08} m={mat('#f8fafc')} />)}
        </group>
      ))}
      {/* front counter (row 1): wood panels with a lit kick strip and a marble top */}
      <B p={[0, 0, 1]} s={[W, 1.0, 0.6]} m={wood} />
      {Array.from({ length: Math.floor(W) }, (_, i) => (
        <B key={i} p={[-W / 2 + 0.5 + i, 0.15, 1.31]} s={[0.04, 0.75, 0.02]} m={mat('#3f2a1a')} shadow={false} />
      ))}
      <B p={[0, 0.04, 1.31]} s={[W, 0.05, 0.02]} m={mat('#f59e0b', { glow: 1.6 })} shadow={false} />
      <B p={[0, 1.0, 1.05]} s={[W + 0.1, 0.07, 0.8]} m={marble} />
      {/* pastry display case */}
      <group position={[W / 2 - 1.3, 1.07, 0.98]}>
        <B p={[0, 0, 0]} s={[1.4, 0.42, 0.55]} m={mat('#bae6fd', { opacity: 0.25, rough: 0.05 })} />
        {['#f59e0b', '#fbbf24', '#b45309', '#fde68a', '#d97706'].map((c, i) => (
          <mesh key={i} geometry={GEO.sphere} material={mat(c)} position={[-0.5 + i * 0.25, 0.1, (i % 2) * 0.1 - 0.05]} scale={[0.18, 0.1, 0.18]} />
        ))}
        <B p={[0, 0.42, 0]} s={[1.4, 0.03, 0.55]} m={mat('#f59e0b', { glow: 0.8 })} shadow={false} />
      </group>
      {/* cups & register on the counter */}
      {[-2.4, -2.1, -1.8].map(x => <Cyl key={x} p={[x, 1.07, 1.1]} r={0.07} h={0.12} m={mat('#f8fafc')} />)}
      <B p={[-0.5, 1.07, 1.05]} s={[0.4, 0.25, 0.3]} m={mat('#111827')} />
      <B p={[-0.5, 1.3, 1.0]} s={[0.32, 0.18, 0.02]} m={mat('#22c55e', { glow: 1.2 })} shadow={false} />
      {/* pendant lamps over the counter */}
      {[-2.2, -0.7, 0.8, 2.3].map(x => <PendantLamp key={x} p={[x, 2.1, 1.05]} />)}
    </group>
  )
}

export function Stool() {
  return (<>
    <Cyl p={[0, 0, 0]} r={0.2} h={0.03} m={mat(C.metal, { metal: 0.7 })} />
    <Cyl p={[0, 0, 0]} r={0.04} h={0.62} m={mat(C.metal, { metal: 0.7 })} />
    <mesh geometry={GEO.torus} material={mat(C.metal, { metal: 0.7 })} position={[0, 0.3, 0]} rotation={[Math.PI / 2, 0, 0]} scale={0.42} />
    <Cyl p={[0, 0.62, 0]} r={0.21} h={0.08} m={mat('#b91c1c', { rough: 0.6 })} />
  </>)
}

export function CafeTable() {
  const chair = (x: number, z: number, ry: number) => (
    <group position={[x, 0, z]} rotation={[0, ry, 0]}>
      <B p={[0, 0.42, 0]} s={[0.36, 0.05, 0.36]} m={mat('#a16207')} />
      <B p={[0, 0.47, -0.16]} s={[0.36, 0.4, 0.04]} m={mat('#a16207')} />
      {[[-0.15, -0.15], [0.15, -0.15], [-0.15, 0.15], [0.15, 0.15]].map(([a, b], i) => <B key={i} p={[a, 0, b]} s={[0.03, 0.42, 0.03]} m={mat(C.metal)} />)}
    </group>
  )
  return (<>
    <Cyl p={[0, 0, 0]} r={0.06} h={0.72} m={mat(C.metal, { metal: 0.7 })} />
    <Cyl p={[0, 0.72, 0]} r={0.36} h={0.04} m={mat('#e7e5e4', { rough: 0.3 })} />
    <Cyl p={[0.08, 0.76, 0.05]} r={0.06} h={0.1} m={mat('#f8fafc')} />
    <mesh geometry={GEO.sphere} material={mat('#f472b6', { glow: 0.4 })} position={[-0.1, 0.83, -0.05]} scale={0.1} />
    {chair(-0.55, 0, Math.PI / 2)}
    {chair(0.55, 0, -Math.PI / 2)}
  </>)
}

/* ------------------------------------------------------------------ TV corner */

export function Tv({ w }: { w: number }) {
  const screen = useRef<THREE.MeshStandardMaterial>(null)
  useFrame(({ clock }) => {           // a gently changing picture
    if (!screen.current) return
    const t = clock.elapsedTime * 0.25
    screen.current.emissive.setHSL((t % 1), 0.55, 0.45)
  })
  return (
    <group position={[(w - 1) / 2, 0, 0]}>
      <B p={[0, 0, -0.15]} s={[w - 0.6, 0.55, 0.45]} m={mat('#292524')} />
      <B p={[0, 0.55, -0.15]} s={[w - 0.5, 0.04, 0.47]} m={mat('#57534e')} />
      <B p={[0, 0.95, -0.38]} s={[3.2, 1.6, 0.08]} m={mat('#0a0a0a', { metal: 0.4, rough: 0.2 })} />
      <mesh geometry={GEO.box} position={[0, 1.75, -0.33]} scale={[3.0, 1.42, 0.01]}>
        <meshStandardMaterial ref={screen} color="#111827" emissive="#3b82f6" emissiveIntensity={0.9} />
      </mesh>
      {[-1, 1].map(s => <B key={s} p={[s * 2.0, 0.59, -0.2]} s={[0.3, 0.7, 0.3]} m={mat('#1c1917')} />)}
      {[-1, 1].map(s => <Cyl key={s} p={[s * 2.0, 1.29, -0.2]} r={0.1} h={0.06} m={mat('#f59e0b', { glow: 1 })} />)}
    </group>
  )
}

export function CoffeeTable({ w }: { w: number }) {
  return (
    <group position={[(w - 1) / 2, 0, 0]}>
      <B p={[0, 0, 0]} s={[w - 0.4, 0.32, 0.7]} m={mat('#44403c')} />
      <B p={[0, 0.32, 0]} s={[w - 0.3, 0.05, 0.8]} m={mat('#a8a29e', { rough: 0.3 })} />
      <B p={[-0.5, 0.37, 0.05]} s={[0.5, 0.04, 0.35]} m={mat('#e5e7eb')} />
      <Cyl p={[0.4, 0.37, -0.1]} r={0.06} h={0.1} m={mat('#f8fafc')} />
      <mesh geometry={GEO.sphere} material={mat('#16a34a')} position={[0.9, 0.5, 0.1]} scale={[0.25, 0.2, 0.25]} />
    </group>
  )
}

/** Sofa facing north (backrest on the south side). */
export function Sofa({ w, color = '#475569' }: { w: number; color?: string }) {
  const fabric = mat(color, { rough: 0.95 })
  const W = w - 0.1
  return (
    <group position={[(w - 1) / 2, 0, 0]}>
      <B p={[0, 0.06, 0.05]} s={[W, 0.34, 0.85]} m={fabric} />
      <B p={[0, 0.4, 0.33]} s={[W, 0.5, 0.22]} m={fabric} />
      {[-1, 1].map(s => <B key={s} p={[s * (W / 2 - 0.09), 0.4, 0.05]} s={[0.18, 0.28, 0.85]} m={fabric} />)}
      {Array.from({ length: w }, (_, i) => (
        <B key={i} p={[-W / 2 + 0.5 + i * ((W - 1) / Math.max(1, w - 1)), 0.4, -0.02]} s={[W / w - 0.08, 0.1, 0.62]} m={mat('#64748b', { rough: 0.95 })} />
      ))}
      <B p={[-W / 2 + 0.45, 0.5, 0.2]} s={[0.35, 0.3, 0.12]} m={mat('#f59e0b', { rough: 0.9 })} />
      {[-1, 1].flatMap(s => [-1, 1].map(t => <B key={`${s}${t}`} p={[s * (W / 2 - 0.1), 0, t * 0.35]} s={[0.06, 0.06, 0.06]} m={mat('#111827')} />))}
    </group>
  )
}

export function Beanbag({ color = '#7c3aed' }: { color?: string }) {
  return <mesh geometry={GEO.sphere} material={mat(color, { rough: 1 })} position={[0, 0.22, 0]} scale={[0.75, 0.45, 0.75]} castShadow receiveShadow />
}

/* ------------------------------------------------------------------ Bos room */

export function Bookshelf() {
  const books = ['#b91c1c', '#1d4ed8', '#15803d', '#a16207', '#6d28d9', '#0f766e', '#be185d']
  return (<>
    <B p={[0, 0, -0.1]} s={[0.95, 1.9, 0.38]} m={mat('#4a3424')} />
    {[0.25, 0.7, 1.15, 1.6].map((y, r) => (
      <group key={y}>
        <B p={[0, y, 0.0]} s={[0.85, 0.03, 0.32]} m={mat('#6b4c35')} />
        {Array.from({ length: 6 }, (_, i) => (
          <B key={i} p={[-0.34 + i * 0.13, y + 0.03, 0.02]} s={[0.09, 0.28 + ((i + r) % 3) * 0.04, 0.24]} m={mat(books[(i + r) % books.length])} />
        ))}
      </group>
    ))}
  </>)
}

export function MeetingTable({ w }: { w: number }) {
  const chair = (x: number, z: number, ry: number) => (
    <group key={`${x}${z}`} position={[x, 0, z]} rotation={[0, ry, 0]}>
      <Cyl p={[0, 0, 0]} r={0.04} h={0.42} m={mat(C.metal)} />
      <B p={[0, 0.42, 0]} s={[0.42, 0.07, 0.42]} m={mat('#1f2937')} />
      <B p={[0, 0.49, -0.19]} s={[0.42, 0.45, 0.05]} m={mat('#1f2937')} />
    </group>
  )
  return (
    <group position={[(w - 1) / 2, 0, 0]}>
      {[-1, 1].map(s => <B key={s} p={[s * (w / 2 - 0.5), 0, 0]} s={[0.08, 0.72, 0.5]} m={mat(C.metal, { metal: 0.6 })} />)}
      <B p={[0, 0.72, 0]} s={[w - 0.3, 0.06, 0.95]} m={mat('#e7e5e4', { rough: 0.3 })} />
      <B p={[-0.4, 0.78, 0.1]} s={[0.5, 0.02, 0.35]} m={mat(C.paper)} />
      <B p={[0.5, 0.78, -0.1]} s={[0.4, 0.25, 0.02]} m={mat('#0ea5e9', { glow: 0.8 })} />
      {[-0.8, 0, 0.8].map(x => chair(x, -0.75, 0))}
      {[-0.8, 0, 0.8].map(x => chair(x, 0.75, Math.PI))}
    </group>
  )
}

export function Armchair() {
  const leather = mat('#7f1d1d', { rough: 0.5 })
  return (<>
    <B p={[0, 0.05, 0]} s={[0.75, 0.38, 0.7]} m={leather} />
    <B p={[0, 0.43, -0.28]} s={[0.75, 0.5, 0.15]} m={leather} />
    {[-1, 1].map(s => <B key={s} p={[s * 0.32, 0.43, 0]} s={[0.12, 0.22, 0.7]} m={leather} />)}
  </>)
}

export function Cooler() {
  return (<>
    <B p={[0, 0, 0]} s={[0.5, 0.95, 0.5]} m={mat('#e2e8f0')} />
    <B p={[0, 0.55, 0.26]} s={[0.3, 0.12, 0.02]} m={mat('#38bdf8', { glow: 0.8 })} shadow={false} />
    <Cyl p={[0, 0.95, 0]} r={0.19} h={0.55} m={mat('#7dd3fc', { opacity: 0.55, glow: 0.3 })} />
    <Cyl p={[0.38, 0, 0]} r={0.13} h={0.4} m={mat('#334155')} />
  </>)
}

/* ------------------------------------------------------------------ Ruang Rapat */

function MeetingChair({ ry = 0 }: { ry?: number }) {
  return (
    <group rotation={[0, ry, 0]}>
      <Cyl p={[0, 0, 0]} r={0.2} h={0.03} m={mat(C.metal, { metal: 0.7 })} />
      <Cyl p={[0, 0, 0]} r={0.035} h={0.42} m={mat(C.metal, { metal: 0.7 })} />
      <B p={[0, 0.42, 0]} s={[0.44, 0.08, 0.44]} m={mat('#1e3a5f', { rough: 0.8 })} />
      <B p={[0, 0.5, -0.2]} s={[0.44, 0.5, 0.06]} m={mat('#1e3a5f', { rough: 0.8 })} />
    </group>
  )
}

/** Round table for 12 (the chairs are drawn here, on the same circle the seats in game/leisure.ts use). */
export function RoundTable({ w, h, seats = 12, radius = 2.15, bossIndex = -1 }: { w: number; h: number; seats?: number; radius?: number; bossIndex?: number }) {
  const [cx, , cz] = [(w - 1) / 2, 0, (h - 1) / 2]
  return (
    <group position={[cx, 0, cz]}>
      <Cyl p={[0, 0, 0]} r={0.55} h={0.05} m={mat(C.metal, { metal: 0.7 })} />
      <Cyl p={[0, 0, 0]} r={0.18} h={0.72} m={mat(C.metal, { metal: 0.7 })} />
      <Cyl p={[0, 0.72, 0]} r={1.45} h={0.07} m={mat('#d6d3d1', { rough: 0.25 })} />
      <mesh geometry={GEO.torus} material={mat('#78716c', { metal: 0.4 })} position={[0, 0.76, 0]} rotation={[Math.PI / 2, 0, 0]} scale={3.6} />
      {/* conference speaker + notes in the middle */}
      <Cyl p={[0, 0.79, 0]} r={0.2} h={0.05} m={mat('#111827')} />
      <Cyl p={[0, 0.84, 0]} r={0.06} h={0.02} m={mat('#38bdf8', { glow: 1.6 })} />
      {Array.from({ length: seats }, (_, i) => {
        const a = (i / seats) * Math.PI * 2
        return (
          <group key={i} position={[Math.cos(a) * radius, 0, Math.sin(a) * radius]}>
            {i === bossIndex ? <BossMeetingChair ry={Math.PI / 2 - a + Math.PI} /> : <MeetingChair ry={Math.PI / 2 - a + Math.PI} />}
            <B p={[-Math.cos(a) * 0.75, 0.79, -Math.sin(a) * 0.75]} s={[0.26, 0.01, 0.2]} m={mat(C.paper)} shadow={false} />
          </group>
        )
      })}
    </group>
  )
}

/** The Bos chair at the head of the round table: wider, high dark-red leather back, gold trim, gold name plate. */
function BossMeetingChair({ ry = 0 }: { ry?: number }) {
  const leather = mat('#3f1d1d', { rough: 0.45 })
  const gold = mat('#d9a441', { metal: 0.7, rough: 0.3 })
  return (
    <group rotation={[0, ry, 0]}>
      <Cyl p={[0, 0, 0]} r={0.26} h={0.04} m={mat(C.metal, { metal: 0.7 })} />
      <Cyl p={[0, 0, 0]} r={0.045} h={0.44} m={mat(C.metal, { metal: 0.7 })} />
      <B p={[0, 0.44, 0]} s={[0.56, 0.1, 0.52]} m={leather} />
      {[-0.3, 0.3].map(x => <B key={x} p={[x, 0.54, 0.02]} s={[0.07, 0.2, 0.42]} m={leather} />)}
      <B p={[0, 0.52, -0.25]} s={[0.56, 0.9, 0.09]} m={leather} />
      <B p={[0, 1.42, -0.25]} s={[0.6, 0.05, 0.11]} m={gold} />
      <B p={[0, 0.79, 0.62]} s={[0.34, 0.09, 0.05]} m={gold} shadow={false} />
    </group>
  )
}

export function WallChair() {
  return <MeetingChair ry={0} />
}

export function Whiteboard() {
  return (<>
    {[-0.4, 0.4].map(x => <B key={x} p={[x, 0, 0]} s={[0.05, 1.0, 0.05]} m={mat(C.metal)} />)}
    <B p={[0, 0.95, 0]} s={[1.1, 0.8, 0.05]} m={mat('#f8fafc', { glow: 0.15 })} />
    <B p={[-0.2, 1.2, 0.03]} s={[0.5, 0.03, 0.01]} m={mat('#2563eb')} shadow={false} />
    <B p={[0.1, 1.05, 0.03]} s={[0.6, 0.03, 0.01]} m={mat('#16a34a')} shadow={false} />
    <B p={[-0.1, 0.9, 0.03]} s={[0.4, 0.03, 0.01]} m={mat('#dc2626')} shadow={false} />
  </>)
}

/** Low cabinet for the Bos room: files, a lamp and a small plant. */
export function Credenza({ w }: { w: number }) {
  return (
    <group position={[(w - 1) / 2, 0, 0]}>
      <B p={[0, 0, 0]} s={[w - 0.3, 0.75, 0.55]} m={mat('#3f2a1a', { rough: 0.5 })} />
      {Array.from({ length: w }, (_, i) => <B key={i} p={[-((w - 0.3) / 2) + 0.5 + i * ((w - 1.3) / Math.max(1, w - 1)), 0.1, 0.28]}
        s={[0.7, 0.5, 0.02]} m={mat('#5b3b24')} shadow={false} />)}
      <B p={[-0.6, 0.75, 0]} s={[0.5, 0.28, 0.3]} m={mat('#e5e7eb')} />
      <Cyl p={[0.5, 0.75, 0]} r={0.08} h={0.4} m={mat(C.metal)} />
      <mesh geometry={GEO.halfSphere} material={mat('#fde68a', { glow: 1 })} position={[0.5, 1.2, 0]} rotation={[Math.PI, 0, 0]} scale={0.3} />
      <mesh geometry={GEO.sphere} material={mat('#16a34a')} position={[1.0, 0.95, 0]} scale={[0.3, 0.35, 0.3]} />
    </group>
  )
}

/** Wall display for office rooms (Bos dashboard, radar dashboards, presentation screen): low cabinet + flat screen. */
export function Display({ w, color = '#38bdf8' }: { w: number; color?: string }) {
  return (
    <group position={[(w - 1) / 2, 0, 0]}>
      <B p={[0, 0, -0.15]} s={[w - 0.4, 0.5, 0.4]} m={mat('#1f2937', { rough: 0.6 })} />
      <B p={[0, 0.5, -0.15]} s={[w - 0.3, 0.03, 0.42]} m={mat('#475569', { metal: 0.4 })} />
      <B p={[0, 0.85, -0.38]} s={[w - 0.7, 1.15, 0.07]} m={mat('#0a0a0a', { metal: 0.4, rough: 0.2 })} />
      <B p={[0, 0.92, -0.34]} s={[w - 0.85, 1.0, 0.01]} m={mat(color, { glow: 0.9 })} shadow={false} />
      {[0, 1, 2].map(i => (
        <B key={i} p={[-(w - 1.3) / 2 + i * ((w - 1.3) / 2), 1.1 - i * 0.12, -0.33]} s={[(w - 1.3) / 3, 0.05 + i * 0.03, 0.005]}
          m={mat('#f8fafc', { glow: 0.6 })} shadow={false} />
      ))}
    </group>
  )
}
