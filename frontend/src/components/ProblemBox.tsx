import { signOut } from "@/app/actions/auth";
import type { Problem } from "@/types";

const STYLES = {
  error: "border-red-400/30 bg-red-500/10 text-red-200",
  warning: "border-amber-400/30 bg-amber-500/10 text-amber-200",
};

export default function ProblemBox({
  problem,
  tone = "error",
  onRetry,
}: {
  problem: Problem;
  tone?: keyof typeof STYLES;
  onRetry?: () => void;
}) {
  return (
    <div className={`rounded-xl border p-4 text-sm leading-relaxed ${STYLES[tone]}`} role="alert">
      <p className="flex items-center gap-2 font-semibold">
        <svg viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" className="h-4 w-4 shrink-0" aria-hidden="true">
          <path d="M10 3 18 17H2z" />
          <path d="M10 8.5v3.5M10 14.5h.01" />
        </svg>
        {problem.title}
      </p>
      <p className="mt-1">{problem.message}</p>
      {problem.hints.length > 0 && (
        <>
          <p className="mt-2">Please verify:</p>
          <ul className="list-disc pl-5 opacity-90">
            {problem.hints.map((hint) => <li key={hint}>{hint}</li>)}
          </ul>
        </>
      )}
      {problem.code === "auth" ? (
        <form action={signOut} className="mt-3">
          <button className="rounded-lg border border-current px-3 py-1.5 font-medium transition hover:bg-white/10">Sign in again</button>
        </form>
      ) : (
        onRetry && (
          <button type="button" onClick={onRetry} className="mt-3 rounded-lg border border-current px-3 py-1.5 font-medium transition hover:bg-white/10">
            Try again
          </button>
        )
      )}
    </div>
  );
}
