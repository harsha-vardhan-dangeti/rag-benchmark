import { useState } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router'
import { useRuns, useSetups, useStartRun, useTestSets } from '@/api/hooks'
import type { Run } from '@/api/client'
import { Empty, ErrorNote, Loading, Status } from '@/components/bits'
import { Term } from '@/components/Term'
import { Button } from '@/components/ui/button'
import { Dialog } from '@/components/ui/dialog'
import { Field, Input, Select } from '@/components/ui/input'
import { int, usd, when } from '@/lib/format'

export function Runs() {
  const { id = '' } = useParams()
  const runs = useRuns(id)
  const [params, setParams] = useSearchParams()
  const [open, setOpenState] = useState(params.get('new') === '1')
  const setOpen = (o: boolean) => {
    setOpenState(o)
    if (!o && params.get('new')) setParams({}, { replace: true })
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h2>Runs and results</h2>
          <p className="mt-1 max-w-2xl text-sm text-steel">
            A <Term k="run">run</Term> puts every setup through the exam: each one answers every question, and the answers are
            graded, timed and priced. Open a run to see its scoreboard. Runs started by the GitHub check use fewer questions.
          </p>
        </div>
        <Button onClick={() => setOpen(true)}>Start a run</Button>
      </div>
      {runs.isLoading && <Loading />}
      <ErrorNote error={runs.error} />
      {runs.data?.length === 0 && (
        <Empty title="No runs yet" action={<Button onClick={() => setOpen(true)}>Start a run</Button>}>
          A run needs a frozen set of questions. Once you have one, start a run and you'll get a ranked scoreboard in a few
          minutes.
        </Empty>
      )}
      {!!runs.data?.length && (
        <table className="w-full text-sm">
          <thead className="text-left text-steel">
            <tr className="border-b border-rule">
              <th className="py-2 font-normal">Started</th>
              <th className="font-normal">Status</th>
              <th className="font-normal">Recommends</th>
              <th className="hidden font-normal md:table-cell">Test set</th>
              <th className="hidden font-normal lg:table-cell">Source</th>
              <th className="text-right font-normal">Tokens</th>
              <th className="text-right font-normal">Cost</th>
            </tr>
          </thead>
          <tbody className="num divide-y divide-rule">
            {runs.data.map((r) => <RunRow key={r.run_id} r={r} />)}
          </tbody>
        </table>
      )}
      <StartRun projectId={id} open={open} onClose={() => setOpen(false)} />
    </div>
  )
}

function RunRow({ r }: { r: Run }) {
  const summary = r.summary as { recommended_setup_id?: string; setups?: { setup_id: string; name: string }[] } | null
  const rec = summary?.setups?.find((s) => s.setup_id === summary.recommended_setup_id)
  const progress = r.jobs_total ? Math.round((r.jobs_done / r.jobs_total) * 100) : 0
  return (
    <tr className="hover:bg-floor/50">
      <td className="py-3">
        <Link to={r.run_id} className="font-medium underline-offset-2 hover:underline">{when(r.created_at)}</Link>
        {r.status === 'completed' && <Link to={r.run_id} className="ml-2 text-steel underline-offset-2 hover:text-ink hover:underline">Scoreboard</Link>}
        {r.is_baseline && <span className="ml-2 rounded bg-ink px-1.5 py-0.5 text-xs text-white">Baseline</span>}
      </td>
      <td>
        <span className="flex items-center gap-2">
          <Status value={r.status} />
          {r.status === 'running' && <span className="text-steel">{progress}%</span>}
        </span>
      </td>
      <td>{rec?.name ?? <span className="text-steel">–</span>}</td>
      <td className="hidden text-steel md:table-cell">
        {r.test_set_name} v{r.test_set_version}
        {r.subset ? `, ${r.subset} questions` : ''}
      </td>
      <td className="hidden text-steel lg:table-cell">
        {r.trigger === 'ci' ? `GitHub check${r.git_sha ? ` at ${r.git_sha.slice(0, 7)}` : ''}` : r.trigger === 'cli' ? 'Command line' : 'Web app'}
      </td>
      <td className="text-right">{int(r.tokens_used)}</td>
      <td className="text-right">{usd(r.cost_usd)}</td>
    </tr>
  )
}

