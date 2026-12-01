import type { InvestigationRecord } from "@/types";

export const STEPS = [
  { key: "pods", label: "Checking Pods" },
  { key: "logs", label: "Reading Logs" },
  { key: "events", label: "Analyzing Events" },
  { key: "deployments", label: "Inspecting Deployments" },
  { key: "network", label: "Checking Networking" },
  { key: "ai_reasoning", label: "AI Reasoning" },
  { key: "done", label: "Root Cause Found" },
];

type State = "done" | "active" | "pending" | "failed";
export type ProgressState = Pick<InvestigationRecord, "status" | "current_step">;

function stepStates(record: ProgressState | null): State[] {
  if (!record) return STEPS.map(() => "pending");
  const current = STEPS.findIndex((s) => s.key === record.current_step);
  return STEPS.map((step, index) => {
    if (record.status === "completed") return "done";
    if (record.status === "failed") {
      // Ticks only for the steps that really finished before the failure.
      if (index < current) return "done";
      return index === STEPS.length - 1 ? "failed" : "pending";
    }
    if (current === -1) return "pending"; // "starting"
    if (index < current) return "done";
    return index === current ? "active" : "pending";
  });
}

const ICON: Record<State, string> = { done: "✓", active: "", pending: "", failed: "✕" };

export default function InvestigationProgress({ record, waiting }: { record: ProgressState | null; waiting: boolean }) {
  const states = stepStates(record);
  return (
    <ol>
      {STEPS.map((step, index) => {
        const state = states[index];
        const label = state === "failed" ? "Investigation did not finish" : step.label;
        return (
          <li key={step.key} className="relative flex items-center gap-3 pb-3.5 text-sm last:pb-0">
            {/* line joining this step to the next one */}
            {index < STEPS.length - 1 && (
              <span
                className={"absolute left-3 top-6 h-[calc(100%-1.5rem)] w-px " + (state === "done" ? "bg-emerald-400/40" : "bg-white/10")}
                aria-hidden="true"
              />
            )}
            <span
              className={
                "flex h-6 w-6 shrink-0 items-center justify-center rounded-full text-xs font-bold " +
                (state === "done" ? "bg-emerald-500/15 text-emerald-300 ring-1 ring-emerald-400/40"
                  : state === "failed" ? "bg-red-500/15 text-red-300 ring-1 ring-red-400/50"
                  : state === "active" ? "border-2 border-cyan-400 border-t-transparent motion-safe:animate-spin"
                  : "border border-white/15 bg-slate-950/60")
              }
              aria-hidden="true"
            >
              {ICON[state]}
            </span>
            <span
              className={
                state === "pending" ? "text-slate-500"
                  : state === "failed" ? "font-medium text-red-300"
                  : state === "active" ? "font-medium text-cyan-200" : "text-slate-200"
              }
            >
              {label}
            </span>
          </li>
        );
      })}
      {waiting && !record && <li className="mt-3 animate-pulse text-xs text-slate-400">Connecting to the cluster...</li>}
    </ol>
  );
}
