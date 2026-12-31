import { ArrowLeftRight, ChevronDown, ChevronRight } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { useSearchParams } from 'react-router'
import { useCompare, useResults } from '@/api/hooks'
import type { CompareGroup, CompareItem } from '@/api/client'
import { ErrorNote, Loading } from '@/components/bits'
import { Explain } from '@/components/Term'
import { Button } from '@/components/ui/button'
import { Select } from '@/components/ui/input'
import { inr, ms, score } from '@/lib/format'
import { cn } from '@/lib/utils'

type SetupOption = { setup_id: string; name: string; rank: number }
type Side = CompareItem['a']
type Passage = { text: string; title?: string; source_url?: string; relevant?: boolean | null }

const PAGE = 50
const PASS_MARK = 0.5
const ORDER: CompareGroup[] = ['only_b', 'only_a', 'both_fail', 'both_pass']

const passed = (r: { error: string | null; quality: number | null }) => !r.error && r.quality !== null && r.quality >= PASS_MARK

/** "+1.10 s" / "−20 ms": B minus A, signed. */
const signed = (v: number | null | undefined, fmt: (x: number) => string) =>
  v === null || v === undefined ? '–' : `${v > 0 ? '+' : v < 0 ? '−' : '±'}${fmt(Math.abs(v))}`

const diff = (b: number | null | undefined, a: number | null | undefined) =>
  b === null || b === undefined || a === null || a === undefined ? null : b - a

/** The scoreboard's "Compare two setups" section: two setups of one run, question by question. */
export function CompareSetups({ runId, setups, recommendedId }: { runId: string; setups: SetupOption[]; recommendedId: string | null }) {
  const [params, setParams] = useSearchParams()
  const ids = new Set(setups.map((s) => s.setup_id))
  const ranked = [...setups].sort((x, y) => x.rank - y.rank)
  const defB = recommendedId && ids.has(recommendedId) ? recommendedId : ranked[0].setup_id
  const defA = ranked.find((s) => s.setup_id !== defB)!.setup_id
  const pa = params.get('a')
  const pb = params.get('b')
  const fromUrl = !!pa && !!pb && pa !== pb && ids.has(pa) && ids.has(pb)
  const a = fromUrl ? pa : defA
  const b = fromUrl ? pb : defB
  const q = fromUrl ? params.get('q') : null
  const name = (id: string) => setups.find((s) => s.setup_id === id)?.name ?? id

  const choose = (nextA: string, nextB: string) => {
    const next = new URLSearchParams(params)
    next.set('a', nextA)
    next.set('b', nextB)
    next.delete('q')
    setParams(next, { replace: true, preventScrollReset: true })
  }

  const summary = useCompare(runId, { a, b })
  // Where the linked question sits: its two results, graded by the same pass rule as the server's groups.
  const target = useResults(runId, { test_case_id: q ?? undefined, limit: 500 }, !!q)
  const ra = target.data?.items.find((r) => r.setup_id === a)
  const rb = target.data?.items.find((r) => r.setup_id === b)
  const qGroup: CompareGroup | null =
    ra && rb ? (passed(ra) && passed(rb) ? 'both_pass' : passed(ra) ? 'only_a' : passed(rb) ? 'only_b' : 'both_fail') : null

  const s = summary.data?.summary
  const titles: Record<CompareGroup, string> = {
    only_b: `Only ${name(b)} passed`,
    only_a: `Only ${name(a)} passed`,
    both_fail: 'Both failed',
    both_pass: 'Both passed',
  }

  return (
    <section id="compare" className="scroll-mt-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h2>Compare two setups</h2>
          <p className="mt-1 max-w-3xl text-sm text-steel">
            Every question both setups answered, grouped by which one passed. A question moves group only when it crosses the{' '}
            <span className="inline-flex items-center gap-1">pass mark <Explain k="pass_mark" /></span>, so small changes in score
            don't count as a fix or a break. Each side shows its quality, its{' '}
            <span className="inline-flex items-center gap-1">evidence rank <Explain k="evidence_rank" /></span>, and how long it took.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <Select aria-label="Setup A" className="w-52" value={a} onChange={(e) => choose(e.target.value, e.target.value === b ? a : b)}>
            {ranked.map((o) => <option key={o.setup_id} value={o.setup_id}>{o.name}</option>)}
          </Select>
          <Button size="sm" variant="ghost" aria-label="Swap the two setups" title="Swap" onClick={() => choose(b, a)}>
            <ArrowLeftRight size={15} />
          </Button>
          <Select aria-label="Setup B" className="w-52" value={b} onChange={(e) => choose(e.target.value === a ? b : a, e.target.value)}>
            {ranked.map((o) => <option key={o.setup_id} value={o.setup_id}>{o.name}</option>)}
          </Select>
        </div>
      </div>

      <ErrorNote error={summary.error} />
      {summary.isLoading && <Loading />}
      {s && (
        <>
          <p className="num mt-4 rounded-lg bg-panel px-4 py-3 text-sm ring-1 ring-rule">
            <span className="font-medium">{name(b)}</span> fixes {s.counts.only_b} · breaks {s.counts.only_a} · both fail{' '}
            {s.counts.both_fail} · both pass {s.counts.both_pass}
            <span className="text-steel">
              {' '}· {signed(diff(s.b.p95_latency_ms, s.a.p95_latency_ms), ms)} p95 ·{' '}
              {signed(diff(s.b.cost_inr_per_q, s.a.cost_inr_per_q), inr)} per question
            </span>
            <span className="block text-xs text-steel">
              Compared with {name(a)}, over the {s.compared} questions both answered.
            </span>
          </p>
          <div className="mt-4 space-y-3">
            {ORDER.map((g) => (
              <Group
                // A new pair or a new linked question starts the groups afresh.
                key={`${a}-${b}-${g}-${q ?? ''}`}
                runId={runId}
                a={a}
                b={b}
                group={g}
                title={titles[g]}
                count={s.counts[g] ?? 0}
                defaultOpen={g === 'only_b' || g === 'only_a'}
                seek={qGroup === g ? q : null}
                nameA={name(a)}
                nameB={name(b)}
              />
            ))}
          </div>
        </>
      )}
    </section>
  )
}

