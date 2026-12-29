import type { Results, Figure } from './api'

const key = 'ia.history.v1'
const limit = 50
export interface Entry {
  id: string
  title: string
  pattern: string
  venue: string
  years: string
  figure: string
  model: string
  saved: number
  duration: number
  rows: Figure[]
}

// Do not persist FormData, uploaded bytes, credentials or the analysis graph.
export async function identify(
  form: FormData,
  config: {
    demo: string
    demoRevision: string
    revision: string
    service: string
  },
): Promise<Omit<Entry, 'rows' | 'saved' | 'duration'>> {
  const param = (name: string) => String(form.get(name) || '')
  const file = form.get('file') as File | null
  const demo = param('example') === '1'
  const text = param('text').trim()
  const bytes = file
    ? await file.arrayBuffer()
    : new TextEncoder().encode(demo ? config.demoRevision : text)
  const digest = new Uint8Array(await crypto.subtle.digest('SHA-256', bytes))
  const hash = Array.from(digest, (b) => b.toString(16).padStart(2, '0')).join('')
  const pattern = param('pattern'),
    venue = param('venue'),
    figure = param('figure')
  const model = param('model')
  const years = param('year') || [param('year_from'), param('year_to')].filter(Boolean).join('–')
  const extension = file?.name.split('.').pop()?.toLowerCase() || ''
  const id = JSON.stringify([
    config.revision,
    demo,
    hash,
    param('mode'),
    extension,
    pattern,
    venue,
    years,
    figure,
    param('deep'),
    model,
    model ? config.service : '',
  ])
  const title =
    file?.name ||
    (demo ? config.demo + '.pdf · 示例' : '粘贴文本 · ' + text.length + ' 字 · ' + hash.slice(0, 6))
  return { id, title, pattern, venue, years, figure, model }
}

function valid(item: Entry) {
  return (
    item &&
    [item.id, item.title, item.pattern, item.years, item.figure, item.venue, item.model].every(
      (v) => typeof v === 'string',
    ) &&
    Number.isFinite(item.saved) &&
    Number.isFinite(item.duration) &&
    Array.isArray(item.rows) &&
    item.rows.length > 0 &&
    item.rows.every(
      (r) =>
        r &&
        [r.id, r.title, r.pattern, r.venue, r.paper].every((v) => typeof v === 'string') &&
        (!r.reasons || (Array.isArray(r.reasons) && r.reasons.every((v) => typeof v === 'string'))),
    )
  )
}

export function readHistory(): Entry[] {
  try {
    const items = JSON.parse(localStorage.getItem(key) || '[]')
    return Array.isArray(items) ? items.filter(valid).slice(0, limit) : []
  } catch {
    return []
  }
}

export function remember(
  input: Awaited<ReturnType<typeof identify>>,
  data: Results,
  duration: number,
) {
  if (!data.rows.length) return
  const rows = data.rows.map(({ id, title, pattern, venue, year, paper, source, reasons }) => ({
    id,
    title,
    pattern,
    venue,
    year,
    paper,
    source,
    reasons,
  }))
  const record = { ...input, saved: Date.now(), duration, rows }
  const others = readHistory().filter((item) => item.id !== record.id)
  localStorage.setItem(key, JSON.stringify([record, ...others].slice(0, limit)))
}

export function removeHistory(id?: string) {
  if (!id) localStorage.removeItem(key)
  else localStorage.setItem(key, JSON.stringify(readHistory().filter((item) => item.id !== id)))
}
