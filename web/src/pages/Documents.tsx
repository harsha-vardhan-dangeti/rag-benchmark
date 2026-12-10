import { FileUp, FolderGit2 } from 'lucide-react'
import { useRef, useState } from 'react'
import { useSearchParams, useParams } from 'react-router'
import { useDocumentSet, useDocumentSets, useLinkGithub, useUploadDocuments } from '@/api/hooks'
import { ErrorNote, Loading, Panel, Status } from '@/components/bits'
import { Explain, Term } from '@/components/Term'
import { Button } from '@/components/ui/button'
import { Dialog } from '@/components/ui/dialog'
import { Field, Input } from '@/components/ui/input'
import { int, modelName, when } from '@/lib/format'

export function Documents() {
  const { id = '' } = useParams()
  const sets = useDocumentSets(id)
  const [selected, setSelected] = useState<string>()
  const [params, setParams] = useSearchParams()
  const asked = params.get('new')
  const [open, setOpenState] = useState<'upload' | 'github' | null>(asked === 'upload' || asked === 'github' ? asked : null)
  const setOpen = (o: 'upload' | 'github' | null) => {
    setOpenState(o)
    if (!o && asked) setParams({}, { replace: true })
  }
  const current = selected ?? sets.data?.[0]?.document_set_id
  const indexing = sets.data?.some((s) => !['ready', 'failed'].includes(s.status))

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h2>Documents</h2>
          <p className="mt-1 max-w-2xl text-sm text-steel">
            The files your bot answers from. After you add them, we split them into passages and{' '}
            <Term k="indexing">index</Term> them for search automatically. Uploading a file again only reprocesses it if it changed.
          </p>
        </div>
        <div className="flex gap-2">
          <Button variant="secondary" onClick={() => setOpen('github')}>
            <FolderGit2 size={16} /> Link GitHub folder
          </Button>
          <Button onClick={() => setOpen('upload')}>
            <FileUp size={16} /> Upload files
          </Button>
        </div>
      </div>
      {sets.isLoading && <Loading />}
      <ErrorNote error={sets.error} />
      {indexing && (
        <p className="flex items-start gap-2 rounded-md bg-wait-soft px-4 py-3 text-sm text-wait">
          <Status value="indexing" className="mt-px shrink-0" />
          <span>
            A few hundred pages can take several minutes, and this page updates by itself. You don't have to wait here: you
            can move on to the questions.
          </span>
        </p>
      )}
      {sets.data?.length === 0 && (
        <div className="grid gap-4 md:grid-cols-2">
          <button
            onClick={() => setOpen('upload')}
            className="cursor-pointer rounded-lg border border-dashed border-steel-light bg-panel p-6 text-left hover:border-ink"
          >
            <FileUp size={22} className="text-steel" />
            <span className="mt-3 block font-medium">Upload files from your computer</span>
            <span className="mt-1 block text-sm text-steel">PDF, Markdown, HTML or plain text, up to 25 MB each. Drag in a whole folder's worth.</span>
          </button>
          <button
            onClick={() => setOpen('github')}
            className="cursor-pointer rounded-lg border border-dashed border-steel-light bg-panel p-6 text-left hover:border-ink"
          >
            <FolderGit2 size={22} className="text-steel" />
            <span className="mt-3 block font-medium">Link a folder on GitHub</span>
            <span className="mt-1 block text-sm text-steel">For docs that live in a public repository. We fetch every supported file in the folder.</span>
          </button>
        </div>
      )}
      {!!sets.data?.length && (
        <div className="grid gap-6 lg:grid-cols-[300px_minmax(0,1fr)]">
          <ul className="space-y-2">
            {sets.data.map((s) => (
              <li key={s.document_set_id}>
                <button
                  onClick={() => setSelected(s.document_set_id)}
                  aria-current={current === s.document_set_id}
                  className="w-full cursor-pointer rounded-lg bg-panel p-4 text-left ring-1 ring-rule hover:ring-steel-light aria-[current=true]:ring-2 aria-[current=true]:ring-ink"
                >
                  <span className="flex items-center justify-between gap-2">
                    <span className="font-medium">{s.name}</span>
                    <Status value={s.status === 'pending' ? 'queued' : s.status} />
                  </span>
                  <span className="mt-1 block text-sm text-steel">
                    {int(s.n_documents)} files, added {when(s.created_at)}
                  </span>
                </button>
              </li>
            ))}
          </ul>
          {current && <SetDetail id={current} />}
        </div>
      )}
      <UploadDialog projectId={id} open={open === 'upload'} onClose={() => setOpen(null)} onDone={setSelected} />
      <GithubDialog projectId={id} open={open === 'github'} onClose={() => setOpen(null)} onDone={setSelected} />
    </div>
  )
}

