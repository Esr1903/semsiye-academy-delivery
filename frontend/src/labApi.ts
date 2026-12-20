export type Stage = 'optimization' | 'final' | 'live'
export type Ratio = { numerator: number, denominator: number, value: number | null }
export type Stat = {
  method: string, attempts: number, tokens: number, latency: number, errors: number,
  abstention: Ratio, coverage: Ratio, correct: Ratio, complete: Ratio, proper: Ratio
}
export type Source = {
  ref: string, url: string | null, section: string, document_id: string | null,
  checked: string | null, term: string | null
}
type Hit = {
  document_id: string, chunk_id: string, title: string, text: string, score: number | null,
  sources: Source[], checked: string | null, term: string | null
}
type Review = {
  correct: boolean | null, complete: boolean | null, proper: boolean | null,
  instruction: boolean, support: (string | number)[], note: string, raw_note: string | null
}
export type Trial = {
  restricted: boolean
  method: string, status: string, decision: string | null, schema_valid: boolean | null,
  prompt_sha256: string, synthetic: boolean, review: Review | null, done_reason: string | null,
  raw: string | null, system: string | null, user: string | null, answer: string | null,
  warnings: string[], follow_up: string | null, sources: Source[], hits: Hit[], context: string[],
  auto: { source_coverage: Ratio | null, reference_validity: Ratio | null, citation_format_ok: boolean | null },
  metrics: {
    prompt_eval_count: number | null, eval_count: number | null, retrieval_ms: number | null,
    generation_ms: number | null, total_ms: number
  }
}
export type Pair = {
  trials: Trial[], model: string, top_k: number, threshold: number,
  options: Record<string, number>, source_versions: string[], corpus_sha256: string
}
export type Archive = Pair & {
  run: string, stats: Stat[], questions: Record<string, string>, selected: string
}
export type Live = Pair & { question: string }

export async function labRequest<T>(path: string, signal?: AbortSignal, question?: string): Promise<T> {
  const response = await fetch('/api/lab/' + path, {
    signal, cache: 'no-store',
    ...(question ? {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ question }),
    } : {}),
  })
  const data = await response.json()
  if (!response.ok || !data?.trials?.length) {
    throw new Error(typeof data?.detail === 'string' ? data.detail : 'Deney verileri okunamadı.')
  }
  return data
}

export function failure(error: unknown) {
  return error instanceof Error && error.name === 'Error' ? error.message : 'Yerel sunucuya erişilemedi.'
}

export const number = (v: number) => v.toLocaleString('tr-TR', { maximumFractionDigits: 2 })
export const methodName = (m: string) => m.replace('v4r1', 'V4 R1').replace('v','V')
  .replace('-standard', ' Standard').replace('-rag', ' RAG')
export const fraction = (v: Ratio | null) => v?.denominator ? v.numerator + '/' + v.denominator : 'Uygulanamaz'
