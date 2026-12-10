-- Close two gaps between the schema and the code.

-- 1. Google Drive was allowed as a document source, but nothing fetches from Drive. Only allow the sources that
--    work: uploads, public GitHub folders, and files loaded from disk (the demo).
ALTER TABLE document_sets DROP CONSTRAINT IF EXISTS document_sets_source_type_check;
ALTER TABLE document_sets
  ADD CONSTRAINT document_sets_source_type_check CHECK (source_type IN ('upload', 'github', 'local'));

-- 2. Run jobs used to stay 'queued' forever; the eval worker now keeps them in step with the run.
--    Bring the job rows of runs that already exist up to date.
UPDATE jobs j
SET status = CASE r.status
               WHEN 'completed' THEN 'done'
               WHEN 'queued' THEN 'queued'
               WHEN 'running' THEN 'running'
               ELSE 'failed'
             END,
    error = CASE
              WHEN r.status = 'failed' THEN coalesce(r.error, 'The run failed.')
              WHEN r.status = 'budget_exceeded' THEN coalesce(r.error, 'Stopped at the token budget.')
            END,
    updated_at = now()
FROM runs r
WHERE j.kind = 'run' AND j.ref_id = r.run_id AND j.status = 'queued';
