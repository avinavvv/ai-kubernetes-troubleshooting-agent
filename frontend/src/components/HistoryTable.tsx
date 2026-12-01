import type { InvestigationRecord } from "@/types";

const STATUS_STYLE: Record<InvestigationRecord["status"], string> = {
  running: "bg-sky-500/10 text-sky-300 ring-sky-400/30",
  completed: "bg-emerald-500/10 text-emerald-300 ring-emerald-400/30",
  failed: "bg-red-500/10 text-red-300 ring-red-400/30",
};

export default function HistoryTable({ rows, loading, error }: { rows: InvestigationRecord[]; loading: boolean; error: string | null }) {
  if (loading) return <p className="animate-pulse text-sm text-slate-400">Loading history...</p>;
  if (error) return <p className="text-sm text-red-300">Could not load history: {error}</p>;
  if (rows.length === 0) return <p className="rounded-xl border border-dashed border-white/15 py-6 text-center text-sm text-slate-400">No investigations yet.</p>;

  return (
    <div className="overflow-x-auto rounded-xl border border-white/10">
      <table className="w-full text-left text-sm">
        <thead className="bg-white/5 text-[11px] uppercase tracking-[0.12em] text-slate-400">
          <tr>
            <th className="py-3 pl-4 pr-4 font-medium">When</th>
            <th className="py-3 pr-4 font-medium">Root cause</th>
            <th className="py-3 pr-4 font-medium">Cluster</th>
            <th className="py-3 pr-4 font-medium">Namespace</th>
            <th className="py-3 pr-4 font-medium">Confidence</th>
            <th className="py-3 pr-4 font-medium">Status</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-white/5">
          {rows.map((row) => (
            <tr key={row.id} className="align-top transition hover:bg-white/5">
              <td className="whitespace-nowrap py-3 pl-4 pr-4 text-xs text-slate-400">{new Date(row.created_at).toLocaleString()}</td>
              <td className="min-w-[12rem] py-3 pr-4 font-medium text-slate-100">
                {row.title || row.root_cause || (row.status === "running" ? "Investigating..." : row.error || "-")}
                {row.issue_count && row.issue_count > 1 ? (
                  <span className="ml-1.5 whitespace-nowrap text-xs font-normal text-slate-500">+{row.issue_count - 1} more</span>
                ) : null}
              </td>
              <td className="max-w-[10rem] truncate py-3 pr-4 font-mono text-xs text-slate-400" title={row.cluster ?? undefined}>
                {row.cluster ? row.cluster.split("cluster/").pop() : "-"}
              </td>
              <td className="py-3 pr-4 text-slate-400">{row.namespace}</td>
              <td className="py-3 pr-4 text-slate-300">{row.confidence != null ? `${row.confidence}%` : "-"}</td>
              <td className="py-3 pr-4">
                <span className={`badge ${STATUS_STYLE[row.status]}`}>{row.status}</span>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
