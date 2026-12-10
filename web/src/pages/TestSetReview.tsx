import { Check, ExternalLink, Plus, Trash2, Undo2 } from 'lucide-react'
import { useEffect, useMemo, useState, type ReactNode } from 'react'
import { Link, useNavigate, useParams } from 'react-router'
import { useTestSet, useTestSetActions } from '@/api/hooks'
import type { TestCase } from '@/api/client'
import { ErrorNote, Guide, Loading, Panel, Status } from '@/components/bits'
import { Button } from '@/components/ui/button'
import { Dialog } from '@/components/ui/dialog'
import { Field, Input, Textarea } from '@/components/ui/input'
import { cn } from '@/lib/utils'

type Filter = 'pending' | 'approved' | 'deleted' | 'all'
const FILTERS: { value: Filter; label: string }[] = [
  { value: 'pending', label: 'To review' },
  { value: 'approved', label: 'Approved' },
  { value: 'deleted', label: 'Deleted' },
  { value: 'all', label: 'All' },
]

export function TestSetReview() {
  const { id = '', tsId = '' } = useParams()
  const ts = useTestSet(tsId)
  const actions = useTestSetActions(tsId)
  const navigate = useNavigate()
  const [filter, setFilter] = useState<Filter>('pending')
  const [selected, setSelected] = useState<string>()
  const [adding, setAdding] = useState(false)
  const [confirmAll, setConfirmAll] = useState(false)

  const cases = ts.data?.cases ?? []
  const visible = useMemo(() => cases.filter((c) => filter === 'all' || c.review_status === filter), [cases, filter])
  const current = cases.find((c) => c.test_case_id === selected) ?? visible[0]
  const frozen = ts.data?.status === 'frozen'
  const counts = ts.data?.counts ?? {}

  // When "To review" opens empty, show everything instead.
  useEffect(() => {
    if (ts.data && filter === 'pending' && !counts.pending) setFilter('all')
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ts.data?.test_set_id])

  function move(step: number) {
    if (!visible.length) return
    const i = Math.max(0, visible.findIndex((c) => c.test_case_id === current?.test_case_id))
    setSelected(visible[Math.min(visible.length - 1, Math.max(0, i + step))].test_case_id)
  }

  function decide(c: TestCase, review_status: 'approved' | 'deleted' | 'pending', edits: Partial<Pick<TestCase, 'question' | 'reference_answer' | 'evidence'>> = {}) {
    // Advance to the next question in the list before the list changes under us.
    const i = visible.findIndex((v) => v.test_case_id === c.test_case_id)
    const next = filter === 'pending' || filter === review_status ? visible[i + 1] ?? visible[i - 1] : visible[i + 1]
    actions.edit.mutate({ id: c.test_case_id, patch: { ...edits, review_status } })
    if (next && review_status !== 'pending') setSelected(next.test_case_id)
  }

  // Keyboard review: j/k to move, a to approve, d to delete.
  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      const t = e.target as HTMLElement
      if (frozen || !current || e.metaKey || e.ctrlKey || ['INPUT', 'TEXTAREA', 'SELECT'].includes(t.tagName)) return
      if (e.key === 'j') move(1)
      else if (e.key === 'k') move(-1)
      else if (e.key === 'a') decide(current, 'approved')
      else if (e.key === 'd') decide(current, 'deleted')
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  })

  if (ts.isLoading) return <Loading />
  if (ts.error) return <ErrorNote error={ts.error} />
  const t = ts.data!

  if (t.status === 'drafting') {
    return (
      <Panel className="p-8 text-center">
        <Status value="drafting" />
        <h2 className="mt-3">Drafting questions</h2>
        <p className="mx-auto mt-2 max-w-md text-sm text-steel">
          The LLM is reading passages and writing questions. This page updates by itself; a set of 80 usually takes two or three
          minutes.
        </p>
      </Panel>
    )
  }

  const reviewed = (counts.approved ?? 0) + (counts.deleted ?? 0)
  const total = reviewed + (counts.pending ?? 0)

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <Link to={`/projects/${id}/test-sets`} className="text-sm text-steel hover:text-ink">Questions</Link>
          <h2 className="mt-1 flex items-center gap-3">
            {t.name} <span className="text-steel">v{t.version}</span> <Status value={t.status} />
          </h2>
          <p className="mt-1 text-sm text-steel">
            {t.drafted_by ? `Drafted by ${t.drafted_by}.` : 'Imported.'}{' '}
            {frozen
              ? `Frozen with ${counts.approved} questions: ready to use in a run.`
              : counts.pending
                ? `${reviewed} of ${total} checked. ${counts.pending} to go.`
                : `All ${total} checked. Freeze the set to use it in a run.`}
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          {frozen ? (
            <Button
              variant="secondary"
              disabled={actions.newVersion.isPending}
              onClick={() => actions.newVersion.mutate(undefined, { onSuccess: (n) => navigate(`/projects/${id}/test-sets/${n.test_set_id}`) })}
            >
              Edit as a new version
            </Button>
          ) : (
            <>
              <Button variant="secondary" onClick={() => setAdding(true)}><Plus size={16} /> Add question</Button>
              {!!counts.pending && <Button variant="secondary" onClick={() => setConfirmAll(true)}>Approve the rest</Button>}
              <Button
                disabled={!!counts.pending || !counts.approved || actions.freeze.isPending}
                title={counts.pending ? `Check the ${counts.pending} remaining questions first` : 'Lock the set so every run uses the same exam'}
                onClick={() => actions.freeze.mutate()}
              >
                Freeze test set
              </Button>
            </>
          )}
        </div>
      </div>
      {!frozen && total > 0 && (
        <div className="h-1.5 overflow-hidden rounded-full bg-rule" aria-hidden>
          <div className="h-full bg-pass transition-[width]" style={{ width: `${(reviewed / total) * 100}%` }} />
        </div>
      )}
      <ErrorNote error={actions.freeze.error ?? actions.newVersion.error ?? actions.edit.error} />
      {!frozen && (
        <Guide id="review" title="How to check a question">
          <p>
            On the right is the page the question came from, with the answering sentence highlighted. Read the question, then:
          </p>
          <ul className="mt-1.5 grid gap-x-6 gap-y-1 sm:grid-cols-3">
            <li><span className="font-medium text-pass">Approve</span> it if the answer is right and the highlight supports it.</li>
            <li><span className="font-medium text-ink">Edit</span> the text if it's close, then save and approve.</li>
            <li><span className="font-medium text-fail">Delete</span> it if it's wrong, vague or not worth asking.</li>
          </ul>
          <p className="mt-1.5">
            When none are left, freeze the set. Shortcuts: <kbd>a</kbd> approve, <kbd>d</kbd> delete, <kbd>j</kbd>/<kbd>k</kbd> next and previous.
          </p>
        </Guide>
      )}

      <div className="grid gap-5 lg:grid-cols-[340px_minmax(0,1fr)]">
        <div className="space-y-3">
          <div className="flex gap-1 rounded-md bg-floor p-1 ring-1 ring-rule" role="tablist" aria-label="Filter questions">
            {FILTERS.map((f) => (
              <button
                key={f.value}
                role="tab"
                aria-selected={filter === f.value}
                onClick={() => setFilter(f.value)}
                className="flex-1 cursor-pointer whitespace-nowrap rounded px-1.5 py-1 text-sm text-steel aria-selected:bg-panel aria-selected:font-medium aria-selected:text-ink aria-selected:shadow-sm"
              >
                {f.label}
                <span className="num ml-1 text-steel">{f.value === 'all' ? total : counts[f.value] ?? 0}</span>
              </button>
            ))}
          </div>
          <ol className="max-h-[68vh] space-y-1 overflow-y-auto pr-1">
            {visible.map((c) => (
              <li key={c.test_case_id}>
                <button
                  onClick={() => setSelected(c.test_case_id)}
                  aria-current={current?.test_case_id === c.test_case_id}
                  className="flex w-full cursor-pointer items-start gap-2.5 rounded-md px-3 py-2 text-left text-sm hover:bg-panel aria-[current=true]:bg-panel aria-[current=true]:ring-1 aria-[current=true]:ring-ink"
                >
                  <span className="num w-6 shrink-0 text-steel">{c.position + 1}</span>
                  <span className={cn('line-clamp-2 flex-1', c.review_status === 'deleted' && 'text-steel line-through')}>{c.question}</span>
                  {c.review_status === 'approved' && <Check size={15} className="mt-0.5 shrink-0 text-pass" aria-label="Approved" />}
                </button>
              </li>
            ))}
            {!visible.length && <li className="px-3 py-6 text-sm text-steel">Nothing here.</li>}
          </ol>
          {!frozen && (
            <p className="px-1 text-xs text-steel">
              Keys: <kbd>j</kbd> and <kbd>k</kbd> move, <kbd>a</kbd> approves, <kbd>d</kbd> deletes.
            </p>
          )}
        </div>
        {current ? (
          <CaseEditor key={current.test_case_id} c={current} frozen={frozen} onDecide={decide} actions={actions} />
        ) : (
          <Panel className="p-8 text-sm text-steel">Pick a question to review.</Panel>
        )}
      </div>

      <AddDialog open={adding} onClose={() => setAdding(false)} actions={actions} />
      <Dialog
        open={confirmAll}
        onOpenChange={setConfirmAll}
        title={`Approve ${counts.pending} questions without reading them?`}
        description="Scores are only as good as the exam. Unread questions may have wrong reference answers or quotes that don't answer them."
      >
        <div className="flex justify-end gap-2">
          <Button variant="secondary" onClick={() => setConfirmAll(false)}>Keep reviewing</Button>
          <Button onClick={() => actions.approveAll.mutate(undefined, { onSuccess: () => setConfirmAll(false) })}>
            Approve {counts.pending}
          </Button>
        </div>
      </Dialog>
    </div>
  )
}

