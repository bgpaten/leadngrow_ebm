import * as THREE from 'three'

/**
 * Shared geometry + material cache. Every mesh in the office reuses these, so
 * re-renders (agents move every ~120 ms) never allocate GPU resources.
 */
export const GEO = {
  box: new THREE.BoxGeometry(1, 1, 1),
  cyl: new THREE.CylinderGeometry(0.5, 0.5, 1, 20),
  sphere: new THREE.SphereGeometry(0.5, 16, 12),
  halfSphere: new THREE.SphereGeometry(0.5, 16, 8, 0, Math.PI * 2, 0, Math.PI / 2),
  disc: new THREE.CircleGeometry(0.5, 32),
  ring: new THREE.RingGeometry(0.38, 0.5, 48),
  torus: new THREE.TorusGeometry(0.4, 0.06, 8, 40),
}

const cache = new Map<string, THREE.MeshStandardMaterial>()

interface MatOpts { glow?: number; opacity?: number; metal?: number; rough?: number }

/** Cached standard material. `glow` > 0 makes it emissive in its own colour. */
export function mat(color: string, o: MatOpts = {}): THREE.MeshStandardMaterial {
  const key = `${color}|${o.glow ?? 0}|${o.opacity ?? 1}|${o.metal ?? 0.2}|${o.rough ?? 0.7}`
  let m = cache.get(key)
  if (!m) {
    m = new THREE.MeshStandardMaterial({
      color,
      roughness: o.rough ?? 0.7,
      metalness: o.metal ?? 0.2,
      emissive: o.glow ? new THREE.Color(color) : new THREE.Color(0x000000),
      emissiveIntensity: o.glow ?? 0,
      transparent: (o.opacity ?? 1) < 1,
      opacity: o.opacity ?? 1,
    })
    cache.set(key, m)
  }
  return m
}

export const C = {
  floor: '#0d1520',
  corridor: '#0f1a27',
  wall: '#1a2433',
  wallTop: '#24324a',
  dark: '#151c28',
  metal: '#2b3546',
  wood: '#3a2c24',
  paper: '#dfe7ee',
  skin: '#f1cfb8',
}
