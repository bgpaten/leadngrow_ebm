import { useOffice } from './store'
import { ROOM_FOR_STAGE, getRoom } from './map'
import type { Campaign } from './types'
import { cn } from '@/lib/utils'

/**
 * PRD §4.2 Kanban as a glass overlay on top of the office (toggle: PIPELINE / key P).
 * Read-only on purpose: the pipeline owns stage moves; the Bos acts through the
 * Approval Gate. Clicking a card glides the camera to the room handling it.
 */
const COLUMNS: { key: string; title: string; hint: string; match: (c: Campaign) => boolean }[] = [
  { key: 'raw', title: 'Backlog & Raw Data', hint: 'Tahap 1–2', match: c => c.stage <= 2 && c.status !== 'REJECTED' },
  { key: 'plan', title: 'Planning & Financials', hint: 'Tahap 3–5', match: c => c.stage >= 3 && c.stage <= 5 && c.status !== 'REJECTED' },
  { key: 'gate', title: 'Pending Approval Gate', hint: 'Tahap 6', match: c => c.status === 'PAUSED_FOR_HUMAN_VALIDATION' || (c.stage === 6 && c.status !== 'REJECTED') },
  { key: 'asset', title: 'Asset Generation', hint: 'Tahap 7', match: c => c.stage === 7 && c.status !== 'REJECTED' },
  { key: 'pub', title: 'Publishing & Schedule', hint: 'Tahap 8', match: c => c.stage === 8 && c.status !== 'REJECTED' },
  { key: 'pdca', title: 'Active Monitoring / PDCA', hint: 'Tahap 9', match: c => c.stage === 9 && c.status !== 'REJECTED' },
]
const OBJ_ICON: Record<string, string> = { acquisition: '🎯', bonding: '🤝', reactivation: '🔄' }

export function PipelineOverlay() {
  const open = useOffice(s => s.pipelineOpen)
  const campaigns = useOffice(s => s.campaigns)
  const focusOn = useOffice(s => s.focusOn)
  const setDialog = useOffice(s => s.setDialog)
  if (!open) return null
  const archived = campaigns.filter(c => c.status === 'REJECTED')

  const openCard = (c: Campaign) => {
    if (c.status === 'PAUSED_FOR_HUMAN_VALIDATION') { setDialog({ kind: 'approval', campaignId: c.id }); return }
    focusOn(getRoom(ROOM_FOR_STAGE[c.stage] ?? 1).stand)
  }

  return (
    <section className="pipeline-overlay glass" aria-label="Papan Kanban kampanye">
      <header>
        <b>PIPELINE KAMPANYE</b><span className="muted">{campaigns.length} kampanye · klik kartu untuk melihat ruangannya</span>
        <button className="panel-close" onClick={() => useOffice.setState({ pipelineOpen: false })} aria-label="Tutup pipeline">✕</button>
      </header>
      <div className="kanban">
        {COLUMNS.map(col => {
          const cards = campaigns.filter(col.match)
          return (
            <div key={col.key} className={cn('kanban-col', col.key === 'gate' && cards.length > 0 && 'alert')}>
              <div className="kanban-head"><b>{col.title}</b><span>{col.hint} · {cards.length}</span></div>
              {cards.map(c => (
                <button key={c.id} className="kanban-card" onClick={() => openCard(c)}>
                  <span className="kc-title">{OBJ_ICON[c.objective]} {c.title}</span>
                  <span className="kc-meta">
                    <span className={cn('fin-badge', c.discountPct <= 30 ? 'ok' : 'bad')}>{c.discountPct}%</span>
                    {c.netMarginPct > 0 && <span className={cn('fin-badge', c.netMarginPct >= 20 ? 'ok' : 'bad')}>m {c.netMarginPct}%</span>}
                    <span className="kc-status">{c.status === 'PAUSED_FOR_HUMAN_VALIDATION' ? '⚑ TTD' : c.status}</span>
                  </span>
                  {c.strategy?.headline && <span className="kc-sub">{c.strategy.headline}</span>}
                </button>
              ))}
            </div>
          )
        })}
      </div>
      {archived.length > 0 && (
        <footer><b>Diarsipkan (ditolak):</b> {archived.map(c => <span key={c.id} className="archived-chip">{c.title} · tahap {c.stage}</span>)}</footer>
      )}
    </section>
  )
}
