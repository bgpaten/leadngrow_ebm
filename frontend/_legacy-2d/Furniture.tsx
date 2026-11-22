import type { DecorItem, Room } from './map'
import { ISO_TILE_W, ISO_TILE_H, isoProject } from './map'
import { cn } from '@/lib/utils'

/* ------------------------------------------------------------------ *
 * Visual-only isometric furniture for the virtual office.
 * Every piece is drawn with SVG primitives (no emoji, no external art).
 * Decor NEVER changes the logical grid: it is not added to SOLID and is
 * never hit-tested — click handling still belongs to SceneObject/agents.
 * ------------------------------------------------------------------ */

const ACCENT = '#2dd4bf'
const DARK = '#0d1620'
const MID = '#1b2b38'
const EDGE = '#3d5563'

function isoBox(topY: number, w: number, d: number, h: number, fill: string) {
  // Returns the 3 visible faces of an isometric box centered on a tile.
  const cx = 32
  const left = cx - w / 2, right = cx + w / 2
  const ty = topY, by = topY + d / 2, fy = topY + h + d / 2
  return {
    top: `${cx},${ty} ${right},${by} ${cx},${by + d / 2} ${left},${by}`,
    left: `${left},${by} ${cx},${by + d / 2} ${cx},${fy + d / 2 - d / 2} ${left},${fy - d / 2}`,
    right: `${cx},${by + d / 2} ${right},${by} ${right},${fy - d / 2} ${cx},${fy}`,
    // simplified flat front faces (kept readable at small zoom)
    frontL: `${left},${by} ${cx},${by + d / 2} ${cx},${fy} ${left},${fy - d / 2}`,
    frontR: `${cx},${by + d / 2} ${right},${by} ${right},${fy - d / 2} ${cx},${fy}`,
  }
}

