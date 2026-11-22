import { useEffect, useRef, useState } from 'react'
import * as THREE from 'three'
import { Canvas, useFrame, useThree, type ThreeEvent } from '@react-three/fiber'
import { MapControls, Grid, PerformanceMonitor } from '@react-three/drei'
import type { MapControls as MapControlsImpl } from 'three-stdlib'
import { MAP_W, MAP_H, isWalkable } from '@/game/map'
import { useOffice, AGENT_SEEDS } from '@/game/store'
import { aStar } from '@/game/pathfinding'
import { Rooms3D } from './Rooms3D'
import { Agents3D } from './Agents3D'
import { TrayStack, Captions, FxLayer, Decor3D } from './Cues3D'
import { Bloom } from './Bloom'
import { gridToWorld, worldToGrid } from './world'
import { mat, C } from './materials'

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
      <mesh rotation={[-Math.PI / 2, 0, 0]} receiveShadow onClick={onClick} material={mat(C.corridor, { rough: 0.95 })}>
        <planeGeometry args={[MAP_W + 2, MAP_H + 2]} />
      </mesh>
      <Grid position={[0, 0.006, 0]} args={[MAP_W, MAP_H]} cellSize={1} cellThickness={0.5} cellColor="#1c2a3c"
        sectionSize={4} sectionThickness={0.9} sectionColor="#24405a" fadeDistance={120} infiniteGrid={false} />
    </group>
  )
}

function Lights() {
  return (
    <>
      <hemisphereLight args={['#9fc2ff', '#0b0f17', 0.55]} />
      <ambientLight color="#3a4a5a" intensity={0.35} />
      <directionalLight color="#dbe8ff" intensity={1.6} position={[14, 26, 10]} castShadow
        shadow-mapSize={[2048, 2048]} shadow-bias={-0.0005}
        shadow-camera-left={-26} shadow-camera-right={26} shadow-camera-top={18} shadow-camera-bottom={-18}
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
