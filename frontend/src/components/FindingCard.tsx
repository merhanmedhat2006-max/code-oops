import { Finding } from "../types";
import EvidenceBlock from "./EvidenceBlock";

const severityStyles: Record<string, string> = {
  High: "bg-red-500/15 text-red-400 border-red-500/30",
  Medium: "bg-amber-500/15 text-amber-400 border-amber-500/30",
  Low: "bg-slate-500/15 text-slate-300 border-slate-500/30",
};

export default function FindingCard({ finding }: { finding: Finding }) {
  const confident = finding.confidence >= 0.85;
  return (
    <div className="rounded-xl border border-line bg-panel p-5">
      <div className="flex flex-wrap items-center gap-2 mb-3">
        <span className={`text-xs px-2 py-0.5 rounded-full border ${severityStyles[finding.severity]}`}>
          {finding.severity}
        </span>
        <span className="text-xs px-2 py-0.5 rounded-full border border-line text-slate-400">
          {finding.type.replaceAll("_", " ")}
        </span>
        <span className="text-xs text-slate-500 ml-auto">confidence {(finding.confidence * 100).toFixed(0)}%</span>
      </div>
      <h3 className="text-base font-semibold mb-1">
        {!confident && <span className="text-slate-400 font-normal">Possible mismatch — </span>}
        {finding.title}
      </h3>
      <p className="text-sm text-slate-300 mb-4">{finding.explanation}</p>
      <div className="grid md:grid-cols-2 gap-3 mb-4">
        <EvidenceBlock label="Documentation evidence" evidence={finding.documentation_evidence} />
        <EvidenceBlock label="Code evidence" evidence={finding.code_evidence} />
      </div>
      {finding.suggested_update && (
        <div>
          <div className="text-[11px] uppercase tracking-wide text-slate-400 mb-1">Suggested documentation update</div>
          <pre className="text-xs bg-emerald-500/5 border border-emerald-500/20 rounded p-2 overflow-x-auto text-emerald-300 whitespace-pre-wrap">
            {finding.suggested_update}
          </pre>
        </div>
      )}
    </div>
  );
}
