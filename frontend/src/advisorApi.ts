export type Source = {
  ref: string
  document_id: string
  university: string
  section: string
  url: string
  checked: string
  term: string | null
}

export type Reply = {
  status: 'answered' | 'insufficient'
  answer: string
  warnings: string[]
  sources: Source[]
  document_ids: string[]
  follow_up: string | null
}

const errors = new Map([
  ['model_missing', 'Yerel danışman modeli bulunamadı.'],
  ['model_unavailable', 'Yerel model hizmetine ulaşılamıyor.'],
  ['timeout', 'Yanıt için bekleme süresi doldu.'],
  ['invalid_response', 'Yanıt veya kaynakları doğrulanamadı.'],
  ['search_unavailable', 'Yerel indeks, arama modeli veya kaynak izinleri doğrulanamadı. Ön kontrolü çalıştırıp tekrar deneyin.'],
  ['empty_corpus', 'Şu anda kullanılabilir izinli rehber yok.'],
  ['busy', 'Danışman başka bir soruyu işliyor.'],
])

function record(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null
}

function text(value: unknown): value is string {
  return typeof value === 'string' && !!value.trim()
}

function trusted(source: unknown): source is Source {
  if (!record(source) || !text(source.url) || !text(source.section) ||
      !text(source.university) || !text(source.document_id) || !text(source.ref) ||
      !/^[MT]\d{2}$/.test(source.ref) || !(source.term === null || text(source.term)) ||
      !text(source.checked) || !/^\d{4}-\d{2}-\d{2}$/.test(source.checked) ||
      !Number.isFinite(Date.parse(source.checked)) ||
      new Date(source.checked).toISOString().slice(0, 10) !== source.checked) return false

  try {
    const url = new URL(source.url)
    const host = source.ref.startsWith('M') ? 'metu.edu.tr' : 'tum.de'
    return url.protocol === 'https:' && !url.username && !url.password && !url.port &&
      (url.hostname === host || url.hostname.endsWith('.' + host))
  } catch {
    return false
  }
}

function validReply(data: unknown): data is Reply {
  if (!record(data) || !text(data.answer) || !Array.isArray(data.sources) ||
      !Array.isArray(data.warnings) || !data.warnings.every(text) ||
      !(data.follow_up === null || text(data.follow_up))) return false
  const ids = data.document_ids
  const sources = data.sources
  if (!Array.isArray(ids) || !ids.every(text) || !sources.every(trusted)) return false
  if (data.status === 'insufficient') return !sources.length && !ids.length && !data.follow_up
  return data.status === 'answered' && ids.length > 0 &&
    ids.every(id => sources.some(s => s.document_id === id)) &&
    sources.every(s => ids.includes(s.document_id))
}

export async function ask(question: string, signal: AbortSignal): Promise<Reply> {
  const response = await fetch('/api/advisor', {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ question }), signal, redirect: 'error', mode: 'same-origin',
    cache: 'no-store', referrerPolicy: 'no-referrer',
  })
  const data: unknown = await response.json()
  if (response.ok && validReply(data)) return data
  const status = record(data) && text(data.status) ? data.status : ''
  throw new AdvisorError(errors.get(status) ?? 'Danışmandan geçerli bir yanıt alınamadı.')
}

export class AdvisorError extends Error {}
