import { Html } from '@react-three/drei'
import { useOffice } from '@/game/store'
import { DECOR, ROOMS, getRoom, propOf, type Room } from '@/game/map'
import type { Campaign } from '@/game/types'
import { GEO, mat, C } from './materials'
import { gridToWorld, edgeX, edgeZ } from './world'
import { B, Cyl, LABEL_Z } from './Rooms3D'

/* ------------------------------------------------------------------ */
/* Folders waiting on the Bos tray (stage 6)                           */
/* ------------------------------------------------------------------ */

export function TrayStack() {
  const waiting = useOffice(s => s.campaigns.filter(c => c.status === 'PAUSED_FOR_HUMAN_VALIDATION').length)
  if (!waiting) return null
  const tray = getRoom(6).interactables.find(i => i.kind === 'inbox') ?? propOf('inbox')
  const [x, , z] = gridToWorld(tray.x, tray.y)
  return (
    <group position={[x, 0.89, z]}>
      {Array.from({ length: Math.min(waiting, 8) }, (_, i) => (
        <B key={i} p={[(i % 2) * 0.04 - 0.02, i * 0.05, (i % 3) * 0.03 - 0.03]} s={[0.42, 0.04, 0.32]}
          m={mat('#f5c542', { glow: 0.6 })} shadow={false} />
      ))}
      <Html position={[0, 0.25 + Math.min(waiting, 8) * 0.05, 0]} center zIndexRange={LABEL_Z} style={{ pointerEvents: 'none' }}>
        <div className="tray-badge">{waiting} menunggu TTD</div>
      </Html>
    </group>
  )
}

/* ------------------------------------------------------------------ */
/* Live captions on room props: the office's "monitors"                */
/* ------------------------------------------------------------------ */

function latest<T>(campaigns: Campaign[], pick: (c: Campaign) => T | undefined | null): { c: Campaign; v: T } | null {
  for (let i = campaigns.length - 1; i >= 0; i--) {
    const v = pick(campaigns[i])
    if (v !== undefined && v !== null) return { c: campaigns[i], v }
  }
  return null
}

function Screen({ at, title, children }: { at: { x: number; y: number }; title: string; children: React.ReactNode }) {
  const [x, , z] = gridToWorld(at.x, at.y, 0)
  return (
    <Html position={[x, 2.15, z]} center zIndexRange={LABEL_Z} style={{ pointerEvents: 'none' }}>
      <div className="prop-screen"><em>{title}</em>{children}</div>
    </Html>
  )
}

export function Captions() {
  const campaigns = useOffice(s => s.campaigns)
  const strategy = latest(campaigns, c => c.strategy?.headline)
  const schedule = latest(campaigns, c => c.schedule)
  const margin = latest(campaigns, c => (c.stage >= 5 && c.netMarginPct > 0 ? c.netMarginPct : null))
  const pdca = latest(campaigns, c => c.pdca?.overall_achievement_pct)
  return (
    <>
      {strategy && <Screen at={propOf('board')} title="STRATEGI">{strategy.v}</Screen>}
      {schedule && <Screen at={propOf('calendar')} title="JADWAL">{schedule.v.start} → {schedule.v.end}</Screen>}
      {margin && <Screen at={propOf('gauge')} title="NET MARGIN">
        <b className={margin.v >= 20 ? 'ok' : 'bad'}>{margin.v}%</b> · diskon {margin.c.discountPct}%</Screen>}
      {pdca && <Screen at={propOf('radar')} title="PDCA">
        <b className={pdca.v >= 90 ? 'ok' : 'bad'}>{pdca.v}%</b>{pdca.c.pdca?.demo ? ' · demo' : ''}</Screen>}
    </>
  )
}

/* ------------------------------------------------------------------ */
/* Stamps / banners (store.fx)                                         */
/* ------------------------------------------------------------------ */

export function FxLayer() {
  const fx = useOffice(s => s.fx)
  return (
    <>
      {fx.map(f => {
        const r = getRoom(f.roomId)
        const [x, , z] = gridToWorld(r.x + r.w / 2, r.y + r.h / 2)
        return (
          <Html key={f.id} position={[x, 2.4, z]} center zIndexRange={LABEL_Z} style={{ pointerEvents: 'none' }}>
            <div className={`fx-stamp ${f.kind}`}>{f.text}</div>
          </Html>
        )
      })}
    </>
  )
}

