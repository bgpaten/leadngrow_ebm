import { useEffect, useRef, useState } from 'react'
import * as THREE from 'three'
import { Canvas, useFrame, useThree, type ThreeEvent } from '@react-three/fiber'
import { MapControls, Grid, PerformanceMonitor } from '@react-three/drei'
import type { MapControls as MapControlsImpl } from 'three-stdlib'
import { MAP_W, MAP_H, CORRIDORS, isWalkable } from '@/game/map'
import { useOffice, AGENT_SEEDS } from '@/game/store'
import { aStar } from '@/game/pathfinding'
import { Rooms3D } from './Rooms3D'
import { Agents3D } from './Agents3D'
import { TrayStack, Captions, FxLayer, Decor3D } from './Cues3D'
import { Barista3D } from './Barista3D'
import { Bloom } from './Bloom'
import { gridToWorld, worldToGrid } from './world'
import { GEO, mat } from './materials'
import { B } from './Rooms3D'

const AGENT_COLOR = Object.fromEntries(AGENT_SEEDS.map(s => [s.id, s.color]))
const CAM_OFFSET = new THREE.Vector3(30, 30, 30) // classic isometric diagonal

/** Fit the whole office into the viewport whenever the canvas is resized. */
function FitZoom() {
  const { size, camera } = useThree()
  const reset = useOffice(s => s.cameraReset)
  useEffect(() => {
    const cam = camera as THREE.OrthographicCamera
    // Iso footprint of a W x H map: width ~ (W+H)/√2, height ~ (W+H)/√2 * sin(35°)+walls
    const span = (MAP_W + MAP_H) / Math.SQRT2
    cam.zoom = Math.min(size.width / (span * 1.04), size.height / (span * 0.62))
    cam.updateProjectionMatrix()
  }, [size.width, size.height, camera, reset])
  return null
}

/**
 * Camera director: glide to `cameraFocus` (teleports, roster clicks), follow
 * the Bos when `followBoss` is on, snap back to the default view on reset.
 */
function CameraRig() {
  const controls = useThree(s => s.controls) as MapControlsImpl | null
  const camera = useThree(s => s.camera)
  const goal = useRef<THREE.Vector3 | null>(null)

  useEffect(() => useOffice.subscribe((s, prev) => {
    if (s.cameraFocus && s.cameraFocus !== prev.cameraFocus) {
      goal.current = new THREE.Vector3(...gridToWorld(s.cameraFocus.x, s.cameraFocus.y))
    }
    if (s.cameraReset !== prev.cameraReset && controls) {
      goal.current = null
      controls.target.set(0, 0, 0)
      camera.position.copy(CAM_OFFSET)
      controls.update()
    }
  }), [controls, camera])

  // Grabbing the camera by hand turns follow mode off.
  useEffect(() => {
    if (!controls) return
    const stop = () => { if (useOffice.getState().followBoss) useOffice.setState({ followBoss: false }) }
    controls.addEventListener('start', stop)
    return () => controls.removeEventListener('start', stop)
  }, [controls])

  useFrame((_, dt) => {
    if (!controls) return
    const s = useOffice.getState()
    if (s.followBoss) goal.current = new THREE.Vector3(...gridToWorld(s.boss.x, s.boss.y))
    if (!goal.current) return
    const step = goal.current.clone().sub(controls.target).multiplyScalar(1 - Math.exp(-dt * 6))
    controls.target.add(step)
    camera.position.add(step)
    controls.update()
    if (!s.followBoss && goal.current.distanceTo(controls.target) < 0.02) goal.current = null
  })
  return null
}

/**
 * M12 · The building: one floor slab with polished-concrete corridors, an outer wall with windows on the far
 * sides (north & west) and a low parapet on the near sides, plus entrance and corridor runners — so the rooms
 * read as one office instead of boxes floating in the dark.
 */
