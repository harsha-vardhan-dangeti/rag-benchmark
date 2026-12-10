import { Check, LoaderCircle } from 'lucide-react'
import { Link, NavLink, Outlet, useLocation, useParams } from 'react-router'
import { useProject } from '@/api/hooks'
import { ErrorNote, Loading, TargetMark } from '@/components/bits'
import { Button } from '@/components/ui/button'
import { useProjectProgress, type Step } from '@/lib/progress'
import { cn } from '@/lib/utils'

const TABS: { to: string; label: string; end?: boolean; step?: Step['key'] }[] = [
  { to: '', label: 'Overview', end: true },
  { to: 'documents', label: 'Documents', step: 'documents' },
  { to: 'test-sets', label: 'Questions', step: 'questions' },
  { to: 'setups', label: 'Setups', step: 'setups' },
  { to: 'runs', label: 'Runs and results', step: 'run' },
]

export function ProjectLayout() {
  const { id = '' } = useParams()
  const project = useProject(id)
  const progress = useProjectProgress(id)
  const { pathname } = useLocation()
  if (project.isLoading) return <Loading />
  if (project.error) return <ErrorNote error={project.error} />

  const base = `/projects/${id}`
  const verdict = project.data?.verdict
  const rec = verdict?.setups.find((s) => s.recommended)
  const here = pathname.slice(base.length).split('/')[1] ?? ''
  const next = progress.current
  const showNext = !progress.loading && !progress.finished && next && here !== '' && next.tab !== here

  return (
    <div>
      <Link to="/projects" className="text-sm text-steel hover:text-ink">All projects</Link>
      <div className="mt-1.5 flex flex-wrap items-end justify-between gap-x-8 gap-y-3">
        <div className="min-w-0">
          <h1>{project.data?.name}</h1>
          {project.data?.description && <p className="mt-2 max-w-3xl text-steel">{project.data.description}</p>}
        </div>
        {rec && verdict && here !== '' && (
          <Link
            to={`${base}/runs/${verdict.run_id}`}
            className="group flex items-center gap-3 rounded-lg bg-ink py-2 pl-2.5 pr-4 text-white hover:bg-ink-soft"
            title="Open the scoreboard behind this recommendation"
          >
            <TargetMark size={28} />
            <span className="leading-tight">
              <span className="block text-xs text-white/60">Recommended setup</span>
              <span className="display block text-[0.95rem]">
                {rec.name.replace(/^[A-Z0-9]{1,2}:\s*/, '')}{' '}
                <span className="num ml-1 rounded bg-marker px-1.5 text-[0.8rem] text-ink">{rec.quality?.toFixed(3)}</span>
              </span>
            </span>
          </Link>
        )}
      </div>
      <nav className="mt-6 flex gap-1 overflow-x-auto overflow-y-hidden border-b border-rule [scrollbar-width:none]" aria-label="Project sections">
        {TABS.map((t, i) => {
          const step = progress.steps.find((s) => s.key === t.step)
          return (
            <NavLink
              key={t.label}
              to={t.to}
              end={t.end}
              className={({ isActive }) =>
                cn(
                  '-mb-px flex items-center gap-2 whitespace-nowrap border-b-2 border-transparent px-3 py-2.5 text-sm text-steel hover:text-ink',
                  isActive && 'border-ink font-medium text-ink',
                )
              }
            >
              {step && <StepDot n={i} step={step} isNext={step.key === next?.key} />}
              {t.label}
            </NavLink>
          )
        })}
      </nav>
      {showNext && <NextStep step={next} base={base} />}
      <div className="pt-7">
        <Outlet />
      </div>
    </div>
  )
}

/** The number of a step in the tab bar: a tick when done, a spinner while it works, ringed when it's next. */
function StepDot({ n, step, isNext }: { n: number; step: Step; isNext: boolean }) {
  const label = step.done ? 'done' : step.working ? 'in progress' : isNext ? 'next step' : 'to do'
  return (
    <span
      title={`Step ${n}: ${label}`}
      className={cn(
        'num grid size-5 shrink-0 place-items-center rounded-full text-[11px] font-semibold',
        step.done ? 'bg-pass text-white' : isNext ? 'bg-ink text-white' : 'bg-floor text-steel ring-1 ring-rule',
      )}
    >
      {step.done ? <Check size={12} strokeWidth={3} /> : step.working ? <LoaderCircle size={12} className="animate-spin" /> : n}
      <span className="sr-only">, {label}</span>
    </span>
  )
}

export function NextStep({ step, base }: { step: Step; base: string }) {
  const to = step.action.to.startsWith('/') ? step.action.to : `${base}/${step.action.to}`
  return (
    <div className="mt-5 flex flex-wrap items-center gap-x-5 gap-y-3 rounded-lg bg-panel px-4 py-3 ring-1 ring-rule">
      <p className="min-w-0 flex-1 text-sm">
        <span className="font-medium">Next: {step.title.charAt(0).toLowerCase() + step.title.slice(1)}.</span>{' '}
        <span className="text-steel">{step.status}</span>
      </p>
      <Button asChild size="sm">
        <Link to={to}>{step.action.label}</Link>
      </Button>
    </div>
  )
}
