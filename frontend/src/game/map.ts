export type TileKind =
  | 'floor' | 'wall' | 'door' | 'desk' | 'shelf' | 'rack' | 'monitor'
  | 'board' | 'calendar' | 'vault' | 'gauge' | 'easel' | 'printer'
  | 'antenna_fb' | 'antenna_ig' | 'antenna_tt' | 'antenna_wa'
  | 'radar' | 'pdca' | 'scanner' | 'inbox' | 'logboard' | 'server'
  | 'chair' | 'plant' | 'carpet'

// Tiled-compatible tile definition. gid 0 = empty, gid 1..N map to /assets/tiles.
export interface TileDef { id: number; kind: TileKind; solid: boolean; glyph: string; color: string }
export const TILESET: TileDef[] = [
  { id: 0, kind: 'floor', solid: false, glyph: '', color: '#2b2a3d' },
  { id: 1, kind: 'wall', solid: true, glyph: '▓', color: '#4a4458' },
  { id: 2, kind: 'door', solid: false, glyph: '░', color: '#d9a441' },
  { id: 3, kind: 'desk', solid: true, glyph: '▤', color: '#8b5a3c' },
  { id: 4, kind: 'shelf', solid: true, glyph: '▥', color: '#6f4e37' },
  { id: 5, kind: 'rack', solid: true, glyph: '▦', color: '#5b6770' },
  { id: 6, kind: 'monitor', solid: true, glyph: '▣', color: '#3aa7a0' },
  { id: 7, kind: 'board', solid: true, glyph: '▢', color: '#3f7d4f' },
  { id: 8, kind: 'calendar', solid: true, glyph: '▦', color: '#c96f4a' },
  { id: 9, kind: 'vault', solid: true, glyph: '▣', color: '#7a7f88' },
  { id: 10, kind: 'gauge', solid: true, glyph: '◉', color: '#d9a441' },
  { id: 11, kind: 'easel', solid: true, glyph: '▧', color: '#c56ba8' },
  { id: 12, kind: 'printer', solid: true, glyph: '▤', color: '#9aa0a6' },
  { id: 13, kind: 'antenna_fb', solid: true, glyph: '▣', color: '#3b82f6' },
  { id: 14, kind: 'antenna_ig', solid: true, glyph: '▢', color: '#e1306c' },
  { id: 15, kind: 'antenna_tt', solid: true, glyph: '▲', color: '#25f4ee' },
  { id: 16, kind: 'antenna_wa', solid: true, glyph: '▤', color: '#25d366' },
  { id: 17, kind: 'radar', solid: true, glyph: '◉', color: '#4ac26a' },
  { id: 18, kind: 'pdca', solid: true, glyph: '◎', color: '#7c6bd6' },
  { id: 19, kind: 'scanner', solid: true, glyph: '▤', color: '#5aa9e6' },
  { id: 20, kind: 'inbox', solid: true, glyph: '▥', color: '#b8863b' },
  { id: 21, kind: 'logboard', solid: true, glyph: '▤', color: '#8d8d99' },
  { id: 22, kind: 'server', solid: true, glyph: '▥', color: '#6c7a89' },
  { id: 23, kind: 'chair', solid: false, glyph: '▭', color: '#7a5230' },
  { id: 24, kind: 'plant', solid: true, glyph: '♣', color: '#3f8f57' },
  { id: 25, kind: 'carpet', solid: false, glyph: '', color: '#39334d' },
]
export const TILE_BY_KIND = Object.fromEntries(TILESET.map(t => [t.kind, t.id])) as Record<TileKind, number>

// Logical grid: 40 x 24 tiles. ONE tile = ONE world unit in the 3D scene
// (see game3d/world.ts). This file is the single source of truth for the
// office layout: rooms, doors, interactables, agent stand points, walkability.
export const MAP_W = 44
export const MAP_H = 30

export interface Room {
  id: number; key: string; name: string; stage: string
  x: number; y: number; w: number; h: number
  color: string; glow: string
  interactables: { kind: TileKind; x: number; y: number; label: string; dialog?: string }[]
  stand: { x: number; y: number } // where the campaign carrier/agent stands
  /** Doorway tile on the room perimeter. All other perimeter tiles are walls. */
  door: { x: number; y: number }
}

