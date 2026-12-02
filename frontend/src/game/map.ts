export type TileKind =
  | 'floor' | 'wall' | 'door' | 'desk' | 'shelf' | 'rack' | 'monitor'
  | 'board' | 'calendar' | 'vault' | 'gauge' | 'easel' | 'printer'
  | 'antenna_fb' | 'antenna_ig' | 'antenna_tt' | 'antenna_wa'
  | 'radar' | 'pdca' | 'scanner' | 'inbox' | 'logboard' | 'server'
  | 'chair' | 'plant' | 'carpet' | 'control'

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
  { id: 26, kind: 'control', solid: true, glyph: '⚙', color: '#64748b' },
]
export const TILE_BY_KIND = Object.fromEntries(TILESET.map(t => [t.kind, t.id])) as Record<TileKind, number>

// Logical grid: MAP_W x MAP_H tiles. ONE tile = ONE world unit in the 3D scene
// (see game3d/world.ts). This file is the single source of truth for the
// office layout: rooms, doors, interactables, agent stand points, walkability.
export const MAP_W = 44
export const MAP_H = 42   // see the floor plan above ROOMS

export interface Room {
  id: number; key: string; name: string; stage: string
  x: number; y: number; w: number; h: number
  color: string; glow: string
  interactables: { kind: TileKind; x: number; y: number; label: string; dialog?: string }[]
  stand: { x: number; y: number } // where the campaign carrier/agent stands
  /** Doorway tile on the room perimeter. All other perimeter tiles are walls. */
  door: { x: number; y: number }
}

/*
 * Office floor plan (M12 layout v2), authored directly on the final grid — one tile = one world unit.
 *
 *   y 1–9    ARSIP · MENARA PENGAMAT · RUANG STRATEGI · RUANG KEUANGAN     (work rooms, follow the pipeline →)
 *   y 10–11  corridor
 *   y 12–20  STUDIO SIARAN · ········ RUANG BOS ········ · STUDIO DESAIN   (Bos in the middle, studios flank it)
 *   y 21–22  corridor
 *   y 23–30  ······ RUANG RADAR ······ · ······ RUANG RAPAT ······
 *   y 31–32  corridor
 *   y 33–40  ················· RUANG SANTAI & KAFE ·················
 *
 * Columns: 9-wide rooms at x = 1, 12, 23, 34 with 2-tile passages (x 10–11, 21–22, 32–33) between them.
 */
