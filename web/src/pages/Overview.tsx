import { Check } from 'lucide-react'
import { useEffect, useMemo, useState } from 'react'
import { Link, useParams } from 'react-router'
import { CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { useBaselines, useDocumentSets, useHistory, useProject, useRuns, useSetups, useTestSets, useUpdateProject } from '@/api/hooks'
import { ErrorNote, Panel, Status } from '@/components/bits'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { METRIC_LABELS, when } from '@/lib/format'
import { cn } from '@/lib/utils'

const SERIES = ['#1E2430', '#5B6B7E', '#C99A0A', '#2F8F5B', '#C2412D', '#7A5BA6']

export function Overview() {
  const { id = '' } = useParams()
  const docs = useDocumentSets(id)
  const testSets = useTestSets(id)
  const setups = useSetups(id)
  const runs = useRuns(id)
  const baselines = useBaselines(id)

  const readyDocs = docs.data?.filter((d) => d.status === 'ready').length ?? 0
  const frozen = testSets.data?.find((t) => t.status === 'frozen')
  const inReview = testSets.data?.find((t) => t.status === 'draft')
  const lastDone = runs.data?.find((r) => r.status === 'completed')
  const lastSummary = lastDone?.summary as { recommended_setup_id?: string; setups?: { setup_id: string; name: string }[] } | null | undefined
  const recommended = lastSummary?.setups?.find((s) => s.setup_id === lastSummary.recommended_setup_id)
  const ciRuns = runs.data?.filter((r) => r.trigger === 'ci').length ?? 0

  const steps = [
    {
      title: 'Connect documents',
      done: readyDocs > 0,
      text: readyDocs ? `${readyDocs} document set${readyDocs > 1 ? 's' : ''} indexed.` : 'Upload files or link a GitHub folder.',
      to: 'documents',
    },
    {
      title: 'Review the test set',
      done: !!frozen,
      text: [
        frozen && `${frozen.name} v${frozen.version} is frozen with ${frozen.counts?.approved} approved questions.`,
        inReview && `v${inReview.version} has ${inReview.counts?.pending ?? 0} questions still to review.`,
        !frozen && !inReview && 'Draft questions with an LLM or import them, then approve each one.',
      ]
        .filter(Boolean)
        .join(' '),
      to: inReview ? `test-sets/${inReview.test_set_id}` : frozen ? `test-sets/${frozen.test_set_id}` : 'test-sets',
    },
    {
      title: 'Pick setups to compare',
      done: !!setups.data?.length && setups.data.every((s) => s.index_ready),
      text: setups.data?.length
        ? `${setups.data.length} setups${setups.data.every((s) => s.index_ready) ? ', all indexed.' : ', some still indexing.'}`
        : 'Add at least one setup.',
      to: 'setups',
    },
    {
      title: 'Read the scoreboard',
      done: !!lastDone,
      text: recommended ? `Last run recommends ${recommended.name}.` : 'Run the exam over every setup.',
      to: lastDone ? `runs/${lastDone.run_id}` : 'runs',
    },
    {
      title: 'Turn on the CI gate',
      done: !!baselines.data?.length && ciRuns > 0,
      text: baselines.data?.length
        ? ciRuns
          ? `Baseline set; ${ciRuns} CI run${ciRuns > 1 ? 's' : ''} so far.`
          : 'Baseline set. Add the GitHub Action with a project API token.'
        : 'Mark a reviewed run as the baseline, then add the GitHub Action.',
      to: baselines.data?.length ? '/settings' : lastDone ? `runs/${lastDone.run_id}` : 'runs',
    },
  ]

  return (
    <div className="grid gap-8 lg:grid-cols-[minmax(0,1fr)_360px]">
      <div className="space-y-8">
        <section>
          <h2>From documents to a decision</h2>
          <ol className="mt-4 space-y-2">
            {steps.map((s, i) => (
              <li key={s.title}>
                <Link
                  to={s.to}
                  className="flex items-start gap-4 rounded-lg bg-panel px-4 py-3.5 ring-1 ring-rule hover:ring-steel-light"
                >
                  <span
                    className={cn(
                      'num mt-0.5 grid size-7 shrink-0 place-items-center rounded-full text-sm font-semibold',
                      s.done ? 'bg-pass text-white' : 'bg-floor text-steel ring-1 ring-rule',
                    )}
                  >
                    {s.done ? <Check size={15} /> : i + 1}
                  </span>
                  <span>
                    <span className="block font-medium">{s.title}</span>
                    <span className="block text-sm text-steel">{s.text}</span>
                  </span>
                </Link>
              </li>
            ))}
          </ol>
        </section>
        <History projectId={id} />
      </div>
      <aside className="space-y-6">
        <RecentRuns projectId={id} />
        <GateSettings projectId={id} />
      </aside>
    </div>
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
      <p className="mt-1 text-sm text-steel">Each point is one finished run. A drop here is what the CI gate blocks.</p>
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
      <h3>CI gate rules</h3>
      <p className="mt-1 text-sm text-steel">
        A pull request passes when every metric is at or above its floor, and no metric falls more than the allowed drop below
        the baseline.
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
            <label key={m} className="contents">
              <span className="text-ink-soft">{label} floor</span>
              <Input
                type="number"
                step="0.01"
                min="0"
                max="1"
                placeholder="none"
                className="num h-8"
                value={floors[m] ?? ''}
                onChange={(e) => setFloors({ ...floors, [m]: e.target.value })}
              />
            </label>
          ))}
          <label className="contents">
            <span className="text-ink-soft">Allowed drop vs baseline</span>
            <Input type="number" step="0.01" min="0" max="1" className="num h-8" value={maxDrop} onChange={(e) => setMaxDrop(e.target.value)} />
          </label>
          <label className="contents">
            <span className="text-ink-soft">Questions per CI run</span>
            <Input type="number" min="1" className="num h-8" value={subset} onChange={(e) => setSubset(e.target.value)} />
          </label>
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
