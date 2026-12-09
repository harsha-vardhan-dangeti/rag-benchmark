import { NavLink, Outlet, useParams } from 'react-router'
import { useProject } from '@/api/hooks'
import { ErrorNote, Loading } from '@/components/bits'
import { cn } from '@/lib/utils'

const TABS = [
  { to: '', label: 'Overview', end: true },
  { to: 'documents', label: 'Documents' },
  { to: 'test-sets', label: 'Test sets' },
  { to: 'setups', label: 'Setups' },
  { to: 'runs', label: 'Runs' },
]

export function ProjectLayout() {
  const { id = '' } = useParams()
  const project = useProject(id)
  if (project.isLoading) return <Loading />
  if (project.error) return <ErrorNote error={project.error} />
  return (
    <div>
      <h1>{project.data?.name}</h1>
      {project.data?.description && <p className="mt-1 max-w-3xl text-steel">{project.data.description}</p>}
      <nav className="mt-6 flex gap-1 overflow-x-auto overflow-y-hidden border-b border-rule [scrollbar-width:none]" aria-label="Project sections">
        {TABS.map((t) => (
          <NavLink
            key={t.label}
            to={t.to}
            end={t.end}
            className={({ isActive }) =>
              cn(
                '-mb-px whitespace-nowrap border-b-2 border-transparent px-3 py-2.5 text-sm text-steel hover:text-ink',
                isActive && 'border-ink font-medium text-ink',
              )
            }
          >
            {t.label}
          </NavLink>
        ))}
      </nav>
      <div className="pt-7">
        <Outlet />
      </div>
    </div>
  )
}
