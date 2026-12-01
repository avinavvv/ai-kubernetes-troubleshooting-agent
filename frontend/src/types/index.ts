export interface HealthResponse {
  status: string;
  service: string;
}

export interface Issue {
  title: string;
  severity: "critical" | "high" | "medium" | "low";
  resource: { kind: string; name: string; namespace: string };
  root_cause: string;
  explanation: string;
  evidence: string[];
  fix: string;
  kubectl_commands: string[];
  prevention: string;
  confidence: number;
  confidence_reasons: string[];
}

export interface Diagnosis {
  healthy: boolean;
  summary: string;
  root_cause: string | null;
  explanation: string | null;
  fix: string | null;
  kubectl_command: string | null;
  confidence: number | null;
  issues: Issue[];
  model: string | null;
}

export interface ClusterList {
  clusters: Cluster[];
  kubeconfig: string;
}

/** A cluster (context) from the kubeconfig file. */
export interface Cluster {
  context: string;
  name: string;
  server: string;
  type: string;
  namespace: string | null;
  current: boolean;
}

/** An error explained for a beginner. */
export interface Problem {
  code: string;
  title: string;
  message: string;
  hints: string[];
}

export interface InvestigateResponse {
  status: "success" | "partial";
  investigation_id: string | null;
  diagnosis: Diagnosis | null;
  diagnosis_error: string | null;
  diagnosis_problem: Problem | null;
  warnings: Problem[];
  investigation: { summary?: Record<string, unknown>; errors?: unknown[] };
}

/** A row of the InsForge `investigations` table (also the payload of realtime events). */
export interface InvestigationRecord {
  id: string;
  status: "running" | "completed" | "failed";
  current_step: string | null;
  namespace: string;
  cluster: string | null;
  title: string | null;
  root_cause: string | null;
  confidence: number | null;
  issue_count: number | null;
  error: string | null;
  created_at: string;
  completed_at: string | null;
}

/** A row of the InsForge `investigation_progress` table (one per step), pushed over realtime. */
export interface ProgressEvent {
  id: string;
  investigation_id: string;
  step: string;
  label: string;
  status: "running" | "completed" | "failed";
  created_at: string;
}
