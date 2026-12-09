import * as D from '@radix-ui/react-dialog'
import { X } from 'lucide-react'
import type { ReactNode } from 'react'

export function Dialog({
  open,
  onOpenChange,
  title,
  description,
  children,
}: {
  open: boolean
  onOpenChange: (o: boolean) => void
  title: string
  description?: string
  children: ReactNode
}) {
  return (
    <D.Root open={open} onOpenChange={onOpenChange}>
      <D.Portal>
        <D.Overlay className="fixed inset-0 z-40 bg-ink/40" />
        <D.Content className="fixed left-1/2 top-[10vh] z-50 max-h-[80vh] w-[min(580px,92vw)] -translate-x-1/2 overflow-y-auto rounded-lg bg-panel p-6 shadow-xl ring-1 ring-rule">
          <D.Title asChild>
            <h2>{title}</h2>
          </D.Title>
          <D.Description className="mt-1 text-sm text-steel">{description}</D.Description>
          <div className="mt-5">{children}</div>
          <D.Close className="absolute right-4 top-4 rounded p-1 text-steel hover:text-ink" aria-label="Close">
            <X size={18} />
          </D.Close>
        </D.Content>
      </D.Portal>
    </D.Root>
  )
}
