-- InsForge setup, part 3 (already applied to the project). Run after 001 and 002.
-- Remember which cluster (kubeconfig context) each investigation looked at.
ALTER TABLE public.investigations ADD COLUMN IF NOT EXISTS cluster TEXT;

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
      'cluster', NEW.cluster, 'title', NEW.title, 'root_cause', NEW.root_cause, 'confidence', NEW.confidence,
      'issue_count', NEW.issue_count, 'error', NEW.error,
      'created_at', NEW.created_at, 'completed_at', NEW.completed_at
    )
  );
  RETURN NEW;
END;
$$;
