import { useEffect, useState } from "react";
import { useRepoRef } from "../hooks/useRepoRef";
import Sidebar from "../components/Sidebar";
import FindingCard from "../components/FindingCard";
import { api } from "../services/api";
import { Finding } from "../types";

const SEVERITIES = ["All", "High", "Medium", "Low"];

export default function Findings() {
  const ref = useRepoRef();
  const [findings, setFindings] = useState<Finding[]>([]);
  const [filter, setFilter] = useState("All");
  const [error, setError] = useState<string | null>(null);
  const [note, setNote] = useState<string | null>(null);

  useEffect(() => {
    if (!ref.repo) return;
    api
      .getFindings(ref)
      .then((data) => { setFindings(data.findings); setNote(data.analysis?.message || null); })
      .catch((e) => setError(e instanceof Error ? e.message : "Failed to load findings."));
  }, [ref.mode, ref.owner, ref.repo]);

  const visible = filter === "All" ? findings : findings.filter((f) => f.severity === filter);

  return (
    <div className="flex min-h-screen">
      <Sidebar />
      <main className="flex-1 px-8 py-8 max-w-4xl">
        <h1 className="text-2xl font-semibold mb-1">Documentation Findings</h1>
        <p className="text-slate-400 mb-6">
          {ref.mode === "demo" ? "demo" : ref.owner}/{ref.repo}
        </p>

        <div className="flex gap-2 mb-6">
          {SEVERITIES.map((s) => (
            <button
              key={s}
              onClick={() => setFilter(s)}
              className={`text-xs px-3 py-1.5 rounded-full border transition-colors ${
                filter === s ? "bg-accent/20 border-accent text-accent" : "border-line text-slate-400 hover:bg-white/5"
              }`}
            >
              {s}
            </button>
          ))}
        </div>

        {error && <p className="text-red-400">{error}</p>}

        {!error && visible.length === 0 && (
          <p className="text-slate-500">{note || "No findings match this filter — nothing to show here."}</p>
        )}

        <div className="space-y-4">
          {visible.map((f, i) => (
            <FindingCard key={i} finding={f} />
          ))}
        </div>
      </main>
    </div>
  );
}