function SetDetail({ id }: { id: string }) {
  const ds = useDocumentSet(id)
  const [filter, setFilter] = useState('')
  if (ds.isLoading || !ds.data) return <Loading />
  const d = ds.data
  const docs = d.documents?.filter((x) => `${x.filename} ${x.title}`.toLowerCase().includes(filter.toLowerCase())) ?? []
  return (
    <Panel className="p-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h3>{d.name}</h3>
        {d.source_uri && <span className="text-sm text-steel">{d.source_uri}</span>}
      </div>
      {d.error && <div className="mt-3"><ErrorNote error={d.error} /></div>}
      <table className="num mt-4 w-full text-sm">
        <caption className="mb-2 text-left text-sm text-steel">
          Search indexes: one for each passage length your setups use.
        </caption>
        <thead className="text-left text-steel">
          <tr><th className="py-1.5 font-normal">Passage length <Explain k="chunk_size" /></th><th className="font-normal">Embedding model <Explain k="embedding" /></th><th className="font-normal">Chunks</th><th className="font-normal">Tokens</th><th className="font-normal">Status</th></tr>
        </thead>
        <tbody className="divide-y divide-rule">
          {d.indexes.map((i) => (
            <tr key={`${i.chunk_config_id}-${i.embedding_model}`}>
              <td className="py-2">{i.chunk_size} tokens, {i.overlap} overlap</td>
              <td>{modelName(i.embedding_model)}</td>
              <td>{int(i.n_chunks)}</td>
              <td>{int(i.n_tokens)}</td>
              <td><Status value={i.status === 'pending' ? 'queued' : i.status} /></td>
            </tr>
          ))}
          {!d.indexes.length && (
            <tr><td colSpan={5} className="py-3 text-steel">Reading the files first. Indexes appear here in a moment.</td></tr>
          )}
        </tbody>
      </table>
      <div className="mt-6 flex items-center justify-between gap-3">
        <h3>Files</h3>
        <Input className="max-w-60" placeholder="Filter files" value={filter} onChange={(e) => setFilter(e.target.value)} aria-label="Filter files" />
      </div>
      <ul className="mt-3 max-h-[420px] divide-y divide-rule overflow-y-auto text-sm">
        {docs.map((doc) => (
          <li key={doc.document_id} className="flex items-baseline justify-between gap-4 py-2">
            <span className="min-w-0">
              <span className="block truncate font-medium">{doc.title ?? doc.filename}</span>
              <span className="block truncate text-steel">
                {doc.source_url ? <a className="underline-offset-2 hover:underline" href={doc.source_url} target="_blank" rel="noreferrer">{doc.filename}</a> : doc.filename}
              </span>
            </span>
            <span className="num shrink-0 text-steel">{doc.parsed ? `${int(doc.n_chars)} chars` : 'parsing'}</span>
          </li>
        ))}
      </ul>
    </Panel>
  )
}

