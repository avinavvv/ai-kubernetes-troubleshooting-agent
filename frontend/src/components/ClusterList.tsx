import type { Cluster } from "@/types";

function HexIcon() {
  return (
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinejoin="round" className="h-5 w-5">
      <path d="M12 3.2 19.6 7.6v8.8L12 20.8 4.4 16.4V7.6z" />
    </svg>
  );
}

export default function ClusterList({
  clusters,
  selected,
  busy,
  onInvestigate,
}: {
  clusters: Cluster[];
  selected: string | null;
  busy: boolean;
  onInvestigate: (cluster: Cluster) => void;
}) {
  // Your current kubectl context comes first.
  const ordered = [...clusters].sort((a, b) => Number(b.current) - Number(a.current));

  return (
    // Scrolls inside the panel when there are many clusters.
    <ul className="scroll-slim grid max-h-[33rem] gap-4 overflow-y-auto p-0.5 sm:grid-cols-2 lg:grid-cols-3">
      {ordered.map((cluster) => {
        const active = selected === cluster.context;
        return (
          <li key={cluster.context} className="min-w-0">
            <button
              type="button"
              disabled={busy}
              onClick={() => onInvestigate(cluster)}
              title={cluster.context}
              className={
                "group flex h-full min-h-[13.5rem] w-full flex-col rounded-2xl border p-4 text-left transition " +
                "focus:outline-none focus-visible:ring-2 focus-visible:ring-cyan-300 disabled:cursor-not-allowed " +
                (active
                  ? "border-cyan-400/70 bg-gradient-to-br from-cyan-500/15 to-indigo-500/15 shadow-lg shadow-cyan-950/50"
                  : "border-white/[0.07] bg-[#071226]/80 hover:-translate-y-0.5 hover:border-cyan-400/40 hover:bg-[#0a1a33] disabled:opacity-50 disabled:hover:translate-y-0")
              }
            >
              <span className="flex w-full items-start justify-between gap-2">
                <span
                  className={
                    "flex h-11 w-11 items-center justify-center rounded-xl transition " +
                    (active
                      ? "bg-gradient-to-br from-sky-500 to-blue-600 text-white shadow-md shadow-blue-900/60"
                      : "bg-white/[0.06] text-slate-400 group-hover:text-cyan-300")
                  }
                  aria-hidden="true"
                >
                  <HexIcon />
                </span>
                <span className="flex flex-col items-end gap-1.5">
                  {cluster.current && <span className="badge bg-emerald-500/10 text-emerald-300 ring-emerald-400/25">current</span>}
                  {active && <span className="badge bg-cyan-500/15 text-cyan-200 ring-cyan-400/30">selected</span>}
                </span>
              </span>

              <span className="mt-4 line-clamp-2 break-all text-sm font-semibold leading-snug text-slate-100">{cluster.name}</span>
              <span className="mt-1 block w-full truncate text-xs text-slate-500">{cluster.context}</span>
              <span className="mt-2 text-[11px] font-medium uppercase tracking-wider text-cyan-300/70">{cluster.type}</span>

              <span className="mt-auto block w-full pt-3">
                <span className="line-clamp-2 break-all font-mono text-[11px] leading-relaxed text-slate-500">
                  {cluster.server || "no server address"}
                </span>
                <span
                  className={
                    "mt-3 flex items-center gap-2 border-t border-white/[0.07] pt-3 text-xs font-semibold " +
                    (active ? "text-cyan-200" : "text-slate-400 group-hover:text-cyan-300")
                  }
                >
                  {busy && active ? (
                    <>
                      <span className="h-3.5 w-3.5 rounded-full border-2 border-cyan-300 border-t-transparent motion-safe:animate-spin" aria-hidden="true" />
                      Investigating...
                    </>
                  ) : (
                    <>
                      Investigate Cluster
                      <span className="transition group-hover:translate-x-1" aria-hidden="true">→</span>
                    </>
                  )}
                </span>
              </span>
            </button>
          </li>
        );
      })}
    </ul>
  );
}
