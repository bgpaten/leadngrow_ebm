import { useOffice } from './store'
import { aStar } from './pathfinding'
import type { Point } from './types'

/**
 * Agent movement engine. Every walk in the office goes through here so two
 * systems never fight over an agent's position. Each agent has a FIFO queue of
 * actions; old pending actions are dropped when the queue gets long so the
 * scene never lags far behind the backend.
 */

/** ms per tile. Work is brisk; a break is a stroll, so the office shows who is relaxing (M11). */
export const PACE = { kerja: 85, santai: 380 } as const
export type Pace = keyof typeof PACE
const MAX_PENDING = 3

type Action = () => Promise<void>
const queues = new Map<string, Action[]>()
const running = new Set<string>()
const generation = new Map<string, number>()   // bumped by cancel(): a walk in progress stops at the next tile

const sleep = (ms: number) => new Promise(r => setTimeout(r, ms))

export function enqueue(agentId: string, action: Action) {
  const q = queues.get(agentId) ?? []
  q.push(action)
  if (q.length > MAX_PENDING) q.splice(0, q.length - MAX_PENDING)
  queues.set(agentId, q)
  void pump(agentId)
}

async function pump(agentId: string) {
  if (running.has(agentId)) return
  running.add(agentId)
  const q = queues.get(agentId)!
  while (q.length) {
    const next = q.shift()!
    try { await next() } catch (e) { console.warn('[movement]', agentId, e) }
  }
  running.delete(agentId)
}

/** Walk an agent tile-by-tile along an A* path. Respects pause and speed. Default pace = work. */
export async function walkTo(agentId: string, target: Point, pace: Pace = 'kerja'): Promise<void> {
  const agent = useOffice.getState().agents.find(a => a.id === agentId)
  if (!agent) return
  const path = aStar(agent.pos, target)
  if (path.length < 2) return
  const gen = generation.get(agentId) ?? 0
  useOffice.getState().patchAgent(agentId, { walking: true, pace })
  try {
    for (const step of path.slice(1)) {
      while (!useOffice.getState().playing) await sleep(120)
      await sleep(PACE[pace] / useOffice.getState().speed)
      if ((generation.get(agentId) ?? 0) !== gen) return     // interrupted (work arrived): stop where we are
      useOffice.getState().patchAgent(agentId, { pos: step })
    }
  } finally {
    useOffice.getState().patchAgent(agentId, { walking: false })
  }
}

/** Is the agent walking or has walks waiting? */
export const isBusy = (agentId: string) => running.has(agentId) || (queues.get(agentId)?.length ?? 0) > 0

export const setCarrying = (agentId: string, carrying: boolean) =>
  useOffice.getState().patchAgent(agentId, { carrying })

/** Drop everything this agent was about to do and stop its current walk (M11: a break ends when work arrives). */
export function cancel(agentId: string) {
  queues.get(agentId)?.splice(0)
  generation.set(agentId, (generation.get(agentId) ?? 0) + 1)
}

/** Clear queues (used when the demo resets the office). */
export function resetMovement() {
  for (const q of queues.values()) q.length = 0
}
