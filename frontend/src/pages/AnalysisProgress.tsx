import { useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { useRepoRef } from "../hooks/useRepoRef";
import { api } from "../services/api";

const STEP_LABELS: [string, string][] = [
  ["repository_connected", "Repository connected"],
  ["reading_files", "Reading files"],
  ["detecting_documentation", "Detecting documentation"],
  ["indexing_code", "Indexing code"],
  ["indexing_documentation", "Indexing documentation"],
  ["reading_history", "Reading repository history"],
  ["building_knowledge", "Building project knowledge"],
  ["checking_consistency", "Checking documentation consistency"],
];

export default function AnalysisProgress() {
  const ref = useRepoRef();
  const navigate = useNavigate();
  const [steps, setSteps] = useState<Record<string, boolean>>({});
  const [status, setStatus] = useState<"in_progress" | "complete" | "error">("in_progress");
  const [error, setError] = useState<string | null>(null);
  const started = useRef(false);

  useEffect(() => {
    if (started.current || !ref.repo) return;
    started.current = true;

    (async () => {
      try {
        await api.analyzeRepository(ref);
      } catch (e) {
        setStatus("error");
        setError(e instanceof Error ? e.message : "Failed to start analysis.");
        return;
      }

      const poll = async () => {
        try {
          const data = await api.getAnalysisStatus(ref);
          setSteps(data.steps);
          setStatus(data.status);
          if (data.status === "error") {
            setError(data.error || "Analysis failed.");
            return;
          }
          if (data.status === "complete") {
            setTimeout(() => navigate(`${ref.base}/dashboard`), 600);
            return;
          }
          setTimeout(poll, 1200);
        } catch (e) {
          setStatus("error");
          setError(e instanceof Error ? e.message : "Lost connection while polling analysis status.");
        }
      };
      poll();
    })();
  }, [ref.mode, ref.owner, ref.repo]);

  return (
    <div className="min-h-screen flex items-center justify-center px-6">
      <div className="max-w-md w-full">
        <h1 className="text-xl font-semibold mb-1">Analyzing repository...</h1>
        <p className="text-slate-500 text-sm mb-6">{ref.mode === "demo" ? "demo/" : `${ref.owner}/`}{ref.repo}{ref.mode === "demo" && <span className="text-accent"> · Demo</span>}</p>

        <ul className="space-y-3">
          {STEP_LABELS.map(([key, label]) => {
            const done = !!steps[key];
            return (
              <li key={key} className="flex items-center gap-3 text-sm">
                <span
                  className={`w-5 h-5 rounded-full flex items-center justify-center text-xs shrink-0 ${
                    done ? "bg-emerald-500/20 text-emerald-400" : "bg-white/5 text-slate-600"
                  }`}
                >
                  {done ? "✓" : "·"}
                </span>
                <span className={done ? "text-slate-200" : "text-slate-500"}>{label}</span>
              </li>
            );
          })}
        </ul>

        {status === "error" && (
          <div className="mt-6 rounded-lg border border-red-500/30 bg-red-500/10 p-4 text-sm text-red-300">
            <p>{error}</p>
            <button onClick={() => navigate(ref.mode === "demo" ? "/demo" : "/repositories")}
                    className="mt-3 text-xs underline underline-offset-4 text-red-200">Back to repositories</button>
          </div>
        )}
        {status === "complete" && <p className="mt-6 text-emerald-400 text-sm">Analysis complete.</p>}
      </div>
    </div>
  );
}