function Building() {
  const x0 = -MAP_W / 2 - 0.6, x1 = MAP_W / 2 + 0.6, z0 = -MAP_H / 2 - 0.6, z1 = MAP_H / 2 + 0.6
  const W = x1 - x0, D = z1 - z0
  const wall = mat('#aab4c3', { rough: 0.9 })
  const glass = mat('#7dd3fc', { glow: 0.35, opacity: 0.55, rough: 0.05 })
  const frame = mat('#334155', { metal: 0.6 })
  const windows = (n: number, len: number) => Array.from({ length: n }, (_, i) => -len / 2 + (i + 0.5) * (len / n))
  return (
    <group>
      {/* slab edge */}
      <mesh geometry={GEO.box} material={mat('#1b2029')} position={[0, -0.16, 0]} scale={[W + 0.4, 0.3, D + 0.4]} receiveShadow />
      {/* north wall with windows */}
      <group position={[0, 0, z0]}>
        <B p={[0, 0, 0]} s={[W, 2.6, 0.25]} m={wall} />
        {windows(14, W - 2).map(x => (
          <group key={x}>
            <B p={[x, 0.9, 0.13]} s={[1.9, 1.3, 0.04]} m={glass} shadow={false} />
            <B p={[x, 0.85, 0.14]} s={[2.0, 0.06, 0.06]} m={frame} shadow={false} />
            <B p={[x, 2.2, 0.14]} s={[2.0, 0.06, 0.06]} m={frame} shadow={false} />
          </group>
        ))}
      </group>
      {/* west wall with windows */}
      <group position={[x0, 0, 0]}>
        <B p={[0, 0, 0]} s={[0.25, 2.6, D]} m={wall} />
        {windows(10, D - 2).map(z => (
          <group key={z}>
            <B p={[0.13, 0.9, z]} s={[0.04, 1.3, 1.9]} m={glass} shadow={false} />
            <B p={[0.14, 0.85, z]} s={[0.06, 0.06, 2.0]} m={frame} shadow={false} />
            <B p={[0.14, 2.2, z]} s={[0.06, 0.06, 2.0]} m={frame} shadow={false} />
          </group>
        ))}
      </group>
      {/* near sides: low parapet + glass rail, so the camera sees in */}
      <B p={[0, 0, z1]} s={[W, 0.35, 0.25]} m={wall} />
      <B p={[x1, 0, 0]} s={[0.25, 0.35, D]} m={wall} />
      <B p={[0, 0.35, z1]} s={[W, 0.5, 0.05]} m={mat('#7dd3fc', { opacity: 0.15 })} shadow={false} />
      <B p={[x1, 0.35, 0]} s={[0.05, 0.5, D]} m={mat('#7dd3fc', { opacity: 0.15 })} shadow={false} />
      {/* corridor runners between the room rows and down the passages (map.ts CORRIDORS) */}
      {CORRIDORS.map((c, i) => (
        <mesh key={i} geometry={GEO.box} material={mat('#3b4452', { rough: 1 })}
          position={[c.x + c.w / 2 - MAP_W / 2, 0.008, c.y + c.h / 2 - MAP_H / 2]}
          scale={[c.w - (c.w > 2 ? 0.4 : 0.8), 0.01, c.h - (c.h > 2 ? 0.4 : 0.8)]} receiveShadow />
      ))}
    </group>
  )
}

/** Corridor floor: the click target for walking. */
function Floor() {
  const onClick = (e: ThreeEvent<MouseEvent>) => {
    if (e.delta > 6) return // camera drag, not a click
    const cell = worldToGrid(e.point)
    if (cell.x < 0 || cell.y < 0 || cell.x >= MAP_W || cell.y >= MAP_H) return
    const s = useOffice.getState()
    const path = aStar(s.boss, cell)
    if (path.length > 1) s.setBossPath(path.slice(1))
    else if (!isWalkable(cell.x, cell.y)) s.addTerminal(`tile ${cell.x},${cell.y} tidak bisa dilalui`, 'warn')
  }
  return (
    <group>
      <mesh rotation={[-Math.PI / 2, 0, 0]} receiveShadow onClick={onClick} material={mat('#2a313c', { rough: 0.6, metal: 0.1 })}>
        <planeGeometry args={[MAP_W + 1.2, MAP_H + 1.2]} />
      </mesh>
      {/* floor tiles: faint, like polished concrete slabs */}
      <Grid position={[0, 0.006, 0]} args={[MAP_W, MAP_H]} cellSize={2} cellThickness={0.4} cellColor="#323a46"
        sectionSize={2} sectionThickness={0.4} sectionColor="#323a46" fadeDistance={200} infiniteGrid={false} />
      <Building />
    </group>
  )
}

function Lights() {
  return (
    <>
      <hemisphereLight args={['#e0ecff', '#1a1f28', 0.85]} />
      <ambientLight color="#8090a4" intensity={0.45} />
      <directionalLight color="#fff4e0" intensity={1.7} position={[14, 26, 10]} castShadow
        shadow-mapSize={[2048, 2048]} shadow-bias={-0.0005}
        shadow-camera-left={-30} shadow-camera-right={30} shadow-camera-top={26} shadow-camera-bottom={-26}
        shadow-camera-near={1} shadow-camera-far={80} />
    </>
  )
}

export function Scene3D() {
  const bloom = useOffice(s => s.bloom)
  const [dpr, setDpr] = useState(1.5)
  return (
    <Canvas orthographic shadows="percentage" dpr={dpr}
      camera={{ position: CAM_OFFSET.toArray(), zoom: 18, near: 0.1, far: 500 }}
      gl={{ antialias: true }}
      onPointerMissed={() => { document.body.style.cursor = '' }}
      style={{ width: '100%', height: '100%', display: 'block', background: '#0b0f17' }}>
      <FitZoom />
      <Lights />
      <Floor />
      <PerformanceMonitor bounds={() => [45, 60]} flipflops={3}
        onDecline={() => {
          setDpr(1)
          if (useOffice.getState().bloom) {
            useOffice.setState({ bloom: false })
            useOffice.getState().addTerminal('FPS turun — efek glow dimatikan otomatis', 'warn')
          }
        }} />
      <Rooms3D agentColor={AGENT_COLOR} />
      <Decor3D />
      <Barista3D />
      <TrayStack />
      <Captions />
      <FxLayer />
      <Agents3D />
      {bloom && <Bloom />}
      <MapControls makeDefault enableDamping dampingFactor={0.12} screenSpacePanning={false}
        minZoom={8} maxZoom={90} minPolarAngle={0.35} maxPolarAngle={1.15} />
      <CameraRig />
    </Canvas>
  )
}
