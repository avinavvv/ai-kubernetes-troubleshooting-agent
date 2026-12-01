"use client";

import { useMutation } from "@tanstack/react-query";
import { useState } from "react";

import { signOut } from "@/app/actions/auth";
import ClusterList from "@/components/ClusterList";
import DiagnosisCard from "@/components/DiagnosisCard";
import HistoryTable from "@/components/HistoryTable";
import InvestigationProgress, { type ProgressState } from "@/components/InvestigationProgress";
import Logo from "@/components/Logo";
import ProblemBox from "@/components/ProblemBox";
import SystemStatus from "@/components/SystemStatus";
import { useClusters } from "@/hooks/useClusters";
import { useHistory } from "@/hooks/useHistory";
import { useInvestigationEvents } from "@/hooks/useInvestigationEvents";
import { getAccessToken } from "@/lib/insforge/client";
import { ProblemError, SESSION_EXPIRED, investigate, toProblem } from "@/services/api";
import type { Cluster } from "@/types";

function Card({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section className="card">
      <h2 className="section-title mb-4">
        <span className="h-4 w-1 rounded-full bg-gradient-to-b from-cyan-300 to-blue-500" aria-hidden="true" />
        <span className="min-w-0 break-words">{title}</span>
      </h2>
      {children}
    </section>
  );
}

export default function Dashboard({ user }: { user: { id: string; email: string } }) {
  const [namespace, setNamespace] = useState("");
  const [current, setRun] = useState<{ id: string; cluster: Cluster } | null>(null);
  const clusters = useClusters();
  const history = useHistory();
  const { progress: progressEvent, lastStep, connected } = useInvestigationEvents(user.id);

  const run = useMutation({
    mutationFn: async ({ id, cluster }: { id: string; cluster: Cluster }) => {
      const token = await getAccessToken();
      if (!token) throw new ProblemError(SESSION_EXPIRED);
      return investigate(token, { investigation_id: id, context: cluster.context, namespace: namespace.trim() || undefined });
    },
  });

  const start = (cluster: Cluster) => {
    if (run.isPending) return;
    const next = { id: crypto.randomUUID(), cluster }; // id chosen here so realtime events can be matched
    setRun(next);
    run.mutate(next);
  };

  const result = run.data;
  const reached = lastStep && lastStep.investigation_id === current?.id ? lastStep.step : null;

  // The HTTP result is final; while waiting, follow the investigation_progress rows pushed over realtime.
  let progress: ProgressState | null = null;
  if (run.isError) progress = { status: "failed", current_step: reached };
  else if (result?.diagnosis_problem) progress = { status: "failed", current_step: "ai_reasoning" };
  else if (result) progress = { status: "completed", current_step: "done" };
  else if (progressEvent && progressEvent.investigation_id === current?.id) {
    progress = { status: "running", current_step: progressEvent.step === "done" ? reached : progressEvent.step };
  }

  return (
    <div className="mx-auto max-w-5xl space-y-6 px-4 py-6 sm:py-8">
      <header className="flex flex-wrap items-center justify-between gap-4">
        <div className="flex min-w-0 items-center gap-3.5">
          <Logo className="h-12 w-12" />
          <div className="min-w-0">
            <p className="text-[11px] font-semibold uppercase tracking-[0.16em] text-slate-500">Signed in as</p>
            <p className="break-all text-sm font-medium text-slate-100">{user.email}</p>
          </div>
        </div>
        <form action={signOut}>
          <button className="btn-ghost whitespace-nowrap">Sign out</button>
        </form>
      </header>

      <div className="flex flex-col items-center py-4 text-center sm:py-6">
        <h1 className="title-gradient text-4xl font-extrabold tracking-tight sm:text-5xl">AI Kubernetes Agent</h1>
        <p className="mt-3 max-w-md text-base leading-relaxed text-slate-400">
          Investigate cluster issues with AI-powered root cause analysis
        </p>
        <div className="mt-4 rounded-full border border-white/10 bg-white/5 px-4 py-1.5">
          <SystemStatus />
        </div>
      </div>

      <section className="card">
        <div className="flex items-center gap-3 border-b border-white/[0.07] pb-4">
          <span className="flex h-10 w-10 items-center justify-center rounded-xl bg-cyan-500/10 text-cyan-300" aria-hidden="true">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinejoin="round" className="h-5 w-5">
              <path d="M12 3 21 12l-9 9-9-9z" />
              <path d="M12 9 15 12l-3 3-3-3z" fill="currentColor" />
            </svg>
          </span>
          <div>
            <h2 className="text-sm font-semibold uppercase tracking-[0.14em] text-slate-200">Select Cluster</h2>
            <p className="text-xs text-slate-500">
              {clusters.data
                ? `${clusters.data.clusters.length} ${clusters.data.clusters.length === 1 ? "cluster" : "clusters"} available. Click one to investigate it.`
                : "Clusters from your kubeconfig"}
            </p>
          </div>
        </div>

        <div className="my-4 grid gap-3 sm:grid-cols-2">
          <div
            className="flex items-center truncate rounded-xl border border-white/[0.06] bg-black/30 px-3.5 py-2.5 font-mono text-xs text-slate-500"
            title="Kubeconfig file"
          >
            <span className="truncate">{clusters.data?.kubeconfig || "kubeconfig"}</span>
          </div>
          <input
            value={namespace}
            onChange={(e) => setNamespace(e.target.value)}
            placeholder="Namespace (optional, empty = all namespaces)"
            aria-label="Namespace"
            className="input"
          />
        </div>

        {clusters.isLoading && <p className="animate-pulse text-sm text-slate-400">Loading clusters from your kubeconfig...</p>}
        {clusters.isError && <ProblemBox problem={toProblem(clusters.error)} onRetry={() => clusters.refetch()} />}
        {clusters.data && (
          <ClusterList
            clusters={clusters.data.clusters}
            selected={current?.cluster.context ?? null}
            busy={run.isPending}
            onInvestigate={start}
          />
        )}
        {!connected && <p className="mt-3 animate-pulse text-xs text-slate-500">Connecting to live updates...</p>}
      </section>

      {current && !run.isIdle && (
        <Card title="Investigation Status">
          <p className="mb-5 text-sm font-medium text-slate-100">
            {run.isPending ? "Investigating Kubernetes Cluster..." : "Investigation of"}{" "}
            <span className="font-mono text-cyan-300">{current.cluster.name}</span>
          </p>
          <InvestigationProgress record={progress} waiting={run.isPending} />
          {run.isError && (
            <div className="mt-4">
              <ProblemBox problem={toProblem(run.error)} onRetry={() => start(current.cluster)} />
            </div>
          )}
        </Card>
      )}

      {result && current && (
        <Card title={`Diagnosis: ${current.cluster.name}`}>
          <div className="space-y-3">
            {result.warnings.map((warning) => <ProblemBox key={warning.message} problem={warning} tone="warning" />)}
            {result.diagnosis && <DiagnosisCard diagnosis={result.diagnosis} />}
            {result.diagnosis_problem && (
              <ProblemBox
                tone="warning"
                problem={{
                  ...result.diagnosis_problem,
                  message: `The cluster evidence was collected, but there is no diagnosis. ${result.diagnosis_problem.message}`,
                }}
                onRetry={() => start(current.cluster)}
              />
            )}
          </div>
        </Card>
      )}

      <Card title="Recent Investigations">
        <HistoryTable
          rows={history.data ?? []}
          loading={history.isLoading}
          error={history.error ? "Please reload the page or sign in again." : null}
        />
      </Card>
    </div>
  );
}
