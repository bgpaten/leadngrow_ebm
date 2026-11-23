import { beforeEach, describe, expect, it } from 'vitest'
import { useOffice } from './store'
import { aStar } from './pathfinding'
import { AGENT_SEEDS } from './store'
import { ROOMS, TRAY, WORKSPOTS, BOSS_START, DECOR, isWalkable } from './map'
import type { Campaign, SourceRecord } from './types'

const campaign = (over: Partial<Campaign> = {}): Campaign => ({
  id: 'CMP-1', title: 'Promo', objective: 'reactivation', scheduleType: 'incidental', stage: 1, status: 'RUNNING',
  discountPct: 25, netMarginPct: 0, dataSources: [], assets: [], revisionNotes: [], path: 'pass', ...over,
})

const initial = useOffice.getState()
beforeEach(() => useOffice.setState(initial, true))

describe('applyOfficeEvent', () => {
  it('hydrates from a snapshot and replays logs only on first load', () => {
    const { applyOfficeEvent } = useOffice.getState()
    applyOfficeEvent({
      type: 'snapshot', campaigns: [campaign()], events: [{ type: 'log', text: 'halo', tone: 'ok' }],
      agents: { data: { state: 'working', campaignId: 'CMP-1', tool: 'ingest_api' } },
    })
    const s = useOffice.getState()
    expect(s.campaigns).toHaveLength(1)
    expect(s.agents.find(a => a.id === 'data')).toMatchObject({ state: 'working', tool: 'ingest_api' })
    expect(s.terminal.filter(t => t.text === 'halo')).toHaveLength(1)
    applyOfficeEvent({ type: 'snapshot', campaigns: [campaign()], events: [{ type: 'log', text: 'halo', tone: 'ok' }], agents: {} })
    expect(useOffice.getState().terminal.filter(t => t.text === 'halo')).toHaveLength(1) // reconnect: no duplicate
  })

  it('upserts campaigns and sources, and deletes sources', () => {
    const { applyOfficeEvent } = useOffice.getState()
    applyOfficeEvent({ type: 'campaign.upsert', campaign: campaign() })
    applyOfficeEvent({ type: 'campaign.upsert', campaign: campaign({ stage: 6, status: 'PAUSED_FOR_HUMAN_VALIDATION' }) })
    expect(useOffice.getState().campaigns).toEqual([expect.objectContaining({ stage: 6 })])
    const src: SourceRecord = { id: 'S1', type: 'file', name: 'a.csv', status: 'parsed', uploadedBy: 'Bos', createdAt: 1 }
    applyOfficeEvent({ type: 'source.upsert', source: src })
    applyOfficeEvent({ type: 'source.upsert', source: { ...src, status: 'committed' } })
    expect(useOffice.getState().sources).toEqual([expect.objectContaining({ status: 'committed' })])
    applyOfficeEvent({ type: 'source.deleted', sourceId: 'S1' })
    expect(useOffice.getState().sources).toEqual([])
  })

  it('turns streamed JSON into a readable speech bubble and clears it when idle', () => {
    const { applyOfficeEvent } = useOffice.getState()
    applyOfficeEvent({ type: 'agent.message', agentId: 'strategi', campaignId: 'CMP-1', text: '{"headline": "Diskon Gajian", ' })
    applyOfficeEvent({ type: 'agent.message', agentId: 'strategi', campaignId: 'CMP-1', text: '"cta": "Beli"}' })
    const speech = useOffice.getState().agents.find(a => a.id === 'strategi')!.speech!
    expect(speech).not.toMatch(/[{}"]/)
    expect(speech).toContain('Diskon Gajian')
    applyOfficeEvent({ type: 'agent.task', agentId: 'strategi', state: 'idle', campaignId: null, tool: null })
    expect(useOffice.getState().agents.find(a => a.id === 'strategi')!.speech).toBeUndefined()
  })

  it('records trigger firings and raises a quest for pipeline errors', () => {
    const { applyOfficeEvent } = useOffice.getState()
    applyOfficeEvent({ type: 'trigger.fired', trigger: 'data-inflow · a.csv', kind: 'data', campaignId: 'CMP-2' })
    expect(useOffice.getState().triggerHistory[0]).toMatchObject({ kind: 'data', campaignId: 'CMP-2' })
    applyOfficeEvent({ type: 'run.error', campaignId: 'CMP-2', message: 'Hermes timeout' })
    expect(useOffice.getState().quests[0].text).toContain('Hermes timeout')
  })
})

describe('office layout', () => {
  it('every stand point, home, workspot and the tray is reachable from the Bos desk', () => {
    const start = BOSS_START
    const targets = [TRAY, ...ROOMS.map(r => r.stand), ...AGENT_SEEDS.map(a => a.home), ...Object.values(WORKSPOTS)]
    for (const t of targets) {
      const path = aStar(start, t)
      expect(path[path.length - 1], `unreachable ${t.x},${t.y}`).toEqual(t)
    }
  })

  it('every room door opens onto walkable floor and no solid decor sits on a route point', () => {
    for (const r of ROOMS) {
      expect(isWalkable(r.door.x, r.door.y), `door ${r.key}`).toBe(true)
      expect(isWalkable(r.stand.x, r.stand.y), `stand ${r.key}`).toBe(true)
    }
    for (const d of DECOR) if (d.kind === 'plant') expect(isWalkable(d.x, d.y)).toBe(false)
  })
})
