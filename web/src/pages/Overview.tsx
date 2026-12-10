import { Check, CircleHelp, LoaderCircle } from 'lucide-react'
import { useEffect, useMemo, useState } from 'react'
import { Link, useParams } from 'react-router'
import { CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { useHistory, useMe, useProject, useRuns, useUpdateProject } from '@/api/hooks'
import { ErrorNote, Loading, Panel, Status, TargetMark } from '@/components/bits'
import { Explain, Term } from '@/components/Term'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { METRIC_LABELS, when } from '@/lib/format'
import type { TermKey } from '@/lib/glossary'
import { useProjectProgress } from '@/lib/progress'
import { cn } from '@/lib/utils'

const SERIES = ['#1E2430', '#5B6B7E', '#C99A0A', '#2F8F5B', '#C2412D', '#7A5BA6']

export function Overview() {
  const { id = '' } = useParams()
  const runs = useRuns(id)
  const hasResults = !!runs.data?.some((r) => r.status === 'completed')
  return (
    <div className="grid gap-8 lg:grid-cols-[minmax(0,1fr)_360px]">
      <div className="space-y-8">
        <Verdict projectId={id} />
        <Journey projectId={id} />
        <History projectId={id} />
      </div>
      <aside className="space-y-6">
        <RecentRuns projectId={id} />
        {hasResults ? <GateSettings projectId={id} /> : <GoodToKnow />}
      </aside>
    </div>
  )
}

/** The answer the project exists for, once there is one: which setup to ship, and how every setup scored. */
function Verdict({ projectId }: { projectId: string }) {
  const project = useProject(projectId)
  const v = project.data?.verdict
  const rec = v?.setups.find((s) => s.recommended)
  if (!v || !rec) return null
  const plain = (n: string) => n.replace(/^[A-Z0-9]{1,2}:\s*/, '')
  const letter = (n: string) => /^([A-Z0-9]{1,2}):/.exec(n)?.[1] ?? n.charAt(0).toUpperCase()
  return (
    <section className="overflow-hidden rounded-xl bg-ink text-white" aria-label="Recommendation">
      <div className="grid gap-6 p-6 md:grid-cols-[minmax(0,1fr)_minmax(0,1.1fr)] md:p-7">
        <div>
          <div className="flex items-center gap-3">
            <TargetMark size={40} />
            <p className="text-sm text-white/65">Ship this setup</p>
          </div>
          <p className="display mt-3 text-[1.9rem] leading-[1.05]">{plain(rec.name)}</p>
          <p className="mt-2 text-sm text-white/70">
            Best of {v.setups.length} setups on {v.n_questions ?? 'every'} questions, {when(String(v.created_at))}.
          </p>
          <div className="mt-5 flex flex-wrap gap-2">
            <Button asChild className="bg-marker text-ink hover:bg-marker/85">
              <Link to={`/projects/${projectId}/runs/${v.run_id}`}>Open the scoreboard</Link>
            </Button>
            <Button asChild variant="ghost" className="text-white/80 ring-1 ring-white/25 hover:bg-white/10 hover:text-white">
              <Link to={`/projects/${projectId}/runs?new=1`}>Run it again</Link>
            </Button>
          </div>
        </div>
        <div className="rounded-lg bg-white/[0.06] p-4">
          <p className="flex justify-between text-xs text-white/60">
            <span>Quality, out of 1</span>
            <Explain k="quality" />
          </p>
          <ul className="mt-3 space-y-2.5">
            {v.setups.map((s) => (
              <li key={s.name} className="grid grid-cols-[1.5rem_minmax(0,1fr)_minmax(0,1fr)_3rem] items-center gap-3 text-sm sm:grid-cols-[1.5rem_minmax(0,9rem)_minmax(0,1fr)_3rem]">
                <span className={cn('num grid size-6 place-items-center rounded-md text-xs font-bold', s.recommended ? 'bg-marker text-ink' : 'bg-white/10')}>
                  {letter(s.name)}
                </span>
                <span className={cn('truncate', s.recommended ? 'font-medium' : 'text-white/75')}>{plain(s.name)}</span>
                <span className="h-2 overflow-hidden rounded-full bg-white/10">
                  <span
                    className={cn('measure block h-full rounded-full', s.recommended ? 'bg-marker' : 'bg-steel')}
                    style={{ width: `${Math.max(0, Math.min(1, s.quality ?? 0)) * 100}%` }}
                  />
                </span>
                <span className={cn('num text-right', s.recommended ? 'font-semibold' : 'text-white/75')}>{s.quality?.toFixed(3) ?? 'n/a'}</span>
              </li>
            ))}
          </ul>
        </div>
      </div>
    </section>
  )
}

/** The guided path from documents to a decision: what's done, what's next and why it matters. */
function Journey({ projectId }: { projectId: string }) {
  const { steps, current, doneCount, requiredCount, finished, loading } = useProjectProgress(projectId)
  const base = `/projects/${projectId}`
  const href = (to: string) => (to.startsWith('/') ? to : `${base}/${to}`)
  if (loading) return <Loading />
  if (finished) {
    // Every required step is done: the verdict above is the point now, so the steps shrink to a row of ticks.
    const optional = steps.find((s) => s.optional && !s.done)
    return (
      <section>
        <h2 className="text-base">Steps</h2>
        <ol className="mt-3 grid gap-2 sm:grid-cols-2">
          {steps.filter((s) => !s.optional).map((s, i) => (
            <li key={s.key}>
              <Link to={href(s.action.to)} className="flex h-full items-start gap-3 rounded-lg bg-white px-4 py-3 ring-1 ring-rule hover:ring-steel-light">
                <StepNumber n={i + 1} done working={false} />
                <span className="min-w-0">
                  <span className="block text-sm font-medium">{s.title}</span>
                  <span className="line-clamp-2 text-xs text-steel">{s.status}</span>
                </span>
              </Link>
            </li>
          ))}
        </ol>
        {optional && (
          <div className="mt-3 flex flex-wrap items-center gap-x-5 gap-y-3 rounded-lg bg-white px-5 py-4 ring-1 ring-rule">
            <span className="min-w-0 flex-1 text-sm">
              <span className="font-medium">Optional next step: {optional.title.charAt(0).toLowerCase() + optional.title.slice(1)}.</span>{' '}
              <span className="text-steel">{optional.why}</span>
            </span>
            <Button asChild size="sm" variant="secondary">
              <Link to={href(optional.action.to)}>{optional.action.label}</Link>
            </Button>
          </div>
        )}
      </section>
    )
  }
  return (
    <section>
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h2>{finished ? 'You have your answer' : 'From documents to a decision'}</h2>
          <p className="mt-1 text-sm text-steel">
            {finished
              ? 'Every step is done. Rerun whenever your documents or setups change.'
              : 'Four steps. Each one unlocks the next; we tell you what to do at every point.'}
          </p>
        </div>
        <p className="num text-sm text-steel" aria-live="polite">
          {doneCount} of {requiredCount} done
        </p>
      </div>
      <div className="mt-3 flex gap-1" aria-hidden>
        {steps.filter((s) => !s.optional).map((s) => (
          <span key={s.key} className={cn('h-1.5 flex-1 rounded-full', s.done ? 'bg-pass' : s.key === current?.key ? 'bg-ink' : 'bg-rule')} />
        ))}
      </div>
      <ol className="mt-5 space-y-2">
        {steps.map((s, i) => {
          const isCurrent = s.key === current?.key
          return (
            <li key={s.key}>
              {isCurrent ? (
                <div className="rounded-lg bg-panel p-5 ring-2 ring-ink">
                  <div className="flex items-start gap-4">
                    <StepNumber n={i + 1} done={false} working={s.working} current />
                    <div className="min-w-0 flex-1">
                      <h3 className="text-lg">
                        {s.title}
                        {s.optional && <span className="ml-2 text-sm font-normal text-steel">optional</span>}
                      </h3>
                      <p className="mt-1">{s.status}</p>
                      <p className="mt-2 text-sm text-steel">{s.why}</p>
                      <Button asChild className="mt-4">
                        <Link to={href(s.action.to)}>{s.action.label}</Link>
                      </Button>
                    </div>
                  </div>
                </div>
              ) : (
                <Link
                  to={href(s.action.to)}
                  className={cn(
                    'flex items-start gap-4 rounded-lg px-5 py-3.5 ring-1 ring-rule hover:ring-steel-light',
                    s.done || s.working ? 'bg-panel' : 'bg-transparent',
                  )}
                >
                  <StepNumber n={i + 1} done={s.done} working={s.working} />
                  <span className="min-w-0 flex-1">
                    <span className={cn('block font-medium', !s.done && !s.working && 'text-ink-soft')}>
                      {s.title}
                      {s.optional && <span className="ml-2 text-sm font-normal text-steel">optional</span>}
                    </span>
                    <span className="block text-sm text-steel">{s.status}</span>
                  </span>
                  <span className="hidden shrink-0 self-center text-sm text-steel sm:block">{s.action.label}</span>
                </Link>
              )}
            </li>
          )
        })}
      </ol>
    </section>
  )
}

function StepNumber({ n, done, working, current }: { n: number; done: boolean; working: boolean; current?: boolean }) {
  return (
    <span
      className={cn(
        'num mt-0.5 grid size-7 shrink-0 place-items-center rounded-full text-sm font-semibold',
        done ? 'bg-pass text-white' : current ? 'bg-ink text-white' : 'bg-floor text-steel ring-1 ring-rule',
      )}
    >
      {done ? <Check size={15} strokeWidth={3} /> : working ? <LoaderCircle size={15} className="animate-spin" /> : n}
    </span>
  )
}

function GoodToKnow() {
  const me = useMe()
  return (
    <Panel className="p-5">
      <h3>Good to know</h3>
      <ul className="mt-3 space-y-3 text-sm text-steel">
        <li>
          <span className="block font-medium text-ink">Slow steps run in the background.</span>
          Indexing, drafting and runs keep going if you leave the page. Come back to this overview any time.
        </li>
        {me.data?.offline_mode && (
          <li>
            <span className="block font-medium text-ink">It's free as it is.</span>
            In <Term k="offline">offline mode</Term> nothing leaves this computer. Add an OpenAI key in{' '}
            <Link className="text-ink underline" to="/settings">Settings</Link> to grade written answers too.
          </li>
        )}
        <li>
          <span className="block font-medium text-ink">Unsure what a word means?</span>
          Click any underlined word or <CircleHelp size={13} className="inline align-[-2px]" /> icon, or open Help at the top of
          the page.
        </li>
      </ul>
    </Panel>
  )
}

function History({ projectId }: { projectId: string }) {
  const history = useHistory(projectId)
  const { rows, names } = useMemo(() => {
    const byRun = new Map<string, Record<string, number | string | null>>()
    const names = new Set<string>()
    for (const p of history.data ?? []) {
      const row = byRun.get(p.run_id) ?? { run: `${new Date(p.created_at).toLocaleDateString('en-GB', { day: 'numeric', month: 'short' })}${p.git_sha ? ` ${p.git_sha.slice(0, 7)}` : ''}` }
      row[p.setup_name] = p.quality ?? null
      names.add(p.setup_name)
      byRun.set(p.run_id, row)
    }
    return { rows: [...byRun.values()], names: [...names].sort() }
  }, [history.data])

  if (!rows.length) return null
  return (
    <section>
      <h2>Quality over time</h2>
      <p className="mt-1 text-sm text-steel">Each point is one finished run; higher is better. A drop here is what the GitHub check blocks.</p>
      <Panel className="mt-4 p-4">
        <div className="h-64">
          <ResponsiveContainer>
            <LineChart data={rows} margin={{ top: 8, right: 12, left: -8, bottom: 0 }}>
              <CartesianGrid stroke="#D5DAE0" vertical={false} />
              <XAxis dataKey="run" tick={{ fontSize: 12, fill: '#5B6B7E' }} tickLine={false} axisLine={{ stroke: '#D5DAE0' }} />
              <YAxis domain={[0, 1]} tick={{ fontSize: 12, fill: '#5B6B7E' }} tickLine={false} axisLine={false} />
              <Tooltip formatter={(v) => (typeof v === 'number' ? v.toFixed(3) : String(v))} />
              <Legend wrapperStyle={{ fontSize: 13 }} />
              {names.map((n, i) => (
                <Line key={n} type="monotone" dataKey={n} stroke={SERIES[i % SERIES.length]} strokeWidth={2} dot={{ r: 3 }} connectNulls />
              ))}
            </LineChart>
          </ResponsiveContainer>
        </div>
      </Panel>
    </section>
  )
}

function RecentRuns({ projectId }: { projectId: string }) {
  const runs = useRuns(projectId)
  if (!runs.data?.length) return null
  return (
    <Panel className="p-4">
      <h3>Recent runs</h3>
      <ul className="mt-3 divide-y divide-rule text-sm">
        {runs.data.slice(0, 6).map((r) => (
          <li key={r.run_id}>
            <Link to={`runs/${r.run_id}`} className="flex items-center justify-between gap-3 py-2 hover:text-ink-soft">
              <span>
                {when(r.created_at)} <span className="text-steel">by {r.trigger === 'ci' ? 'CI' : r.trigger === 'cli' ? 'CLI' : 'you'}</span>
              </span>
              <Status value={r.status} />
            </Link>
          </li>
        ))}
      </ul>
    </Panel>
  )
}

function GateSettings({ projectId }: { projectId: string }) {
  const project = useProject(projectId)
  const update = useUpdateProject(projectId)
  const cfg = project.data?.gate_config
  const [floors, setFloors] = useState<Record<string, string>>({})
  const [maxDrop, setMaxDrop] = useState('0.05')
  const [subset, setSubset] = useState('20')

  useEffect(() => {
    if (!cfg) return
    setFloors(Object.fromEntries(Object.keys(METRIC_LABELS).map((m) => [m, cfg.floors?.[m] !== undefined ? String(cfg.floors[m]) : ''])))
    setMaxDrop(String(cfg.max_drop ?? 0.05))
    setSubset(String(cfg.ci_subset ?? 20))
  }, [cfg])

  return (
    <Panel className="p-4">
      <h3 className="flex items-center gap-1.5">GitHub check rules <Explain k="ci_gate" /></h3>
      <p className="mt-1 text-sm text-steel">
        A pull request passes when every score is at or above its floor, and none falls more than the allowed drop below the
        baseline. Leave a floor empty to skip it.
      </p>
      <form
        className="mt-4 space-y-3"
        onSubmit={(e) => {
          e.preventDefault()
          const f: Record<string, number> = {}
          for (const [k, v] of Object.entries(floors)) if (v.trim() !== '') f[k] = Number(v)
          update.mutate({ gate_config: { floors: f, max_drop: Number(maxDrop), ci_subset: Number(subset) } })
        }}
      >
        <div className="grid grid-cols-[1fr_88px] items-center gap-x-3 gap-y-2 text-sm">
          {Object.entries(METRIC_LABELS).map(([m, label]) => (
            <div key={m} className="contents">
              <span className="flex items-center gap-1.5 text-ink-soft">{label} floor <Explain k={m as TermKey} /></span>
              <Input
                type="number"
                step="0.01"
                min="0"
                max="1"
                placeholder="none"
                className="num h-8"
                value={floors[m] ?? ''}
                aria-label={`${label} floor`}
                onChange={(e) => setFloors({ ...floors, [m]: e.target.value })}
              />
            </div>
          ))}
          <div className="contents">
            <span className="flex items-center gap-1.5 text-ink-soft">Allowed drop vs baseline <Explain k="max_drop" /></span>
            <Input type="number" step="0.01" min="0" max="1" className="num h-8" aria-label="Allowed drop vs baseline" value={maxDrop} onChange={(e) => setMaxDrop(e.target.value)} />
          </div>
          <div className="contents">
            <span className="flex items-center gap-1.5 text-ink-soft">Questions per check <Explain k="ci_subset" /></span>
            <Input type="number" min="1" className="num h-8" aria-label="Questions per check" value={subset} onChange={(e) => setSubset(e.target.value)} />
          </div>
        </div>
        <ErrorNote error={update.error} />
        <div className="flex items-center justify-end gap-3">
          {update.isSuccess && <span className="text-sm text-pass">Saved</span>}
          <Button size="sm" disabled={update.isPending}>Save rules</Button>
        </div>
      </form>
    </Panel>
  )
}
