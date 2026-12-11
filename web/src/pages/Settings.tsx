import { Copy } from 'lucide-react'
import { useEffect, useState } from 'react'
import { useApiTokens, useMe, useProjects, useSettings, useSettingsActions, useTokenActions } from '@/api/hooks'
import { useLocation } from 'react-router'
import { API_BASE } from '@/api/client'
import { ErrorNote, Loading, Panel } from '@/components/bits'
import { Explain, Term } from '@/components/Term'
import { Button } from '@/components/ui/button'
import { Field, Input, Select } from '@/components/ui/input'
import { int, modelName, usd, when } from '@/lib/format'

export function SettingsPage() {
  const settings = useSettings()
  const { hash } = useLocation()
  // Links such as "Set up the GitHub check" land on their section.
  useEffect(() => {
    if (settings.data && hash) document.getElementById(hash.slice(1))?.scrollIntoView({ behavior: 'smooth' })
  }, [settings.data, hash])
  if (settings.isLoading) return <Loading />
  if (settings.error) return <ErrorNote error={settings.error} />
  return (
    <div className="space-y-8">
      <div>
        <h1>Settings</h1>
        <p className="mt-1 text-steel">These apply to everyone in {settings.data?.org_name}. You can use the app without changing any of them.</p>
      </div>
      <div className="grid gap-6 lg:grid-cols-2">
        <OpenAIKey />
        <RunDefaults />
      </div>
      <ApiTokens />
      <Usage />
    </div>
  )
}

function OpenAIKey() {
  const s = useSettings().data!
  const { setKey, deleteKey } = useSettingsActions()
  const [key, setKeyValue] = useState('')
  return (
    <Panel className="p-5">
      <h3>OpenAI key</h3>
      <p className="mt-1 text-sm text-steel">
        Optional. Without one, the app runs in <Term k="offline">offline mode</Term> for free. With one, it can also draft
        questions for you, write answers with OpenAI models and grade them. Your key is encrypted before it's stored and never
        shown again. Get one at platform.openai.com.
      </p>
      <div className="mt-4 text-sm">
        {s.openai_key_hint ? (
          <p className="flex items-center justify-between gap-3">
            <span>Team key ending in <span className="num font-medium">{s.openai_key_hint}</span></span>
            <Button size="sm" variant="danger" disabled={deleteKey.isPending} onClick={() => deleteKey.mutate()}>Remove</Button>
          </p>
        ) : s.server_openai_key ? (
          <p>This server has its own key. A team key, if you add one, is used instead.</p>
        ) : (
          <p className="text-wait">No key yet: you're in offline mode. Runs score search only; written answers aren't graded.</p>
        )}
      </div>
      <form
        className="mt-4 flex gap-2"
        onSubmit={(e) => { e.preventDefault(); setKey.mutate(key, { onSuccess: () => setKeyValue('') }) }}
      >
        <Input type="password" autoComplete="off" placeholder="sk-..." aria-label="OpenAI API key" value={key} onChange={(e) => setKeyValue(e.target.value)} />
        <Button disabled={key.length < 10 || setKey.isPending}>{s.openai_key_hint ? 'Replace' : 'Save key'}</Button>
      </form>
      <div className="mt-3"><ErrorNote error={setKey.error ?? deleteKey.error} /></div>
    </Panel>
  )
}

