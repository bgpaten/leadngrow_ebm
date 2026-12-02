import { beforeEach, describe, expect, it } from 'vitest'
import { useOffice, AGENT_SEEDS } from './store'
import { aStar } from './pathfinding'
import { isWalkable } from './map'
import { __test, interrupt } from './leisure'

const initial = useOffice.getState()
beforeEach(() => useOffice.setState(initial, true))

describe('M11 leisure', () => {
  it('every break spot is a walkable tile reachable from every desk', () => {
    const sp = __test.spots()
    expect(sp.billiard.length).toBeGreaterThanOrEqual(2)
    expect(sp.pingpong.length).toBe(2)
    expect(sp.cafe.length).toBeGreaterThanOrEqual(1)
    for (const kind of ['billiard', 'pingpong', 'cafe', 'sofa', 'chat'] as const) {
      for (const s of sp[kind]) {
        expect(isWalkable(s.p.x, s.p.y)).toBe(true)
        for (const a of AGENT_SEEDS) expect(aStar(a.home, s.p).length).toBeGreaterThan(1)
      }
    }
  })

  it('a pair game reserves two spots and work ends the break for both', () => {
    const [a, b] = AGENT_SEEDS
    __test.pick(a.id, [b.id])
    const act = useOffice.getState().agents.find(x => x.id === a.id)!.activity
    expect(act).toBeTruthy()
    if (act!.partner) {
      expect(useOffice.getState().agents.find(x => x.id === b.id)!.activity?.partner).toBe(a.id)
    }
    interrupt(a.id)
    const me = useOffice.getState().agents.find(x => x.id === a.id)!
    expect(me.activity).toBeNull()
    expect(me.speech).toBe('Balik kerja!')
    const partner = useOffice.getState().agents.find(x => x.id === b.id)!
    if (act!.partner) expect(partner.activity!.until).toBeLessThan(Date.now() + 3000)
  })
})

describe('M11 walking pace', () => {
  it('a break is a stroll, a task is brisk', async () => {
    const { walkTo, PACE } = await import('./movement')
    expect(PACE.santai / PACE.kerja).toBeGreaterThanOrEqual(4)
    useOffice.setState({ speed: 4, playing: true })
    const id = AGENT_SEEDS[0].id
    const start = AGENT_SEEDS[0].home
    const to = { x: start.x, y: start.y + 2 }
    const time = async (pace: 'kerja' | 'santai') => {
      useOffice.getState().patchAgent(id, { pos: start })
      const t0 = Date.now()
      await walkTo(id, to, pace)
      expect(useOffice.getState().agents.find(a => a.id === id)!.pace).toBe(pace)
      return Date.now() - t0
    }
    const brisk = await time('kerja')
    const stroll = await time('santai')
    expect(stroll).toBeGreaterThan(brisk * 2.5)
  })
})

describe('M10 meeting table', () => {
  it('chat partners get a seat at the Bos meeting table', async () => {
    const { joinMeeting } = await import('./leisure')
    const seats = __test.spots().meeting
    expect(seats.length).toBeGreaterThanOrEqual(12)                  // round table (12) + spare wall chairs
    for (const s of seats) expect(isWalkable(s.p.x, s.p.y)).toBe(true)
    const tiles = new Set(seats.map(s => `${s.p.x},${s.p.y}`))
    expect(tiles.size).toBe(seats.length)                             // every chair has its own approach tile
    joinMeeting(['data', 'kalkulus'], Date.now() + 60_000)
    const act = (id: string) => useOffice.getState().agents.find(a => a.id === id)!.activity
    expect(act('data')?.kind).toBe('meeting')
    expect(act('kalkulus')?.seat).not.toEqual(act('data')?.seat)       // one chair each
    interrupt('data')                                                   // real work still wins
    expect(act('data')).toBeNull()
  })

  it('the meeting stays seated while the Bos is still typing in Tanya Tim', async () => {
    const { joinMeeting } = await import('./leisure')
    useOffice.setState({ playing: true })
    joinMeeting(['kalkulus'], Date.now() - 1)                           // the bridge's timer has already run out…
    useOffice.getState().setDialog({ kind: 'team-chat' })               // …but the chat panel is still open
    __test.tick()
    const act = useOffice.getState().agents.find(a => a.id === 'kalkulus')!.activity
    expect(act?.kind).toBe('meeting')
    expect(act!.until).toBeGreaterThan(Date.now() + 2 * 60_000)        // stays a few minutes after the panel closes
  })
})

describe('M12 unhurried breaks', () => {
  it('a break lasts minutes, counted from arrival', () => {
    useOffice.setState({ speed: 1 })
    const id = AGENT_SEEDS[2].id
    __test.pick(id, [])
    const act = useOffice.getState().agents.find(a => a.id === id)!.activity!
    expect(act.arrived).toBe(false)
    expect(act.until - Date.now()).toBeGreaterThan(10 * 60_000)         // walking over never ends the coffee early
  })
})
