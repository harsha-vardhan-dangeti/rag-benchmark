import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api, unwrap, uploadFiles, type CompareGroup, type Run, type Schemas } from './client'

const FINAL_RUN = new Set(['completed', 'failed', 'budget_exceeded'])

export const useMe = () => useQuery({ queryKey: ['me'], queryFn: async () => unwrap(await api.GET('/me')) })

export const useProjects = () =>
  useQuery({ queryKey: ['projects'], queryFn: async () => unwrap(await api.GET('/projects')) })

export const useProject = (projectId: string) =>
  useQuery({
    queryKey: ['project', projectId],
    queryFn: async () => unwrap(await api.GET('/projects/{project_id}', { params: { path: { project_id: projectId } } })),
  })

export function useCreateProject() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async (body: Schemas['ProjectIn']) => unwrap(await api.POST('/projects', { body })),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['projects'] }),
  })
}

/** Adds the Kubernetes example project (or finds it, if it's already there). */
export function useLoadDemo() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async () => unwrap(await api.POST('/demo')),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['projects'] }),
  })
}

export function useUpdateProject(projectId: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async (body: Schemas['ProjectPatch']) =>
      unwrap(await api.PATCH('/projects/{project_id}', { params: { path: { project_id: projectId } }, body })),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['project', projectId] }),
  })
}

// ---------------------------------------------------------------- documents

const busy = (s?: string) => s === 'pending' || s === 'indexing'

export const useDocumentSets = (projectId: string) =>
  useQuery({
    queryKey: ['document-sets', projectId],
    queryFn: async () =>
      unwrap(await api.GET('/projects/{project_id}/document-sets', { params: { path: { project_id: projectId } } })),
    // Poll while anything is still indexing.
    refetchInterval: (q) =>
      q.state.data?.some((d) => busy(d.status) || d.indexes.some((i) => busy(i.status))) ? 3000 : false,
  })

export const useDocumentSet = (id: string | undefined) =>
  useQuery({
    enabled: !!id,
    queryKey: ['document-set', id],
    queryFn: async () => unwrap(await api.GET('/document-sets/{document_set_id}', { params: { path: { document_set_id: id! } } })),
    refetchInterval: (q) => (busy(q.state.data?.status) ? 3000 : false),
  })

export function useUploadDocuments(projectId: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: ({ name, files }: { name: string; files: File[] }) =>
      uploadFiles(`/projects/${projectId}/document-sets`, files, { name }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['document-sets', projectId] }),
  })
}

export function useLinkGithub(projectId: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async (body: Schemas['GithubSource']) =>
      unwrap(await api.POST('/projects/{project_id}/document-sets/github', { params: { path: { project_id: projectId } }, body })),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['document-sets', projectId] }),
  })
}

// ---------------------------------------------------------------- test sets

export const useTestSets = (projectId: string) =>
  useQuery({
    queryKey: ['test-sets', projectId],
    queryFn: async () => unwrap(await api.GET('/projects/{project_id}/test-sets', { params: { path: { project_id: projectId } } })),
    refetchInterval: (q) => (q.state.data?.some((t) => t.status === 'drafting') ? 3000 : false),
  })

export const useTestSet = (id: string) =>
  useQuery({
    queryKey: ['test-set', id],
    queryFn: async () => unwrap(await api.GET('/test-sets/{test_set_id}', { params: { path: { test_set_id: id } } })),
    refetchInterval: (q) => (q.state.data?.status === 'drafting' ? 3000 : false),
  })

export function useDraftTestSet(projectId: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async (body: Schemas['DraftRequest']) =>
      unwrap(await api.POST('/projects/{project_id}/test-sets/draft', { params: { path: { project_id: projectId } }, body })),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['test-sets', projectId] }),
  })
}

export function useTestSetActions(testSetId: string) {
  const qc = useQueryClient()
  const refresh = () => {
    qc.invalidateQueries({ queryKey: ['test-set', testSetId] })
    qc.invalidateQueries({ queryKey: ['test-sets'] })
  }
  return {
    edit: useMutation({
      mutationFn: async ({ id, patch }: { id: string; patch: Schemas['TestCasePatch'] }) =>
        unwrap(await api.PATCH('/test-cases/{test_case_id}', { params: { path: { test_case_id: id } }, body: patch })),
      onSuccess: (updated) => {
        qc.setQueryData<Schemas['TestSetDetail']>(['test-set', testSetId], (old) =>
          old && { ...old, cases: old.cases?.map((c) => (c.test_case_id === updated.test_case_id ? updated : c)) },
        )
        qc.invalidateQueries({ queryKey: ['test-set', testSetId] })
      },
    }),
    add: useMutation({
      mutationFn: async (body: Schemas['TestCaseIn']) =>
        unwrap(await api.POST('/test-sets/{test_set_id}/test-cases', { params: { path: { test_set_id: testSetId } }, body })),
      onSuccess: refresh,
    }),
    approveAll: useMutation({
      mutationFn: async () =>
        unwrap(await api.POST('/test-sets/{test_set_id}/approve-all', { params: { path: { test_set_id: testSetId } } })),
      onSuccess: refresh,
    }),
    freeze: useMutation({
      mutationFn: async () => unwrap(await api.POST('/test-sets/{test_set_id}/freeze', { params: { path: { test_set_id: testSetId } } })),
      onSuccess: refresh,
    }),
    newVersion: useMutation({
      mutationFn: async () =>
        unwrap(await api.POST('/test-sets/{test_set_id}/new-version', { params: { path: { test_set_id: testSetId } } })),
      onSuccess: refresh,
    }),
  }
}

// ---------------------------------------------------------------- setups

