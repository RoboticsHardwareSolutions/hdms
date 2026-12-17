// Small formatting helpers shared by the registry views.

export const ITEM_TYPES = ['P', 'A', 'D', 'E', 'B', 'C', 'G'] as const
export type ItemType = (typeof ITEM_TYPES)[number]

export const UOMS = ['шт', 'м', 'кг', 'м2', 'л'] as const
export const FILE_ROLES = ['model', 'drawing', 'schematic', 'pcb', 'manual', 'other'] as const
export type FileRole = (typeof FILE_ROLES)[number]

export const SYSTEM_ROLES = ['reader', 'engineer', 'approver', 'admin'] as const

/** `GAD.32.00002` from its parts — mirrors the backend's generated `display_sku`. */
export function skuOf(project: string, type: string, group: string, sequence: number): string {
  return `${project}${type}.${group}.${String(sequence).padStart(5, '0')}`
}

export function formatDateTime(value: string | null | undefined, locale: string): string {
  if (!value) return '—'
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return value
  return new Intl.DateTimeFormat(locale === 'ru' ? 'ru-RU' : 'en-GB', {
    dateStyle: 'medium',
    timeStyle: 'short',
  }).format(date)
}

export function formatDate(value: string | null | undefined, locale: string): string {
  if (!value) return '—'
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return value
  return new Intl.DateTimeFormat(locale === 'ru' ? 'ru-RU' : 'en-GB', { dateStyle: 'medium' }).format(date)
}

export function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KiB`
  return `${(bytes / (1024 * 1024)).toFixed(1)} MiB`
}

/** Splits "M1, M2 ,M3" → ["M1","M2","M3"]; joins back with ", ". */
export function splitRefDes(value: string): string[] {
  return value
    .split(',')
    .map((s) => s.trim())
    .filter((s) => s.length > 0)
}

export async function copyText(text: string): Promise<boolean> {
  try {
    await navigator.clipboard.writeText(text)
    return true
  } catch {
    return false
  }
}

export function isEmptyObject(value: unknown): boolean {
  return typeof value === 'object' && value !== null && Object.keys(value).length === 0
}
