-- InsForge setup for the dashboard (already applied to the project).
-- Re-run safely in the InsForge SQL editor if you create a new project.

-- 1. Investigation history: one row per investigation, owned by the user who ran it.
CREATE TABLE IF NOT EXISTS public.investigations (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id UUID NOT NULL DEFAULT auth.uid() REFERENCES auth.users(id) ON DELETE CASCADE,
  namespace TEXT NOT NULL DEFAULT 'all',
  status TEXT NOT NULL DEFAULT 'running' CHECK (status IN ('running', 'completed', 'failed')),
  current_step TEXT,          -- pods | logs | events | deployments | network | ai_reasoning | done
  title TEXT,                 -- short name of the main problem
  root_cause TEXT,
  confidence INTEGER CHECK (confidence BETWEEN 0 AND 100),
  issue_count INTEGER,
  error TEXT,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  completed_at TIMESTAMPTZ
);

CREATE INDEX IF NOT EXISTS investigations_user_created_idx
  ON public.investigations (user_id, created_at DESC);

-- 2. Row-level security: users only see and change their own rows. No deletes.
ALTER TABLE public.investigations ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS "users read own investigations" ON public.investigations;
CREATE POLICY "users read own investigations" ON public.investigations
  FOR SELECT TO authenticated USING (user_id = (SELECT auth.uid()));

DROP POLICY IF EXISTS "users create own investigations" ON public.investigations;
CREATE POLICY "users create own investigations" ON public.investigations
  FOR INSERT TO authenticated WITH CHECK (user_id = (SELECT auth.uid()));

DROP POLICY IF EXISTS "users update own investigations" ON public.investigations;
CREATE POLICY "users update own investigations" ON public.investigations
  FOR UPDATE TO authenticated
  USING (user_id = (SELECT auth.uid())) WITH CHECK (user_id = (SELECT auth.uid()));

REVOKE ALL ON public.investigations FROM anon;
REVOKE DELETE ON public.investigations FROM authenticated;
GRANT SELECT, INSERT, UPDATE ON public.investigations TO authenticated;

-- 3. Realtime: every insert/update is pushed to channel investigations:<user_id>.
INSERT INTO realtime.channels (pattern, description, enabled)
VALUES ('investigations:%', 'Per-user investigation progress (investigations:<user_id>)', true)
ON CONFLICT (pattern) DO UPDATE SET description = EXCLUDED.description, enabled = EXCLUDED.enabled;

CREATE OR REPLACE FUNCTION public.publish_investigation_update()
RETURNS TRIGGER LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, public, pg_temp
AS $$
BEGIN
  PERFORM realtime.publish(
    'investigations:' || NEW.user_id::text,
    'investigation_updated',
    jsonb_build_object(
      'id', NEW.id, 'status', NEW.status, 'current_step', NEW.current_step, 'namespace', NEW.namespace,
      'title', NEW.title, 'root_cause', NEW.root_cause, 'confidence', NEW.confidence,
      'issue_count', NEW.issue_count, 'error', NEW.error,
      'created_at', NEW.created_at, 'completed_at', NEW.completed_at
    )
  );
  RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS investigations_publish_update ON public.investigations;
CREATE TRIGGER investigations_publish_update
  AFTER INSERT OR UPDATE ON public.investigations
  FOR EACH ROW EXECUTE FUNCTION public.publish_investigation_update();

-- 4. Users may only subscribe to their own channel.
ALTER TABLE realtime.channels ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS "users subscribe to own investigation channel" ON realtime.channels;
CREATE POLICY "users subscribe to own investigation channel" ON realtime.channels
  FOR SELECT TO authenticated
  USING (pattern = 'investigations:%'
         AND split_part(realtime.channel_name(), ':', 2) = (SELECT auth.uid())::text);
