import { Evidence } from "../types";

export default function EvidenceBlock({ label, evidence }: { label: string; evidence?: Evidence | null }) {
  if (!evidence) {
    return (
      <div className="rounded-lg border border-dashed border-line p-3 text-xs text-slate-500">
        {label}: none found
      </div>
    );
  }
  return (
    <div className="rounded-lg border border-line bg-black/30 p-3">
      <div className="flex items-center justify-between mb-2">
        <span className="text-[11px] uppercase tracking-wide text-slate-400">{label}</span>
        <span className="text-xs text-accent font-mono">
          {evidence.file}
          {evidence.start_line ? `:${evidence.start_line}-${evidence.end_line}` : ""}
        </span>
      </div>
      {evidence.section && <div className="text-xs text-slate-400 mb-1">Section: {evidence.section}</div>}
      {evidence.symbol && <div className="text-xs text-slate-400 mb-1">Symbol: <span className="font-mono">{evidence.symbol}</span></div>}
      {evidence.snippet && (
        <pre className="text-xs bg-black/40 rounded p-2 overflow-x-auto text-slate-200 whitespace-pre-wrap">
          {evidence.snippet}
        </pre>
      )}
    </div>
  );
}
