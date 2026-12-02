import { useOffice, AGENT_SEEDS } from './store'
import { AGENT_FOR_STAGE, ROOM_FOR_STAGE, TRAY, WORKSPOTS, getRoom, BOSS_START } from './map'
import { enqueue, isBusy, setCarrying, walkTo } from './movement'
import { interrupt } from './leisure'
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
  interrupt(agentId)                      // M11: a folder to carry ends any break
  enqueue(agentId, async () => {
    setCarrying(agentId, true)
    await walkTo(agentId, to)
    setCarrying(agentId, false)
    await walkTo(agentId, home(agentId))
  })
}

function fetchFromTray(agentId: string) {
  interrupt(agentId)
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

/** An agent needs data from the archive: Data (the archivist) brings the folder to its desk; when Data is busy,
 *  the agent walks to the archive and back itself. */
function fetchFromArchive(agentId: string, what: string) {
  const s = useOffice.getState()
  const shelf = getRoom(1).stand
  const desk = WORKSPOTS[agentId] ?? home(agentId)
  const name = AGENT_SEEDS.find(a => a.id === agentId)?.name ?? agentId
  const data = s.agents.find(a => a.id === 'data')
  if (agentId !== 'data' && data && data.state === 'idle' && (!isBusy('data') || data.activity)) {
    interrupt('data')                     // Data leaves the billiard table to bring the folder
    s.patchAgent('data', { speech: `Mengantar ${what} ke ${name}`, speechStatus: true })
    enqueue('data', async () => {
      await walkTo('data', shelf)
      setCarrying('data', true)
      await walkTo('data', desk)
      setCarrying('data', false)
      useOffice.getState().patchAgent('data', { speech: undefined })
      await walkTo('data', home('data'))
    })
    return
  }
  interrupt(agentId)
  s.patchAgent(agentId, { speech: `Mengambil ${what} di Ruang Arsip`, speechStatus: true })
  enqueue(agentId, async () => {
    await walkTo(agentId, shelf)
    setCarrying(agentId, true)
    await walkTo(agentId, desk)
    setCarrying(agentId, false)
  })
}

/** While a job runs for a long time the agent keeps moving around its own room (scanner, shelves, desk) instead of
 *  standing still — so a busy agent looks busy. */
const lastMove = new Map<string, number>()
function patrol() {
  const s = useOffice.getState()
  if (!s.playing) return
  const now = Date.now()
  for (const a of s.agents) {
    if (a.state !== 'working' && a.state !== 'thinking') { lastMove.delete(a.id); continue }
    if (isBusy(a.id)) continue
    const since = lastMove.get(a.id)
    if (since === undefined) { lastMove.set(a.id, now); continue }
    if (now - since < 4500 / s.speed) continue
    const seed = AGENT_SEEDS.find(x => x.id === a.id)
    const room = seed ? getRoom(ROOM_FOR_STAGE[seed.stage] ?? 1) : null
    if (!room) continue
    const spots = [...room.interactables.map(i => ({ x: i.x, y: i.y + 1 })), room.stand, WORKSPOTS[a.id] ?? seed!.home]
      .filter(p => p.x !== a.pos.x || p.y !== a.pos.y)
    const to = spots[Math.floor(Math.random() * spots.length)]
    lastMove.set(a.id, now)
    if (to) enqueue(a.id, () => walkTo(a.id, to))
  }
}

export function startChoreography(): () => void {
  const timer = setInterval(patrol, 1500)
  const seen = new Map<string, { stage: number; status: CampaignStatus }>()
  for (const c of useOffice.getState().campaigns) seen.set(c.id, { stage: c.stage, status: c.status })

  const unsub = useOffice.subscribe((s, prev) => {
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
    if (s.archiveFetch && s.archiveFetch !== prev.archiveFetch) fetchFromArchive(s.archiveFetch.agentId, s.archiveFetch.what)
    if (s.handoff && s.handoff !== prev.handoff) {       // program folder: one desk to the next
      const to = s.handoff.to === 'bos' ? TRAY : WORKSPOTS[s.handoff.to]   // M8: the region report lands on the Bos tray
      if (to && s.handoff.from !== 'bos') carry(s.handoff.from, to)
      else if (s.handoff.from === 'bos' && WORKSPOTS[s.handoff.to]) fetchFromTray(s.handoff.to)   // Revisi: Strategi fetches it back
    }
    if (s.agents !== prev.agents) {
      for (const a of s.agents) {
        const was = prev.agents.find(p => p.id === a.id)
        const busy = (st?: string) => st === 'working' || st === 'thinking'
        if (busy(a.state) && !busy(was?.state)) {
          interrupt(a.id)                   // work wins over any break
          const spot = WORKSPOTS[a.id]
          if (spot) enqueue(a.id, () => walkTo(a.id, spot))
        } else if (a.state === 'idle' && busy(was?.state)) {
          enqueue(a.id, () => walkTo(a.id, home(a.id)))     // job done: back to its own spot
        }
      }
    }
  })
  return () => { clearInterval(timer); unsub() }
}