export const useSetups = (projectId: string) =>
  useQuery({
    queryKey: ['setups', projectId],
    queryFn: async () => unwrap(await api.GET('/projects/{project_id}/setups', { params: { path: { project_id: projectId } } })),
    refetchInterval: (q) => (q.state.data?.some((s) => !s.index_ready) ? 4000 : false),
  })

export function useSetupActions(projectId: string) {
  const qc = useQueryClient()
  const refresh = () => qc.invalidateQueries({ queryKey: ['setups', projectId] })
  return {
    create: useMutation({
      mutationFn: async (body: Schemas['SetupIn']) =>
        unwrap(await api.POST('/projects/{project_id}/setups', { params: { path: { project_id: projectId } }, body })),
      onSuccess: refresh,
    }),
    archive: useMutation({
      mutationFn: async (id: string) => unwrap(await api.DELETE('/setups/{setup_id}', { params: { path: { setup_id: id } } })),
      onSuccess: refresh,
    }),
  }
}

// ---------------------------------------------------------------- runs

export const useRuns = (projectId: string) =>
  useQuery({
    queryKey: ['runs', projectId],
    queryFn: async () => unwrap(await api.GET('/projects/{project_id}/runs', { params: { path: { project_id: projectId } } })),
    refetchInterval: (q) => (q.state.data?.some((r) => !FINAL_RUN.has(r.status)) ? 3000 : false),
  })

/** Polls GET /runs/{id} every few seconds until the status is final, then stops. */
export const useRun = (runId: string) =>
  useQuery({
    queryKey: ['run', runId],
    queryFn: async () => unwrap(await api.GET('/runs/{run_id}', { params: { path: { run_id: runId } } })),
    refetchInterval: (q) => (q.state.data && FINAL_RUN.has(q.state.data.status) ? false : 2500),
  })

export const isFinal = (r?: Run) => !!r && FINAL_RUN.has(r.status)

export const useResults = (
  runId: string,
  query: { setup_id?: string; sort?: 'position' | 'worst' | 'best' | 'slowest'; limit?: number; offset?: number; test_case_id?: string },
  enabled = true,
) =>
  useQuery({
    enabled,
    queryKey: ['results', runId, query],
    queryFn: async () => unwrap(await api.GET('/runs/{run_id}/results', { params: { path: { run_id: runId }, query } })),
  })

/** Two setups of one run: the summary, plus one group's questions when `group` is set. */
export const useCompare = (
  runId: string,
  query: { a: string; b: string; group?: CompareGroup; limit?: number; offset?: number },
  enabled = true,
) =>
  useQuery({
    enabled,
    queryKey: ['compare', runId, query],
    queryFn: async () => unwrap(await api.GET('/runs/{run_id}/compare', { params: { path: { run_id: runId }, query } })),
  })

export function useStartRun(projectId: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async (body: Omit<Schemas['RunIn'], 'project_id'>) =>
      unwrap(await api.POST('/runs', { body: { ...body, project_id: projectId } })),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['runs', projectId] }),
  })
}

export const useGate = (runId: string, enabled: boolean) =>
  useQuery({
    enabled,
    queryKey: ['gate', runId],
    queryFn: async () => unwrap(await api.POST('/runs/{run_id}/gate', { params: { path: { run_id: runId } } })),
  })

export const useBaselines = (projectId: string) =>
  useQuery({
    queryKey: ['baselines', projectId],
    queryFn: async () => unwrap(await api.GET('/projects/{project_id}/baselines', { params: { path: { project_id: projectId } } })),
  })

export function useSetBaseline(projectId: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async (runId: string) =>
      unwrap(await api.POST('/projects/{project_id}/baselines', { params: { path: { project_id: projectId } }, body: { run_id: runId } })),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['baselines', projectId] })
      qc.invalidateQueries({ queryKey: ['run'] })
      qc.invalidateQueries({ queryKey: ['gate'] })
    },
  })
}

export const useHistory = (projectId: string) =>
  useQuery({
    queryKey: ['history', projectId],
    queryFn: async () => unwrap(await api.GET('/projects/{project_id}/history', { params: { path: { project_id: projectId } } })),
  })

// ---------------------------------------------------------------- settings

export const useSettings = () => useQuery({ queryKey: ['settings'], queryFn: async () => unwrap(await api.GET('/settings')) })

export function useSettingsActions() {
  const qc = useQueryClient()
  const refresh = () => {
    qc.invalidateQueries({ queryKey: ['settings'] })
    qc.invalidateQueries({ queryKey: ['me'] })
  }
  return {
    save: useMutation({ mutationFn: async (body: Schemas['OrgSettings']) => unwrap(await api.PUT('/settings', { body })), onSuccess: refresh }),
    setKey: useMutation({
      mutationFn: async (api_key: string) => unwrap(await api.PUT('/settings/keys/openai', { body: { api_key } })),
      onSuccess: refresh,
    }),
    deleteKey: useMutation({ mutationFn: async () => unwrap(await api.DELETE('/settings/keys/openai')), onSuccess: refresh }),
  }
}

export const useApiTokens = () =>
  useQuery({ queryKey: ['api-tokens'], queryFn: async () => unwrap(await api.GET('/settings/api-tokens')) })

export function useTokenActions() {
  const qc = useQueryClient()
  const refresh = () => qc.invalidateQueries({ queryKey: ['api-tokens'] })
  return {
    create: useMutation({
      mutationFn: async (body: Schemas['ApiTokenIn']) => unwrap(await api.POST('/settings/api-tokens', { body })),
      onSuccess: refresh,
    }),
    revoke: useMutation({
      mutationFn: async (id: string) => unwrap(await api.DELETE('/settings/api-tokens/{token_id}', { params: { path: { token_id: id } } })),
      onSuccess: refresh,
    }),
  }
}
