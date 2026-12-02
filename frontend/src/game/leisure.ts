import { useOffice, AGENT_SEEDS } from './store'
import { DECOR, isWalkable, MEETING_TABLE_SEATS, MEETING_SEAT_RADIUS, MEETING_BOSS_INDEX, meetingCenter } from './map'
import { cancel, enqueue, isBusy, walkTo } from './movement'
import type { AgentActivity, LeisureKind, Point } from './types'

/**
 * M11 · Waktu istirahat. An agent with nothing to do for a while takes a break like any employee: billiard or
 * ping-pong with a colleague, a coffee at the café, the sofa, a chat at the water cooler, or a short walk. Work always
 * wins: the moment a task, folder or archive fetch arrives, `interrupt()` ends the break and the agent goes back.
 * Purely visual — it only moves avatars; it never touches campaigns, programs or the bridge.
 */

const IDLE_BEFORE_BREAK_MS = 20000    // at desk this long before a break is considered (scaled by sim speed)
/** After the Tanya Tim panel closes, the meeting stays seated this long (the Bos may come back with a follow-up). */
const MEETING_LINGER_MS = 3 * 60_000
/** A break lasts this long ONCE the agent is there (walking over does not eat into the coffee). */
const WALKING = 10 * 60_000
const CHANCE_PER_TICK = 0.35
const TICK_MS = 2000
const LABEL: Record<LeisureKind, string> = {
  billiard: 'Main biliar 🎱', pingpong: 'Main pingpong 🏓', cafe: 'Ngopi dulu ☕', sofa: 'Rebahan sebentar 🛋️',
  chat: 'Ngobrol santai 💬', stroll: 'Jalan-jalan 🚶', meeting: 'Ke Ruang Rapat',
}
export const ACTIVITY_LABEL: Record<LeisureKind, string> = {
  billiard: 'Istirahat · biliar', pingpong: 'Istirahat · pingpong', cafe: 'Istirahat · ngopi', sofa: 'Istirahat · sofa',
  chat: 'Istirahat · ngobrol', stroll: 'Istirahat · jalan', meeting: 'Rapat dengan Bos',
}

interface Spot { p: Point; face: Point; seat?: Point }
const center = (d: { x: number; y: number; w?: number; h?: number }): Point =>
  ({ x: d.x + ((d.w ?? 1) - 1) / 2, y: d.y + ((d.h ?? 1) - 1) / 2 })

/** Walkable tiles hugging a piece of furniture, the given sides only. */
function around(kind: string, sides: ('left' | 'right' | 'top' | 'bottom')[]): Spot[] {
  const d = DECOR.find(x => x.kind === kind)
  if (!d) return []
  const w = d.w ?? 1, h = kind === 'sofa' || kind === 'cooler' ? 1 : d.h ?? 1
  const c = center({ ...d, h })
  const mid = Math.round(d.y + (h - 1) / 2)
  const out: Point[] = []
  if (sides.includes('left')) out.push({ x: d.x - 1, y: mid })
  if (sides.includes('right')) out.push({ x: d.x + w, y: mid })
  if (sides.includes('top')) for (let i = 0; i < w; i++) out.push({ x: d.x + i, y: d.y - 1 })
  if (sides.includes('bottom')) for (let i = 0; i < w; i++) out.push({ x: d.x + i, y: d.y + h })
  return out.filter(p => isWalkable(p.x, p.y)).map(p => ({ p, face: c }))
}

/** Bar stools in front of the café counter: sit on the stool, face the barista. */
function cafeSeats(): Spot[] {
  const bar = DECOR.find(d => d.kind === 'cafe')
  return DECOR.filter(d => d.kind === 'stool' && isWalkable(d.x, d.y))
    .map(d => ({ p: { x: d.x, y: d.y }, face: { x: d.x, y: bar ? bar.y : d.y - 1 }, seat: { x: d.x, y: d.y } }))
}

/** TV corner: stand in front of a sofa seat, then sit back onto it (or drop into a bean bag), facing the TV. */
function loungeSeats(): Spot[] {
  const tv = DECOR.find(d => d.kind === 'tv')
  const face = tv ? center({ ...tv, h: 1 }) : { x: 0, y: 0 }
  const out: Spot[] = []
  for (const d of DECOR.filter(x => x.kind === 'sofa')) {
    for (const dx of [0, (d.w ?? 1) - 1]) {                 // the two ends of each sofa
      const p = { x: d.x + dx, y: d.y - 1 }
      if (isWalkable(p.x, p.y)) out.push({ p, face, seat: { x: d.x + dx, y: d.y + 0.1 } })
    }
  }
  for (const d of DECOR.filter(x => x.kind === 'beanbag')) out.push({ p: { x: d.x, y: d.y }, face, seat: { x: d.x, y: d.y } })
  return out
}

/** The meeting table in the Bos room: 3 chairs on each long side; stand next to the chair, then sit, facing the table. */
/** Ruang Rapat: 12 chairs around the round table (walk to the nearest free tile, then sit on the chair facing the
 *  middle), then the spare chairs along the walls. Seats are generated, so more agents only need more chairs. */
