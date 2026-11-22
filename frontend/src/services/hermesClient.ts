import type { WsEvent, Campaign } from '../game/types'

/**
 * MOCK tool layer used by the local simulation (mock mode). Real backend calls
 * go through services/officeClient.ts -> leadngrow-bridge; the browser never
 * talks to the Hermes gateway directly.
 */

export const REQUIRED_TOOLS = [
  'ingest_api', 'parse_file', 'scraper', 'generate_campaign',
  'approval_gate', 'trigger_engine', 'calc_margin', 'pdca_metrics',
]

type EventHandler = (e: WsEvent) => void
const handlers = new Set<EventHandler>()

export function onHermesEvent(fn: EventHandler) {
  handlers.add(fn)
  return () => handlers.delete(fn)
}
export function emit(e: WsEvent) { handlers.forEach(h => h(e)) }

const sleep = (ms: number) => new Promise(r => setTimeout(r, ms))

class HermesClient {
  // Local mock: emits events that the scene/store consume.
  mockEnabled = true

  async callTool(name: string, args: Record<string, unknown> = {}): Promise<unknown> {
    // MOCK: realistic-looking payloads, no fabricated business numbers presented
    // as real — these are clearly demo values from the event generator.
    await sleep(120)
    switch (name) {
      case 'ingest_api': {
        const rows = 128
        emit({ type: 'data.ingested', source: String(args.url || args.endpoint || 'wms-inventory') })
        return { ok: true, rows, source: args.url ?? args.endpoint }
      }
      case 'parse_file': return { ok: true, rows: 64, schema: ['SKU', 'Inventory', 'Price', 'Sales'], preview: [{ SKU: 'SKU-001', Inventory: 150, Price: 45000, Sales: 23 }] }
      case 'scraper': return {
        ok: true,
        findings: [
          { source: 'GoFood', title: 'Promo kompetitor', detail: 'Diskon 30-40% area Jagakarsa' },
          { source: 'Tren', title: 'Pencarian "promo bulanan"', detail: 'Naik +18% minggu ini' },
          { source: 'Instagram', title: 'Pin menjelang gajian', detail: '12 pin, 5 TikTok tanggal gajian' },
        ],
      }
      case 'generate_campaign': return { ok: true, campaignId: args.title ?? 'demo', assets: 2 }
      case 'calc_margin': {
        const disc = Number(args.discountPct ?? 25)
        return { ok: true, valid: disc <= 30, discountPct: disc, netMarginPct: disc <= 30 ? 21 : 12 }
      }
      case 'approval_gate': return { ok: true, decision: args.decision ?? 'APPROVE' }
      case 'trigger_engine': return { ok: true, scheduled: true, label: args.label ?? 'trigger' }
      case 'pdca_metrics': return { ok: true, views: 18450, comments: 286, conversions: 312, roiPct: 34.8 }
      default: return { ok: true }
    }
  }

  // Convenience wrappers used by dialogs.
  parseFile(name: string) { return this.callTool('parse_file', { fileName: name }) }
  calcMargin(discountPct: number) { return this.callTool('calc_margin', { discountPct }) }
  approve(id: string) { return this.callTool('approval_gate', { campaignId: id, decision: 'APPROVE' }) }
  reject(id: string) { return this.callTool('approval_gate', { campaignId: id, decision: 'REJECT' }) }
  ingestApi(endpointId: string, url: string) { return this.callTool('ingest_api', { endpoint: endpointId, url }) }
  scrape(platform = 'all') { return this.callTool('scraper', { platform }) }
  generateCampaign(draft: Record<string, unknown>) { return this.callTool('generate_campaign', draft) }
  pdcaMetrics(campaignId: string) { return this.callTool('pdca_metrics', { campaignId }) }
  fireTrigger(label: string) { return this.callTool('trigger_engine', { label }) }

}

export const hermesClient = new HermesClient()

/** Demo scenario branch definitions (PRD 6.2). */
export const DEMO_BRANCHES: { path: Campaign['path']; title: string; discountPct: number }[] = [
  { path: 'pass', title: 'Laporan_Penjualan_Oktober.pdf · Reaktivasi', discountPct: 25 },
  { path: 'reject', title: 'Bundle Hemat Ramadan · Bonding', discountPct: 35 },
  { path: 'revise', title: 'Akuisisi Gajian Awal · Akuisisi', discountPct: 28 },
]
