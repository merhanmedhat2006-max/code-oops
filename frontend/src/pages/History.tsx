import { useEffect, useState } from "react";
import { useRepoRef } from "../hooks/useRepoRef";
import Sidebar from "../components/Sidebar";
import { api } from "../services/api";
import { HistoryEvent } from "../types";

export default function History() {
  const ref = useRepoRef();
  const [events, setEvents] = useState<HistoryEvent[]>([]);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!ref.repo) return;
    api
      .getHistory(ref)
      .then((data) => setEvents(data.events))
      .catch((e) => setError(e instanceof Error ? e.message : "Failed to load history."));
  }, [ref.mode, ref.owner, ref.repo]);

  return (
    <div className="flex min-h-screen">
      <Sidebar />
      <main className="flex-1 px-8 py-8 max-w-3xl">
        <h1 className="text-2xl font-semibold mb-1">Project History</h1>
        <p className="text-slate-400 mb-6">Notable changes reasoned from real commits, issues, and pull requests. A reason is shown only when the history states it.</p>

        {error && <p className="text-red-400">{error}</p>}
        {!error && events.length === 0 && (
          <p className="text-slate-500">No notable historical changes were detected yet.</p>
        )}

        <div className="space-y-4">
          {events.map((ev, i) => (
            <div key={i} className="rounded-xl border border-line bg-panel p-5">
              <div className="text-xs uppercase tracking-wide text-accent mb-1">{ev.title}</div>
              <h3 className="font-semibold mb-2">{ev.what_changed}</h3>
              <div className="flex flex-wrap gap-3 text-xs text-slate-500 mb-3">
                {ev.commit_sha && <span>Commit: {ev.commit_sha}</span>}
                {ev.related_pr && <span>PR: {ev.related_pr}</span>}
                {ev.related_issue && <span>Issue: {ev.related_issue}</span>}
                {ev.when && <span>{ev.when}</span>}
              </div>
              <p className="text-sm text-slate-300 mb-1">{ev.why}</p>
              {ev.why_evidence && <p className="text-xs text-slate-500 italic mb-3">“{ev.why_evidence}”</p>}
              {ev.sources && ev.sources.length > 0 && <p className="text-xs text-slate-500 mb-2">Sources: {ev.sources.join(", ")}</p>}
              {ev.files_changed.length > 0 && (
                <div className="text-xs font-mono text-slate-500">
                  Files: {ev.files_changed.join(", ")}
                </div>
              )}
            </div>
          ))}
        </div>
      </main>
    </div>
  );
}
