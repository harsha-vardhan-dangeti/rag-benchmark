import { useState } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router'
import { useDocumentSets, useDraftTestSet, useMe, useTestSets } from '@/api/hooks'
import { Empty, ErrorNote, Loading, Status } from '@/components/bits'
import { Term } from '@/components/Term'
import { Button } from '@/components/ui/button'
import { Dialog } from '@/components/ui/dialog'
import { Field, Input, Select } from '@/components/ui/input'
import { when } from '@/lib/format'

export function TestSets() {
  const { id = '' } = useParams()
  const sets = useTestSets(id)
  const [params, setParams] = useSearchParams()
  const [open, setOpenState] = useState(params.get('new') === '1')
  const setOpen = (o: boolean) => {
    setOpenState(o)
    if (!o && params.get('new')) setParams({}, { replace: true })
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h2>Questions</h2>
          <p className="mt-1 max-w-2xl text-sm text-steel">
            The exam every setup takes: questions with known answers, called a <Term k="test_set">test set</Term>. An AI drafts
            them from your documents, then you <Term k="review">check each one</Term> and lock the set. Once it's{' '}
            <Term k="frozen">frozen</Term> it never changes, so scores stay comparable over time.
          </p>
        </div>
        <Button onClick={() => setOpen(true)}>Draft questions</Button>
      </div>
      {sets.isLoading && <Loading />}
      <ErrorNote error={sets.error} />
      {sets.data?.length === 0 && (
        <Empty title="No questions yet" action={<Button onClick={() => setOpen(true)}>Draft questions</Button>}>
          The AI reads your documents and writes about 80 questions, each with its answer and the sentence it came from. You
          then check them one by one; it takes about 20 minutes for 80.
        </Empty>
      )}
      {!!sets.data?.length && (
        <table className="w-full text-sm">
          <thead className="text-left text-steel">
            <tr className="border-b border-rule">
              <th className="py-2 font-normal">Name</th>
              <th className="font-normal">Status</th>
              <th className="font-normal">Questions</th>
              <th className="hidden font-normal md:table-cell">Drafted by</th>
              <th className="font-normal">Created</th>
            </tr>
          </thead>
          <tbody className="num divide-y divide-rule">
            {sets.data.map((t) => (
              <tr key={t.test_set_id} className="hover:bg-floor/50">
                <td className="py-3">
                  <Link to={t.test_set_id} className="font-medium underline-offset-2 hover:underline">
                    {t.name} <span className="text-steel">v{t.version}</span>
                  </Link>
                  {t.error && <p className="text-xs text-fail">{t.error}</p>}
                </td>
                <td><Status value={t.status} /></td>
                <td>
                  {t.counts?.approved ?? 0} approved
                  {!!t.counts?.pending && (
                    <Link to={t.test_set_id} className="ml-1 font-medium text-wait underline-offset-2 hover:underline">
                      {t.counts.pending} to review
                    </Link>
                  )}
                </td>
                <td className="hidden max-w-64 truncate text-steel md:table-cell">{t.drafted_by ?? 'Imported'}</td>
                <td className="text-steel">{when(t.created_at)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      <DraftDialog projectId={id} open={open} onClose={() => setOpen(false)} />
    </div>
  )
}

function DraftDialog({ projectId, open, onClose }: { projectId: string; open: boolean; onClose: () => void }) {
  const me = useMe()
  const docs = useDocumentSets(projectId)
  const draft = useDraftTestSet(projectId)
  const navigate = useNavigate()
  const ready = docs.data?.filter((d) => d.status === 'ready') ?? []
  const [docSet, setDocSet] = useState('')
  const [name, setName] = useState('Draft test set')
  const [n, setN] = useState('80')
  const chosen = docSet || ready[0]?.document_set_id || ''

  return (
    <Dialog
      open={open}
      onOpenChange={(o) => !o && onClose()}
      title="Draft questions"
      description="The AI reads a sample of passages and writes one question per passage, with the exact sentence that answers it. Nothing counts until you've checked it."
    >
      {me.data?.offline_mode ? (
        <div className="space-y-3 text-sm">
          <p className="rounded-md bg-wait-soft px-3 py-2 text-wait">
            Writing questions needs an AI model, and you're in <Term k="offline">offline mode</Term>.
          </p>
          <p className="text-steel">You can:</p>
          <ul className="list-disc space-y-1 pl-5 text-steel">
            <li>
              Add an OpenAI key in <Link className="text-ink underline" to="/settings">Settings</Link>, then come back here.
            </li>
            <li>Write questions by hand: create a set from a JSON file through the API, then add more on the review screen.</li>
            <li>
              Or <Link className="text-ink underline" to="/projects">open the example project</Link>, which comes with 81 drafted
              questions.
            </li>
          </ul>
        </div>
      ) : !ready.length ? (
        <p className="rounded-md bg-wait-soft px-3 py-2 text-sm text-wait">
          {docs.data?.length
            ? 'Your documents are still being indexed. Questions can be drafted as soon as they are ready, usually within a few minutes.'
            : 'Add documents first: the questions are written from them.'}
        </p>
      ) : (
        <form
          className="space-y-4"
          onSubmit={(e) => {
            e.preventDefault()
            draft.mutate(
              { document_set_id: chosen, name, n_questions: Number(n) },
              { onSuccess: (r) => { onClose(); navigate(r.id) } },
            )
          }}
        >
          <Field label="Document set">
            <Select required value={chosen} onChange={(e) => setDocSet(e.target.value)}>
              {ready.map((d) => (
                <option key={d.document_set_id} value={d.document_set_id}>{d.name}</option>
              ))}
            </Select>
          </Field>
          <div className="grid grid-cols-[1fr_120px] gap-3">
            <Field label="Name"><Input required value={name} onChange={(e) => setName(e.target.value)} /></Field>
            <Field label="How many" hint="80 is a good start."><Input type="number" min={1} max={300} className="num" value={n} onChange={(e) => setN(e.target.value)} /></Field>
          </div>
          <ErrorNote error={draft.error} />
          <div className="flex justify-end"><Button disabled={draft.isPending || !chosen}>{draft.isPending ? 'Starting…' : 'Draft questions'}</Button></div>
        </form>
      )}
    </Dialog>
  )
}
