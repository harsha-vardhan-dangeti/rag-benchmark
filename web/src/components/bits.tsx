import { AlertTriangle, Lightbulb, LoaderCircle, X } from 'lucide-react'
import { useState, type ReactNode } from 'react'
import { cn } from '@/lib/utils'

/** The crash-test target: the mark on the logo and on the setup a run recommends. */
export function TargetMark({ size = 20, className }: { size?: number; className?: string }) {
  return (
    <svg width={size} height={size} viewBox="0 0 32 32" aria-hidden className={className}>
      <circle cx="16" cy="16" r="15" fill="#1E2430" />
      <path d="M16 3a13 13 0 0 1 13 13H16z" fill="#F2C230" />
      <path d="M16 29A13 13 0 0 1 3 16h13z" fill="#F2C230" />
      <circle cx="16" cy="16" r="13" fill="none" stroke="#F2C230" strokeWidth="1.5" />
    </svg>
  )
}

const TONES: Record<string, string> = {
  ready: 'bg-pass-soft text-pass',
  completed: 'bg-pass-soft text-pass',
  approved: 'bg-pass-soft text-pass',
  frozen: 'bg-ink text-white',
  done: 'bg-pass-soft text-pass',
  failed: 'bg-fail-soft text-fail',
  deleted: 'bg-fail-soft text-fail',
  budget_exceeded: 'bg-fail-soft text-fail',
  pending: 'bg-wait-soft text-wait',
  draft: 'bg-wait-soft text-wait',
  drafting: 'bg-wait-soft text-wait',
  queued: 'bg-wait-soft text-wait',
  indexing: 'bg-wait-soft text-wait',
  running: 'bg-wait-soft text-wait',
}

const LABELS: Record<string, string> = {
  budget_exceeded: 'Budget reached',
  pending: 'Needs review',
  draft: 'In review',
  drafting: 'Drafting',
  queued: 'Waiting to start',
  no_documents: 'Needs documents',
}

export function Status({ value, className }: { value: string; className?: string }) {
  const working = ['drafting', 'queued', 'indexing', 'running'].includes(value)
  return (
    <span className={cn('inline-flex items-center gap-1 rounded px-2 py-0.5 text-xs font-medium', TONES[value] ?? 'bg-floor text-steel', className)}>
      {working && <LoaderCircle size={12} className="animate-spin" />}
      {LABELS[value] ?? value.charAt(0).toUpperCase() + value.slice(1)}
    </span>
  )
}

export function Panel({ children, className, id }: { children: ReactNode; className?: string; id?: string }) {
  return <section id={id} className={cn('scroll-mt-6 rounded-xl bg-white ring-1 ring-rule shadow-[0_1px_2px_rgba(30,36,48,0.05)]', className)}>{children}</section>
}

export function ErrorNote({ error }: { error: unknown }) {
  if (!error) return null
  return (
    <p role="alert" className="flex items-start gap-2 rounded-md bg-fail-soft px-3 py-2 text-sm text-fail">
      <AlertTriangle size={16} className="mt-0.5 shrink-0" />
      {error instanceof Error ? error.message : String(error)}
    </p>
  )
}

export function Loading({ label = 'Loading' }: { label?: string }) {
  return (
    <p className="flex items-center gap-2 py-10 text-sm text-steel">
      <LoaderCircle size={16} className="animate-spin" /> {label}…
    </p>
  )
}

export function Empty({ title, children, action }: { title: string; children?: ReactNode; action?: ReactNode }) {
  return (
    <div className="rounded-lg border border-dashed border-steel-light px-6 py-10 text-center">
      <h3>{title}</h3>
      {children && <div className="mx-auto mt-2 max-w-md text-sm text-steel">{children}</div>}
      {action && <div className="mt-5 flex justify-center">{action}</div>}
    </div>
  )
}

/** A horizontal measurement bar for a 0–1 score. */
export function ScoreBar({ value, best, animate }: { value: number | null | undefined; best?: boolean; animate?: boolean }) {
  const pct = value === null || value === undefined ? 0 : Math.max(0, Math.min(1, value)) * 100
  return (
    <div className="relative h-2 w-full overflow-hidden rounded-full bg-rule/70">
      <div
        className={cn('h-full rounded-full', best ? 'bg-marker' : 'bg-steel', animate && 'measure')}
        style={{ width: `${pct}%` }}
      />
    </div>
  )
}

/** A short how-to shown the first time someone reaches a screen. Dismissed for good with the close button. */
export function Guide({ id, title, children }: { id: string; title: string; children: ReactNode }) {
  const key = `rbk:guide:${id}`
  const [hidden, setHidden] = useState(() => localStorage.getItem(key) === 'hidden')
  if (hidden) return null
  return (
    <aside className="relative flex gap-3.5 rounded-lg bg-white px-5 py-4 ring-1 ring-rule" aria-label={title}>
      <Lightbulb size={20} className="mt-0.5 shrink-0 text-steel" />
      <div className="min-w-0 flex-1 pr-6 text-sm">
        <h3 className="text-[0.95rem]">{title}</h3>
        <div className="mt-1.5 text-steel">{children}</div>
      </div>
      <button
        className="absolute right-3 top-3 cursor-pointer rounded p-1 text-steel hover:text-ink"
        aria-label="Got it, hide this"
        title="Got it, hide this"
        onClick={() => {
          localStorage.setItem(key, 'hidden')
          setHidden(true)
        }}
      >
        <X size={16} />
      </button>
    </aside>
  )
}
