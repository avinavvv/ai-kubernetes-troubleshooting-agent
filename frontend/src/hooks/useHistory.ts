import { useQuery } from "@tanstack/react-query";

import { insforge } from "@/lib/insforge/client";
import type { InvestigationRecord } from "@/types";

export const HISTORY_KEY = ["investigations"];
export const HISTORY_LIMIT = 10;

/** The signed-in user's latest investigations (row-level security returns only their own). */
export function useHistory() {
  return useQuery({
    queryKey: HISTORY_KEY,
    queryFn: async () => {
      const { data, error } = await insforge.database
        .from("investigations")
        .select("id, status, current_step, namespace, cluster, title, root_cause, confidence, issue_count, error, created_at, completed_at")
        .order("created_at", { ascending: false })
        .limit(HISTORY_LIMIT);
      if (error) throw new Error(error.message);
      return (data ?? []) as InvestigationRecord[];
    },
  });
}
