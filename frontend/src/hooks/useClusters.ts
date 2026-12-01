import { useQuery } from "@tanstack/react-query";

import { getAccessToken } from "@/lib/insforge/client";
import { ProblemError, SESSION_EXPIRED, getClusters } from "@/services/api";

/** The clusters in the backend's kubeconfig file. */
export function useClusters() {
  return useQuery({
    queryKey: ["clusters"],
    queryFn: async () => {
      const token = await getAccessToken();
      if (!token) throw new ProblemError(SESSION_EXPIRED);
      return getClusters(token);
    },
    retry: 1,
  });
}
