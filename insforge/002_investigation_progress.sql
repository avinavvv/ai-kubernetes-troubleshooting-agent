-- InsForge setup, part 2 (already applied to the project). Run after 001_investigations.sql.

-- One row per investigation step: Checking Pods, Reading Logs, ..., AI Reasoning, Root Cause Found.
CREATE TABLE IF NOT EXISTS public.investigation_progress (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  investigation_id UUID NOT NULL REFERENCES public.investigations(id) ON DELETE CASCADE,
  user_id UUID NOT NULL DEFAULT auth.uid() REFERENCES auth.users(id) ON DELETE CASCADE,
  step TEXT NOT NULL,         -- pods | logs | events | deployments | network | ai_reasoning | done
  label TEXT NOT NULL,        -- what the dashboard shows, e.g. "Checking Pods"
  status TEXT NOT NULL CHECK (status IN ('running', 'completed', 'failed')),
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS investigation_progress_investigation_idx
  ON public.investigation_progress (investigation_id, created_at);

-- Users read their own rows, and may only add rows to their own investigations. No updates or deletes.
ALTER TABLE public.investigation_progress ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS "users read own progress" ON public.investigation_progress;
CREATE POLICY "users read own progress" ON public.investigation_progress
  FOR SELECT TO authenticated USING (user_id = (SELECT auth.uid()));

DROP POLICY IF EXISTS "users add progress to own investigations" ON public.investigation_progress;
CREATE POLICY "users add progress to own investigations" ON public.investigation_progress
  FOR INSERT TO authenticated
  WITH CHECK (
    user_id = (SELECT auth.uid())
    AND EXISTS (SELECT 1 FROM public.investigations i
                WHERE i.id = investigation_id AND i.user_id = (SELECT auth.uid()))
  );

REVOKE ALL ON public.investigation_progress FROM anon;
REVOKE UPDATE, DELETE ON public.investigation_progress FROM authenticated;
GRANT SELECT, INSERT ON public.investigation_progress TO authenticated;

-- Realtime: each new progress row is pushed to investigations:<user_id> as a "progress" event.
CREATE OR REPLACE FUNCTION public.publish_investigation_progress()
RETURNS TRIGGER LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, public, pg_temp
AS $$
BEGIN
  PERFORM realtime.publish(
    'investigations:' || NEW.user_id::text,
    'progress',
    jsonb_build_object(
      'id', NEW.id, 'investigation_id', NEW.investigation_id, 'step', NEW.step,
      'label', NEW.label, 'status', NEW.status, 'created_at', NEW.created_at
    )
  );
  RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS investigation_progress_publish ON public.investigation_progress;
CREATE TRIGGER investigation_progress_publish
  AFTER INSERT ON public.investigation_progress
  FOR EACH ROW EXECUTE FUNCTION public.publish_investigation_progress();
