import { zodResolver } from '@hookform/resolvers/zod'
import { useState } from 'react'
import { useForm } from 'react-hook-form'
import { useParams } from 'react-router'
import { z } from 'zod'
import { useDocumentSets, useMe, useSetupActions, useSetups } from '@/api/hooks'
import type { Setup } from '@/api/client'
import { Empty, ErrorNote, Guide, Loading, Panel, Status } from '@/components/bits'
import { Explain, Term } from '@/components/Term'
import { Button } from '@/components/ui/button'
import { Dialog } from '@/components/ui/dialog'
import { Field, Input, Select } from '@/components/ui/input'
import { modelName, plainSetup } from '@/lib/format'

const EMBEDDING_MODELS = [
  { value: 'local:BAAI/bge-small-en-v1.5', label: 'bge-small-en-v1.5 (runs locally, free)', openai: false },
  { value: 'openai:text-embedding-3-small', label: 'text-embedding-3-small', openai: true },
]
const ANSWER_MODELS = [
  { value: 'local:extractive', label: 'Extractive (no LLM, offline)', openai: false },
  { value: 'openai:gpt-4o-mini', label: 'gpt-4o-mini', openai: true },
  { value: 'openai:gpt-4.1-mini', label: 'gpt-4.1-mini', openai: true },
  { value: 'openai:gpt-4.1-nano', label: 'gpt-4.1-nano', openai: true },
  { value: 'openai:gpt-4o', label: 'gpt-4o', openai: true },
]

const schema = z
  .object({
    name: z.string().trim().min(1, 'Give the setup a name').max(80),
    chunk_size: z.coerce.number().int().min(64).max(8192),
    overlap: z.coerce.number().int().min(0),
    search_mode: z.enum(['vector', 'keyword', 'hybrid']),
    top_k: z.coerce.number().int().min(1).max(50),
    rerank: z.boolean(),
    rerank_candidates: z.coerce.number().int().min(1).max(200),
    embedding_model: z.string().min(1),
    answer_model: z.string().min(1),
  })
  .refine((v) => v.overlap < v.chunk_size, { path: ['overlap'], message: 'Overlap must be smaller than the chunk size' })
  .refine((v) => !v.rerank || v.rerank_candidates >= v.top_k, {
    path: ['rerank_candidates'],
    message: 'Rerank at least as many passages as you keep',
  })

type FormIn = z.input<typeof schema>
type FormOut = z.output<typeof schema>

export function Setups() {
  const { id = '' } = useParams()
  const setups = useSetups(id)
  const docs = useDocumentSets(id)
  const hasDocs = !!docs.data?.length
  const actions = useSetupActions(id)
  const [open, setOpen] = useState(false)

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h2>Setups</h2>
          <p className="mt-1 max-w-2xl text-sm text-steel">
            A <Term k="setup">setup</Term> is one way of building your bot: how documents are split, how passages are found, and
            which model writes the answer. Every run puts each setup through the same exam, so you see which works best.
          </p>
        </div>
        <Button onClick={() => setOpen(true)}>Add setup</Button>
      </div>
      {setups.isLoading && <Loading />}
      <ErrorNote error={setups.error ?? actions.archive.error} />
      <Guide id="setups" title="You don't have to change anything here">
        Four setups that cover the most common choices were added for you, from simplest to most advanced. Run the comparison
        with them first; add your own later if you want to test an idea, such as a different answer model.
      </Guide>
      {setups.data?.length === 0 && (
        <Empty title="No setups" action={<Button onClick={() => setOpen(true)}>Add setup</Button>}>
          Add a setup to compare.
        </Empty>
      )}
      <ul className="grid gap-4 md:grid-cols-2">
        {setups.data?.map((s) => <SetupCard key={s.setup_id} s={s} hasDocs={hasDocs} onArchive={() => actions.archive.mutate(s.setup_id)} />)}
      </ul>
      <NewSetup projectId={id} open={open} onClose={() => setOpen(false)} />
    </div>
  )
}

function SetupCard({ s, hasDocs, onArchive }: { s: Setup; hasDocs: boolean; onArchive: () => void }) {
  const [confirm, setConfirm] = useState(false)
  const c = s.config as Record<string, unknown>
  return (
    <li>
      <Panel className="h-full p-5">
        <div className="flex items-start justify-between gap-3">
          <h3>{s.name}</h3>
          <Status value={s.index_ready ? 'ready' : hasDocs ? 'indexing' : 'no_documents'} />
        </div>
        <p className="mt-1.5 text-sm text-steel">{plainSetup(c)}</p>
        <dl className="num mt-4 grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 text-sm">
          <dt className="flex items-center gap-1.5 text-steel">Passage length <Explain k="chunk_size" /></dt>
          <dd>{String(c.chunk_size)} tokens, {String(c.overlap)} shared with the next</dd>
          <dt className="flex items-center gap-1.5 text-steel">Search <Explain k={c.search_mode === 'hybrid' ? 'hybrid' : c.search_mode === 'keyword' ? 'keyword' : 'vector'} /></dt>
          <dd>{c.search_mode === 'hybrid' ? 'Hybrid (meaning + exact words)' : c.search_mode === 'keyword' ? 'Keyword (exact words)' : 'Vector (meaning)'}</dd>
          <dt className="flex items-center gap-1.5 text-steel">Reranker <Explain k="reranker" /></dt>
          <dd>{c.reranker ? `${modelName(c.reranker)}, re-sorts the top ${String(c.rerank_candidates)}` : 'None'}</dd>
          <dt className="flex items-center gap-1.5 text-steel">Embeddings <Explain k="embedding" /></dt>
          <dd>{modelName(c.embedding_model)}</dd>
          <dt className="flex items-center gap-1.5 text-steel">Answers <Explain k="answer_model" /></dt>
          <dd>{modelName(c.answer_model)}</dd>
        </dl>
        <div className="mt-4 flex justify-end">
          {confirm ? (
            <span className="flex items-center gap-2 text-sm">
              Hide it from new runs? Past results stay.
              <Button size="sm" variant="ghost" onClick={() => setConfirm(false)}>Cancel</Button>
              <Button size="sm" variant="danger" onClick={onArchive}>Archive</Button>
            </span>
          ) : (
            <Button size="sm" variant="ghost" onClick={() => setConfirm(true)}>Archive</Button>
          )}
        </div>
      </Panel>
    </li>
  )
}

