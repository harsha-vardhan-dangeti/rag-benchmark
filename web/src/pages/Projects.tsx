import { BookOpen, CirclePlay, FileUp, LoaderCircle } from 'lucide-react'
import { useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router'
import { useCreateProject, useLoadDemo, useMe, useProjects } from '@/api/hooks'
import { ErrorNote, Loading, Status, TargetMark } from '@/components/bits'
import { openIntro } from '@/lib/intro'
import { Term } from '@/components/Term'
import { Button } from '@/components/ui/button'
import { Dialog } from '@/components/ui/dialog'
import { Field, Input, Textarea } from '@/components/ui/input'
import { when } from '@/lib/format'
import { JOURNEY } from '@/lib/glossary'

const DEMO_NAME = 'Kubernetes docs (demo)'

export function Projects() {
  const projects = useProjects()
  const [params, setParams] = useSearchParams()
  const [openState, setOpenState] = useState(false)
  // ?new=1 (from the tour) opens the new-project form straight away.
  const open = openState || !!params.get('new')
  const setOpen = (o: boolean) => {
    setOpenState(o)
    if (!o && params.get('new')) setParams({}, { replace: true })
  }

  if (projects.isLoading) return <Loading />
  if (projects.data?.length === 0) {
    return (
      <>
        <Welcome onStart={() => setOpen(true)} />
        <NewProject open={open} onOpenChange={setOpen} />
      </>
    )
  }

  const hasDemo = projects.data?.some((p) => p.name === DEMO_NAME)
  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1>Projects</h1>
          <p className="mt-1 max-w-2xl text-steel">
            RAG Benchmark tests different ways of building a document bot on your own files and tells you which one gives the
            best answers. Each project is one bot; open one to pick up where you left off.
          </p>
          <button
            className="mt-2 inline-flex cursor-pointer items-center gap-1.5 text-sm font-medium text-ink underline decoration-rule underline-offset-4 hover:decoration-ink"
            onClick={openIntro}
          >
            <CirclePlay size={16} /> New here? Take the 1-minute tour
          </button>
        </div>
        <Button onClick={() => setOpen(true)}>New project</Button>
      </div>
      <ErrorNote error={projects.error} />
      <ul className="grid gap-4 md:grid-cols-2">
        {projects.data?.map((p) => (
          <li key={p.project_id}>
            <Link
              to={`/projects/${p.project_id}`}
              className="block h-full rounded-lg bg-panel p-5 ring-1 ring-rule transition-shadow hover:ring-steel-light"
            >
              <h2>{p.name}</h2>
              {p.description && <p className="mt-1.5 line-clamp-2 text-sm text-steel">{p.description}</p>}
              <dl className="num mt-4 flex flex-wrap gap-x-6 gap-y-1 text-sm">
                <div><dt className="inline text-steel">Document sets </dt><dd className="inline font-medium">{p.n_document_sets}</dd></div>
                <div><dt className="inline text-steel">Question sets </dt><dd className="inline font-medium">{p.n_test_sets}</dd></div>
                <div><dt className="inline text-steel">Runs </dt><dd className="inline font-medium">{p.n_runs}</dd></div>
              </dl>
              <p className="mt-3 flex items-center gap-2 text-sm text-steel">
                {p.last_run ? (
                  <>Last run {when(String(p.last_run.created_at))} <Status value={String(p.last_run.status)} /></>
                ) : (
                  'No runs yet. Open it to see the next step.'
                )}
              </p>
            </Link>
          </li>
        ))}
        {!hasDemo && (
          <li>
            <DemoCard compact />
          </li>
        )}
      </ul>
      <NewProject open={open} onOpenChange={setOpen} />
    </div>
  )
}

