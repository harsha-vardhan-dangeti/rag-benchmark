import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { lazy, StrictMode, Suspense } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter, Navigate, Route, Routes } from 'react-router'
import { RequireAuth } from '@/auth/RequireAuth'
import { Loading } from '@/components/bits'
import { Shell } from '@/components/Shell'
import { Documents } from '@/pages/Documents'
import { Login } from '@/pages/Login'
import { ProjectLayout } from '@/pages/ProjectLayout'
import { Projects } from '@/pages/Projects'
import { Runs } from '@/pages/Runs'
import { Scoreboard } from '@/pages/Scoreboard'
import { SettingsPage } from '@/pages/Settings'
import { Setups } from '@/pages/Setups'
import { TestSetReview } from '@/pages/TestSetReview'
import { TestSets } from '@/pages/TestSets'
import './index.css'

// The overview's chart pulls in Recharts; load it on demand so the first page stays small.
const Overview = lazy(() => import('@/pages/Overview').then((m) => ({ default: m.Overview })))

const queryClient = new QueryClient({
  defaultOptions: { queries: { retry: 1, refetchOnWindowFocus: false, staleTime: 5_000 } },
})

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <BrowserRouter>
        <Routes>
          <Route path="/login" element={<Login />} />
          <Route
            element={
              <RequireAuth>
                <Shell />
              </RequireAuth>
            }
          >
            <Route index element={<Navigate to="/projects" replace />} />
            <Route path="/projects" element={<Projects />} />
            <Route path="/projects/:id" element={<ProjectLayout />}>
              <Route index element={<Suspense fallback={<Loading />}><Overview /></Suspense>} />
              <Route path="documents" element={<Documents />} />
              <Route path="test-sets" element={<TestSets />} />
              <Route path="test-sets/:tsId" element={<TestSetReview />} />
              <Route path="setups" element={<Setups />} />
              <Route path="runs" element={<Runs />} />
              <Route path="runs/:runId" element={<Scoreboard />} />
            </Route>
            <Route path="/settings" element={<SettingsPage />} />
            <Route path="*" element={<Navigate to="/projects" replace />} />
          </Route>
        </Routes>
      </BrowserRouter>
    </QueryClientProvider>
  </StrictMode>,
)
