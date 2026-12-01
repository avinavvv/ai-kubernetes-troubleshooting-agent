"use client";

import { useHealth } from "@/hooks/useHealth";

export default function SystemStatus() {
  const { data, isLoading, isError } = useHealth();

  let label = "Checking...";
  let dot = "bg-slate-500";

  if (isError) {
    label = "Backend unreachable";
    dot = "bg-red-400 shadow-[0_0_8px_2px_rgba(248,113,113,0.6)]";
  } else if (!isLoading && data?.status === "healthy") {
    label = "Ready";
    dot = "bg-emerald-400 shadow-[0_0_8px_2px_rgba(52,211,153,0.6)]";
  }

  return (
    <p className="flex items-center gap-2 text-xs text-slate-400">
      <span className={`h-2 w-2 rounded-full ${dot}`} aria-hidden="true" />
      System Status: <span className="font-medium text-slate-200">{label}</span>
    </p>
  );
}
