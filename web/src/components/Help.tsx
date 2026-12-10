import * as D from '@radix-ui/react-dialog'
import { CirclePlay, CircleHelp, Search, X } from 'lucide-react'
import { useMemo, useState } from 'react'
import { GLOSSARY, JOURNEY } from '@/lib/glossary'
import { openIntro } from '@/lib/intro'

/** The header's Help button: how the product works, every term in plain words, and keyboard shortcuts. */
export function HelpButton() {
  const [open, setOpen] = useState(false)
  const [q, setQ] = useState('')
  const terms = useMemo(
    () =>
      Object.values(GLOSSARY)
        .filter((g) => `${g.term} ${g.text}`.toLowerCase().includes(q.trim().toLowerCase()))
        .sort((a, b) => a.term.localeCompare(b.term)),
    [q],
  )
  return (
    <D.Root open={open} onOpenChange={setOpen}>
      <D.Trigger className="flex cursor-pointer items-center gap-1.5 rounded px-2 py-1.5 text-sm text-white/75 hover:text-white">
        <CircleHelp size={18} /> <span className="hidden sm:inline">Help</span>
      </D.Trigger>
      <D.Portal>
        <D.Overlay className="fixed inset-0 z-40 bg-ink/40" />
        <D.Content className="fixed inset-y-0 right-0 z-50 flex w-[min(440px,100vw)] flex-col bg-panel shadow-2xl ring-1 ring-rule">
          <div className="flex items-start justify-between gap-4 border-b border-rule px-6 py-5">
            <div>
              <D.Title asChild><h2>How RAG Benchmark works</h2></D.Title>
              <D.Description className="mt-1 text-sm text-steel">
                It tells you which way of building your document bot gives the best answers, and proves it.
              </D.Description>
            </div>
            <D.Close className="rounded p-1 text-steel hover:text-ink" aria-label="Close help"><X size={18} /></D.Close>
          </div>
          <div className="flex-1 space-y-8 overflow-y-auto px-6 py-6">
            <button
              className="flex w-full cursor-pointer items-center gap-3 rounded-lg bg-white p-4 text-left ring-1 ring-rule hover:ring-steel-light"
              onClick={() => {
                setOpen(false)
                openIntro()
              }}
            >
              <CirclePlay size={22} className="shrink-0 text-ink" />
              <span className="text-sm">
                <span className="block font-medium">Take the 1-minute tour</span>
                <span className="text-steel">What this app is, what it helps you decide, and how to use it.</span>
              </span>
            </button>
            <section>
              <h3>The four steps</h3>
              <ol className="mt-3 space-y-3">
                {JOURNEY.map((s, i) => (
                  <li key={s.title} className="flex gap-3">
                    <span className="num grid size-6 shrink-0 place-items-center rounded-full bg-ink text-xs font-semibold text-white">{i + 1}</span>
                    <span className="text-sm">
                      <span className="block font-medium">{s.title}</span>
                      <span className="text-steel">{s.text}</span>
                    </span>
                  </li>
                ))}
              </ol>
              <p className="mt-3 text-sm text-steel">
                Inside a project, the numbered tabs follow these steps, and a bar under them always says what to do next.
              </p>
            </section>

            <section>
              <h3>Words you'll see</h3>
              <p className="mt-1 text-sm text-steel">Underlined words and question marks across the app open these too.</p>
              <label className="relative mt-3 block">
                <Search size={15} className="absolute left-3 top-1/2 -translate-y-1/2 text-steel" />
                <input
                  value={q}
                  onChange={(e) => setQ(e.target.value)}
                  placeholder="Search terms"
                  aria-label="Search terms"
                  className="h-9 w-full rounded-md bg-white pl-9 pr-3 text-sm ring-1 ring-rule placeholder:text-steel-light focus:outline-none focus:ring-2 focus:ring-ink"
                />
              </label>
              <dl className="mt-3 divide-y divide-rule">
                {terms.map((g) => (
                  <div key={g.term} className="py-2.5 text-sm">
                    <dt className="font-medium">{g.term}</dt>
                    <dd className="mt-0.5 text-steel">{g.text}</dd>
                  </div>
                ))}
                {!terms.length && <p className="py-3 text-sm text-steel">No term matches “{q}”.</p>}
              </dl>
            </section>

            <section>
              <h3>Keyboard shortcuts</h3>
              <p className="mt-1 text-sm text-steel">On the question review screen:</p>
              <dl className="mt-2 grid grid-cols-[auto_1fr] gap-x-4 gap-y-1.5 text-sm">
                <dt><kbd>j</kbd> <kbd>k</kbd></dt><dd className="text-steel">Next and previous question</dd>
                <dt><kbd>a</kbd></dt><dd className="text-steel">Approve the question</dd>
                <dt><kbd>d</kbd></dt><dd className="text-steel">Delete the question</dd>
              </dl>
            </section>
          </div>
        </D.Content>
      </D.Portal>
    </D.Root>
  )
}
