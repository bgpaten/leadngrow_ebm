import { useOffice } from './store'
import { aStar } from './pathfinding'
import type { Point } from './types'

/**
 * Agent movement engine. Every walk in the office goes through here so two
 * systems never fight over an agent's position. Each agent has a FIFO queue of
 * actions; old pending actions are dropped when the queue gets long so the
 * scene never lags far behind the backend.
 */

const STEP_MS = 100
const MAX_PENDING = 3

type Action = () => Promise<void>
const queues = new Map<string, Action[]>()
const running = new Set<string>()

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

/** Walk an agent tile-by-tile along an A* path. Respects pause and speed. */
export async function walkTo(agentId: string, target: Point): Promise<void> {
  const agent = useOffice.getState().agents.find(a => a.id === agentId)
  if (!agent) return
  const path = aStar(agent.pos, target)
  if (path.length < 2) return
  useOffice.getState().patchAgent(agentId, { walking: true })
  try {
    for (const step of path.slice(1)) {
      while (!useOffice.getState().playing) await sleep(120)
      await sleep(STEP_MS / useOffice.getState().speed)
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

/** Clear queues (used when the demo resets the office). */
export function resetMovement() {
  for (const q of queues.values()) q.length = 0
}