function Group(props: {
  runId: string
  a: string
  b: string
  group: CompareGroup
  title: string
  count: number
  defaultOpen: boolean
  seek: string | null
  nameA: string
  nameB: string
}) {
  const { title, count, defaultOpen, seek } = props
  // null until the user clicks: then their choice wins over the default and over a linked question.
  const [toggled, setToggled] = useState<boolean | null>(null)
  const [shown, setShown] = useState(1)
  const [found, setFound] = useState(false)
  const [missed, setMissed] = useState(0)
  const isOpen = toggled ?? (defaultOpen || !!seek)
  // A linked question keeps pages loading, one after another, until the page holding it is shown.
  const pages = Math.max(shown, seek ? Math.min(missed + 1, Math.ceil(count / PAGE)) : 1)

  const report = (page: number, hasSeek: boolean) => {
    if (hasSeek) setFound(true)
    else if (!found) setMissed((m) => Math.max(m, page + 1))
  }

  return (
    <div className="overflow-hidden rounded-lg bg-panel ring-1 ring-rule">
      <button
        className="flex w-full cursor-pointer items-center justify-between gap-3 px-4 py-3 text-left hover:bg-white"
        onClick={() => setToggled(!isOpen)}
        aria-expanded={isOpen}
      >
        <span className="flex items-center gap-2 font-medium">
          {isOpen ? <ChevronDown size={16} /> : <ChevronRight size={16} />} {title}
        </span>
        <span className="num text-sm text-steel">{count}</span>
      </button>
      {isOpen && count > 0 && (
        <div className="border-t border-rule">
          {Array.from({ length: pages }, (_, i) => (
            <GroupPage key={i} {...props} offset={i * PAGE} onLoaded={(has) => report(i, has)} />
          ))}
          {pages * PAGE < count && (
            <div className="border-t border-rule px-4 py-2">
              <Button size="sm" variant="secondary" onClick={() => setShown(pages + 1)}>
                Show more ({count - pages * PAGE} left)
              </Button>
            </div>
          )}
        </div>
      )}
      {isOpen && count === 0 && <p className="border-t border-rule px-4 py-3 text-sm text-steel">None.</p>}
    </div>
  )
}

