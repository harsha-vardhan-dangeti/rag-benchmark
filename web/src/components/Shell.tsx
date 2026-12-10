import { Settings, LogOut } from 'lucide-react'
import { Link, NavLink, Outlet } from 'react-router'
import { useMe } from '@/api/hooks'
import { supabase } from '@/auth/supabase'
import { TargetMark } from './bits'
import { HelpButton } from './Help'
import { Intro } from './Intro'
import { cn } from '@/lib/utils'

export function Shell() {
  const me = useMe()
  return (
    <div className="min-h-screen">
      <header className="bg-ink text-white">
        <div className="mx-auto flex h-14 max-w-7xl items-center gap-3 px-4 sm:gap-6 sm:px-5">
          <Link to="/projects" className="flex shrink-0 items-center gap-2.5 rounded">
            <TargetMark size={24} />
            <span className="display whitespace-nowrap text-[1.05rem]">RAG Benchmark</span>
          </Link>
          <nav className="hidden items-center gap-1 text-sm sm:flex">
            <NavLink
              to="/projects"
              end
              className={({ isActive }) => cn('rounded px-2.5 py-1.5 text-white/70 hover:text-white', isActive && 'text-white')}
            >
              Projects
            </NavLink>
          </nav>
          <div className="ml-auto flex items-center gap-1.5 text-sm sm:gap-3">
            {me.data?.offline_mode && (
              <Link
                to="/settings"
                className="whitespace-nowrap rounded px-2 py-0.5 text-xs font-medium text-white/85 ring-1 ring-white/30 hover:bg-white/10"
                title="No OpenAI key yet: everything runs on this computer for free, and only search is scored. Click to add a key."
              >
                Offline mode
              </Link>
            )}
            <span className="hidden text-white/60 md:inline">{me.data?.org_name}</span>
            <HelpButton />
            <NavLink to="/settings" className="rounded p-1.5 text-white/70 hover:text-white" aria-label="Settings">
              <Settings size={18} />
            </NavLink>
            {supabase && (
              <button
                className="cursor-pointer rounded p-1.5 text-white/70 hover:text-white"
                aria-label="Sign out"
                onClick={() => supabase!.auth.signOut()}
              >
                <LogOut size={18} />
              </button>
            )}
          </div>
        </div>
      </header>
      <main className="mx-auto max-w-7xl px-5 pb-20 pt-8">
        {me.error && (
          <p className="mb-6 rounded-md bg-fail-soft px-3 py-2 text-sm text-fail">
            The app can't reach its server at {import.meta.env.VITE_API_URL ?? 'http://localhost:8100'}. Start it with{' '}
            <code>make api</code> in a terminal, then reload this page.
          </p>
        )}
        <Outlet />
      </main>
      <Intro />
    </div>
  )
}