/* ------------------------------------------------------------------ */
/* Decor: plants, sofa, rugs, water cooler + wall pieces               */
/* ------------------------------------------------------------------ */

function Plant() {
  return (<>
    <Cyl p={[0, 0, 0]} r={0.2} h={0.32} m={mat('#5b4636')} />
    <mesh geometry={GEO.sphere} material={mat('#2f8f57', { rough: 0.9 })} position={[0, 0.62, 0]} scale={[0.6, 0.7, 0.6]} castShadow />
    <mesh geometry={GEO.sphere} material={mat('#3fae68', { rough: 0.9 })} position={[0.12, 0.88, 0.05]} scale={[0.35, 0.4, 0.35]} castShadow />
  </>)
}

function Sofa({ w }: { w: number }) {
  const cushion = mat('#4b3a5e', { rough: 0.9 })
  return (
    <group position={[(w - 1) / 2, 0, 0]}>
      <B p={[0, 0, 0]} s={[w * 0.95, 0.38, 0.8]} m={cushion} />
      <B p={[0, 0.38, 0.3]} s={[w * 0.95, 0.45, 0.2]} m={cushion} />
      <B p={[-(w * 0.95) / 2 + 0.08, 0.38, 0]} s={[0.16, 0.22, 0.8]} m={cushion} />
      <B p={[(w * 0.95) / 2 - 0.08, 0.38, 0]} s={[0.16, 0.22, 0.8]} m={cushion} />
    </group>
  )
}

function Cooler() {
  return (<>
    <B p={[0, 0, 0]} s={[0.45, 0.9, 0.45]} m={mat('#d7dee6')} />
    <Cyl p={[0, 0.9, 0]} r={0.17} h={0.45} m={mat('#7cc7ff', { opacity: 0.6, glow: 0.3 })} />
  </>)
}

export function Decor3D() {
  return (
    <>
      {DECOR.map((d, i) => {
        if (d.kind === 'rug') {
          const [x, , z] = gridToWorld(d.x, d.y)
          const w = d.w ?? 1, h = d.h ?? 1
          return <mesh key={i} geometry={GEO.box} material={mat(d.color ?? '#334155', { opacity: 0.35, rough: 1 })}
            position={[x - 0.5 + w / 2, 0.025, z - 0.5 + h / 2]} scale={[w - 0.1, 0.01, h - 0.1]} receiveShadow />
        }
        return (
          <group key={i} position={gridToWorld(d.x, d.y)}>
            {d.kind === 'plant' && <Plant />}
            {d.kind === 'sofa' && <Sofa w={d.w ?? 2} />}
            {d.kind === 'cooler' && <Cooler />}
          </group>
        )
      })}
      {ROOMS.map(r => <WallPiece key={r.id} r={r} />)}
    </>
  )
}

/** One accent per room, mounted on the back wall. */
function WallPiece({ r }: { r: Room }) {
  const z = edgeZ(r.y) + 0.6
  const x = (fx: number) => edgeX(r.x) + fx
  switch (r.key) {
    case 'intel': // big trend wall screen
      return (<>
        <B p={[x(r.w / 2), 0.55, z - 0.05]} s={[3.2, 0.85, 0.05]} m={mat(C.dark)} shadow={false} />
        <B p={[x(r.w / 2), 0.6, z - 0.02]} s={[3.0, 0.72, 0.01]} m={mat('#38bdf8', { glow: 1.1 })} shadow={false} />
      </>)
    case 'broadcast': // ON AIR sign
      return <B p={[x(r.w / 2 + 2), 1.05, z - 0.05]} s={[1.0, 0.32, 0.05]} m={mat('#ef4444', { glow: 2.4 })} shadow={false} />
    case 'finance': // ticker strip
      return <B p={[x(r.w / 2), 1.15, z - 0.04]} s={[r.w - 2, 0.12, 0.03]} m={mat('#d9a441', { glow: 1.6 })} shadow={false} />
    case 'warroom': // status lights
      return (<>{['#22c55e', '#f59e0b', '#38bdf8', '#c026d3'].map((c, i) => (
        <B key={c} p={[x(6 + i * 1.2), 0.9, z - 0.04]} s={[0.9, 0.55, 0.03]} m={mat(c, { glow: 1.2 })} shadow={false} />
      ))}</>)
    default:
      return null
  }
}
