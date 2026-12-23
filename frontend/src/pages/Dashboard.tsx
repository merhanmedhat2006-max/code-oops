import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import Sidebar from "../components/Sidebar";
import HealthGauge from "../components/HealthGauge";
import { api } from "../services/api";
import { HealthData } from "../types";
import { useRepoRef } from "../hooks/useRepoRef";

export default function Dashboard() {
  const ref = useRepoRef();
  const [health, setHealth] = useState<HealthData | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!ref.repo) return;
    api.getHealth(ref).then(setHealth)
      .catch((e) => setError(e instanceof Error ? e.message : "Failed to load health data."));
  }, [ref.mode, ref.owner, ref.repo]);

  return (
    <div className="flex min-h-screen">
      <Sidebar />
      <main className="flex-1 px-8 py-8 max-w-5xl">
        <h1 className="text-2xl font-semibold mb-1">Repository Health</h1>
        <p className="text-slate-400 mb-8">
          {ref.mode === "demo" ? "demo" : ref.owner}/{ref.repo} {health?.is_demo && <span className="text-accent">· Demo Analysis</span>}
        </p>

        {error && <p className="text-red-400">{error}</p>}

        {health && !health.analysis_complete && (
          <div className="mb-6 rounded-lg border border-amber-500/30 bg-amber-500/10 p-4 text-sm text-amber-200">
            <strong>Consistency analysis did not complete.</strong> {health.analysis_message}
            <div className="text-xs text-amber-300/80 mt-1">The repository was still indexed, so repository chat may work. No health score is shown because nothing was actually checked.</div>
          </div>
        )}
        {health && health.warnings.length > 0 && (
          <ul className="mb-6 rounded-lg border border-line bg-panel p-4 text-xs text-slate-400 space-y-1">
            {health.warnings.map((w) => <li key={w}>• {w}</li>)}
          </ul>
        )}

        {health && (
          <div className="grid md:grid-cols-3 gap-6 mb-8">
            <div className="rounded-xl border border-line bg-panel p-6 flex flex-col items-center justify-center">
              <HealthGauge score={health.health_score} />
              <p className="text-[11px] text-slate-500 mt-3 text-center">{health.note}</p>
            </div>

            <div className="rounded-xl border border-line bg-panel p-6 md:col-span-2">
              <h2 className="text-sm text-slate-400 mb-4">Documentation Issues</h2>
              <div className="text-4xl font-bold mb-4">{health.analysis_complete ? health.total_findings : "—"}</div>
              <div className="grid grid-cols-3 gap-4">
                <Stat label="High" value={health.high} color="text-red-400" />
                <Stat label="Medium" value={health.medium} color="text-amber-400" />
                <Stat label="Low" value={health.low} color="text-slate-300" />
              </div>
              {health.documentation_coverage != null && (
                <p className="text-sm text-slate-400 mt-6">
                  Documentation coverage estimate: <span className="text-slate-200">{health.documentation_coverage}%</span>
                </p>
              )}
              {health.last_analysis_time && (
                <p className="text-xs text-slate-500 mt-2">Last analyzed {new Date(health.last_analysis_time).toLocaleString()}</p>
              )}
            </div>
          </div>
        )}

        {health?.index && (
          <div className="rounded-xl border border-line bg-panel p-5 mb-8 text-sm">
            <h2 className="text-sm text-slate-400 mb-2">Local index (ChromaDB)</h2>
            <p className="text-slate-300">
              {health.index.total} chunks · <span className="text-emerald-400">{health.index.reused} reused</span> ·{" "}
              {health.index.embedded} newly embedded · {health.index.deleted} removed
            </p>
            <p className="text-xs text-slate-500 mt-1">Embedded locally with {health.index.embedding_model}. Unchanged content is never re-embedded.</p>
          </div>
        )}

        {health && health.affected_files.length > 0 && (
          <div className="rounded-xl border border-line bg-panel p-6 mb-8">
            <h2 className="text-sm text-slate-400 mb-3">Affected files</h2>
            <ul className="text-sm font-mono space-y-1 text-slate-300">
              {health.affected_files.map((f) => <li key={f}>{f}</li>)}
            </ul>
          </div>
        )}

        <div className="flex gap-4">
          <Link to={`${ref.base}/findings`} className="text-accent underline underline-offset-4 text-sm">View all findings →</Link>
          <Link to={`${ref.base}/chat`} className="text-accent underline underline-offset-4 text-sm">Ask Code Oops →</Link>
        </div>
      </main>
    </div>
  );
}

function Stat({ label, value, color }: { label: string; value: number; color: string }) {
  return (
    <div className="text-center">
      <div className={`text-2xl font-bold ${color}`}>{value}</div>
      <div className="text-xs text-slate-500">{label}</div>
    </div>
  );
}