/** Single-tile furniture renderers, keyed by decor kind. */
const SINGLE: Record<string, (color: string, i: number) => React.ReactNode> = {
  'gear-rack': (color) => {
    const f = isoBox(12, 34, 18, 30, MID)
    return <>
      <ellipse cx="32" cy="50" rx="20" ry="6" fill="#0009" />
      <polygon points={f.top} fill="#243744" stroke={EDGE} strokeWidth="1" />
      <polygon points={f.frontL} fill="#16232e" stroke={EDGE} strokeWidth="1" />
      <polygon points={f.frontR} fill="#1d2d3a" stroke={EDGE} strokeWidth="1" />
      {[0, 1, 2].map(s => (
        <g key={s}>
          <line x1="20" y1={27 + s * 8} x2="32" y2={33 + s * 8} stroke="#0a1118" strokeWidth="3" />
          <circle cx="24" cy={29 + s * 8} r="1.3" fill={s === 1 ? '#ef4444' : '#22c55e'} className={s === 1 ? 'decor-led-blink' : ''} />
          <circle cx="28" cy={31 + s * 8} r="1.1" fill={color} />
        </g>
      ))}
      <line x1="32" y1="32" x2="45" y2="25" stroke={EDGE} strokeWidth="1" />
    </>
  },
  'monitor-bank': (color) => (
    <>
      <ellipse cx="32" cy="49" rx="22" ry="6" fill="#0009" />
      {[0, 1, 2].map(s => {
        const bx = 14 + s * 10, by = 16 + s * 4
        return <g key={s}>
          <polygon points={`${bx},${by} ${bx + 14},${by + 5} ${bx + 14},${by + 20} ${bx},${by + 15}`}
            fill="#0a1118" stroke={EDGE} strokeWidth="1" />
          <polygon points={`${bx + 2},${by + 3} ${bx + 12},${by + 7} ${bx + 12},${by + 17} ${bx + 2},${by + 13}`}
            fill={s === 1 ? '#0d3b3b' : '#102b33'} />
          <polyline points={`${bx + 3},${by + 12} ${bx + 6},${by + 9} ${bx + 9},${by + 14} ${bx + 12},${by + 10}`}
            fill="none" stroke={color} strokeWidth="1.2" opacity=".9" />
          <line x1={bx + 7} y1={by + 16} x2={bx + 7} y2={by + 22} stroke={EDGE} strokeWidth="2" />
        </g>
      })}
    </>
  ),
  'control-desk': (color) => {
    const f = isoBox(26, 48, 22, 14, MID)
    return <>
      <ellipse cx="32" cy="50" rx="26" ry="7" fill="#0009" />
      <polygon points={f.top} fill="#2b3f4b" stroke={color} strokeWidth="1" />
      <polygon points={f.frontL} fill="#15232d" stroke={EDGE} strokeWidth="1" />
      <polygon points={f.frontR} fill="#1c2c38" stroke={EDGE} strokeWidth="1" />
      {/* control surface: faders + glowing buttons */}
      <line x1="20" y1="31" x2="42" y2="41" stroke="#0a1118" strokeWidth="6" />
      {[0, 1, 2, 3, 4].map(s => (
        <g key={s}>
          <circle cx={22 + s * 5} cy={32 + s * 2} r="1.6"
            fill={s % 2 ? color : '#d9a441'} className="decor-led-soft" />
          <line x1={20 + s * 5} y1={35 + s * 2} x2={20 + s * 5} y2={39 + s * 2} stroke="#0a1118" strokeWidth="1" />
        </g>
      ))}
      <rect x="33" y="30" width="10" height="7" rx="1" fill="#0a2426" stroke={color} strokeWidth=".8" transform="rotate(22 38 33)" />
    </>
  },
  'camera': (color) => (
    <>
      <ellipse cx="32" cy="51" rx="16" ry="5" fill="#0009" />
      <line x1="32" y1="26" x2="22" y2="50" stroke="#3b4b57" strokeWidth="2.5" />
      <line x1="32" y1="26" x2="42" y2="50" stroke="#3b4b57" strokeWidth="2.5" />
      <line x1="32" y1="26" x2="32" y2="51" stroke="#4b5d6a" strokeWidth="2.5" />
      <polygon points="20,18 38,14 44,20 26,25" fill="#1c2b36" stroke={EDGE} strokeWidth="1" />
      <polygon points="20,18 26,25 26,32 20,25" fill="#111c25" stroke={EDGE} strokeWidth="1" />
      <rect x="26" y="19" width="10" height="8" fill="#22323e" stroke={EDGE} strokeWidth=".8" />
      <ellipse cx="43" cy="20" rx="5" ry="4" fill="#0a1a1f" stroke={color} strokeWidth="1.4" />
      <ellipse cx="44" cy="20" rx="2.6" ry="2.2" fill={color} opacity=".8" />
      <circle cx="21" cy="16" r="2" fill="#ef4444" className="decor-rec" />
      <rect x="29" y="11" width="10" height="3" rx="1" fill="#3b4b57" />
    </>
  ),
  'softbox': (color, i) => (
    <>
      <ellipse cx="32" cy="51" rx="13" ry="4" fill="#0009" />
      <line x1="32" y1="24" x2="32" y2="50" stroke="#4b5d6a" strokeWidth="2.5" />
      <line x1="27" y1="50" x2="37" y2="50" stroke="#4b5d6a" strokeWidth="2" />
      <g transform={`rotate(${i % 2 ? 14 : -14} 32 20)`}>
        <rect x="16" y="8" width="32" height="20" rx="2" fill={i % 2 ? '#1b2f36' : '#232a3a'} stroke={EDGE} strokeWidth="1" />
        <rect x="19" y="11" width="26" height="14" rx="1" fill={i % 2 ? '#bff7ff' : '#ffe9c7'} opacity=".55" className="decor-glow" />
        <line x1="19" y1="18" x2="45" y2="18" stroke="#fff8" strokeWidth=".6" />
      </g>
    </>
  ),
  'onair-rug': (color) => (
    <>
      <polygon points="32,18 58,32 32,46 6,32" fill="#3a1218" stroke="#ef4444" strokeWidth="1.4" opacity=".85" />
      <polygon points="32,22 52,32 32,42 12,32" fill="none" stroke="#ef444480" strokeWidth=".8" />
      <text x="32" y="35" textAnchor="middle" fill="#ff6b6b" fontSize="8" fontFamily="monospace"
        fontWeight="700" letterSpacing="1" className="decor-onair">ON AIR</text>
    </>
  ),
  'work-desk': (color) => {
    const f = isoBox(24, 50, 24, 15, MID)
    return <>
      <ellipse cx="32" cy="52" rx="26" ry="7" fill="#0009" />
      {/* legs */}
      <line x1="14" y1="42" x2="14" y2="53" stroke="#0a1118" strokeWidth="3" />
      <line x1="50" y1="42" x2="50" y2="53" stroke="#0a1118" strokeWidth="3" />
      <polygon points={f.top} fill="#3a2b22" stroke="#a8764a" strokeWidth="1.2" />
      <polygon points={f.frontL} fill="#2a1f19" stroke="#7a5638" strokeWidth="1" />
      <polygon points={f.frontR} fill="#35261d" stroke="#7a5638" strokeWidth="1" />
      {/* monitor on desk */}
      <polygon points="22,14 40,20 40,33 22,27" fill="#0a1a20" stroke={color} strokeWidth="1.2" />
      <polygon points="24,17 38,22 38,30 24,25" fill="#0d3236" />
      <polyline points="25,24 29,21 32,26 36,22" fill="none" stroke={color} strokeWidth="1.2" />
      <line x1="31" y1="30" x2="31" y2="34" stroke={EDGE} strokeWidth="2" />
      {/* keyboard + mug */}
      <polygon points="26,34 38,39 34,41 22,36" fill="#16232e" stroke={EDGE} strokeWidth=".6" />
      <circle cx="44" cy="36" r="2.5" fill={color} opacity=".8" />
    </>
  },
  'office-chair': (color) => (
    <>
      <ellipse cx="32" cy="52" rx="13" ry="4" fill="#0009" />
      {/* 5-star base */}
      <line x1="32" y1="42" x2="32" y2="50" stroke="#4b5d6a" strokeWidth="2.5" />
      {[0,1,2,3,4].map(s => { const a = s*72*Math.PI/180; return <line key={s} x1="32" y1="49"
        x2={32+Math.cos(a)*9} y2={50+Math.sin(a)*3} stroke="#3b4b57" strokeWidth="1.4" /> })}
      {/* seat */}
      <polygon points="32,32 44,38 32,44 20,38" fill="#24323e" stroke={EDGE} strokeWidth="1" />
      {/* backrest */}
      <polygon points="22,20 42,28 42,38 22,30" fill="#1b2833" stroke={color} strokeWidth="1.2" />
      <line x1="25" y1="25" x2="39" y2="31" stroke={color} strokeWidth=".8" opacity=".5" />
    </>
  ),
  'door-frame': (color) => (
    <>
      <ellipse cx="32" cy="50" rx="15" ry="4" fill="#0009" />
      {/* doorway opening */}
      <polygon points="20,48 32,54 44,48 44,18 32,12 20,18" fill="#080e14" stroke={EDGE} strokeWidth="1" />
      {/* frame posts + lintel */}
      <polygon points="18,18 22,20 22,49 18,47" fill="#3b4b57" stroke={EDGE} strokeWidth=".6" />
      <polygon points="42,20 46,18 46,47 42,49" fill="#3b4b57" stroke={EDGE} strokeWidth=".6" />
      <polygon points="18,18 32,11 46,18 42,20 32,15 22,20" fill="#4b5d6a" stroke={color} strokeWidth="1" />
      {/* door panel slightly open */}
      <polygon points="22,22 32,17 32,49 22,46" fill="#24323e" stroke={EDGE} strokeWidth=".8" opacity=".85" />
      <circle cx="29" cy="34" r="1.6" fill={color} className="decor-led-soft" />
      {/* sign */}
      <rect x="25" y="8" width="14" height="5" rx="1" fill="#0b1a1d" stroke={color} strokeWidth=".7" />
      <circle cx="32" cy="10.5" r="1.1" fill="#22c55e" className="decor-led-blink" />
    </>
  ),
  'cable': (color) => (
    <path d="M4 30 L18 34 L24 28 L36 34 L44 29 L58 33" fill="none" stroke="#1a2830" strokeWidth="3" strokeLinecap="round" />
  ),
}