export const ROOMS: Room[] = [
  { id: 1, key: 'archive', name: 'RUANG ARSIP DATA', stage: 'Tahap 1 · Backlog & Raw Data', x: 1, y: 2, w: 8, h: 8, color: '#2dd4bf', glow: 'rgba(45,212,191,.18)',
    door: { x: 5, y: 9 }, stand: { x: 5, y: 8 }, interactables: [
      { kind: 'server', x: 2, y: 3, label: 'Panel Server / Kabel', dialog: 'data-api' },
      { kind: 'scanner', x: 5, y: 3, label: 'Mesin Scanner', dialog: 'data-api' },
      { kind: 'inbox', x: 7, y: 3, label: 'Kotak Masuk Data', dialog: 'data-api' },
      { kind: 'logboard', x: 2, y: 7, label: 'Papan Log Aliran Data', dialog: 'trigger' },
      { kind: 'shelf', x: 4, y: 3, label: 'Rak Arsip' },
    ]},
  { id: 2, key: 'intel', name: 'MENARA PENGAMAT', stage: 'Tahap 2 · Cek Ombak Eksternal', x: 10, y: 2, w: 8, h: 8, color: '#3aa7a0', glow: 'rgba(58,167,160,.18)',
    door: { x: 14, y: 9 }, stand: { x: 14, y: 8 }, interactables: [
      { kind: 'monitor', x: 11, y: 3, label: 'Dinding Monitor Tren', dialog: 'intel' },
      { kind: 'monitor', x: 14, y: 3, label: 'Peta Kompetitor / GoFood', dialog: 'intel' },
      { kind: 'monitor', x: 16, y: 3, label: 'Pin Sosmed', dialog: 'intel' },
    ]},
  { id: 3, key: 'strategy', name: 'RUANG STRATEGI', stage: 'Tahap 3–4 · Tujuan & Kalender', x: 19, y: 2, w: 9, h: 8, color: '#8b6bd6', glow: 'rgba(139,107,214,.18)',
    door: { x: 23, y: 9 }, stand: { x: 23, y: 8 }, interactables: [
      { kind: 'board', x: 20, y: 3, label: 'Papan Tulis Strategi', dialog: 'strategy' },
      { kind: 'calendar', x: 25, y: 3, label: 'Kalender Dinding', dialog: 'calendar' },
    ]},
  { id: 4, key: 'finance', name: 'RUANG KEUANGAN / BRANKAS', stage: 'Tahap 5 · Kelayakan Promo', x: 29, y: 2, w: 10, h: 8, color: '#d9a441', glow: 'rgba(217,164,65,.18)',
    door: { x: 34, y: 9 }, stand: { x: 34, y: 8 }, interactables: [
      { kind: 'vault', x: 30, y: 3, label: 'Brankas' },
      { kind: 'gauge', x: 34, y: 3, label: 'Meteran Margin', dialog: 'margin' },
      { kind: 'rack', x: 37, y: 3, label: 'Rak Kalkulasi' },
    ]},
  { id: 6, key: 'boss', name: 'RUANG BOS · APPROVAL', stage: 'Tahap 6 · Human Gate', x: 14, y: 11, w: 12, h: 7, color: '#e05c5c', glow: 'rgba(224,92,92,.2)',
    door: { x: 20, y: 11 }, stand: { x: 20, y: 15 }, interactables: [
      { kind: 'desk', x: 17, y: 12, label: 'Meja Kerja Bos', dialog: 'approval' },
      { kind: 'inbox', x: 22, y: 12, label: 'Baki Persetujuan · Rencana Program', dialog: 'plan-queue' },
    ]},
  { id: 7, key: 'design', name: 'STUDIO DESAIN', stage: 'Tahap 7 · Pembuatan Materi', x: 1, y: 14, w: 10, h: 8, color: '#c56ba8', glow: 'rgba(197,107,168,.18)',
    door: { x: 6, y: 21 }, stand: { x: 6, y: 19 }, interactables: [
      { kind: 'easel', x: 2, y: 15, label: 'Easel · Studio Desain', dialog: 'design' },
      { kind: 'printer', x: 7, y: 15, label: 'Printer Poster' },
    ]},
  { id: 8, key: 'broadcast', name: 'STUDIO SIARAN', stage: 'Tahap 8 · Publikasi', x: 12, y: 18, w: 11, h: 5, color: '#4ac2c2', glow: 'rgba(74,194,194,.18)',
    door: { x: 17, y: 22 }, stand: { x: 17, y: 21 }, interactables: [
      { kind: 'antenna_fb', x: 13, y: 19, label: 'Terminal Facebook', dialog: 'broadcast' },
      { kind: 'antenna_ig', x: 15, y: 19, label: 'Terminal Instagram', dialog: 'broadcast' },
      { kind: 'antenna_tt', x: 17, y: 19, label: 'Terminal TikTok', dialog: 'broadcast' },
      { kind: 'antenna_wa', x: 19, y: 19, label: 'Terminal WhatsApp', dialog: 'broadcast' },
    ]},
  { id: 9, key: 'warroom', name: 'RUANG RADAR · WAR ROOM PDCA', stage: 'Tahap 9 · Monitoring', x: 27, y: 14, w: 12, h: 8, color: '#4ac26a', glow: 'rgba(74,194,106,.18)',
    door: { x: 33, y: 21 }, stand: { x: 33, y: 19 }, interactables: [
      { kind: 'radar', x: 28, y: 15, label: 'Layar Radar', dialog: 'radar' },
      { kind: 'pdca', x: 35, y: 15, label: 'Roda PDCA', dialog: 'radar' },
    ]},
]

