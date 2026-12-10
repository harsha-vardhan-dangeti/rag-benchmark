import { useBaselines, useDocumentSets, useRuns, useSetups, useTestSets } from '@/api/hooks'

export type StepKey = 'documents' | 'questions' | 'setups' | 'run' | 'ci'

export type Step = {
  key: StepKey
  /** The project tab this step lives on. */
  tab: string
  title: string
  done: boolean
  /** Something is happening in the background; the user can wait or move on. */
  working: boolean
  optional?: boolean
  /** Where things stand, in one sentence. */
  status: string
  /** Why the step matters, for someone who has never done it. */
  why: string
  action: { label: string; to: string }
}

/** Where a project is in the journey from documents to a decision, and what to do next. */
export function useProjectProgress(projectId: string) {
  const docs = useDocumentSets(projectId)
  const testSets = useTestSets(projectId)
  const setups = useSetups(projectId)
  const runs = useRuns(projectId)
  const baselines = useBaselines(projectId)
  const loading = docs.isLoading || testSets.isLoading || setups.isLoading || runs.isLoading

  const readyDocs = docs.data?.filter((d) => d.status === 'ready') ?? []
  const indexingDocs = docs.data?.filter((d) => !['ready', 'failed'].includes(d.status)) ?? []
  const frozen = testSets.data?.find((t) => t.status === 'frozen')
  const drafting = testSets.data?.find((t) => t.status === 'drafting')
  const inReview = testSets.data?.find((t) => t.status === 'draft')
  const pending = inReview?.counts?.pending ?? 0
  const activeRun = runs.data?.find((r) => r.status === 'queued' || r.status === 'running')
  const lastDone = runs.data?.find((r) => r.status === 'completed')
  const recName = (() => {
    const s = lastDone?.summary as { recommended_setup_id?: string; setups?: { setup_id: string; name: string }[] } | null | undefined
    return s?.setups?.find((x) => x.setup_id === s.recommended_setup_id)?.name
  })()
  const nSetups = setups.data?.length ?? 0
  const setupsReady = nSetups > 0 && !!setups.data?.every((s) => s.index_ready)
  const ciRuns = runs.data?.filter((r) => r.trigger === 'ci').length ?? 0
  const hasBaseline = !!baselines.data?.length

  const steps: Step[] = [
    {
      key: 'documents',
      tab: 'documents',
      title: 'Add your documents',
      done: readyDocs.length > 0,
      working: !readyDocs.length && indexingDocs.length > 0,
      status: readyDocs.length
        ? `${readyDocs.length} document set${readyDocs.length > 1 ? 's' : ''} ready for search.`
        : indexingDocs.length
          ? 'Indexing your documents. A few hundred pages can take several minutes; carry on meanwhile.'
          : 'Nothing uploaded yet.',
      why: 'The bot can only answer from what you give it. Upload the same files your real bot will use.',
      action: readyDocs.length || indexingDocs.length
        ? { label: 'View documents', to: 'documents' }
        : { label: 'Upload documents', to: 'documents?new=upload' },
    },
    {
      key: 'questions',
      tab: 'test-sets',
      title: 'Check the exam questions',
      done: !!frozen,
      working: !frozen && !!drafting,
      status: frozen
        ? `${frozen.counts?.approved ?? 0} approved questions, locked in.${inReview ? ` A new version has ${pending} to review.` : ''}`
        : drafting
          ? 'The AI is writing questions. It takes two or three minutes.'
          : inReview
            ? pending
              ? `${pending} question${pending > 1 ? 's' : ''} waiting for you to check.`
              : 'Every question is checked. Lock the set to use it.'
            : 'No questions yet. Let the AI draft about 80 from your documents.',
      why: 'Scores are only as good as the exam. The AI drafts questions fast, but a person has to confirm each one is right.',
      action: frozen
        ? { label: 'View questions', to: `test-sets/${frozen.test_set_id}` }
        : drafting
          ? { label: 'Watch the draft', to: `test-sets/${drafting.test_set_id}` }
          : inReview
            ? { label: pending ? `Review ${pending} questions` : 'Lock the test set', to: `test-sets/${inReview.test_set_id}` }
            : { label: 'Draft questions', to: 'test-sets?new=1' },
    },
    {
      key: 'setups',
      tab: 'setups',
      title: 'Choose what to compare',
      done: setupsReady,
      working: nSetups > 0 && !setupsReady && indexingDocs.length > 0,
      status: nSetups
        ? setupsReady
          ? `${nSetups} setups ready. Four were added for you; add your own if you like.`
          : docs.data?.length
            ? `${nSetups} setups, waiting for your documents to finish indexing.`
            : `${nSetups} setups were added for you. They're ready once you add documents.`
        : 'No setups. Add at least one.',
      why: 'Each setup is a different way to build the bot. Comparing them on the same exam shows which one is worth shipping.',
      action: { label: nSetups ? 'See the setups' : 'Add a setup', to: 'setups' },
    },
    {
      key: 'run',
      tab: 'runs',
      title: 'Run the comparison',
      done: !!lastDone,
      working: !lastDone && !!activeRun,
      status: lastDone
        ? recName
          ? `Done. The scoreboard recommends ${recName}.`
          : 'Done. Open the scoreboard to see the ranking.'
        : activeRun
          ? `Running now${activeRun.jobs_total ? `: ${Math.round((activeRun.jobs_done / activeRun.jobs_total) * 100)}% done` : ''}.`
          : 'Every setup answers every question; you get a ranked scoreboard.',
      why: 'This is the answer you came for: which setup scores best, how fast it is, and what each answer costs.',
      action: lastDone
        ? { label: 'Open the scoreboard', to: `runs/${lastDone.run_id}` }
        : activeRun
          ? { label: 'Watch progress', to: `runs/${activeRun.run_id}` }
          : { label: 'Start the comparison', to: 'runs?new=1' },
    },
    {
      key: 'ci',
      tab: 'runs',
      title: 'Guard it in GitHub',
      optional: true,
      done: hasBaseline && ciRuns > 0,
      working: false,
      status: hasBaseline
        ? ciRuns
          ? `Baseline set; ${ciRuns} pull-request check${ciRuns > 1 ? 's' : ''} so far.`
          : 'Baseline set. Add the GitHub check to your repository.'
        : 'Keep a good run as the baseline, then add a check to your pull requests.',
      why: 'Optional, for teams. Every pull request reruns a short exam, and merging is blocked if quality drops.',
      action: hasBaseline
        ? { label: 'Set up the GitHub check', to: '/settings#ci' }
        : lastDone
          ? { label: 'Choose a baseline', to: `runs/${lastDone.run_id}` }
          : { label: 'Learn how', to: '/settings#ci' },
    },
  ]

  const open = steps.filter((s) => !s.done)
  const current = open.find((s) => !s.working) ?? open[0]
  const required = steps.filter((s) => !s.optional)
  return {
    loading,
    steps,
    current,
    doneCount: required.filter((s) => s.done).length,
    requiredCount: required.length,
    finished: required.every((s) => s.done),
  }
}
