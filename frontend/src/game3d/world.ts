import * as THREE from 'three'
import { MAP_W, MAP_H } from '@/game/map'
import type { Point } from '@/game/types'

/**
 * Grid <-> world mapping. One logical tile is one world unit; the map is
 * centred on the origin. The isometric look comes ONLY from the orthographic
 * camera — coordinates are never projected here.
 */
export const OX = -MAP_W / 2
export const OZ = -MAP_H / 2

/** World position of a tile centre. */
export function gridToWorld(x: number, y: number, h = 0): [number, number, number] {
  return [x + 0.5 + OX, h, y + 0.5 + OZ]
}

/** Tile containing a world point (e.g. a raycast hit on the floor). */
export function worldToGrid(p: THREE.Vector3): Point {
  return { x: Math.floor(p.x - OX), y: Math.floor(p.z - OZ) }
}

/** World coordinate of a grid line (tile edge) — used for room rectangles. */
export const edgeX = (gx: number) => gx + OX
export const edgeZ = (gy: number) => gy + OZ

export const hex = (c: string) => new THREE.Color(c)
