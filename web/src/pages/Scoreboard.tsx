import { ChevronDown, ChevronRight, CircleCheck, CircleX } from 'lucide-react'
import { Fragment, useMemo, useState } from 'react'
import { Link, useParams } from 'react-router'
import { isFinal, useGate, useResults, useRun, useSetBaseline } from '@/api/hooks'
import type { RunResult } from '@/api/client'
import { ErrorNote, Guide, Loading, Panel, ScoreBar, Status, TargetMark } from '@/components/bits'
import { Explain, Term } from '@/components/Term'
import { CompareSetups } from '@/components/CompareSetups'
import { Button } from '@/components/ui/button'
import { Select } from '@/components/ui/input'
import { inr, int, METRIC_LABELS, METRIC_ORDER, modelName, ms, score, usd, when } from '@/lib/format'
import type { TermKey } from '@/lib/glossary'
import { cn } from '@/lib/utils'

type Metric = { mean: number; n: number; missing: number }
type SetupRow = {
  setup_id: string
  name: string
  config: Record<string, unknown>
  rank: number
  n: number
  n_errors: number
  quality: number | null
  metrics: Record<string, Metric>
  latency_p50_ms: number | null
  latency_p95_ms: number | null
  cost_per_question_usd: number | null
  cost_per_question_inr: number | null
  tokens_per_question: number | null
}
type Example = { test_case_id: string; winner: number; other: number }
type Insight = {
  vs_setup_id: string
  text: string
  metric_deltas: { metric: string; from: number; to: number }[]
  examples_better: Example[]
  examples_worse: Example[]
}
type Summary = {
  quality_basis: string[]
  setups: SetupRow[]
  recommended_setup_id: string | null
  recommendation: string
  insights: Insight[]
  judge_model?: string | null
  n_questions?: number
}

export function Scoreboard() {
  const { id = '', runId = '' } = useParams()
  const run = useRun(runId)
  const final = isFinal(run.data)
  const summary = run.data?.summary as Summary | null | undefined
  const gate = useGate(runId, !!run.data && ['completed', 'budget_exceeded'].includes(run.data.status))
  const setBaseline = useSetBaseline(id)
  // All results of the recommended setup: gives the question text behind each insight's examples.
  const winnerResults = useResults(runId, { setup_id: summary?.recommended_setup_id ?? undefined, limit: 500 }, !!summary?.recommended_setup_id)
  const questions = useMemo(
    () => Object.fromEntries((winnerResults.data?.items ?? []).map((r) => [r.test_case_id, r.question])),
    [winnerResults.data],
  )

  if (run.isLoading) return <Loading />
  if (run.error) return <ErrorNote error={run.error} />
  const r = run.data!
  const names = Object.fromEntries(Object.entries((r.snapshot.setups ?? {}) as Record<string, { name: string }>).map(([k, v]) => [k, v.name]))
  const progress = r.jobs_total ? r.jobs_done / r.jobs_total : 0

  return (
    <div className="space-y-8">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <Link to={`/projects/${id}/runs`} className="text-sm text-steel hover:text-ink">Runs and results</Link>
          <h2 className="mt-1 flex flex-wrap items-center gap-3">
            Scoreboard <Status value={r.status} />
            {r.is_baseline && <span className="rounded bg-ink px-2 py-0.5 text-xs font-medium text-white">Baseline</span>}
          </h2>
          <p className="num mt-1 text-sm text-steel">
            {r.test_set_name} v{r.test_set_version}, {summary?.n_questions ?? r.subset ?? 'all'} questions. Started {when(r.created_at)}
            {r.trigger === 'ci' ? ` by the GitHub check${r.git_sha ? ` at ${r.git_sha.slice(0, 7)}` : ''}` : r.trigger === 'cli' ? ' from the command line' : ''}.
            {' '}{int(r.tokens_used)} tokens, {usd(r.cost_usd)}.
          </p>
        </div>
        {r.status === 'completed' && !r.is_baseline && (
          <div className="flex items-center gap-2">
            <Button variant="secondary" disabled={setBaseline.isPending} onClick={() => setBaseline.mutate(runId)}>
              Set as baseline
            </Button>
            <Explain k="baseline" />
          </div>
        )}
      </div>
      <ErrorNote error={setBaseline.error ?? r.error} />

      {!final && (
        <Panel className="p-5">
          <p className="text-sm">
            Answering and grading questions: {r.jobs_done} of {r.jobs_total} batches done. The scoreboard appears here when it
            finishes. You can leave this page; the run keeps going.
          </p>
          <div className="mt-3 h-2 overflow-hidden rounded-full bg-rule">
            <div className="h-full rounded-full bg-steel transition-[width] duration-700" style={{ width: `${Math.max(3, progress * 100)}%` }} />
          </div>
        </Panel>
      )}

      {summary && (
        <Guide id="scoreboard" title="How to read the scoreboard">
          The dark band names the setup to ship and why. In the table, every score runs from 0 to 1, and higher is better;
          the best in each column is in bold. Click the ? beside a column to see what it measures. Below, compare it with the other
          setups, then open single answers to see exactly what search found.
        </Guide>
      )}
      {summary && <Board summary={summary} questions={questions} />}

      {final && summary && summary.setups.filter((s) => s.n > 0).length >= 2 && (
        <CompareSetups
          runId={runId}
          setups={summary.setups.filter((s) => s.n > 0).map((s) => ({ setup_id: s.setup_id, name: s.name, rank: s.rank }))}
          recommendedId={summary.recommended_setup_id}
        />
      )}

      {gate.data && <GatePanel gate={gate.data} />}
      {summary && <Drilldown runId={runId} names={names} basis={summary.quality_basis} />}
    </div>
  )
}