export const ROOMS: Room[] = [
  { id: 1, key: 'archive', name: 'RUANG ARSIP DATA', stage: 'Merapikan data', x: 1, y: 1, w: 9, h: 9, color: '#2dd4bf', glow: 'rgba(45,212,191,.18)',
    door: { x: 5, y: 9 }, stand: { x: 5, y: 8 }, interactables: [
      { kind: 'server', x: 2, y: 2, label: 'Panel Server / Kabel', dialog: 'data-api' },
      { kind: 'shelf', x: 3, y: 2, label: 'Rak Arsip' },
      { kind: 'scanner', x: 5, y: 2, label: 'Mesin Scanner', dialog: 'data-api' },
      { kind: 'inbox', x: 7, y: 2, label: 'Kotak Masuk Data', dialog: 'data-api' },
      { kind: 'logboard', x: 2, y: 6, label: 'Papan Jadwal Otomatis', dialog: 'trigger' },
    ]},
  { id: 2, key: 'intel', name: 'MENARA PENGAMAT', stage: 'Riset kompetitor & wilayah', x: 12, y: 1, w: 9, h: 9, color: '#3aa7a0', glow: 'rgba(58,167,160,.18)',
    door: { x: 16, y: 9 }, stand: { x: 16, y: 8 }, interactables: [
      { kind: 'monitor', x: 13, y: 2, label: 'Dinding Monitor Tren', dialog: 'intel' },
      { kind: 'monitor', x: 16, y: 2, label: 'Peta Kompetitor / GoFood', dialog: 'intel' },
      { kind: 'monitor', x: 19, y: 2, label: 'Pin Sosmed', dialog: 'intel' },
    ]},
  { id: 3, key: 'strategy', name: 'RUANG STRATEGI', stage: 'Merancang program & momen', x: 23, y: 1, w: 9, h: 9, color: '#8b6bd6', glow: 'rgba(139,107,214,.18)',
    door: { x: 27, y: 9 }, stand: { x: 27, y: 8 }, interactables: [
      { kind: 'board', x: 24, y: 2, label: 'Papan Strategi', dialog: 'strategy' },
      { kind: 'calendar', x: 29, y: 2, label: 'Rencana Tahunan', dialog: 'calendar' },
    ]},
  { id: 4, key: 'finance', name: 'RUANG KEUANGAN', stage: 'Menghitung biaya', x: 34, y: 1, w: 9, h: 9, color: '#d9a441', glow: 'rgba(217,164,65,.18)',
    door: { x: 38, y: 9 }, stand: { x: 38, y: 8 }, interactables: [
      { kind: 'vault', x: 35, y: 2, label: 'Brankas' },
      { kind: 'gauge', x: 38, y: 2, label: 'Meteran Margin', dialog: 'margin' },
      { kind: 'rack', x: 41, y: 2, label: 'Rak Kalkulasi' },
    ]},
  { id: 6, key: 'boss', name: 'RUANG BOS', stage: 'Keputusan Bos', x: 12, y: 12, w: 20, h: 9, color: '#e05c5c', glow: 'rgba(224,92,92,.2)',
    door: { x: 21, y: 12 }, stand: { x: 21, y: 13 }, interactables: [
      { kind: 'desk', x: 17, y: 15, label: 'Meja Kerja Bos', dialog: 'approval' },
      { kind: 'inbox', x: 25, y: 15, label: 'Baki Bos · Laporan Wilayah', dialog: 'plan-queue' },
      { kind: 'control', x: 27, y: 13, label: 'Lemari Pengaturan · kunci, model & gateway', dialog: 'settings' },
    ]},
  { id: 7, key: 'design', name: 'STUDIO DESAIN', stage: 'Membuat materi', x: 34, y: 12, w: 9, h: 9, color: '#c56ba8', glow: 'rgba(197,107,168,.18)',
    door: { x: 34, y: 16 }, stand: { x: 35, y: 16 }, interactables: [
      { kind: 'easel', x: 36, y: 13, label: 'Easel · Studio Desain', dialog: 'design' },
      { kind: 'printer', x: 40, y: 13, label: 'Printer Poster' },
    ]},
  { id: 8, key: 'broadcast', name: 'STUDIO SIARAN', stage: 'Posting ke sosmed', x: 1, y: 12, w: 9, h: 9, color: '#4ac2c2', glow: 'rgba(74,194,194,.18)',
    door: { x: 9, y: 16 }, stand: { x: 8, y: 16 }, interactables: [
      { kind: 'antenna_fb', x: 2, y: 13, label: 'Terminal Facebook', dialog: 'broadcast' },
      { kind: 'antenna_ig', x: 4, y: 13, label: 'Terminal Instagram', dialog: 'broadcast' },
      { kind: 'antenna_tt', x: 6, y: 13, label: 'Terminal TikTok', dialog: 'broadcast' },
      { kind: 'antenna_wa', x: 8, y: 13, label: 'Terminal WhatsApp', dialog: 'broadcast' },
    ]},
  { id: 9, key: 'warroom', name: 'RUANG RADAR', stage: 'Memantau program', x: 1, y: 23, w: 20, h: 8, color: '#4ac26a', glow: 'rgba(74,194,106,.18)',
    door: { x: 10, y: 23 }, stand: { x: 10, y: 24 }, interactables: [
      { kind: 'radar', x: 4, y: 24, label: 'Layar Radar', dialog: 'radar' },
      { kind: 'pdca', x: 17, y: 24, label: 'Roda PDCA', dialog: 'radar' },
    ]},
]

/**
 * Agent workstations: a desk tile (solid) right in front of the agent's home
 * tile. Agents stand on `home` (store.AGENT_SEEDS) and face the desk (-y).
 */
export const WORKSTATIONS: { agentId: string; x: number; y: number }[] = [
  { agentId: 'data', x: 5, y: 5 },
  { agentId: 'scout', x: 16, y: 5 },
  { agentId: 'strategi', x: 25, y: 5 },
  { agentId: 'kalender', x: 29, y: 5 },
  { agentId: 'kalkulus', x: 38, y: 5 },
  { agentId: 'desainer', x: 38, y: 16 },
  { agentId: 'poster', x: 5, y: 16 },
  { agentId: 'pemantau', x: 10, y: 27 },
]

/**
 * Workspots: the tile in front of the room prop an agent uses while working
 * (scanner, monitor wall, whiteboard, calendar, margin gauge, easel, antenna,
 * radar). Agents face the prop (-y) when standing here.
 */