/** First visit: what this is, how it works, and two ways to begin. */
function Welcome({ onStart }: { onStart: () => void }) {
  const me = useMe()
  return (
    <div className="mx-auto max-w-5xl">
      <section className="overflow-hidden rounded-xl bg-ink text-white">
        <div className="px-6 pb-8 pt-8 md:px-10 md:pt-10">
          <TargetMark size={44} />
          <h1 className="mt-5 max-w-3xl text-3xl md:text-[2.6rem] md:leading-[1.1]">
            Find out which way of building your document bot gives the best answers.
          </h1>
          <p className="mt-4 max-w-2xl text-white/80">
            You give it the files your bot answers from. It writes an exam from them, puts four common setups through it, and
            tells you which one to ship, with the evidence to back it up.
          </p>
        </div>
        <ol className="grid gap-px border-t border-white/15 bg-white/15 sm:grid-cols-2 lg:grid-cols-4">
          {JOURNEY.map((s, i) => (
            <li key={s.title} className="bg-ink px-6 py-5 md:px-7">
              <span className="num text-sm text-steel-light">Step {i + 1}</span>
              <span className="display mt-1 block text-[1.05rem]">{s.title}</span>
              <span className="mt-1.5 block text-sm text-white/70">{s.text}</span>
            </li>
          ))}
        </ol>
      </section>

      <h2 className="mt-10">How would you like to start?</h2>
      <div className="mt-4 grid gap-4 md:grid-cols-2">
        <DemoCard />
        <div className="flex flex-col rounded-lg bg-panel p-6 ring-1 ring-rule">
          <FileUp size={22} className="text-steel" />
          <h3 className="mt-3 text-lg">Use my own documents</h3>
          <p className="mt-1.5 flex-1 text-sm text-steel">
            Bring PDF, Markdown, HTML or text files, or link a public GitHub folder. Each step tells you what to do next, and
            nothing is shared outside your workspace.
          </p>
          <div className="mt-5">
            <Button variant="secondary" onClick={onStart}>Start a project</Button>
          </div>
        </div>
      </div>

      {me.data?.offline_mode && (
        <p className="mt-6 max-w-3xl text-sm text-steel">
          You're in <Term k="offline">offline mode</Term>: everything runs on this computer for free, and the comparison scores
          how well each setup finds the right passages. Add an OpenAI key in <Link className="underline" to="/settings">Settings</Link>{' '}
          whenever you want full answers written and graded too.
        </p>
      )}
    </div>
  )
}

/** One click to a ready-made project, so people can see the whole flow before uploading anything. */
function DemoCard({ compact }: { compact?: boolean }) {
  const load = useLoadDemo()
  const navigate = useNavigate()
  const start = () => load.mutate(undefined, { onSuccess: (r) => navigate(`/projects/${r.project_id}`) })
  if (compact) {
    return (
      <div className="flex h-full flex-col justify-between gap-4 rounded-lg border border-dashed border-steel-light p-5">
        <div>
          <h2 className="text-steel">Try the example</h2>
          <p className="mt-1.5 text-sm text-steel">A project built on the Kubernetes docs, with 81 questions ready to review.</p>
        </div>
        <ErrorNote error={load.error} />
        <div><Button variant="secondary" size="sm" disabled={load.isPending} onClick={start}>{load.isPending ? 'Setting it up…' : 'Open the example'}</Button></div>
      </div>
    )
  }
  return (
    <div className="flex flex-col rounded-lg bg-panel p-6 ring-2 ring-ink">
      <BookOpen size={22} className="text-steel" />
      <h3 className="mt-3 text-lg">Try the example first</h3>
      <p className="mt-1.5 flex-1 text-sm text-steel">
        A ready-made project built on 189 pages of the Kubernetes documentation, with 81 drafted questions waiting for review.
        Nothing to upload: you can start checking questions straight away while it indexes in the background. A good way to learn the steps.
      </p>
      <ErrorNote error={load.error} />
      <div className="mt-5">
        <Button disabled={load.isPending} onClick={start}>
          {load.isPending ? <><LoaderCircle size={16} className="animate-spin" /> Setting it up…</> : 'Open the example'}
        </Button>
      </div>
    </div>
  )
}

function NewProject({ open, onOpenChange }: { open: boolean; onOpenChange: (o: boolean) => void }) {
  const create = useCreateProject()
  const navigate = useNavigate()
  const [name, setName] = useState('')
  const [description, setDescription] = useState('')
  return (
    <Dialog
      open={open}
      onOpenChange={onOpenChange}
      title="New project"
      description="Name it after the bot you're building. Next, you'll upload its documents."
    >
      <form
        className="space-y-4"
        onSubmit={(e) => {
          e.preventDefault()
          create.mutate({ name, description }, { onSuccess: (p) => navigate(`/projects/${p.project_id}/documents?new=upload`) })
        }}
      >
        <Field label="Name">
          <Input required autoFocus value={name} onChange={(e) => setName(e.target.value)} placeholder="HR policy bot" />
        </Field>
        <Field label="Description" hint="Optional. What the bot answers, and for whom.">
          <Textarea rows={3} value={description} onChange={(e) => setDescription(e.target.value)} placeholder="Answers employee questions about leave, pay and benefits." />
        </Field>
        <p className="text-sm text-steel">
          We add four common setups to compare for you: small chunks, big chunks, hybrid search, and hybrid search with a
          reranker. You don't need to know what those mean yet.
        </p>
        <ErrorNote error={create.error} />
        <div className="flex justify-end">
          <Button disabled={create.isPending || !name.trim()}>Create and add documents</Button>
        </div>
      </form>
    </Dialog>
  )
}
