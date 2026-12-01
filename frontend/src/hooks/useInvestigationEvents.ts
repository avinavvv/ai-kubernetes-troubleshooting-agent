import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";

import { HISTORY_KEY, HISTORY_LIMIT } from "@/hooks/useHistory";
import { getAccessToken, insforge } from "@/lib/insforge/client";
import type { InvestigationRecord, ProgressEvent } from "@/types";

/**
 * Subscribe to the user's realtime channel (investigations:<userId>). Two database triggers publish there:
 * - "progress": a new investigation_progress row (one per step) -> live progress list
 * - "investigation_updated": an investigations row changed -> keeps the history table fresh, no polling
 */
export function useInvestigationEvents(userId: string) {
  const queryClient = useQueryClient();
  const [latest, setLatest] = useState<InvestigationRecord | null>(null);
  const [progress, setProgress] = useState<ProgressEvent | null>(null);
  // The last real step that started (not "done"), so a failed run can show how far it got.
  const [lastStep, setLastStep] = useState<ProgressEvent | null>(null);
  const [connected, setConnected] = useState(false);

  useEffect(() => {
    const channel = `investigations:${userId}`;
    let active = true;

    const onUpdate = (payload: InvestigationRecord & { meta?: { channel?: string } }) => {
      if (payload.meta?.channel && payload.meta.channel !== channel) return;
      const { meta: _meta, ...record } = payload;
      setLatest(record);
      queryClient.setQueryData<InvestigationRecord[]>(HISTORY_KEY, (rows = []) =>
        [record, ...rows.filter((row) => row.id !== record.id)]
          .sort((a, b) => b.created_at.localeCompare(a.created_at))
          .slice(0, HISTORY_LIMIT),
      );
    };

    const onProgress = (payload: ProgressEvent & { meta?: { channel?: string } }) => {
      if (payload.meta?.channel && payload.meta.channel !== channel) return;
      const { meta: _meta, ...event } = payload;
      setProgress(event);
      if (event.step !== "done") setLastStep(event);
    };

    insforge.realtime.on("investigation_updated", onUpdate);
    insforge.realtime.on("progress", onProgress);
    // Make sure the access token is fresh before opening the realtime connection.
    getAccessToken()
      .then(() => insforge.realtime.subscribe(channel))
      .then((response) => {
        if (active) setConnected(response.ok);
        if (!response.ok) console.warn("Realtime subscribe failed:", response.error?.message);
      })
      .catch((error) => console.warn("Realtime subscribe failed:", error));

    return () => {
      active = false;
      insforge.realtime.off("investigation_updated", onUpdate);
      insforge.realtime.off("progress", onProgress);
      insforge.realtime.unsubscribe(channel);
    };
  }, [userId, queryClient]);

  return { latest, progress, lastStep, connected };
}