function RunDefaults() {
  const s = useSettings().data!
  const me = useMe()
  const { save } = useSettingsActions()
  const [budget, setBudget] = useState('')
  const [monthly, setMonthly] = useState('')
  const [judge, setJudge] = useState('')
  useEffect(() => {
    setBudget(String(s.settings.default_token_budget ?? 2000000))
    setMonthly(s.settings.monthly_token_limit ? String(s.settings.monthly_token_limit) : '')
    setJudge(s.settings.judge_model ?? '')
  }, [s.settings])
  const canJudge = !me.data?.offline_mode

  return (
    <Panel className="p-5">
      <h3>Run limits and grading</h3>
      <form
        className="mt-4 space-y-4"
        onSubmit={(e) => {
          e.preventDefault()
          save.mutate({
            default_token_budget: Number(budget),
            monthly_token_limit: monthly ? Number(monthly) : null,
            judge_model: judge || null,
          })
        }}
      >
        <div className="grid grid-cols-2 gap-3">
          <Field label="Token budget per run" hint="A run stops when it reaches this.">
            <Input type="number" min={1000} step={1000} className="num" value={budget} onChange={(e) => setBudget(e.target.value)} />
          </Field>
          <Field
            label="Monthly token limit"
            hint={`${int(s.tokens_this_month)} used since the 1st (UTC). Runs and drafting stop at the limit; empty means no limit.`}
          >
            <Input type="number" min={1000} step={1000} className="num" placeholder="No limit" value={monthly} onChange={(e) => setMonthly(e.target.value)} />
          </Field>
        </div>
        <Field
          label="Judge model"
          hint={canJudge ? 'Grades every answer. A stronger model than the one answering gives fairer grades.' : 'Needs an OpenAI key.'}
        >
          <Select value={judge} disabled={!canJudge} onChange={(e) => setJudge(e.target.value)}>
            <option value="">Default ({modelName(me.data?.default_judge_model) || 'none'})</option>
            <option value="openai:gpt-4o">gpt-4o</option>
            <option value="openai:gpt-4.1">gpt-4.1</option>
            <option value="openai:gpt-4o-mini">gpt-4o-mini</option>
          </Select>
        </Field>
        <ErrorNote error={save.error} />
        <div className="flex items-center justify-end gap-3">
          {save.isSuccess && <span className="text-sm text-pass">Saved</span>}
          <Button disabled={save.isPending}>Save</Button>
        </div>
      </form>
    </Panel>
  )
}

