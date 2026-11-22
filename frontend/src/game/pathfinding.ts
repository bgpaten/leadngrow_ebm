import { isWalkable } from './map'
import type { Point } from './types'

// A* on the tile grid (4-directional). Used by agents and the boss avatar.
export function aStar(start: Point, goal: Point): Point[] {
  const key = (p: Point) => `${p.x},${p.y}`
  if (!isWalkable(goal.x, goal.y)) {
    // snap goal to nearest walkable neighbour
    const alt = [ {x:goal.x+1,y:goal.y},{x:goal.x-1,y:goal.y},{x:goal.x,y:goal.y+1},{x:goal.x,y:goal.y-1} ]
      .find(p => isWalkable(p.x, p.y))
    if (!alt) return []
    goal = alt
  }
  const open: Point[] = [start]
  const cameFrom = new Map<string, Point>()
  const g = new Map<string, number>([[key(start), 0]])
  const f = new Map<string, number>([[key(start), heuristic(start, goal)]])
  const seen = new Set<string>()

  while (open.length) {
    open.sort((a, b) => (f.get(key(a)) ?? Infinity) - (f.get(key(b)) ?? Infinity))
    const cur = open.shift()!
    if (cur.x === goal.x && cur.y === goal.y) {
      const path: Point[] = [cur]
      let k = key(cur)
      while (cameFrom.has(k)) {
        const prev = cameFrom.get(k)!
        path.unshift(prev)
        k = key(prev)
      }
      return path
    }
    seen.add(key(cur))
    for (const n of neighbours(cur)) {
      const nk = key(n)
      if (seen.has(nk)) continue
      const tentative = (g.get(key(cur)) ?? Infinity) + 1
      if (tentative < (g.get(nk) ?? Infinity)) {
        cameFrom.set(nk, cur)
        g.set(nk, tentative)
        f.set(nk, tentative + heuristic(n, goal))
        if (!open.some(o => o.x === n.x && o.y === n.y)) open.push(n)
      }
    }
  }
  return []
}

function heuristic(a: Point, b: Point) { return Math.abs(a.x - b.x) + Math.abs(a.y - b.y) }
function neighbours(p: Point): Point[] {
  return [
    { x: p.x + 1, y: p.y }, { x: p.x - 1, y: p.y },
    { x: p.x, y: p.y + 1 }, { x: p.x, y: p.y - 1 },
  ].filter(n => isWalkable(n.x, n.y))
}

export const samePoint = (a: Point, b: Point) => a.x === b.x && a.y === b.y
