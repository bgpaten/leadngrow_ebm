import { useOffice, AGENT_SEEDS } from './store'
import { AGENT_FOR_STAGE, ROOM_FOR_STAGE, TRAY, WORKSPOTS, getRoom, BOSS_START } from './map'
import { enqueue, setCarrying, walkTo } from './movement'
import type { Campaign, CampaignStatus, Point } from './types'

/**
 * Turns campaign/agent state changes into physical activity in the office.
 * Works the same in mock and bridge mode because it only watches the store:
 *
 *  - agent becomes `working`       -> walks to its workspot (scanner, board, gauge...)
 *  - campaign stage p -> n         -> agent(p) carries the folder to room(n), then goes home
 *  - stage 5 -> 6                  -> Kalkulus drops the folder on the Bos tray
 *  - leaving stage 6 (approve/revise) -> agent(n) fetches the folder from the tray
 *  - REJECTED at 5                 -> folder goes back to the strategy room, red stamp
 *  - DONE                          -> Pemantau brings the PDCA report back to the archive
 */

const home = (agentId: string): Point => AGENT_SEEDS.find(a => a.id === agentId)?.home ?? BOSS_START
const dropPoint = (stage: number): Point => stage === 6 ? TRAY : getRoom(ROOM_FOR_STAGE[stage] ?? 1).stand

function carry(agentId: string, to: Point) {
  enqueue(agentId, async () => {
    setCarrying(agentId, true)
    await walkTo(agentId, to)
    setCarrying(agentId, false)
    await walkTo(agentId, home(agentId))
  })
}

function fetchFromTray(agentId: string) {
  enqueue(agentId, async () => {
    await walkTo(agentId, TRAY)
    setCarrying(agentId, true)
    await walkTo(agentId, WORKSPOTS[agentId] ?? home(agentId))
    setCarrying(agentId, false)
  })
}

function onTransition(c: Campaign, from: number, to: number) {
  if (from === 6) {
    const fetcher = AGENT_FOR_STAGE[to]
    if (fetcher) fetchFromTray(fetcher)
    return
  }
  const courier = AGENT_FOR_STAGE[from]
  if (courier) carry(courier, dropPoint(to))
}

function onStatus(c: Campaign, from: CampaignStatus, to: CampaignStatus) {
  const s = useOffice.getState()
  switch (to) {
    case 'APPROVED':
      s.addFx({ kind: 'approve', roomId: 6, text: 'DISETUJUI' })
      break
    case 'REVISION':
      s.addFx({ kind: 'revise', roomId: 6, text: 'REVISI' })
      break
    case 'REJECTED':
      if (from === 'PAUSED_FOR_HUMAN_VALIDATION') s.addFx({ kind: 'reject', roomId: 6, text: 'DITOLAK' })
      else {
        s.addFx({ kind: 'reject', roomId: ROOM_FOR_STAGE[c.stage] ?? 4, text: 'DITOLAK' })
        const owner = AGENT_FOR_STAGE[c.stage]
        if (owner) carry(owner, dropPoint(3)) // "kembali ke Ruang Strategi"
      }
      break
    case 'DONE':
      s.addFx({ kind: 'done', roomId: 9, text: 'SELESAI' })
      carry('pemantau', dropPoint(1)) // PDCA report loops back to stage 1
      break
  }
}

export function startChoreography(): () => void {
  const seen = new Map<string, { stage: number; status: CampaignStatus }>()
  for (const c of useOffice.getState().campaigns) seen.set(c.id, { stage: c.stage, status: c.status })

  return useOffice.subscribe((s, prev) => {
    if (s.campaigns !== prev.campaigns) {
      // A snapshot (reconnect) replaces the list: remember it without replaying history.
      const isSnapshot = s.campaigns.length > 0 && prev.campaigns.length === 0 && seen.size === 0
      for (const c of s.campaigns) {
        const old = seen.get(c.id)
        seen.set(c.id, { stage: c.stage, status: c.status })
        if (!old || isSnapshot) continue
        if (old.stage !== c.stage) onTransition(c, old.stage, c.stage)
        if (old.status !== c.status) onStatus(c, old.status, c.status)
      }
      if (s.campaigns.length === 0) seen.clear()
    }
    if (s.agents !== prev.agents) {
      for (const a of s.agents) {
        const was = prev.agents.find(p => p.id === a.id)
        if (a.state === 'working' && was?.state !== 'working') {
          const spot = WORKSPOTS[a.id]
          if (spot) enqueue(a.id, () => walkTo(a.id, spot))
        }
      }
    }
  })
}
