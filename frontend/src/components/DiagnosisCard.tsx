"use client";

import { useState } from "react";

import type { Diagnosis, Issue } from "@/types";

function CopyCommand({ command }: { command: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <div className="flex items-start gap-3 rounded-lg border border-white/10 bg-black/50 px-3.5 py-2.5">
      <span className="select-none font-mono text-xs text-emerald-400" aria-hidden="true">$</span>
      <code className="flex-1 whitespace-pre-wrap break-all font-mono text-xs leading-relaxed text-sky-100">{command}</code>
      <button
        type="button"
        className="shrink-0 rounded-md border border-white/10 px-2 py-0.5 text-xs text-slate-400 transition hover:border-white/30 hover:text-white"
        onClick={() => {
          navigator.clipboard?.writeText(command).then(() => {
            setCopied(true);
            setTimeout(() => setCopied(false), 1500);
          });
        }}
      >
        {copied ? "Copied" : "Copy"}
      </button>
    </div>
  );
}

function confidenceColor(value: number) {
  if (value >= 80) return "bg-emerald-500/10 text-emerald-300 ring-emerald-400/30";
  if (value >= 60) return "bg-amber-500/10 text-amber-300 ring-amber-400/30";
  return "bg-white/5 text-slate-300 ring-white/15";
}

const SEVERITY_STYLE: Record<Issue["severity"], { badge: string; bar: string }> = {
  critical: { badge: "bg-red-500/10 text-red-300 ring-red-400/30", bar: "border-l-red-500" },
  high: { badge: "bg-orange-500/10 text-orange-300 ring-orange-400/30", bar: "border-l-orange-400" },
  medium: { badge: "bg-amber-500/10 text-amber-200 ring-amber-400/30", bar: "border-l-amber-300" },
  low: { badge: "bg-sky-500/10 text-sky-300 ring-sky-400/30", bar: "border-l-sky-400" },
};

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div>
      <h4 className="text-[11px] font-semibold uppercase tracking-[0.14em] text-cyan-300/80">{label}</h4>
      <div className="mt-1.5 text-sm leading-relaxed text-slate-200">{children}</div>
    </div>
  );
}

function IssueDetails({ issue }: { issue: Issue }) {
  return (
    <div className="space-y-4">
      <Field label="Root Cause">{issue.root_cause}</Field>
      {issue.explanation && <Field label="Explanation">{issue.explanation}</Field>}
      {issue.fix && <Field label="Suggested Fix">{issue.fix}</Field>}
      {issue.kubectl_commands.length > 0 && (
        <Field label="kubectl Commands">
          <div className="space-y-2">
            {issue.kubectl_commands.map((command) => <CopyCommand key={command} command={command} />)}
          </div>
        </Field>
      )}
      {issue.prevention && <Field label="Prevention">{issue.prevention}</Field>}
      {issue.confidence_reasons.length > 0 && (
        <Field label="Why this confidence">
          <ul className="list-disc space-y-1 pl-5 text-slate-400 marker:text-slate-600">
            {issue.confidence_reasons.map((reason) => <li key={reason}>{reason}</li>)}
          </ul>
        </Field>
      )}
    </div>
  );
}

export default function DiagnosisCard({ diagnosis }: { diagnosis: Diagnosis }) {
  const [open, setOpen] = useState(0);

  if (diagnosis.issues.length === 0) {
    // Green only when every check ran; amber when we couldn't confirm health.
    return (
      <div
        className={
          "rounded-xl border p-4 text-sm leading-relaxed " +
          (diagnosis.healthy ? "border-emerald-400/30 bg-emerald-500/10 text-emerald-200" : "border-amber-400/30 bg-amber-500/10 text-amber-200")
        }
      >
        {diagnosis.summary}
      </div>
    );
  }

  return (
    <div className="space-y-3">
      <p className="rounded-xl border border-white/10 bg-white/5 p-4 text-sm leading-relaxed text-slate-300">{diagnosis.summary}</p>
      {diagnosis.issues.map((issue, index) => (
        <article
          key={`${issue.title}-${index}`}
          className={`overflow-hidden rounded-xl border border-l-4 border-white/10 bg-slate-950/50 ${SEVERITY_STYLE[issue.severity].bar}`}
        >
          <button
            type="button"
            onClick={() => setOpen(open === index ? -1 : index)}
            aria-expanded={open === index}
            className="flex w-full items-center gap-3 px-4 py-3.5 text-left transition hover:bg-white/5"
          >
            <span className={`badge shrink-0 uppercase ${SEVERITY_STYLE[issue.severity].badge}`}>{issue.severity}</span>
            <span className="min-w-0 flex-1 text-sm font-semibold text-slate-100">{issue.title || issue.root_cause}</span>
            <span className={`badge shrink-0 ${confidenceColor(issue.confidence)}`}>{issue.confidence}%</span>
            <svg
              viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden="true"
              className={`h-4 w-4 shrink-0 text-slate-500 transition-transform ${open === index ? "rotate-180" : ""}`}
            >
              <path d="m5 8 5 5 5-5" />
            </svg>
          </button>
          {open === index && (
            <div className="border-t border-white/10 px-4 py-5">
              <IssueDetails issue={issue} />
            </div>
          )}
        </article>
      ))}
      {diagnosis.model && <p className="text-xs text-slate-500">Model: {diagnosis.model}</p>}
    </div>
  );
}