function GroupPage({
  runId,
  a,
  b,
  group,
  seek,
  offset,
  onLoaded,
  nameA,
  nameB,
}: {
  runId: string
  a: string
  b: string
  group: CompareGroup
  seek: string | null
  offset: number
  onLoaded: (hasSeek: boolean) => void
  nameA: string
  nameB: string
}) {
  const page = useCompare(runId, { a, b, group, limit: PAGE, offset })
  const items = page.data?.items
  const hasSeek = !!seek && !!items?.some((i) => i.test_case_id === seek)
  useEffect(() => {
    if (items) onLoaded(hasSeek)
    // onLoaded is a new function each render; only the data matters.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [items, hasSeek])

  if (page.error) return <div className="px-4 py-2"><ErrorNote error={page.error} /></div>
  if (!items) return <div className="px-4 py-2"><Loading /></div>
  return (
    <ul className="divide-y divide-rule">
      {items.map((i) => <Row key={i.test_case_id} item={i} startOpen={i.test_case_id === seek} nameA={nameA} nameB={nameB} />)}
    </ul>
  )
}

function Row({ item, startOpen, nameA, nameB }: { item: CompareItem; startOpen: boolean; nameA: string; nameB: string }) {
  const [toggled, setToggled] = useState<boolean | null>(null)
  const open = toggled ?? startOpen
  const ref = useRef<HTMLLIElement>(null)
  useEffect(() => {
    if (startOpen) ref.current?.scrollIntoView({ block: 'start', behavior: 'smooth' })
  }, [startOpen])

  return (
    <li ref={ref} className={cn('scroll-mt-4', startOpen && 'bg-marker/10')}>
      <button className="flex w-full cursor-pointer gap-3 px-4 py-3 text-left hover:bg-white" onClick={() => setToggled(!open)} aria-expanded={open}>
        <span className="mt-0.5 text-steel">{open ? <ChevronDown size={15} /> : <ChevronRight size={15} />}</span>
        <span className="min-w-0 flex-1">
          <span className="block">{item.question}</span>
          <span className="num mt-1.5 grid gap-1 text-xs md:grid-cols-2 md:gap-4">
            <SideLine name={nameA} side={item.a} hasEvidence={item.evidence !== null} />
            <SideLine name={nameB} side={item.b} hasEvidence={item.evidence !== null} />
          </span>
        </span>
      </button>
      {open && <RowDetail item={item} nameA={nameA} nameB={nameB} />}
    </li>
  )
}

/** Where search put the evidence. Null for an answer that errored: its error says what went wrong. */
function evidenceText(side: Side, hasEvidence: boolean) {
  if (side.error) return null
  if (!hasEvidence) return 'no evidence quote'
  if (side.evidence_rank !== null) return `evidence at #${side.evidence_rank}`
  if (!side.contexts.length) return 'no passages returned'
  return `evidence not in top ${side.contexts.length}`
}

function SideLine({ name, side, hasEvidence }: { name: string; side: Side; hasEvidence: boolean }) {
  const ok = passed(side)
  const evidence = evidenceText(side, hasEvidence)
  return (
    <span className="flex flex-wrap items-center gap-x-3 text-steel">
      <span className="w-full truncate text-ink-soft md:w-auto md:max-w-48">{name}</span>
      <span className={cn('font-medium', ok ? 'text-pass' : 'text-fail')}>{score(side.quality, 2)}</span>
      {evidence && <span>{evidence}</span>}
      <span>{ms(side.latency_ms)}</span>
      {side.error && <span className="text-fail">{side.error}</span>}
    </span>
  )
}

function RowDetail({ item, nameA, nameB }: { item: CompareItem; nameA: string; nameB: string }) {
  return (
    <div className="space-y-4 bg-white px-4 pb-5 pt-1 md:pl-12">
      <div className="grid gap-3 text-sm md:grid-cols-2">
        <div>
          <h4 className="font-medium">Correct answer</h4>
          <p className="mt-1 text-steel">{item.reference_answer}</p>
        </div>
        {item.evidence && (
          <div>
            <h4 className="font-medium">Evidence</h4>
            <p className="mt-1 text-steel">“{item.evidence}”</p>
          </div>
        )}
      </div>
      <div className="grid gap-5 lg:grid-cols-2">
        <SideDetail name={nameA} side={item.a} />
        <SideDetail name={nameB} side={item.b} />
      </div>
    </div>
  )
}

function SideDetail({ name, side }: { name: string; side: Side }) {
  const ctx = side.contexts as Passage[]
  return (
    <div className="min-w-0">
      <h3 className="mb-2 border-b border-rule pb-1 text-base font-semibold">{name}</h3>
      {side.error && <p className="mb-2 text-sm text-fail">{side.error}</p>}
      <h4 className="text-sm font-medium">Answer</h4>
      <p className="mt-1 whitespace-pre-wrap text-sm">{side.answer ?? <span className="text-steel">No answer.</span>}</p>
      <h4 className="mt-3 text-sm font-medium">Passages search returned</h4>
      {!ctx.length && <p className="mt-1 text-sm text-steel">None.</p>}
      <ol className="mt-2 space-y-2">
        {ctx.map((c, i) => (
          <li key={i} className={cn('rounded-md p-3 text-sm ring-1', c.relevant ? 'bg-pass-soft/60 ring-pass/40' : 'bg-panel ring-rule')}>
            <span className="flex items-center justify-between gap-3 text-xs text-steel">
              <span>
                {i + 1}. {c.source_url ? <a className="underline-offset-2 hover:underline" href={c.source_url} target="_blank" rel="noreferrer">{c.title}</a> : c.title}
              </span>
              {c.relevant && <span className="font-medium text-pass">Contains the evidence</span>}
            </span>
            <span className="doc mt-1.5 line-clamp-5 whitespace-pre-wrap text-[0.95rem] leading-relaxed text-ink-soft">{c.text}</span>
          </li>
        ))}
      </ol>
    </div>
  )
}