export const WORKSPOTS: Record<string, { x: number; y: number }> = {
  data: { x: 5, y: 3 },
  scout: { x: 16, y: 3 },
  strategi: { x: 24, y: 3 },
  kalender: { x: 29, y: 3 },
  kalkulus: { x: 38, y: 3 },
  desainer: { x: 36, y: 14 },
  poster: { x: 6, y: 14 },
  pemantau: { x: 4, y: 25 },
}

/** Tile in front of the Bos approval tray: region reports wait here. */
export const TRAY = { x: 25, y: 16 }

/** Stage -> agent that owns it (stage 6 is the human gate). */
export const AGENT_FOR_STAGE: Record<number, string> = {
  1: 'data', 2: 'scout', 3: 'strategi', 4: 'kalender', 5: 'kalkulus',
  7: 'desainer', 8: 'poster', 9: 'pemantau',
}

/** Stage -> room id. */
export const ROOM_FOR_STAGE: Record<number, number> = { 1: 1, 2: 2, 3: 3, 4: 3, 5: 4, 6: 6, 7: 7, 8: 8, 9: 9 }

export type DecorKind = 'plant' | 'sofa' | 'rug' | 'cooler' | 'billiard' | 'pingpong' | 'cafe'
  | 'cafetable' | 'tv' | 'coffeetable' | 'beanbag' | 'bookshelf' | 'meeting' | 'armchair' | 'stool'
  | 'roundtable' | 'chair' | 'credenza' | 'whiteboard' | 'screen'

/** Visual furniture. `solid` items block their tiles (placed off every walking route). */
export const DECOR: { kind: DecorKind; x: number; y: number; w?: number; h?: number; color?: string }[] = [
  // Ruang Arsip
  { kind: 'rug', x: 3, y: 4, w: 5, h: 3, color: '#2dd4bf' },
  { kind: 'bookshelf', x: 8, y: 4 }, { kind: 'bookshelf', x: 8, y: 5 },
  { kind: 'plant', x: 2, y: 8 }, { kind: 'plant', x: 8, y: 8 },
  // Menara Pengamat
  { kind: 'rug', x: 14, y: 4, w: 5, h: 3, color: '#3aa7a0' },
  { kind: 'plant', x: 13, y: 8 }, { kind: 'plant', x: 19, y: 8 },
  // Ruang Strategi
  { kind: 'rug', x: 24, y: 4, w: 7, h: 3, color: '#8b6bd6' },
  { kind: 'plant', x: 24, y: 8 }, { kind: 'plant', x: 30, y: 8 },
  // Ruang Keuangan
  { kind: 'rug', x: 36, y: 4, w: 5, h: 3, color: '#d9a441' },
  { kind: 'plant', x: 35, y: 8 }, { kind: 'plant', x: 41, y: 8 },
  // Studio Siaran
  { kind: 'rug', x: 3, y: 15, w: 5, h: 3, color: '#4ac2c2' },
  { kind: 'plant', x: 2, y: 19 }, { kind: 'plant', x: 8, y: 19 },
  // Studio Desain
  { kind: 'rug', x: 36, y: 15, w: 5, h: 3, color: '#c56ba8' },
  { kind: 'bookshelf', x: 41, y: 16 },
  { kind: 'plant', x: 35, y: 19 }, { kind: 'plant', x: 41, y: 19 },
  // Ruang Bos: an executive office — desk zone on the left, report tray & display wall on the right; no sofas
  { kind: 'rug', x: 15, y: 14, w: 5, h: 5, color: '#e05c5c' },
  { kind: 'rug', x: 23, y: 15, w: 5, h: 3, color: '#7f1d1d' },
  { kind: 'bookshelf', x: 13, y: 13 }, { kind: 'bookshelf', x: 14, y: 13 },
  { kind: 'bookshelf', x: 29, y: 13 }, { kind: 'bookshelf', x: 30, y: 13 },
  { kind: 'screen', x: 23, y: 13, w: 4, color: '#f87171' },
  { kind: 'armchair', x: 16, y: 18 }, { kind: 'armchair', x: 18, y: 18 },
  { kind: 'credenza', x: 27, y: 19, w: 3 },
  { kind: 'plant', x: 13, y: 19 }, { kind: 'plant', x: 30, y: 19 }, { kind: 'plant', x: 19, y: 13 },
  // Ruang Radar: dashboards on the back wall, radar table left, PDCA wheel right
  { kind: 'rug', x: 7, y: 26, w: 7, h: 3, color: '#4ac26a' },
  { kind: 'screen', x: 6, y: 24, w: 3, color: '#4ade80' }, { kind: 'screen', x: 12, y: 24, w: 3, color: '#38bdf8' },
  { kind: 'bookshelf', x: 2, y: 28 },
  { kind: 'plant', x: 2, y: 24 }, { kind: 'plant', x: 19, y: 29 }, { kind: 'plant', x: 19, y: 26 },
]

