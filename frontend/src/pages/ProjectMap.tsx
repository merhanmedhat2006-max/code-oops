import { useEffect, useState } from "react";
import { useRepoRef } from "../hooks/useRepoRef";
import Sidebar from "../components/Sidebar";
import { api } from "../services/api";

type MapNode = Record<string, any> | string[] | null;

function TreeNode({ name, node, depth }: { name: string; node: MapNode; depth: number }) {
  const pad = { paddingLeft: `${depth * 16}px` };

  if (node === null) {
    return (
      <div style={pad} className="text-sm text-slate-300 py-0.5 font-mono">
        {name}
      </div>
    );
  }

  if (Array.isArray(node)) {
    return (
      <div>
        <div style={pad} className="text-sm text-accent py-0.5 font-mono">{name}</div>
        {node.map((f) => (
          <div key={f} style={{ paddingLeft: `${(depth + 1) * 16}px` }} className="text-sm text-slate-300 py-0.5 font-mono">
            {f}
          </div>
        ))}
      </div>
    );
  }

  // dict node: may contain __files__ plus nested directories
  const files: string[] = node.__files__ || [];
  const dirs = Object.keys(node).filter((k) => k !== "__files__");

  return (
    <div>
      {depth > 0 && <div style={pad} className="text-sm text-accent py-0.5 font-mono">{name}</div>}
      {files.map((f) => (
        <div key={f} style={{ paddingLeft: `${(depth + 1) * 16}px` }} className="text-sm text-slate-300 py-0.5 font-mono">
          {f}
        </div>
      ))}
      {dirs.map((d) => (
        <TreeNode key={d} name={d} node={node[d]} depth={depth + 1} />
      ))}
    </div>
  );
}

export default function ProjectMap() {
  const ref = useRepoRef();
  const [map, setMap] = useState<Record<string, any> | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!ref.repo) return;
    api
      .getProjectMap(ref)
      .then((data) => setMap(data.map))
      .catch((e) => setError(e instanceof Error ? e.message : "Failed to load project map."));
  }, [ref.mode, ref.owner, ref.repo]);

  return (
    <div className="flex min-h-screen">
      <Sidebar />
      <main className="flex-1 px-8 py-8 max-w-3xl">
        <h1 className="text-2xl font-semibold mb-1">Project Map</h1>
        <p className="text-slate-400 mb-6">A repository-evidence-based file layout for {ref.mode === "demo" ? "demo" : ref.owner}/{ref.repo} (indexed files only).</p>

        {error && <p className="text-red-400">{error}</p>}

        {map && (
          <div className="rounded-xl border border-line bg-panel p-6 overflow-x-auto">
            <TreeNode name="/" node={map} depth={0} />
          </div>
        )}
      </main>
    </div>
  );
}
