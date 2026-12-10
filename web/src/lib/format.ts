export const METRIC_LABELS: Record<string, string> = {
  context_recall: 'Context recall',
  context_precision: 'Context precision',
  faithfulness: 'Faithfulness',
  answer_relevancy: 'Answer relevancy',
  hit_rate: 'Hit rate',
  mrr: 'MRR',
  answer_f1: 'Answer F1',
}

/** What each metric asks, in the brief's own words. */
export const METRIC_QUESTIONS: Record<string, string> = {
  context_recall: 'Did search find the right passages?',
  context_precision: 'Did it rank them near the top?',
  faithfulness: 'Did the answer stick to those passages?',
  answer_relevancy: 'Did it actually answer the question?',
  hit_rate: 'Was the source passage anywhere in the top results?',
  mrr: 'How near the top was the source passage?',
  answer_f1: 'Word overlap between the answer and the reference answer.',
}

export const METRIC_ORDER = ['context_recall', 'context_precision', 'faithfulness', 'answer_relevancy', 'hit_rate', 'mrr', 'answer_f1']

export const score = (v: number | null | undefined, digits = 3) => (v === null || v === undefined ? '–' : v.toFixed(digits))

export const ms = (v: number | null | undefined) =>
  v === null || v === undefined ? '–' : v >= 1000 ? `${(v / 1000).toFixed(2)} s` : `${Math.round(v)} ms`

export const inr = (v: number | null | undefined) =>
  v === null || v === undefined ? '–' : `₹${v > 0 && v < 0.01 ? v.toFixed(4) : v.toFixed(2)}`

export const usd = (v: number | null | undefined) =>
  v === null || v === undefined ? '–' : `$${v > 0 && v < 0.01 ? v.toFixed(5) : v.toFixed(2)}`

export const int = (v: number | null | undefined) => (v === null || v === undefined ? '–' : v.toLocaleString('en-IN'))

export function when(iso: string | null | undefined) {
  if (!iso) return '–'
  const d = new Date(iso)
  const diff = (Date.now() - d.getTime()) / 1000
  if (diff < 60) return 'just now'
  if (diff < 3600) return `${Math.floor(diff / 60)} min ago`
  if (diff < 86400) return `${Math.floor(diff / 3600)} h ago`
  return d.toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' })
}

export function describeSetup(cfg: Record<string, unknown>) {
  const parts = [`${cfg.chunk_size}-token chunks`]
  parts.push(cfg.search_mode === 'hybrid' ? 'keyword + vector search' : cfg.search_mode === 'keyword' ? 'keyword search' : 'vector search')
  if (cfg.reranker) parts.push(`reranked from top ${cfg.rerank_candidates}`)
  parts.push(`${cfg.top_k} passages`)
  return parts.join(', ')
}

export const modelName = (m: unknown) => String(m ?? '').replace(/^(openai|local|flashrank):/, '')

/** A setup described as a sentence anyone can follow. */
export function plainSetup(cfg: Record<string, unknown>) {
  const words = Math.round((Number(cfg.chunk_size) * 0.75) / 10) * 10
  const search =
    cfg.search_mode === 'hybrid'
      ? 'searches by meaning and by exact words together'
      : cfg.search_mode === 'keyword'
        ? 'searches by exact words'
        : 'searches by meaning'
  const rerank = cfg.reranker ? `, has a second model re-sort the best ${cfg.rerank_candidates}` : ''
  return `Splits documents into passages of about ${words} words, ${search}${rerank}, then reads the top ${cfg.top_k} before answering.`
}
