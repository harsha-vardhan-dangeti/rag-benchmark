import * as P from '@radix-ui/react-popover'
import { CircleHelp } from 'lucide-react'
import type { ReactNode } from 'react'
import { GLOSSARY, type TermKey } from '@/lib/glossary'
import { cn } from '@/lib/utils'

function Card({ k }: { k: TermKey }) {
  const g = GLOSSARY[k]
  return (
    <P.Portal>
      <P.Content
        side="top"
        sideOffset={6}
        collisionPadding={12}
        className="z-50 w-72 rounded-lg bg-ink px-4 py-3 text-left text-sm font-normal leading-relaxed text-white shadow-xl"
      >
        <span className="block font-semibold">{g.term}</span>
        <span className="mt-1 block text-white/85">{g.text}</span>
        <P.Arrow className="fill-ink" />
      </P.Content>
    </P.Portal>
  )
}

/** A word with a plain-language definition: dotted underline, opens on click or keyboard. */
export function Term({ k, children, className }: { k: TermKey; children?: ReactNode; className?: string }) {
  return (
    <P.Root>
      <P.Trigger
        className={cn(
          'cursor-help rounded-sm underline decoration-steel-light decoration-dotted decoration-1 underline-offset-[3px] hover:decoration-ink',
          className,
        )}
      >
        {children ?? GLOSSARY[k].term}
      </P.Trigger>
      <Card k={k} />
    </P.Root>
  )
}

/** A small question-mark button beside a label or column heading that explains it. */
export function Explain({ k, className }: { k: TermKey; className?: string }) {
  return (
    <P.Root>
      <P.Trigger
        aria-label={`What is ${GLOSSARY[k].term.toLowerCase()}?`}
        className={cn('inline-flex cursor-help rounded-full align-[-2px] text-steel-light hover:text-ink', className)}
      >
        <CircleHelp size={14} />
      </P.Trigger>
      <Card k={k} />
    </P.Root>
  )
}