function NewSetup({ projectId, open, onClose }: { projectId: string; open: boolean; onClose: () => void }) {
  const me = useMe()
  const { create } = useSetupActions(projectId)
  const offline = me.data?.offline_mode ?? true
  const form = useForm<FormIn, unknown, FormOut>({
    resolver: zodResolver(schema),
    values: {
      name: '',
      chunk_size: 512,
      overlap: 64,
      search_mode: 'hybrid',
      top_k: 5,
      rerank: false,
      rerank_candidates: 20,
      embedding_model: me.data?.default_embedding_model ?? EMBEDDING_MODELS[0].value,
      answer_model: me.data?.default_answer_model ?? ANSWER_MODELS[0].value,
    },
  })
  const { register, handleSubmit, watch, formState } = form
  const e = formState.errors
  const rerank = watch('rerank')

  return (
    <Dialog
      open={open}
      onOpenChange={(o) => !o && onClose()}
      title="Add a setup"
      description="Change one thing at a time from a setup you know, so you can tell what made the difference. New passage lengths are indexed before the setup can run."
    >
      <form
        className="space-y-4"
        onSubmit={handleSubmit((v) =>
          create.mutate(
            {
              name: v.name,
              config: {
                chunk_size: v.chunk_size,
                overlap: v.overlap,
                search_mode: v.search_mode,
                top_k: v.top_k,
                reranker: v.rerank ? 'flashrank:ms-marco-MiniLM-L-12-v2' : null,
                rerank_candidates: v.rerank_candidates,
                embedding_model: v.embedding_model,
                answer_model: v.answer_model,
              },
            },
            { onSuccess: () => { form.reset(); onClose() } },
          ),
        )}
      >
        <Field label="Name" hint="Say what's different, so it's easy to spot on the scoreboard." error={e.name?.message}><Input placeholder="E: Big chunks + rerank" {...register('name')} /></Field>
        <fieldset className="space-y-3 border-t border-rule pt-4">
          <legend className="pr-2 text-sm text-steel">How documents are split</legend>
          <div className="grid grid-cols-2 gap-3">
            <Field label="Passage length" help="chunk_size" hint="In tokens. 256 is short, 1024 is long." error={e.chunk_size?.message}><Input type="number" className="num" {...register('chunk_size')} /></Field>
            <Field label="Overlap" help="overlap" hint="Usually about a tenth of the length." error={e.overlap?.message}><Input type="number" className="num" {...register('overlap')} /></Field>
          </div>
        </fieldset>
        <fieldset className="space-y-3 border-t border-rule pt-4">
          <legend className="pr-2 text-sm text-steel">How passages are found</legend>
          <div className="grid grid-cols-[1fr_140px] gap-3">
            <Field label="Search" help="hybrid">
              <Select {...register('search_mode')}>
                <option value="vector">By meaning (vector)</option>
                <option value="keyword">By exact words (keyword)</option>
                <option value="hybrid">Both together (hybrid)</option>
              </Select>
            </Field>
            <Field label="Passages kept" help="top_k" error={e.top_k?.message}><Input type="number" className="num" {...register('top_k')} /></Field>
          </div>
        <div className="grid grid-cols-[auto_1fr] items-end gap-3">
          <span className="flex h-9 items-center gap-2 text-sm">
            <label className="flex items-center gap-2">
              <input type="checkbox" className="size-4 accent-ink" {...register('rerank')} /> Re-sort results with a reranker
            </label>
            <Explain k="reranker" />
          </span>
          {rerank && (
            <Field label="How many to re-sort" error={e.rerank_candidates?.message}>
              <Input type="number" className="num" {...register('rerank_candidates')} />
            </Field>
          )}
        </div>
        </fieldset>
        <fieldset className="grid grid-cols-2 gap-3 border-t border-rule pt-4">
          <legend className="pr-2 text-sm text-steel">Which models</legend>
          <Field label="Embedding model" help="embedding">
            <Select {...register('embedding_model')}>
              {EMBEDDING_MODELS.map((m) => <option key={m.value} value={m.value} disabled={m.openai && offline}>{m.label}</option>)}
            </Select>
          </Field>
          <Field label="Answer model" help="answer_model">
            <Select {...register('answer_model')}>
              {ANSWER_MODELS.map((m) => <option key={m.value} value={m.value} disabled={m.openai && offline}>{m.label}</option>)}
            </Select>
          </Field>
        </fieldset>
        {offline && <p className="text-sm text-steel">OpenAI models unlock once you add a key in Settings.</p>}
        <ErrorNote error={create.error} />
        <div className="flex justify-end"><Button disabled={create.isPending}>Add setup</Button></div>
      </form>
    </Dialog>
  )
}
