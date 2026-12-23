import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api, ApiError } from "../services/api";
import { Repository } from "../types";

export default function Repositories({ demo = false }: { demo?: boolean }) {
  const isDemo = demo;
  const navigate = useNavigate();

  const [repos, setRepos] = useState<Repository[]>([]);
  const [search, setSearch] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    (async () => {
      setLoading(true);
      setError(null);
      try {
        const data = isDemo ? await api.listDemoRepositories() : await api.listRepositories();
        setRepos(data.repositories);
      } catch (e) {
        if (e instanceof ApiError && e.status === 401) {
          navigate("/");
          return;
        }
        setError(e instanceof Error ? e.message : "Failed to load repositories.");
      } finally {
        setLoading(false);
      }
    })();
  }, [isDemo]);

  const filtered = repos.filter((r) => r.name.toLowerCase().includes(search.toLowerCase()));

  function analyze(repo: Repository) {
    navigate(isDemo ? `/demo/repo/${repo.name}/analyzing` : `/repo/${repo.owner}/${repo.name}/analyzing`);
  }

  return (
    <div className="min-h-screen max-w-5xl mx-auto px-6 py-10">
      <h1 className="text-2xl font-semibold mb-1">Choose a repository</h1>
      <p className="text-slate-400 mb-6">
        {isDemo ? "DEMO: browsing the bundled sample repository (static data, no GitHub or API keys involved)." : "Select a repository to analyze. Indexing runs locally; Gemini is only used for the analysis itself."}
      </p>

      {!isDemo && (
        <input
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          placeholder="Search repositories..."
          className="w-full mb-6 px-4 py-2.5 rounded-lg bg-panel border border-line focus:outline-none focus:border-accent text-sm"
        />
      )}

      {loading && <p className="text-slate-400">Loading repositories...</p>}
      {error && <p className="text-red-400">{error}</p>}

      <div className="grid md:grid-cols-2 gap-4">
        {filtered.map((repo) => (
          <div key={repo.full_name} className="rounded-xl border border-line bg-panel p-5 flex flex-col">
            <div className="flex items-start justify-between mb-2">
              <div>
                <h3 className="font-semibold">{repo.name}</h3>
                <p className="text-xs text-slate-500">{repo.owner}</p>
              </div>
              <span className={`text-[10px] px-2 py-0.5 rounded-full border ${repo.private ? "border-amber-500/30 text-amber-400" : "border-slate-500/30 text-slate-400"}`}>
                {repo.private ? "Private" : "Public"}
              </span>
            </div>
            <p className="text-sm text-slate-400 flex-1 mb-4">{repo.description || "No description."}</p>
            <div className="flex items-center justify-between">
              <span className="text-xs text-slate-500">
                {repo.language || "Unknown"} · updated {new Date(repo.updated_at).toLocaleDateString()}
              </span>
              <button
                onClick={() => analyze(repo)}
                className="text-sm px-3 py-1.5 rounded-lg bg-accent hover:bg-accent/90 transition-colors"
              >
                Analyze
              </button>
            </div>
          </div>
        ))}
      </div>

      {!loading && filtered.length === 0 && !error && (
        <p className="text-slate-500 mt-10 text-center">No repositories found.</p>
      )}
    </div>
  );
}