export { MEETING_TABLE_SEATS, MEETING_SEAT_RADIUS }
function meetingSeats(): Spot[] {
  const c = meetingCenter()
  if (!c) return []
  const out: Spot[] = []
  for (let i = 0; i < MEETING_TABLE_SEATS; i++) {
    if (i === MEETING_BOSS_INDEX) continue                // the Bos chair at the head of the table
    const a = (i / MEETING_TABLE_SEATS) * Math.PI * 2
    const seat = { x: c.x + Math.cos(a) * MEETING_SEAT_RADIUS, y: c.y + Math.sin(a) * MEETING_SEAT_RADIUS }
    const near = [{ x: Math.round(seat.x), y: Math.round(seat.y) }, { x: Math.round(seat.x + Math.cos(a) * 0.6), y: Math.round(seat.y + Math.sin(a) * 0.6) }]
      .find(p => isWalkable(p.x, p.y))
    if (near) out.push({ p: near, face: c, seat })
  }
  for (const d of DECOR.filter(x => x.kind === 'chair')) out.push({ p: { x: d.x, y: d.y }, face: c, seat: { x: d.x, y: d.y } })
  return out
}

let SPOTS: Record<LeisureKind, Spot[]> | null = null
function spots(): Record<LeisureKind, Spot[]> {
  if (SPOTS) return SPOTS
  SPOTS = {
    billiard: around('billiard', ['left', 'right']),
    pingpong: around('pingpong', ['left', 'right']),
    cafe: cafeSeats(),
    sofa: loungeSeats(),
    chat: around('cooler', ['right', 'bottom']).slice(0, 2),
    stroll: [],
    meeting: meetingSeats(),
  }
  return SPOTS
}

const home = (id: string) => AGENT_SEEDS.find(a => a.id === id)?.home ?? { x: 0, y: 0 }
const idleSince = new Map<string, number>()
const taken = new Map<string, string>()     // "x,y" -> agent id
const key = (p: Point) => `${p.x},${p.y}`

function free(kind: LeisureKind): Spot[] {
  return spots()[kind].filter(s => !taken.has(key(s.p)))
}

function release(agentId: string) {
  for (const [k, v] of taken) if (v === agentId) taken.delete(k)
}

function begin(agentId: string, kind: LeisureKind, spot: Spot | null, ms: number, partner?: string) {
  const s = useOffice.getState()
  if (spot) taken.set(key(spot.p), agentId)
  const act: AgentActivity = { kind, face: spot?.face ?? null, seat: spot?.seat, until: Date.now() + WALKING + ms, partner, arrived: false }
  s.patchAgent(agentId, { activity: act, speech: LABEL[kind], speechStatus: true })
  enqueue(agentId, async () => {
    if (spot) await walkTo(agentId, spot.p, 'santai')
    else {                                         // stroll: a few random open tiles, then home
      for (let i = 0; i < 3; i++) {
        const me = useOffice.getState().agents.find(a => a.id === agentId)
        if (!me?.activity) return
        const to = { x: me.pos.x + Math.round(Math.random() * 10 - 5), y: me.pos.y + Math.round(Math.random() * 8 - 4) }
        if (isWalkable(to.x, to.y)) await walkTo(agentId, to, 'santai')
      }
    }
    const me = useOffice.getState().agents.find(a => a.id === agentId)
    if (me?.activity?.kind === kind)                  // arrived: now the break really starts
      useOffice.getState().patchAgent(agentId, { activity: { ...me.activity, arrived: true, until: Date.now() + ms }, speech: undefined })
  })
}

function finish(agentId: string, walkHome = true) {
  release(agentId)
  const s = useOffice.getState()
  const a = s.agents.find(x => x.id === agentId)
  if (!a?.activity) return
  s.patchAgent(agentId, { activity: null, speech: undefined })
  idleSince.set(agentId, Date.now())
  if (walkHome) enqueue(agentId, () => walkTo(agentId, home(agentId), a.activity?.kind === 'meeting' ? 'kerja' : 'santai'))   // break over, no rush
}

/** Tanya Tim: these agents go to the Bos meeting table (or stay longer if they are already there). */
export function joinMeeting(ids: string[], until: number) {
  const s = useOffice.getState()
  for (const id of ids) {
    const a = s.agents.find(x => x.id === id)
    if (!a) continue
    if (a.activity?.kind === 'meeting') { s.patchAgent(id, { activity: { ...a.activity, until } }); continue }
    if (a.state === 'working' || a.state === 'thinking') continue     // busy on a report: they answer from their desk
    if (a.activity) { cancel(id); release(id) }                         // leave the billiard table for the Bos
    const seat = free('meeting')[0]
    if (!seat) continue
    taken.set(key(seat.p), id)
    s.patchAgent(id, { activity: { kind: 'meeting', face: seat.face, seat: seat.seat, until, arrived: false }, speech: LABEL.meeting, speechStatus: true })
    enqueue(id, async () => {
      await walkTo(id, seat.p, 'kerja')                                 // the Bos calls: no strolling
      const me = useOffice.getState().agents.find(x => x.id === id)
      if (me?.activity?.kind === 'meeting') useOffice.getState().patchAgent(id, { activity: { ...me.activity, arrived: true } })
    })
  }
}