function UploadDialog({ projectId, open, onClose, onDone }: { projectId: string; open: boolean; onClose: () => void; onDone: (id: string) => void }) {
  const upload = useUploadDocuments(projectId)
  const [name, setName] = useState('')
  const [files, setFiles] = useState<File[]>([])
  const input = useRef<HTMLInputElement>(null)
  return (
    <Dialog open={open} onOpenChange={(o) => !o && onClose()} title="Upload files" description="Add the files your bot answers from: PDF, HTML, Markdown or plain text, up to 25 MB each.">
      <form
        className="space-y-4"
        onSubmit={(e) => {
          e.preventDefault()
          upload.mutate({ name, files }, { onSuccess: (r) => { onDone(r.id); setFiles([]); setName(''); onClose() } })
        }}
      >
        <Field label="Name" hint="A label for this batch of files, so you can tell sets apart."><Input required value={name} onChange={(e) => setName(e.target.value)} placeholder="Employee handbook 2026" /></Field>
        <div
          className="cursor-pointer rounded-lg border border-dashed border-steel-light bg-white px-4 py-8 text-center text-sm text-steel"
          onClick={() => input.current?.click()}
          onDragOver={(e) => e.preventDefault()}
          onDrop={(e) => { e.preventDefault(); setFiles([...files, ...Array.from(e.dataTransfer.files)]) }}
        >
          {files.length ? (
            <>
              <span className="block font-medium text-ink">{files.length} file{files.length > 1 ? 's' : ''} selected</span>
              <span className="mt-1 block truncate">{files.slice(0, 3).map((f) => f.name).join(', ')}{files.length > 3 ? ` and ${files.length - 3} more` : ''}</span>
              <span className="mt-2 block text-xs">Click or drop to add more.</span>
            </>
          ) : (
            <>
              <FileUp size={22} className="mx-auto mb-2" />
              Drop files here, or click to choose
            </>
          )}
          <input ref={input} type="file" multiple hidden accept=".pdf,.md,.markdown,.html,.htm,.txt" onChange={(e) => setFiles([...files, ...Array.from(e.target.files ?? [])])} />
        </div>
        <ErrorNote error={upload.error} />
        <div className="flex justify-end"><Button disabled={upload.isPending || !files.length || !name.trim()}>{upload.isPending ? 'Uploading…' : 'Upload and index'}</Button></div>
      </form>
    </Dialog>
  )
}

function GithubDialog({ projectId, open, onClose, onDone }: { projectId: string; open: boolean; onClose: () => void; onDone: (id: string) => void }) {
  const link = useLinkGithub(projectId)
  const [f, setF] = useState({ name: '', repo: '', path: '', ref: 'main' })
  return (
    <Dialog open={open} onOpenChange={(o) => !o && onClose()} title="Link a GitHub folder" description="From a public repository. We fetch every Markdown, HTML, PDF and text file under the folder, up to 300 files.">
      <form
        className="space-y-4"
        onSubmit={(e) => { e.preventDefault(); link.mutate({ ...f, max_files: 300 }, { onSuccess: (r) => { onDone(r.id); onClose() } }) }}
      >
        <Field label="Name"><Input required value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} /></Field>
        <Field label="Repository" hint="The part of the URL after github.com/, like owner/repo."><Input required pattern="[\w.\-]+/[\w.\-]+" value={f.repo} onChange={(e) => setF({ ...f, repo: e.target.value })} placeholder="kubernetes/website" /></Field>
        <div className="grid grid-cols-[1fr_140px] gap-3">
          <Field label="Folder" hint="Leave empty for the whole repository."><Input value={f.path} onChange={(e) => setF({ ...f, path: e.target.value })} placeholder="content/en/docs/concepts" /></Field>
          <Field label="Branch or tag"><Input required value={f.ref} onChange={(e) => setF({ ...f, ref: e.target.value })} /></Field>
        </div>
        <ErrorNote error={link.error} />
        <div className="flex justify-end"><Button disabled={link.isPending}>Link and index</Button></div>
      </form>
    </Dialog>
  )
}