/** Render one decor item as an absolutely-positioned SVG. */
export function FurnitureItem({ item, index, room }: { item: DecorItem; index: number; room: Room }) {
  const color = item.color ?? room.color ?? ACCENT

  // Walls span several tiles: compute their screen bounds from both endpoints.
  const isWall = item.kind === 'wall-x' || item.kind === 'wall-y'
    || item.kind === 'low-wall-x' || item.kind === 'low-wall-y'
  if (isWall) {
    const len = item.len ?? 1
    const isX = item.kind === 'wall-x' || item.kind === 'low-wall-x'
    const end = isX ? isoProject(item.x + len, item.y) : isoProject(item.x, item.y + len)
    const start = isoProject(item.x, item.y)
    const H = item.h ?? (item.kind.startsWith('low') ? 18 : 46)
    const left = Math.min(start.x, end.x)
    const top = Math.min(start.y, end.y) - H
    const width = Math.abs(end.x - start.x) + ISO_TILE_W
    const height = Math.abs(end.y - start.y) + ISO_TILE_H + H
    const b0 = { x: start.x + ISO_TILE_W / 2 - left, y: start.y + ISO_TILE_H / 2 - top }
    const b1 = { x: end.x + ISO_TILE_W / 2 - left, y: end.y + ISO_TILE_H / 2 - top }
    const rise = H - 8
    const t0 = { x: b0.x, y: b0.y - rise }
    const t1 = { x: b1.x, y: b1.y - rise }
    const panels = Math.max(1, len * 2)
    return (
      <div className="decor-item decor-wall" style={{ left, top, width, height, zIndex: 2 }}>
        <svg viewBox={`0 0 ${width} ${height}`} width={width} height={height}>
          <defs>
            <linearGradient id={`wg-${index}`} x1="0" y1="0" x2="0" y2="1">
              <stop offset="0" stopColor="#1d2c38" />
              <stop offset="1" stopColor="#0b131b" />
            </linearGradient>
          </defs>
          <polygon points={`${b0.x},${b0.y} ${b1.x},${b1.y} ${t1.x},${t1.y} ${t0.x},${t0.y}`}
            fill={`url(#wg-${index})`} stroke={EDGE} strokeWidth="1.2" />
          {Array.from({ length: panels }, (_, p) => {
            const t = (p + 1) / (panels + 1)
            const bx = b0.x + (b1.x - b0.x) * t, by = b0.y + (b1.y - b0.y) * t
            const tx = t0.x + (t1.x - t0.x) * t, ty = t0.y + (t1.y - t0.y) * t
            return <line key={p} x1={bx} y1={by} x2={tx} y2={ty} stroke="#0a1218" strokeWidth="1" opacity=".7" />
          })}
          <line x1={t0.x} y1={t0.y} x2={t1.x} y2={t1.y} stroke={color} strokeWidth="2" className="decor-neon-line" />
          <line x1={b0.x} y1={b0.y} x2={b1.x} y2={b1.y} stroke={color} strokeWidth="1" opacity=".35" />
        </svg>
      </div>
    )
  }

  const p = isoProject(item.x, item.y)
  const w = 64, h = 56
  const renderer = SINGLE[item.kind]
  return (
    <div className="decor-item" style={{ left: p.x, top: p.y - 10, width: w, height: h }}>
      <svg viewBox={`0 0 ${w} ${h}`} width={w} height={h}>
        {renderer ? renderer(color, index) : null}
      </svg>
    </div>
  )
}