/** Decor that only stands where you can walk over it (rugs) or sit on it (stools, bean bags, chairs). */
const isSolidDecor = (k: DecorKind) => !['rug', 'stool', 'beanbag', 'chair'].includes(k)

/** Kept for older callers: the layout is authored on the final grid now, so a point stays where it is. */
export function placed(p: { x: number; y: number }): { x: number; y: number } {
  return { x: p.x, y: p.y }
}

/** Ruang Rapat: where Tanya Tim conversations happen — a round table for 12 in the middle, spare chairs along the
 *  walls (18 seats in all, so new agents fit), a presentation screen and a whiteboard. */
export const MEETING: Room = {
  id: 11, key: 'meeting', name: 'RUANG RAPAT', stage: 'Rapat tim & Bos', x: 23, y: 23, w: 20, h: 8,
  color: '#38bdf8', glow: 'rgba(56,189,248,.16)', door: { x: 27, y: 23 }, stand: { x: 27, y: 24 }, interactables: [],
}
ROOMS.push(MEETING)
DECOR.push(
  { kind: 'rug', x: 30, y: 24, w: 7, h: 5, color: '#0c4a6e' },
  { kind: 'roundtable', x: 32, y: 25, w: 3, h: 3 },
  { kind: 'screen', x: 37, y: 24, w: 4, color: '#38bdf8' },
  { kind: 'whiteboard', x: 41, y: 27 },
  { kind: 'chair', x: 24, y: 29 }, { kind: 'chair', x: 25, y: 29 }, { kind: 'chair', x: 26, y: 29 },
  { kind: 'chair', x: 38, y: 29 }, { kind: 'chair', x: 39, y: 29 }, { kind: 'chair', x: 40, y: 29 },
  { kind: 'credenza', x: 24, y: 26, w: 1 },
  { kind: 'plant', x: 24, y: 24 }, { kind: 'plant', x: 41, y: 24 }, { kind: 'plant', x: 41, y: 29 },
)

/** Ruang Santai & Kafe: the breaks — café, billiard, ping-pong, TV corner, water cooler. */
export const LOUNGE: Room = {
  id: 10, key: 'lounge', name: 'RUANG SANTAI & KAFE', stage: 'Istirahat karyawan', x: 1, y: 33, w: 42, h: 8,
  color: '#f59e0b', glow: 'rgba(245,158,11,.16)', door: { x: 21, y: 33 }, stand: { x: 21, y: 34 }, interactables: [],
}
ROOMS.push(LOUNGE)
DECOR.push(
  // café along the west wall: back bar + counter (2 rows), stools in front, two café tables
  { kind: 'cafe', x: 3, y: 34, w: 7, h: 2, color: '#7c4a1e' },
  ...[3, 4, 5, 7, 8, 9].map(x => ({ kind: 'stool' as const, x, y: 36 })),
  { kind: 'cafetable', x: 4, y: 38 }, { kind: 'cafetable', x: 8, y: 38 },
  { kind: 'plant', x: 2, y: 39 }, { kind: 'plant', x: 11, y: 34 },
  // games in the middle
  { kind: 'billiard', x: 13, y: 35, w: 5, h: 3, color: '#0f6b4f' },
  { kind: 'pingpong', x: 23, y: 35, w: 5, h: 3, color: '#1d4ed8' },
  { kind: 'rug', x: 12, y: 34, w: 7, h: 5, color: '#14532d' },
  // TV corner along the east side: TV on the back wall, coffee table, two sofas facing it, bean bags
  { kind: 'tv', x: 33, y: 34, w: 5 },
  { kind: 'coffeetable', x: 34, y: 36, w: 3 },
  { kind: 'sofa', x: 32, y: 38, w: 3 }, { kind: 'sofa', x: 36, y: 38, w: 3 },
  { kind: 'beanbag', x: 40, y: 36 }, { kind: 'beanbag', x: 40, y: 38 },
  { kind: 'rug', x: 32, y: 35, w: 8, h: 5, color: '#7c2d12' },
  { kind: 'cooler', x: 30, y: 34 },
  { kind: 'plant', x: 41, y: 34 }, { kind: 'plant', x: 29, y: 39 }, { kind: 'plant', x: 20, y: 39 },
)

