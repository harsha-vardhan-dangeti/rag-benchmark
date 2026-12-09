import { useState } from 'react'
import { Link, useNavigate } from 'react-router'
import { useCreateProject, useProjects } from '@/api/hooks'
import { Empty, ErrorNote, Loading, Status } from '@/components/bits'
import { Button } from '@/components/ui/button'
import { Dialog } from '@/components/ui/dialog'
import { Field, Input, Textarea } from '@/components/ui/input'
import { when } from '@/lib/format'

export function Projects() {
  const projects = useProjects()
  const [open, setOpen] = useState(false)

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1>Projects</h1>
          <p className="mt-1 max-w-xl text-steel">One project per document bot you want to test.</p>
        </div>
        <Button onClick={() => setOpen(true)}>New project</Button>
      </div>
      {projects.isLoading && <Loading />}
      <ErrorNote error={projects.error} />
      {projects.data?.length === 0 && (
        <Empty title="No projects yet" action={<Button onClick={() => setOpen(true)}>New project</Button>}>
          Create a project, upload the documents your bot answers from, and RAG Benchmark compares four retrieval setups on
          them. Or load the Kubernetes demo with <code>make demo</code>.
        </Empty>
      )}
      <ul className="grid gap-4 md:grid-cols-2">
        {projects.data?.map((p) => (
          <li key={p.project_id}>
            <Link
              to={`/projects/${p.project_id}`}
              className="block h-full rounded-lg bg-panel p-5 ring-1 ring-rule transition-shadow hover:ring-steel-light"
            >
              <h2>{p.name}</h2>
              {p.description && <p className="mt-1.5 line-clamp-2 text-sm text-steel">{p.description}</p>}
              <dl className="num mt-4 flex flex-wrap gap-x-6 gap-y-1 text-sm">
                <div><dt className="inline text-steel">Document sets </dt><dd className="inline font-medium">{p.n_document_sets}</dd></div>
                <div><dt className="inline text-steel">Test sets </dt><dd className="inline font-medium">{p.n_test_sets}</dd></div>
                <div><dt className="inline text-steel">Runs </dt><dd className="inline font-medium">{p.n_runs}</dd></div>
              </dl>
              {p.last_run && (
                <p className="mt-3 flex items-center gap-2 text-sm text-steel">
                  Last run {when(String(p.last_run.created_at))} <Status value={String(p.last_run.status)} />
                </p>
              )}
            </Link>
          </li>
        ))}
      </ul>
      <NewProject open={open} onOpenChange={setOpen} />
    </div>
  )
}

function NewProject({ open, onOpenChange }: { open: boolean; onOpenChange: (o: boolean) => void }) {
  const create = useCreateProject()
  const navigate = useNavigate()
  const [name, setName] = useState('')
  const [description, setDescription] = useState('')
  return (
    <Dialog
      open={open}
      onOpenChange={onOpenChange}
      title="New project"
      description="It starts with four setups to compare: small chunks, big chunks, hybrid search, and hybrid search with a reranker."
    >
      <form
        className="space-y-4"
        onSubmit={(e) => {
          e.preventDefault()
          create.mutate({ name, description }, { onSuccess: (p) => navigate(`/projects/${p.project_id}/documents`) })
        }}
      >
        <Field label="Name">
          <Input required autoFocus value={name} onChange={(e) => setName(e.target.value)} placeholder="HR policy bot" />
        </Field>
        <Field label="Description" hint="Optional. What the bot answers, and for whom.">
          <Textarea rows={3} value={description} onChange={(e) => setDescription(e.target.value)} />
        </Field>
        <ErrorNote error={create.error} />
        <div className="flex justify-end">
          <Button disabled={create.isPending || !name.trim()}>Create project</Button>
        </div>
      </form>
    </Dialog>
  )
}
