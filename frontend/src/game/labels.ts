import type { Agent, AgentState } from './types'
import { ACTIVITY_LABEL } from './leisure'

/** Plain-language status for an agent, shared by the 3D name tags and the avatar strip (M11/M12). */
export const STATE_LABEL: Record<AgentState | 'boss', string> = {
  idle: 'Santai', walking: 'Berjalan', working: 'Kerja', thinking: 'Berpikir', waiting: 'Menunggu', boss: 'Bos',
}
const TOOL_LABEL: Record<string, string> = {
  berkas_wilayah: 'Menyusun laporan wilayah', riset_wilayah: 'Riset wilayah', 'hermes:riset_wilayah': 'Riset wilayah',
  'hermes:web_search': 'Riset web', tanya_tim: 'Menjawab Bos', siapkan_program: 'Menyiapkan program', analyst_scan: 'Membaca data',
  chat: 'Membalas chat', shelve_archive: 'Merapikan arsip',
  gsheet_sync: 'Menarik data Google Sheets', parse_file: 'Membaca berkas', ingest_api: 'Menarik data API',
  'hermes:ocr': 'Membaca gambar (OCR)', 'hermes:pustakawan': 'Mengenali sheet baru',
  style_learn: 'Mempelajari gaya desain', asset_extract: 'Memotong logo & foto produk',
}
export const toolLabel = (t: string) => TOOL_LABEL[t] ?? (t.startsWith('hermes:') ? 'Memakai AI' : 'Kerja')

export function statusText(a: Pick<Agent, 'state' | 'tool' | 'walking' | 'activity'>): string {
  if (a.tool && a.state !== 'idle' && !a.walking) return toolLabel(a.tool)
  if (a.activity && a.state === 'idle') return ACTIVITY_LABEL[a.activity.kind]
  return STATE_LABEL[a.walking ? 'walking' : a.state]
}

/** Friendly role names (the seeds keep the English ids for the backend). */
export const ROLE_LABEL: Record<string, string> = {
  data: 'Merapikan data', scout: 'Riset pasar & wilayah', strategi: 'Merancang program', kalender: 'Momen & jadwal',
  kalkulus: 'Keuangan', desainer: 'Desain materi', poster: 'Siaran & posting', pemantau: 'Memantau hasil',
}