/** The corridors between the room rows (drawn as runners in the 3D floor). */
export const CORRIDORS: { x: number; y: number; w: number; h: number }[] = [
  { x: 1, y: 10, w: 42, h: 2 }, { x: 1, y: 21, w: 42, h: 2 }, { x: 1, y: 31, w: 42, h: 2 },
  { x: 10, y: 12, w: 2, h: 9 }, { x: 32, y: 12, w: 2, h: 9 }, { x: 21, y: 23, w: 2, h: 8 },
  { x: 10, y: 1, w: 2, h: 9 }, { x: 21, y: 1, w: 2, h: 9 }, { x: 32, y: 1, w: 2, h: 9 },
]

/** First interactable of a kind (used by 3D captions / tray so nothing is hard-coded). */
export function propOf(kind: TileKind): { x: number; y: number } {
  for (const r of ROOMS) for (const it of r.interactables) if (it.kind === kind) return { x: it.x, y: it.y }
  return { x: 0, y: 0 }
}

/** Where the Bos avatar starts: in front of the desk in the Bos room. */
export const BOSS_START = { x: 17, y: 16 }
/** The Bos' chair behind the desk (desk at 17,15): the Bos sits here, facing the room, while a desk panel is open. */
export const BOSS_DESK = { x: 17, y: 15 }
export const BOSS_SEAT = { x: 17, y: 14 }

/** Which room a panel belongs to: opening it walks the Bos there ('desk' = sit at the Bos desk). */
export const DIALOG_ROOM: Record<string, string> = {
  approval: 'desk', 'plan-queue': 'desk', 'region-report': 'desk', settings: 'control', reset: 'control',
  'data-api': 'archive', 'data-log': 'archive', trigger: 'archive',
  intel: 'intel', strategy: 'strategy', calendar: 'strategy', roadmap: 'strategy',
  margin: 'finance', design: 'design', broadcast: 'broadcast', radar: 'warroom', warroom: 'warroom',
  'team-chat': 'meeting',
}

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
  for (const d of DECOR) if (isSolidDecor(d.kind)) {          // the whole footprint (tables are 3 tiles deep)
    const h = d.kind === 'sofa' || d.kind === 'plant' || d.kind === 'cooler' || d.kind === 'tv' || d.kind === 'credenza' || d.kind === 'screen' ? 1 : d.h ?? 1
    for (let j = 0; j < h; j++) for (let i = 0; i < (d.w ?? 1); i++) if (grid[d.y + j]) grid[d.y + j][d.x + i] = true
  }
  return grid
}

export const SOLID = buildSolidGrid()
export const isWalkable = (x: number, y: number) =>
  x >= 0 && y >= 0 && x < MAP_W && y < MAP_H && !SOLID[y][x]

/* ------------------------------------------------------------------ */
/* Ruang Rapat: 12 chairs on a circle around the round table. One of     */
/* them — at the head, on the far (north) side — is the Bos chair: the    */
/* Bos sits there facing the whole team when Tanya Tim opens.             */
/* ------------------------------------------------------------------ */
export const MEETING_TABLE_SEATS = 12
export const MEETING_SEAT_RADIUS = 2.15
/** Ring index of the Bos chair (index i sits at angle i/12 · 360°; 9 = 270° = north side, facing the room). */
export const MEETING_BOSS_INDEX = 9

export function meetingCenter(): { x: number; y: number } | null {
  const t = DECOR.find(d => d.kind === 'roundtable')
  return t ? { x: t.x + ((t.w ?? 3) - 1) / 2, y: t.y + ((t.h ?? 3) - 1) / 2 } : null
}

/** The Bos chair at the round table: the tile the Bos walks to, the exact seat point, and the table centre to face. */
export const MEETING_BOSS = (() => {
  const c = meetingCenter() ?? { x: 0, y: 0 }
  const a = (MEETING_BOSS_INDEX / MEETING_TABLE_SEATS) * Math.PI * 2
  const seat = { x: c.x + Math.cos(a) * MEETING_SEAT_RADIUS, y: c.y + Math.sin(a) * MEETING_SEAT_RADIUS }
  return { tile: { x: Math.round(seat.x), y: Math.round(seat.y) }, seat, face: c }
})()

/** Where the Bos stands to use the Lemari Pengaturan (in front of it). */
export const CONTROL_SPOT = { x: 27, y: 14 }
