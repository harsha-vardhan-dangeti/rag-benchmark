import { cloneElement, isValidElement, useId, type InputHTMLAttributes, type ReactElement, type ReactNode, type SelectHTMLAttributes, type TextareaHTMLAttributes } from 'react'
import { Explain } from '@/components/Term'
import type { TermKey } from '@/lib/glossary'
import { cn } from '@/lib/utils'

const field =
  'w-full rounded-md bg-white px-3 text-sm ring-1 ring-rule placeholder:text-steel-light focus:outline-none focus:ring-2 focus:ring-ink'

export const Input = ({ className, ...p }: InputHTMLAttributes<HTMLInputElement>) => <input className={cn(field, 'h-9', className)} {...p} />

export const Textarea = ({ className, ...p }: TextareaHTMLAttributes<HTMLTextAreaElement>) => (
  <textarea className={cn(field, 'py-2 leading-relaxed', className)} {...p} />
)

export const Select = ({ className, ...p }: SelectHTMLAttributes<HTMLSelectElement>) => (
  <select className={cn(field, 'h-9 pr-8', className)} {...p} />
)

export function Field({
  label,
  hint,
  error,
  help,
  children,
}: {
  label: string
  hint?: string
  error?: string
  /** A glossary entry explaining the field, shown behind a question-mark button. */
  help?: TermKey
  children: ReactNode
}) {
  const auto = useId()
  const el = isValidElement(children) ? (children as ReactElement<{ id?: string }>) : null
  const id = el?.props.id ?? auto
  return (
    <div className="block space-y-1.5">
      <span className="flex items-center gap-1.5">
        <label htmlFor={id} className="text-sm font-medium text-ink">{label}</label>
        {help && <Explain k={help} />}
      </span>
      {el ? cloneElement(el, { id }) : children}
      {error ? <span className="block text-xs text-fail">{error}</span> : hint && <span className="block text-xs text-steel">{hint}</span>}
    </div>
  )
}