/**
 * Agent workstations: a desk tile (solid) right in front of the agent's home
 * tile. Agents stand on `home` (store.AGENT_SEEDS) and face the desk (-y).
 */
export const WORKSTATIONS: { agentId: string; x: number; y: number }[] = [
  { agentId: 'data', x: 5, y: 5 },
  { agentId: 'scout', x: 14, y: 5 },
  { agentId: 'strategi', x: 22, y: 5 },
  { agentId: 'kalender', x: 25, y: 5 },
  { agentId: 'kalkulus', x: 34, y: 5 },
  { agentId: 'desainer', x: 6, y: 17 },
  { agentId: 'poster', x: 20, y: 20 },
  { agentId: 'pemantau', x: 33, y: 17 },
]

/**
 * Workspots: the tile in front of the room prop an agent uses while working
 * (scanner, monitor wall, whiteboard, calendar, margin gauge, easel, antenna,
 * radar). Agents face the prop (-y) when standing here.
 */
export const WORKSPOTS: Record<string, { x: number; y: number }> = {
  data: { x: 5, y: 4 },
  scout: { x: 14, y: 4 },
  strategi: { x: 20, y: 4 },
  kalender: { x: 25, y: 4 },
  kalkulus: { x: 34, y: 4 },
  desainer: { x: 2, y: 16 },
  poster: { x: 17, y: 20 },
  pemantau: { x: 28, y: 16 },
}

/** Tile in front of the Bos approval tray (inbox at 22,12): campaigns wait here at stage 6. */
export const TRAY = { x: 22, y: 13 }

/** Stage -> agent that owns it (stage 6 is the human gate). */
export const AGENT_FOR_STAGE: Record<number, string> = {
  1: 'data', 2: 'scout', 3: 'strategi', 4: 'kalender', 5: 'kalkulus',
  7: 'desainer', 8: 'poster', 9: 'pemantau',
}

/** Stage -> room id. */
export const ROOM_FOR_STAGE: Record<number, number> = { 1: 1, 2: 2, 3: 3, 4: 3, 5: 4, 6: 6, 7: 7, 8: 8, 9: 9 }

export type DecorKind = 'plant' | 'sofa' | 'rug' | 'cooler'

/** Visual furniture. `solid` items block their tiles (placed off every walking route). */
export const DECOR: { kind: DecorKind; x: number; y: number; w?: number; h?: number; color?: string }[] = [
  { kind: 'plant', x: 7, y: 8 }, { kind: 'plant', x: 16, y: 8 }, { kind: 'plant', x: 26, y: 8 },
  { kind: 'plant', x: 37, y: 8 }, { kind: 'plant', x: 24, y: 16 }, { kind: 'plant', x: 9, y: 20 },
  { kind: 'plant', x: 21, y: 21 }, { kind: 'plant', x: 37, y: 20 },
  { kind: 'sofa', x: 15, y: 16, w: 2 },
  { kind: 'cooler', x: 0, y: 12 },
  { kind: 'rug', x: 18, y: 14, w: 5, h: 2, color: '#e05c5c' },
  { kind: 'rug', x: 21, y: 6, w: 5, h: 2, color: '#8b6bd6' },
  { kind: 'rug', x: 31, y: 17, w: 4, h: 3, color: '#4ac26a' },
  { kind: 'rug', x: 3, y: 5, w: 4, h: 2, color: '#2dd4bf' },
]
const isSolidDecor = (k: DecorKind) => k !== 'rug'