function CaseEditor({
  c,
  frozen,
  onDecide,
  actions,
}: {
  c: TestCase
  frozen: boolean
  onDecide: (c: TestCase, s: 'approved' | 'deleted' | 'pending', edits?: Partial<Pick<TestCase, 'question' | 'reference_answer' | 'evidence'>>) => void
  actions: ReturnType<typeof useTestSetActions>
}) {
  const [q, setQ] = useState(c.question)
  const [a, setA] = useState(c.reference_answer)
  const [ev, setEv] = useState(c.evidence ?? '')
  const dirty = q !== c.question || a !== c.reference_answer || ev !== (c.evidence ?? '')
  const evidenceFound = !c.evidence || !c.source_excerpt || !!findEvidence(c.source_excerpt, c.evidence)

  return (
    <div className="grid gap-5 xl:grid-cols-2">
      <Panel className="space-y-4 p-5">
        <div className="flex items-center justify-between gap-3">
          <h3>Question {c.position + 1}</h3>
          <span className="flex items-center gap-2">
            {c.in_ci_subset && <span className="rounded bg-floor px-2 py-0.5 text-xs text-steel ring-1 ring-rule" title="One of the questions the GitHub check asks">In GitHub check</span>}
            {c.edited && <span className="text-xs text-steel">Edited</span>}
            <Status value={c.review_status} />
          </span>
        </div>
        <Field label="Question"><Textarea rows={3} value={q} disabled={frozen} onChange={(e) => setQ(e.target.value)} /></Field>
        <Field label="Correct answer" hint="What a good bot should say. Answers are graded against it."><Textarea rows={4} value={a} disabled={frozen} onChange={(e) => setA(e.target.value)} /></Field>
        <Field label="Evidence" help="evidence" hint="Copied word for word from the source. Search is scored on whether it finds this sentence.">
          <Textarea rows={3} value={ev} disabled={frozen} onChange={(e) => setEv(e.target.value)} />
        </Field>
        {!evidenceFound && (
          <p className="text-sm text-wait">This sentence isn't in the excerpt shown, so it isn't highlighted. Open the full page to check it.</p>
        )}
        {!frozen && (
          <div className="flex flex-wrap items-center justify-between gap-2 border-t border-rule pt-4">
            <div className="flex gap-2">
              {c.review_status !== 'deleted' ? (
                <Button variant="danger" onClick={() => onDecide(c, 'deleted')}><Trash2 size={15} /> Delete</Button>
              ) : (
                <Button variant="ghost" onClick={() => onDecide(c, 'pending')}><Undo2 size={15} /> Restore</Button>
              )}
              <Button
                variant="ghost"
                onClick={() => actions.edit.mutate({ id: c.test_case_id, patch: { in_ci_subset: !c.in_ci_subset } })}
              >
                {c.in_ci_subset ? 'Remove from GitHub check' : 'Add to GitHub check'}
              </Button>
            </div>
            <div className="flex gap-2">
              {dirty && (
                <Button
                  variant="secondary"
                  disabled={actions.edit.isPending}
                  onClick={() => actions.edit.mutate({ id: c.test_case_id, patch: { question: q, reference_answer: a, evidence: ev || null } })}
                >
                  Save edits
                </Button>
              )}
              {c.review_status !== 'approved' && (
                <Button
                  variant="approve"
                  disabled={actions.edit.isPending}
                  onClick={() => onDecide(c, 'approved', dirty ? { question: q, reference_answer: a, evidence: ev || null } : {})}
                >
                  <Check size={15} /> {dirty ? 'Save and approve' : 'Approve'}
                </Button>
              )}
            </div>
          </div>
        )}
      </Panel>
      <Panel className="p-5">
        <div className="flex items-start justify-between gap-3">
          <div>
            <h3>Where it came from</h3>
            <p className="mt-0.5 text-sm text-steel">{c.source_title ?? 'No source document'}</p>
          </div>
          {c.source_url && (
            <a href={c.source_url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-sm text-steel hover:text-ink">
              Open <ExternalLink size={14} />
            </a>
          )}
        </div>
        <div className="mt-4 max-h-[60vh] overflow-y-auto whitespace-pre-wrap rounded-md bg-white p-4 text-sm leading-relaxed ring-1 ring-rule">
          {c.source_excerpt ? highlight(c.source_excerpt, ev || c.evidence) : <span className="text-steel">No excerpt available.</span>}
        </div>
      </Panel>
    </div>
  )
}

function findEvidence(text: string, evidence: string): [number, number] | null {
  const words = evidence.match(/\w+/g)
  if (!words?.length) return null
  const pattern = new RegExp(words.map((w) => w.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')).join('\\W+'), 'i')
  const m = pattern.exec(text)
  return m ? [m.index, m.index + m[0].length] : null
}

function highlight(text: string, evidence: string | null | undefined): ReactNode {
  const span = evidence ? findEvidence(text, evidence) : null
  if (!span) return text
  return (
    <>
      {text.slice(0, span[0])}
      <mark className="rounded-sm bg-marker/45 px-0.5 text-ink">{text.slice(span[0], span[1])}</mark>
      {text.slice(span[1])}
    </>
  )
}

function AddDialog({ open, onClose, actions }: { open: boolean; onClose: () => void; actions: ReturnType<typeof useTestSetActions> }) {
  const [f, setF] = useState({ question: '', reference_answer: '', evidence: '' })
  return (
    <Dialog open={open} onOpenChange={(o) => !o && onClose()} title="Add a question" description="Questions you write are approved when added.">
      <form
        className="space-y-4"
        onSubmit={(e) => {
          e.preventDefault()
          actions.add.mutate(
            { question: f.question, reference_answer: f.reference_answer, evidence: f.evidence || null },
            { onSuccess: () => { setF({ question: '', reference_answer: '', evidence: '' }); onClose() } },
          )
        }}
      >
        <Field label="Question"><Input required minLength={3} value={f.question} onChange={(e) => setF({ ...f, question: e.target.value })} /></Field>
        <Field label="Correct answer"><Textarea required rows={3} value={f.reference_answer} onChange={(e) => setF({ ...f, reference_answer: e.target.value })} /></Field>
        <Field label="Evidence" hint="Optional. Paste the sentence from the document that answers it.">
          <Textarea rows={2} value={f.evidence} onChange={(e) => setF({ ...f, evidence: e.target.value })} />
        </Field>
        <ErrorNote error={actions.add.error} />
        <div className="flex justify-end"><Button disabled={actions.add.isPending}>Add question</Button></div>
      </form>
    </Dialog>
  )
}
