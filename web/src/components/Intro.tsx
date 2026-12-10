import * as D from '@radix-ui/react-dialog'
import { ArrowLeft, ArrowRight, BookOpen, CircleHelp, FileUp, Gauge, GitPullRequest, ListChecks, Trophy, X } from 'lucide-react'
import { useEffect, useState, type ReactNode } from 'react'
import { useNavigate } from 'react-router'
import { useLoadDemo } from '@/api/hooks'
import { Button } from '@/components/ui/button'
import { JOURNEY } from '@/lib/glossary'
import { INTRO_OPEN_EVENT as OPEN_EVENT, INTRO_SEEN_KEY as SEEN_KEY } from '@/lib/intro'
import { cn } from '@/lib/utils'
import { TargetMark } from './bits'


/**
 * The tour people see the first time they open the app: what it is, what it helps with, how to use it,
 * and how to find their way around. It opens by itself once, and again whenever someone asks for it.
 */
export function Intro() {
  const [open, setOpen] = useState(() => localStorage.getItem(SEEN_KEY) !== '1')
  const [page, setPage] = useState(0)

  useEffect(() => {
    const show = () => {
      setPage(0)
      setOpen(true)
    }
    window.addEventListener(OPEN_EVENT, show)
    return () => window.removeEventListener(OPEN_EVENT, show)
  }, [])

  const close = () => {
    localStorage.setItem(SEEN_KEY, '1')
    setOpen(false)
  }
  const last = PAGES.length - 1
  const current = PAGES[page]

  return (
    <D.Root open={open} onOpenChange={(o) => (o ? setOpen(true) : close())}>
      <D.Portal>
        <D.Overlay className="fixed inset-0 z-40 bg-ink/50" />
        <D.Content
          className="fixed left-1/2 top-[6vh] z-50 flex max-h-[88vh] w-[min(760px,94vw)] -translate-x-1/2 flex-col overflow-hidden rounded-xl bg-panel shadow-2xl ring-1 ring-rule"
          onKeyDown={(e) => {
            if (e.key === 'ArrowRight' && page < last) setPage(page + 1)
            if (e.key === 'ArrowLeft' && page > 0) setPage(page - 1)
          }}
        >
          <div className="flex items-center gap-3 bg-ink px-6 py-4 text-white md:px-8">
            <TargetMark size={26} />
            <span className="display text-[1.05rem]">RAG Benchmark</span>
            <span className="num ml-auto text-sm text-white/60">
              {page + 1} of {PAGES.length}
            </span>
            <D.Close className="-mr-1 rounded p-1 text-white/70 hover:text-white" aria-label="Close the tour">
              <X size={18} />
            </D.Close>
          </div>

          <div className="flex-1 overflow-y-auto px-5 pb-6 pt-6 sm:px-6 sm:pt-7 md:px-8">
            <D.Title asChild>
              <h2 className="text-[1.45rem] leading-tight sm:text-2xl md:text-[1.9rem]">{current.title}</h2>
            </D.Title>
            <D.Description className="mt-2 max-w-2xl text-steel">{current.lead}</D.Description>
            <div className="mt-6">{page === last ? <Start onDone={close} /> : current.body}</div>
          </div>

          <div className="flex items-center gap-4 border-t border-rule bg-white px-4 py-3.5 sm:px-6 md:px-8">
            <div className="hidden gap-1.5 sm:flex" aria-hidden>
              {PAGES.map((p, i) => (
                <button
                  key={p.title}
                  tabIndex={-1}
                  onClick={() => setPage(i)}
                  className={cn('h-1.5 cursor-pointer rounded-full transition-all', i === page ? 'w-7 bg-ink' : 'w-3 bg-rule hover:bg-steel-light')}
                />
              ))}
            </div>
            <div className="ml-auto flex items-center gap-1 sm:gap-2">
              {page > 0 ? (
                <Button variant="ghost" size="sm" onClick={() => setPage(page - 1)}>
                  <ArrowLeft size={15} /> Back
                </Button>
              ) : (
                <Button variant="ghost" size="sm" onClick={close}>
                  Skip the tour
                </Button>
              )}
              {page < last ? (
                <Button size="sm" autoFocus onClick={() => setPage(page + 1)}>
                  {page === 0 ? 'Show me how' : 'Next'} <ArrowRight size={15} />
                </Button>
              ) : (
                <Button variant="secondary" size="sm" onClick={close}>
                  I'll look around myself
                </Button>
              )}
            </div>
          </div>
        </D.Content>
      </D.Portal>
    </D.Root>
  )
}