/* ------------------------------------------------------------------ */
/* Wider layout: rooms are authored on the original 40x24 grid above and  */
/* then shifted apart, so the Bos room gets breathing space on all sides. */
/* Every point inside a room (door, props, stand, desks, workspots, tray, */
/* decor, agent homes via placed()) moves with its room.                  */
/* ------------------------------------------------------------------ */
const ROOM_SHIFT: Record<string, [number, number]> = {
  archive: [0, 0], intel: [1, 0], strategy: [2, 0], finance: [3, 0],
  boss: [3, 3], design: [0, 4], broadcast: [3, 6], warroom: [4, 4],
}
const ORIGINAL_RECTS = ROOMS.map(r => ({ key: r.key, x: r.x, y: r.y, w: r.w, h: r.h }))

/** Map a point authored on the original grid to its place in the widened layout. */
export function placed(p: { x: number; y: number }): { x: number; y: number } {
  const r = ORIGINAL_RECTS.find(o => p.x >= o.x && p.x < o.x + o.w && p.y >= o.y && p.y < o.y + o.h)
  const [dx, dy] = r ? ROOM_SHIFT[r.key] ?? [0, 0] : [0, 0]
  return { x: p.x + dx, y: p.y + dy }
}

function movePoint(p: { x: number; y: number }) { const q = placed(p); p.x = q.x; p.y = q.y }
for (const w of WORKSTATIONS) movePoint(w)
for (const k of Object.keys(WORKSPOTS)) movePoint(WORKSPOTS[k])
movePoint(TRAY)
for (const d of DECOR) movePoint(d)
for (const r of ROOMS) {
  const [dx, dy] = ROOM_SHIFT[r.key] ?? [0, 0]
  r.x += dx; r.y += dy
  r.door = { x: r.door.x + dx, y: r.door.y + dy }
  r.stand = { x: r.stand.x + dx, y: r.stand.y + dy }
  r.interactables = r.interactables.map(it => ({ ...it, x: it.x + dx, y: it.y + dy }))
}

/** First interactable of a kind (used by 3D captions / tray so nothing is hard-coded). */
export function propOf(kind: TileKind): { x: number; y: number } {
  for (const r of ROOMS) for (const it of r.interactables) if (it.kind === kind) return { x: it.x, y: it.y }
  return { x: 0, y: 0 }
}

/** Where the Bos avatar starts: in front of the desk in the Bos room. */
export const BOSS_START = placed({ x: 20, y: 16 })

export function getRoom(id: number): Room { return ROOMS.find(r => r.id === id) ?? ROOMS[0] }

export function roomAt(x: number, y: number): Room | undefined {
  return ROOMS.find(r => x >= r.x && x < r.x + r.w && y >= r.y && y < r.y + r.h)
}

const isPerimeter = (r: Room, x: number, y: number) =>
  x === r.x || y === r.y || x === r.x + r.w - 1 || y === r.y + r.h - 1

/**
 * Walkability: open floor between rooms is walkable, a room's perimeter is wall
 * except its door tile, and solid furniture blocks its tile.
 */
export function buildSolidGrid(): boolean[][] {
  const grid: boolean[][] = Array.from({ length: MAP_H }, () => Array(MAP_W).fill(false))
  for (const r of ROOMS) {
    for (let y = r.y; y < r.y + r.h; y++) for (let x = r.x; x < r.x + r.w; x++) {
      grid[y][x] = isPerimeter(r, x, y) && !(x === r.door.x && y === r.door.y)
    }
    for (const it of r.interactables) {
      if (TILESET[TILE_BY_KIND[it.kind]].solid) grid[it.y][it.x] = true
    }
  }
  for (const w of WORKSTATIONS) grid[w.y][w.x] = true
  for (const d of DECOR) if (isSolidDecor(d.kind)) for (let i = 0; i < (d.w ?? 1); i++) grid[d.y][d.x + i] = true
  return grid
}

export const SOLID = buildSolidGrid()
export const isWalkable = (x: number, y: number) =>
  x >= 0 && y >= 0 && x < MAP_W && y < MAP_H && !SOLID[y][x]