function Board({ summary, questions }: { summary: Summary; questions: Record<string, string> }) {
  const rec = summary.setups.find((s) => s.setup_id === summary.recommended_setup_id)
  const shown = METRIC_ORDER.filter((m) => summary.setups.some((s) => s.metrics[m]))
  const judged = summary.quality_basis.includes('faithfulness')
  const best = (m: string) => Math.max(...summary.setups.map((s) => s.metrics[m]?.mean ?? -1))

  return (
    <section className="overflow-hidden rounded-xl bg-ink text-white">
      {rec && (
        <div className="flex flex-wrap items-center gap-5 px-6 py-6 md:px-8">
          <TargetMark size={52} />
          <div className="min-w-0 flex-1">
            <p className="text-sm text-steel-light">Ship this setup</p>
            <p className="display text-3xl font-semibold leading-tight md:text-4xl">{rec.name}</p>
            <p className="mt-1 max-w-3xl text-sm text-white/75">{summary.recommendation}</p>
          </div>
          <dl className="num grid grid-cols-3 gap-6 text-right">
            <div><dt className="text-xs text-steel-light">Quality</dt><dd className="text-2xl font-semibold text-marker">{score(rec.quality)}</dd></div>
            <div><dt className="text-xs text-steel-light">Slow-case time</dt><dd className="text-2xl font-semibold">{ms(rec.latency_p95_ms)}</dd></div>
            <div><dt className="text-xs text-steel-light">Per question</dt><dd className="text-2xl font-semibold">{inr(rec.cost_per_question_inr)}</dd></div>
          </dl>
        </div>
      )}
      <div className="bg-panel text-ink">
        <div className="overflow-x-auto">
          <table className="num w-full min-w-[860px] text-sm">
            <thead className="text-left text-steel">
              <tr className="border-b border-rule">
                <th className="w-16 py-3 pl-6 font-normal">Rank</th>
                <th className="font-normal">Setup</th>
                <th className="w-56 font-normal"><span className="inline-flex items-center gap-1.5">Quality <Explain k="quality" /></span></th>
                {shown.map((m) => (
                  <th key={m} className="px-2 text-right font-normal">
                    <span className="inline-flex items-center gap-1.5">{METRIC_LABELS[m]} <Explain k={m as TermKey} /></span>
                  </th>
                ))}
                <th className="px-2 text-right font-normal">Typical time</th>
                <th className="px-2 text-right font-normal"><span className="inline-flex items-center gap-1.5">Slow case <Explain k="latency" /></span></th>
                <th className="pr-6 pl-2 text-right font-normal"><span className="inline-flex items-center gap-1.5">Cost per question <Explain k="cost" /></span></th>
              </tr>
            </thead>
            <tbody>
              {summary.setups.map((s) => {
                const isRec = s.setup_id === summary.recommended_setup_id
                return (
                  <tr key={s.setup_id} className={cn('border-b border-rule last:border-0', isRec && 'bg-marker/12')}>
                    <td className="py-4 pl-6 text-lg font-semibold text-steel">{s.rank}</td>
                    <td className="pr-4">
                      <span className="flex items-center gap-2 font-medium">
                        {isRec && <TargetMark size={16} />}
                        {s.name}
                      </span>
                      <span className="block text-xs text-steel">
                        {String(s.config.chunk_size)} tokens, {s.config.search_mode === 'hybrid' ? 'hybrid' : String(s.config.search_mode)}
                        {s.config.reranker ? ', reranked' : ''}, {modelName(s.config.answer_model)}
                      </span>
                      {!!s.n_errors && <span className="block text-xs text-fail">{s.n_errors} questions failed</span>}
                    </td>
                    <td className="pr-4">
                      <span className="flex items-center gap-3">
                        <span className="w-12 text-base font-semibold">{score(s.quality)}</span>
                        <ScoreBar value={s.quality} best={isRec} animate />
                      </span>
                    </td>
                    {shown.map((m) => {
                      const v = s.metrics[m]
                      return (
                        <td key={m} className={cn('px-2 text-right', v && v.mean === best(m) && 'font-semibold')}>
                          {score(v?.mean)}
                          {!!v?.missing && <span className="block text-xs text-steel" title="The judge could not score these">{v.missing} unscored</span>}
                        </td>
                      )
                    })}
                    <td className="px-2 text-right">{ms(s.latency_p50_ms)}</td>
                    <td className="px-2 text-right">{ms(s.latency_p95_ms)}</td>
                    <td className="pr-6 pl-2 text-right">
                      {inr(s.cost_per_question_inr)}
                      <span className="block text-xs text-steel">{usd(s.cost_per_question_usd)}</span>
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
        <p className="border-t border-rule px-6 py-3 text-xs text-steel">
          {judged
            ? `Quality is the mean of context recall, context precision, faithfulness and answer relevancy, graded by ${modelName(summary.judge_model) || 'the judge model'}.`
            : 'Quality is the mean of hit rate and MRR: whether search found the passage that answers each question, and how near the top. Written answers were not graded because you are in offline mode; add an OpenAI key in Settings to grade them.'}{' '}
          Cost covers embedding the question and writing the answer, not grading.
        </p>
      </div>
      {!!summary.insights.length && (
        <div className="space-y-px bg-rule">
          {summary.insights.map((i) => (
            <InsightRow key={i.vs_setup_id} i={i} questions={questions} recommendedId={summary.recommended_setup_id} />
          ))}
        </div>
      )}
    </section>
  )
}

function InsightRow({ i, questions, recommendedId }: { i: Insight; questions: Record<string, string>; recommendedId: string | null }) {
  const [open, setOpen] = useState(false)
  const hasExamples = i.examples_better.length + i.examples_worse.length > 0
  return (
    <div className="bg-panel px-6 py-4 text-ink">
      <div className="flex items-start justify-between gap-4">
        <p className="max-w-4xl">{i.text}</p>
        {hasExamples && (
          <button onClick={() => setOpen(!open)} className="inline-flex shrink-0 cursor-pointer items-center gap-1 text-sm text-steel hover:text-ink" aria-expanded={open}>
            {open ? <ChevronDown size={15} /> : <ChevronRight size={15} />} Example questions
          </button>
        )}
      </div>
      {!!i.metric_deltas.length && (
        <p className="num mt-1 text-sm text-steel">
          {i.metric_deltas.map((d) => `${METRIC_LABELS[d.metric]} ${d.from.toFixed(3)} to ${d.to.toFixed(3)}`).join('; ')}
        </p>
      )}
      {open && (
        <div className="mt-4 grid gap-4 md:grid-cols-2">
          <Examples title="Where it did better" items={i.examples_better} questions={questions} vsSetupId={i.vs_setup_id} recommendedId={recommendedId} />
          <Examples title="Where it did worse" items={i.examples_worse} questions={questions} vsSetupId={i.vs_setup_id} recommendedId={recommendedId} />
        </div>
      )}
    </div>
  )
}

function Examples({
  title,
  items,
  questions,
  vsSetupId,
  recommendedId,
}: {
  title: string
  items: Example[]
  questions: Record<string, string>
  vsSetupId: string
  recommendedId: string | null
}) {
  return (
    <div>
      <h4 className="text-sm font-medium">{title}</h4>
      {items.length ? (
        <ul className="mt-2 space-y-2 text-sm">
          {items.map((e) => (
            <li key={e.test_case_id}>
              {/* Opens this question in Compare two setups, with this pair selected. */}
              <Link
                to={recommendedId ? { search: `?a=${vsSetupId}&b=${recommendedId}&q=${e.test_case_id}`, hash: 'compare' } : { hash: 'compare' }}
                preventScrollReset
                className="block rounded-md bg-white px-3 py-2 ring-1 ring-rule hover:ring-steel-light"
              >
                <span className="block">{questions[e.test_case_id] ?? 'Loading question…'}</span>
                <span className="num block text-xs text-steel">
                  {e.winner.toFixed(2)} vs {e.other.toFixed(2)} · compare side by side
                </span>
              </Link>
            </li>
          ))}
        </ul>
      ) : (
        <p className="mt-2 text-sm text-steel">None in this run.</p>
      )}
    </div>
  )
}

type GateCheck = { setup: string; kind: string; metric: string | null; value?: number; baseline?: number; drop?: number; threshold?: number; passed: boolean; note?: string }

function GatePanel({ gate }: { gate: { passed: boolean; reasons: string[]; checks: Record<string, unknown>[]; worst_questions: Record<string, unknown>[] } }) {
  const checks = gate.checks as GateCheck[]
  const [all, setAll] = useState(false)
  const failing = checks.filter((c) => !c.passed)
  const list = all ? checks.filter((c) => c.metric) : failing
  return (
    <Panel className="p-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h3 className="flex items-center gap-2">
          {gate.passed ? <CircleCheck className="text-pass" size={20} /> : <CircleX className="text-fail" size={20} />}
          {gate.passed ? 'This run would pass the GitHub check' : 'This run would fail the GitHub check'}
          <Explain k="ci_gate" />
        </h3>
        <button className="cursor-pointer text-sm text-steel hover:text-ink" onClick={() => setAll(!all)}>
          {all ? 'Show failures only' : `Show all ${checks.filter((c) => c.metric).length} checks`}
        </button>
      </div>
      <p className="mt-1 text-sm text-steel">
        What would happen if a pull request produced these scores, under the rules on the project overview.
        {checks.some((c) => c.note) && ' Some setups have no baseline yet, so only their floors were checked.'}
      </p>
      {!!gate.reasons.length && (
        <ul className="mt-3 list-disc space-y-1 pl-5 text-sm text-fail">
          {gate.reasons.map((r) => <li key={r}>{r}</li>)}
        </ul>
      )}
      {!!list.length && (
        <table className="num mt-4 w-full text-sm">
          <thead className="text-left text-steel">
            <tr><th className="py-1 font-normal">Setup</th><th className="font-normal">Check</th><th className="text-right font-normal">Value</th><th className="text-right font-normal">Limit</th><th className="w-10" /></tr>
          </thead>
          <tbody className="divide-y divide-rule">
            {list.map((c, i) => (
              <tr key={i}>
                <td className="py-1.5">{c.setup}</td>
                <td>{METRIC_LABELS[c.metric!] ?? c.metric} {c.kind === 'floor' ? 'floor' : 'vs baseline'}</td>
                <td className="text-right">{score(c.value)}</td>
                <td className="text-right text-steel">
                  {c.kind === 'floor' ? `at least ${score(c.threshold, 2)}` : `${score(c.baseline)} minus ${score(c.threshold, 2)}`}
                </td>
                <td className="text-right">{c.passed ? <CircleCheck size={15} className="ml-auto text-pass" /> : <CircleX size={15} className="ml-auto text-fail" />}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </Panel>
  )
}

function Drilldown({ runId, names, basis }: { runId: string; names: Record<string, string>; basis: string[] }) {
  const [setup, setSetup] = useState('')
  const [sort, setSort] = useState<'position' | 'worst' | 'best' | 'slowest'>('worst')
  const [page, setPage] = useState(0)
  const [open, setOpen] = useState<string | null>(null)
  const size = 25
  const results = useResults(runId, { setup_id: setup || undefined, sort, limit: size, offset: page * size })
  const total = results.data?.total ?? 0

  return (
    <section>
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h2>Every answer</h2>
          <p className="mt-1 text-sm text-steel">
            Every question, as each setup answered it. Open a row to see the answer, the <Term k="evidence">evidence</Term>, and
            the passages search found. Start with the worst to learn where a setup goes wrong.
          </p>
        </div>
        <div className="flex gap-2">
          <Select aria-label="Setup" className="w-48" value={setup} onChange={(e) => { setSetup(e.target.value); setPage(0) }}>
            <option value="">All setups</option>
            {Object.entries(names).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </Select>
          <Select aria-label="Sort" className="w-40" value={sort} onChange={(e) => { setSort(e.target.value as typeof sort); setPage(0) }}>
            <option value="worst">Worst first</option>
            <option value="best">Best first</option>
            <option value="slowest">Slowest first</option>
            <option value="position">Exam order</option>
          </Select>
        </div>
      </div>
      <ErrorNote error={results.error} />
      <div className="mt-4 overflow-x-auto rounded-lg ring-1 ring-rule">
        <table className="num w-full min-w-[720px] bg-panel text-sm">
          <thead className="text-left text-steel">
            <tr className="border-b border-rule">
              <th className="w-8" />
              <th className="py-2 font-normal">Question</th>
              <th className="font-normal">Setup</th>
              <th className="px-2 text-right font-normal">Quality</th>
              {basis.map((m) => <th key={m} className="px-2 text-right font-normal">{METRIC_LABELS[m]}</th>)}
              <th className="px-3 text-right font-normal">Latency</th>
            </tr>
          </thead>
          <tbody>
            {results.data?.items.map((r) => (
              <Fragment key={r.result_id}>
                <tr className="cursor-pointer border-b border-rule hover:bg-white" onClick={() => setOpen(open === r.result_id ? null : r.result_id)}>
                  <td className="pl-3 text-steel">{open === r.result_id ? <ChevronDown size={15} /> : <ChevronRight size={15} />}</td>
                  <td className="max-w-md py-2.5 pr-3">
                    <span className="line-clamp-2">{r.question}</span>
                    {r.error && <span className="text-xs text-fail">{r.error}</span>}
                  </td>
                  <td className="whitespace-nowrap pr-3 text-steel">{names[r.setup_id]}</td>
                  <td className={cn('px-2 text-right font-medium', r.quality !== null && r.quality < 0.5 && 'text-fail')}>{score(r.quality, 2)}</td>
                  {basis.map((m) => <td key={m} className="px-2 text-right">{score(r.scores[m] as number | null, 2)}</td>)}
                  <td className="px-3 text-right">{ms(r.latency_ms)}</td>
                </tr>
                {open === r.result_id && (
                  <tr className="border-b border-rule bg-white">
                    <td />
                    <td colSpan={4 + basis.length} className="py-4 pr-4"><ResultDetail r={r} /></td>
                  </tr>
                )}
              </Fragment>
            ))}
          </tbody>
        </table>
      </div>
      {total > size && (
        <div className="mt-3 flex items-center justify-end gap-3 text-sm">
          <span className="num text-steel">{page * size + 1} to {Math.min(total, (page + 1) * size)} of {total}</span>
          <Button size="sm" variant="secondary" disabled={page === 0} onClick={() => setPage(page - 1)}>Previous</Button>
          <Button size="sm" variant="secondary" disabled={(page + 1) * size >= total} onClick={() => setPage(page + 1)}>Next</Button>
        </div>
      )}
    </section>
  )
}

function ResultDetail({ r }: { r: RunResult }) {
  const ctx = r.contexts as { text: string; title?: string; source_url?: string; score: number; relevant?: boolean | null }[]
  return (
    <div className="grid gap-5 lg:grid-cols-2">
      <div className="space-y-3">
        <div>
          <h4 className="text-sm font-medium">Answer</h4>
          <p className="mt-1 whitespace-pre-wrap">{r.answer ?? <span className="text-steel">No answer.</span>}</p>
        </div>
        <div>
          <h4 className="text-sm font-medium">Correct answer</h4>
          <p className="mt-1 text-steel">{r.reference_answer}</p>
        </div>
        {r.evidence && (
          <div>
            <h4 className="text-sm font-medium">Evidence</h4>
            <p className="mt-1 text-steel">“{r.evidence}”</p>
          </div>
        )}
        <dl className="num grid grid-cols-[auto_1fr] gap-x-4 gap-y-0.5 text-sm">
          {Object.entries(r.scores).filter(([, v]) => typeof v === 'number').map(([k, v]) => (
            <Fragment key={k}><dt className="text-steel">{METRIC_LABELS[k] ?? k}</dt><dd>{score(v as number)}</dd></Fragment>
          ))}
          <dt className="text-steel">Search time</dt><dd>{ms(r.retrieval_ms)}</dd>
          <dt className="text-steel">Tokens</dt><dd>{int(r.tokens_in + r.tokens_out)} answering, {int(r.judge_tokens)} grading</dd>
        </dl>
      </div>
      <div>
        <h4 className="text-sm font-medium">Passages search returned</h4>
        <ol className="mt-2 space-y-2">
          {ctx.map((c, i) => (
            <li key={i} className={cn('rounded-md p-3 text-sm ring-1', c.relevant ? 'bg-pass-soft/60 ring-pass/40' : 'bg-panel ring-rule')}>
              <span className="flex items-center justify-between gap-3 text-xs text-steel">
                <span>
                  {i + 1}. {c.source_url ? <a className="underline-offset-2 hover:underline" href={c.source_url} target="_blank" rel="noreferrer">{c.title}</a> : c.title}
                </span>
                {c.relevant && <span className="font-medium text-pass">Contains the evidence</span>}
              </span>
              <span className="doc mt-1.5 line-clamp-5 block whitespace-pre-wrap text-[0.95rem] leading-relaxed text-ink-soft">{c.text}</span>
            </li>
          ))}
        </ol>
      </div>
    </div>
  )
}