const PAGES: { title: string; lead: string; body?: ReactNode }[] = [
  {
    title: 'Find out which way of building your document bot gives the best answers',
    lead:
      'A document bot (often called a RAG bot) answers questions from your own files: policies, manuals, product docs. There are many ways to build one, and from the outside they all look the same. This app tests them side by side on your documents, so you can pick one on evidence instead of guesswork.',
    body: <Picture />,
  },
  {
    title: 'What it helps you decide',
    lead: 'At the end you get a scoreboard that answers three questions, with every answer kept so you can check the evidence yourself.',
    body: (
      <ul className="grid gap-3 sm:grid-cols-3">
        <Benefit icon={<Trophy size={20} />} title="Which setup to ship">
          Every setup takes the same exam. The one that gets the most right, at a sensible speed and cost, is recommended.
        </Benefit>
        <Benefit icon={<Gauge size={20} />} title="How fast and how costly">
          Each answer is timed and priced, so you know what the winner will cost you before your users find out.
        </Benefit>
        <Benefit icon={<GitPullRequest size={20} />} title="When quality slips">
          Optional: a GitHub check reruns a short exam on every pull request and blocks changes that make answers worse.
        </Benefit>
      </ul>
    ),
  },
  {
    title: 'How you use it: four steps',
    lead: 'You do the parts that need a person; the app does the rest in the background. A first comparison takes about half an hour, mostly checking questions.',
    body: (
      <ol className="grid gap-px overflow-hidden rounded-lg bg-rule ring-1 ring-rule sm:grid-cols-2">
        {JOURNEY.map((s, i) => (
          <li key={s.title} className="flex gap-3 bg-white p-4">
            <span className="num grid size-7 shrink-0 place-items-center rounded-full bg-ink text-sm font-semibold text-white">{i + 1}</span>
            <span className="text-sm">
              <span className="block font-medium text-ink">{s.title}</span>
              <span className="mt-0.5 block text-steel">{s.text}</span>
            </span>
          </li>
        ))}
      </ol>
    ),
  },
  {
    title: "You won't get lost",
    lead: 'Everything you need to know is on the screen where you need it.',
    body: (
      <ul className="grid gap-3 sm:grid-cols-2">
        <Tip icon={<ListChecks size={18} />} title="Numbered tabs">
          Inside a project, the tabs follow the four steps. A tick means done, and the dark circle is what to do next.
        </Tip>
        <Tip icon={<ArrowRight size={18} />} title="A “Next” bar">
          Under the tabs, one line always says what to do next, with a button that takes you there.
        </Tip>
        <Tip
          icon={<span className="text-[0.95rem] font-semibold underline decoration-dotted underline-offset-4">Aa</span>}
          title="Underlined words and ?"
        >
          Click any dotted-underlined word or question mark to see what it means, in plain language.
        </Tip>
        <Tip icon={<CircleHelp size={18} />} title="Help, top right">
          The steps, every term, keyboard shortcuts, and this tour again whenever you want it.
        </Tip>
      </ul>
    ),
  },
  {
    title: 'How would you like to start?',
    lead: 'If this is your first time, the example is the quickest way to see the whole thing work.',
  },
]