function ApiTokens() {
  const tokens = useApiTokens()
  const projects = useProjects()
  const { create, revoke } = useTokenActions()
  const [name, setName] = useState('GitHub Actions')
  const [project, setProject] = useState('')
  const [fresh, setFresh] = useState<{ token: string; project_id: string } | null>(null)
  const chosen = project || projects.data?.[0]?.project_id || ''
  const projectName = (id: string) => projects.data?.find((p) => p.project_id === id)?.name ?? 'Deleted project'
  const active = tokens.data?.filter((t) => !t.revoked_at) ?? []

  const snippet = `name: RAG quality gate
on: pull_request
jobs:
  rag-gate:
    runs-on: ubuntu-latest
    steps:
      - uses: your-org/rag-benchmark/.github/actions/rag-gate@main
        with:
          api-url: ${API_BASE}
          project-id: ${fresh?.project_id ?? chosen}
          api-token: \${{ secrets.RAG_BENCHMARK_TOKEN }}`

  return (
    <Panel className="p-5" id="ci">
      <h3 className="flex items-center gap-1.5">GitHub check <Explain k="ci_gate" /></h3>
      <p className="mt-1 max-w-3xl text-sm text-steel">
        Optional, for teams. It reruns a short exam on every pull request and blocks the merge if quality drops below your{' '}
        <Term k="baseline">baseline</Term>. To set it up: create a token below, save it in your GitHub repository as the secret{' '}
        <code>RAG_BENCHMARK_TOKEN</code>, then add the workflow file shown.
      </p>
      <form
        className="mt-4 flex flex-wrap items-end gap-2"
        onSubmit={(e) => {
          e.preventDefault()
          create.mutate({ name, project_id: chosen }, { onSuccess: (t) => setFresh({ token: t.token!, project_id: t.project_id }) })
        }}
      >
        <div className="w-56"><Field label="Name"><Input required value={name} onChange={(e) => setName(e.target.value)} /></Field></div>
        <div className="w-64">
          <Field label="Project">
            <Select value={chosen} onChange={(e) => setProject(e.target.value)}>
              {projects.data?.map((p) => <option key={p.project_id} value={p.project_id}>{p.name}</option>)}
            </Select>
          </Field>
        </div>
        <Button disabled={!chosen || create.isPending}>Create token</Button>
      </form>
      <div className="mt-3"><ErrorNote error={create.error ?? revoke.error} /></div>
      {fresh && (
        <div className="mt-4 rounded-md bg-wait-soft p-4 text-sm">
          <p className="font-medium">Copy this token now. It won't be shown again.</p>
          <CopyLine text={fresh.token} />
        </div>
      )}
      {!!active.length && (
        <table className="num mt-5 w-full text-sm">
          <thead className="text-left text-steel">
            <tr className="border-b border-rule"><th className="py-1.5 font-normal">Name</th><th className="font-normal">Project</th><th className="font-normal">Token</th><th className="font-normal">Last used</th><th /></tr>
          </thead>
          <tbody className="divide-y divide-rule">
            {active.map((t) => (
              <tr key={t.token_id}>
                <td className="py-2">{t.name}</td>
                <td>{projectName(t.project_id)}</td>
                <td className="text-steel">{t.prefix}…</td>
                <td className="text-steel">{t.last_used_at ? when(t.last_used_at) : 'Never'}</td>
                <td className="text-right"><Button size="sm" variant="ghost" onClick={() => revoke.mutate(t.token_id)}>Revoke</Button></td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      <h4 className="mt-6 text-sm font-medium">Workflow</h4>
      <p className="mt-1 text-sm text-steel">
        Add this as <code>.github/workflows/rag-gate.yml</code>. Each pull request runs the CI subset and fails if a metric drops
        below its floor or more than the allowed amount below the baseline.
      </p>
      <div className="relative mt-2">
        <pre className="overflow-x-auto rounded-md bg-ink p-4 text-[13px] leading-relaxed text-white/90">{snippet}</pre>
        <CopyButton text={snippet} className="absolute top-2 right-2" />
      </div>
    </Panel>
  )
}

function Usage() {
  const s = useSettings().data!
  return (
    <Panel className="p-5">
      <h3>Usage in the last 30 days</h3>
      <p className="num mt-1 text-sm text-steel">{int(s.tokens_30d)} tokens, {usd(s.cost_30d_usd)} at list prices.</p>
      {s.usage_30d.length ? (
        <table className="num mt-4 w-full text-sm">
          <thead className="text-left text-steel">
            <tr className="border-b border-rule"><th className="py-1.5 font-normal">Used for</th><th className="font-normal">Model</th><th className="text-right font-normal">Tokens</th><th className="text-right font-normal">Cost</th></tr>
          </thead>
          <tbody className="divide-y divide-rule">
            {s.usage_30d.map((u, i) => (
              <tr key={i}>
                <td className="py-1.5">{KIND[String(u.kind)] ?? String(u.kind)}</td>
                <td>{modelName(u.model)}</td>
                <td className="text-right">{int(Number(u.tokens))}</td>
                <td className="text-right">{usd(Number(u.cost_usd))}</td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : (
        <p className="mt-3 text-sm text-steel">Nothing yet.</p>
      )}
    </Panel>
  )
}

const KIND: Record<string, string> = {
  embed: 'Embedding passages and questions',
  answer: 'Writing answers',
  judge: 'Grading answers',
  draft: 'Drafting test sets',
}

function CopyLine({ text }: { text: string }) {
  return (
    <div className="mt-2 flex items-center gap-2">
      <code className="flex-1 overflow-x-auto rounded bg-white px-3 py-2 ring-1 ring-rule">{text}</code>
      <CopyButton text={text} />
    </div>
  )
}

function CopyButton({ text, className }: { text: string; className?: string }) {
  const [done, setDone] = useState(false)
  return (
    <Button
      size="sm"
      variant="secondary"
      className={className}
      onClick={() => navigator.clipboard.writeText(text).then(() => { setDone(true); setTimeout(() => setDone(false), 1500) })}
    >
      <Copy size={14} /> {done ? 'Copied' : 'Copy'}
    </Button>
  )
}