/** Depth key for sorting decor relative to agents/objects. */
export function decorDepth(item: DecorItem): number {
  const len = item.len ?? 1
  const ex = item.kind === 'wall-x' || item.kind === 'low-wall-x' ? item.x + len : item.x
  const ey = item.kind === 'wall-y' || item.kind === 'low-wall-y' ? item.y + len : item.y
  const base = (item.x + item.y + ex + ey) / 2
  if (item.kind === 'wall-x' || item.kind === 'wall-y' || item.kind === 'low-wall-x' || item.kind === 'low-wall-y') return base - 0.6
  if (item.kind === 'door-frame') return base + 0.1
  if (item.kind === 'onair-rug' || item.kind === 'cable') return base - 0.3
  return base + 0.2
}

/* ------------------------------------------------------------------ *
 * Shaped avatar — head, hair, torso, arms, legs, shadow.
 * Replaces the flat emoji bodies; keeps existing status/name labels.
 * ------------------------------------------------------------------ */
export function AvatarSprite({ color, face, state, boss = false }: {
  color: string; face: string; state?: string; boss?: boolean
}) {
  const skin = '#e8b892'
  const hair = boss ? '#20242c' : '#2e2a38'
  const jacket = boss ? '#7a2740' : color
  return (
    <svg viewBox="0 0 40 56" width="40" height="56" className={cn('avatar-svg', state && `avatar-${state}`)}>
      <ellipse cx="20" cy="52" rx="12" ry="3.4" fill="#000a" />
      {/* legs */}
      <polygon points="14,38 19,38 18,50 13,50" fill="#1b2430" stroke="#0a1118" strokeWidth=".8" />
      <polygon points="21,38 26,38 27,50 22,50" fill="#1b2430" stroke="#0a1118" strokeWidth=".8" />
      <rect x="12" y="49" width="7" height="3" rx="1" fill="#0d141c" />
      <rect x="21" y="49" width="7" height="3" rx="1" fill="#0d141c" />
      {/* torso / jacket */}
      <polygon points="20,21 30,25 29,40 20,43 11,40 10,25" fill={jacket} stroke="#0a1118" strokeWidth="1" />
      <polygon points="20,21 30,25 29,40 20,43" fill="#0004" />
      <polygon points="18,22 22,22 20,34" fill={boss ? '#d9a441' : '#e6f7f7'} opacity=".9" />
      {/* arms */}
      <polygon points="10,26 6,34 9,36 13,29" fill={jacket} stroke="#0a1118" strokeWidth=".8" />
      <polygon points="30,26 34,34 31,36 27,29" fill={jacket} stroke="#0a1118" strokeWidth=".8" />
      <circle cx="8" cy="35" r="2.2" fill={skin} />
      <circle cx="32" cy="35" r="2.2" fill={skin} />
      {/* head */}
      <rect x="18" y="17" width="4" height="5" fill={skin} />
      <circle cx="20" cy="12" r="9" fill={skin} stroke="#0a1118" strokeWidth="1" />
      <path d="M11 12 Q11 2 20 3 Q29 2 29 12 Q25 7 20 7 Q15 7 11 12" fill={hair} />
      <circle cx="17" cy="13" r="1.2" fill="#1a1a22" />
      <circle cx="23" cy="13" r="1.2" fill="#1a1a22" />
      <path d="M18 17 Q20 19 22 17" fill="none" stroke="#a86a52" strokeWidth=".9" />
      {/* role glyph badge */}
      <text x="20" y="34" textAnchor="middle" fontSize="9" fill="#fff" opacity=".92">{face}</text>
      {boss && <polygon points="20,4 22,9 27,9 23,12 25,17 20,14 15,17 17,12 13,9 18,9"
        fill="#d9a441" stroke="#7a5a10" strokeWidth=".5" transform="translate(0,-3) scale(.6) translate(13,2)" />}
    </svg>
  )
}