function StartRun({ projectId, open, onClose }: { projectId: string; open: boolean; onClose: () => void }) {
  const testSets = useTestSets(projectId)
  const setups = useSetups(projectId)
  const start = useStartRun(projectId)
  const navigate = useNavigate()
  const frozen = testSets.data?.filter((t) => t.status === 'frozen') ?? []
  const [ts, setTs] = useState('')
  const [picked, setPicked] = useState<Set<string> | null>(null)
  const [subset, setSubset] = useState('')
  const [budget, setBudget] = useState('')
  const chosenTs = ts || frozen[0]?.test_set_id || ''
  const chosen = picked ?? new Set(setups.data?.map((s) => s.setup_id))
  const notReady = setups.data?.filter((s) => chosen.has(s.setup_id) && !s.index_ready) ?? []

  return (
    <Dialog open={open} onOpenChange={(o) => !o && onClose()} title="Start a run" description="Each chosen setup answers every question, then the answers are graded. You can leave the page; it keeps going.">
      {!frozen.length ? (
        <p className="text-sm text-steel">
          A run needs a frozen set of questions, and there isn't one yet. Check the drafted questions and freeze them on the{' '}
          <Link className="underline" to={`/projects/${projectId}/test-sets`}>Questions</Link> tab first.
        </p>
      ) : (
        <form
          className="space-y-4"
          onSubmit={(e) => {
            e.preventDefault()
            start.mutate(
              {
                test_set_id: chosenTs,
                setup_ids: [...chosen],
                subset: subset ? Number(subset) : null,
                token_budget: budget ? Number(budget) : null,
                trigger: 'ui',
              },
              { onSuccess: (r) => { onClose(); navigate(`/projects/${projectId}/runs/${r.run_id}`) } },
            )
          }}
        >
          <Field label="Questions" help="test_set">
            <Select value={chosenTs} onChange={(e) => setTs(e.target.value)}>
              {frozen.map((t) => (
                <option key={t.test_set_id} value={t.test_set_id}>{t.name} v{t.version}, {t.counts?.approved} questions</option>
              ))}
            </Select>
          </Field>
          <fieldset>
            <legend className="text-sm font-medium">Setups to compare</legend>
            <ul className="mt-2 space-y-1.5">
              {setups.data?.map((s) => (
                <li key={s.setup_id}>
                  <label className="flex items-center gap-2 text-sm">
                    <input
                      type="checkbox"
                      className="size-4 accent-ink"
                      checked={chosen.has(s.setup_id)}
                      onChange={(e) => {
                        const next = new Set(chosen)
                        if (e.target.checked) next.add(s.setup_id)
                        else next.delete(s.setup_id)
                        setPicked(next)
                      }}
                    />
                    {s.name}
                    {!s.index_ready && <Status value="indexing" />}
                  </label>
                </li>
              ))}
            </ul>
          </fieldset>
          <div className="grid grid-cols-2 gap-3">
            <Field label="Limit questions" hint="Empty runs them all. Try 20 for a quick check.">
              <Input type="number" min={1} className="num" placeholder="All" value={subset} onChange={(e) => setSubset(e.target.value)} />
            </Field>
            <Field label="Spending cap" help="token_budget" hint="In tokens. The run stops if it's reached.">
              <Input type="number" min={1000} step={1000} className="num" placeholder="Team default" value={budget} onChange={(e) => setBudget(e.target.value)} />
            </Field>
          </div>
          {!!notReady.length && (
            <p className="text-sm text-wait">
              {notReady.map((s) => s.name).join(', ')} {notReady.length > 1 ? 'are' : 'is'} still being indexed. Wait a minute, or untick{' '}
              {notReady.length > 1 ? 'them' : 'it'} to start now.
            </p>
          )}
          <ErrorNote error={start.error} />
          <div className="flex justify-end">
            <Button disabled={start.isPending || !chosen.size || !!notReady.length}>Start run</Button>
          </div>
        </form>
      )}
    </Dialog>
  )
}