/** Documents go in, four setups take the same exam, one comes out on top. */
function Picture() {
  const setups = [
    { name: 'Small chunks', score: 71 },
    { name: 'Big chunks', score: 64 },
    { name: 'Hybrid search', score: 78 },
    { name: 'Hybrid + reranker', score: 86, best: true },
  ]
  return (
    <div className="grid items-center gap-3 rounded-lg bg-white p-4 ring-1 ring-rule sm:grid-cols-[1fr_auto_1.6fr] sm:gap-4 sm:p-5">
      <div className="rounded-md bg-floor p-4 text-sm">
        <FileUp size={20} className="text-steel" />
        <p className="mt-2 font-medium">Your documents</p>
        <p className="mt-0.5 text-steel">and an exam written from them</p>
      </div>
      <ArrowRight size={20} className="mx-auto rotate-90 text-steel-light sm:rotate-0" aria-hidden />
      <div>
        <p className="mb-2 text-sm text-steel">Each setup answers every question. Score out of 100:</p>
        <ul className="space-y-1.5">
          {setups.map((s) => (
            <li key={s.name} className="grid grid-cols-[8.5rem_1fr_2rem] items-center gap-2 text-sm">
              <span className={cn('truncate', s.best && 'font-medium')}>{s.name}</span>
              <span className="h-2.5 overflow-hidden rounded-full bg-floor">
                <span className={cn('block h-full rounded-full', s.best ? 'bg-marker' : 'bg-steel-light')} style={{ width: `${s.score}%` }} />
              </span>
              <span className={cn('num text-right', s.best ? 'font-semibold' : 'text-steel')}>{s.score}</span>
            </li>
          ))}
        </ul>
        <p className="mt-3 text-sm">
          <span className="rounded bg-marker px-1.5 py-0.5 font-medium">Recommended</span>{' '}
          <span className="text-steel">Illustration only: your own results will differ.</span>
        </p>
      </div>
    </div>
  )
}

function Benefit({ icon, title, children }: { icon: ReactNode; title: string; children: ReactNode }) {
  return (
    <li className="rounded-lg bg-white p-4 ring-1 ring-rule">
      <span className="text-steel">{icon}</span>
      <h3 className="mt-2.5 text-[1rem]">{title}</h3>
      <p className="mt-1 text-sm text-steel">{children}</p>
    </li>
  )
}

function Tip({ icon, title, children }: { icon: ReactNode; title: string; children: ReactNode }) {
  return (
    <li className="flex gap-3 rounded-lg bg-white p-4 ring-1 ring-rule">
      <span className="grid size-8 shrink-0 place-items-center rounded-md bg-floor text-ink">{icon}</span>
      <span className="text-sm">
        <span className="block font-medium">{title}</span>
        <span className="mt-0.5 block text-steel">{children}</span>
      </span>
    </li>
  )
}

function Start({ onDone }: { onDone: () => void }) {
  const load = useLoadDemo()
  const navigate = useNavigate()
  return (
    <div className="grid gap-3 sm:grid-cols-2">
      <div className="flex flex-col rounded-lg bg-white p-5 ring-2 ring-ink">
        <BookOpen size={20} className="text-steel" />
        <h3 className="mt-2.5 text-[1.05rem]">Open the example</h3>
        <p className="mt-1 flex-1 text-sm text-steel">
          A ready-made project on the Kubernetes documentation, with questions already drafted. Nothing to upload.
        </p>
        {load.error && <p className="mt-2 text-sm text-fail">The example couldn't be set up. Check that the server is running and try again.</p>}
        <div className="mt-4">
          <Button
            size="sm"
            disabled={load.isPending}
            onClick={() =>
              load.mutate(undefined, {
                onSuccess: (r) => {
                  onDone()
                  navigate(`/projects/${r.project_id}`)
                },
              })
            }
          >
            {load.isPending ? 'Setting it up…' : 'Open the example'}
          </Button>
        </div>
      </div>
      <div className="flex flex-col rounded-lg bg-white p-5 ring-1 ring-rule">
        <FileUp size={20} className="text-steel" />
        <h3 className="mt-2.5 text-[1.05rem]">Use my own documents</h3>
        <p className="mt-1 flex-1 text-sm text-steel">
          Create a project, upload the files your bot answers from, and follow the steps. Nothing leaves your workspace.
        </p>
        <div className="mt-4">
          <Button
            variant="secondary"
            size="sm"
            onClick={() => {
              onDone()
              navigate('/projects?new=1')
            }}
          >
            Start a project
          </Button>
        </div>
      </div>
    </div>
  )
}