/** Work arrived: end the break right now (called by the choreography before it gives the agent a job). */
export function interrupt(agentId: string) {
  const a = useOffice.getState().agents.find(x => x.id === agentId)
  idleSince.delete(agentId)
  if (!a?.activity) return
  const partner = a.activity.partner
  cancel(agentId)
  release(agentId)
  useOffice.getState().patchAgent(agentId, { activity: null, speech: 'Balik kerja!', speechStatus: true })
  setTimeout(() => {
    const me = useOffice.getState().agents.find(x => x.id === agentId)
    if (me?.speech === 'Balik kerja!') useOffice.getState().patchAgent(agentId, { speech: undefined })
  }, 2500)
  if (partner) {                                    // the game is over for the partner too, a bit later
    const p = useOffice.getState().agents.find(x => x.id === partner)
    if (p?.activity) useOffice.getState().patchAgent(partner, { activity: { ...p.activity, until: Date.now() + 2500, partner: undefined } })
  }
}

function pick(agentId: string, others: string[]) {
  const s = useOffice.getState()
  const scale = 1 / s.speed
  const mins = (a: number, b: number) => (a + Math.random() * (b - a)) * 60_000 * scale   // real minutes at 1x
  const partner = others.find(o => o !== agentId)
  const options: LeisureKind[] = []
  if (partner && free('pingpong').length >= 2) options.push('pingpong', 'pingpong')
  if (free('billiard').length >= (partner ? 2 : 1)) options.push('billiard', 'billiard')
  if (free('cafe').length) options.push('cafe', 'cafe')
  if (free('sofa').length) options.push('sofa')
  if (partner && free('chat').length >= 2) options.push('chat')
  options.push('stroll')
  const kind = options[Math.floor(Math.random() * options.length)]
  if ((kind === 'pingpong' || kind === 'chat' || (kind === 'billiard' && partner && Math.random() < 0.7)) && partner) {
    const [a, b] = free(kind)
    const ms = mins(3, 6)                                          // a proper game
    begin(agentId, kind, a, ms, partner)
    begin(partner, kind, b, ms, agentId)
    idleSince.delete(partner)
    return
  }
  if (kind === 'stroll') return begin(agentId, kind, null, mins(1, 2))
  const seats = free(kind)
  begin(agentId, kind, seats[Math.floor(Math.random() * seats.length)], kind === 'cafe' || kind === 'sofa' ? mins(4, 8) : mins(3, 6))
}

function tick() {
  const s = useOffice.getState()
  if (!s.playing) return
  const now = Date.now()
  const chatOpen = s.dialog.kind === 'team-chat'
  const loafers: string[] = []
  for (const a of s.agents) {
    const atRest = a.state === 'idle' && !a.walking && !isBusy(a.id)
    if (a.activity?.kind === 'meeting' && chatOpen && a.activity.until < now + MEETING_LINGER_MS) {
      s.patchAgent(a.id, { activity: { ...a.activity, until: now + MEETING_LINGER_MS } })   // the Bos is still writing
      continue
    }
    if (a.activity) {
      if (a.state !== 'idle') { interrupt(a.id); continue }       // safety net: work state without an interrupt call
      if (now > a.activity.until && !isBusy(a.id)) finish(a.id)
      continue
    }
    if (!atRest) { idleSince.delete(a.id); continue }
    if (!idleSince.has(a.id)) idleSince.set(a.id, now)
    if (now - idleSince.get(a.id)! > IDLE_BEFORE_BREAK_MS / s.speed) loafers.push(a.id)
  }
  // shuffle so the same pair does not always play together
  loafers.sort(() => Math.random() - 0.5)
  const busyNow = new Set<string>()
  for (const id of loafers) {
    if (busyNow.has(id) || Math.random() > CHANCE_PER_TICK) continue
    const others = loafers.filter(o => o !== id && !busyNow.has(o))
    pick(id, others)
    busyNow.add(id)
    const p = useOffice.getState().agents.find(a => a.id === id)?.activity?.partner
    if (p) busyNow.add(p)
  }
}

export function startLeisure(): () => void {
  const t = setInterval(tick, TICK_MS)
  const unsub = useOffice.subscribe((st, prev) => {
    if (st.meeting && st.meeting !== prev.meeting) joinMeeting(st.meeting.agents, st.meeting.until)
  })
  return () => {
    clearInterval(t)
    unsub()
    for (const a of useOffice.getState().agents) if (a.activity) finish(a.id, false)
  }
}
export const __test = { spots, tick, pick }
