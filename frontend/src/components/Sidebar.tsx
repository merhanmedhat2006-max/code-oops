import { NavLink } from "react-router-dom";
import { useRepoRef } from "../hooks/useRepoRef";

const links = [
  { to: "dashboard", label: "Dashboard" },
  { to: "findings", label: "Findings" },
  { to: "map", label: "Project Map" },
  { to: "history", label: "History" },
  { to: "chat", label: "Ask Code Oops" },
];

export default function Sidebar() {
  const ref = useRepoRef();

  return (
    <aside className="w-56 shrink-0 border-r border-line bg-panel min-h-screen flex flex-col">
      <div className="px-5 py-5 border-b border-line">
        <span className="text-lg font-semibold tracking-tight">
          Code <span className="text-accent">Oops</span>
        </span>
      </div>
      <nav className="flex-1 px-3 py-4 space-y-1">
        {links.map((l) => (
          <NavLink
            key={l.to}
            to={`${ref.base}/${l.to}`}
            className={({ isActive }) =>
              `block px-3 py-2 rounded-lg text-sm transition-colors ${
                isActive ? "bg-accent/15 text-accent font-medium" : "text-slate-300 hover:bg-white/5"
              }`
            }
          >
            {l.label}
          </NavLink>
        ))}
      </nav>
      <div className="px-4 py-4 border-t border-line text-xs text-slate-400">
        <div className="uppercase tracking-wide text-[10px] text-slate-500 mb-1">Repository</div>
        <div className="text-slate-200 truncate">{ref.repo}</div>
        {ref.mode === "demo" && <div className="mt-2 inline-block text-[10px] px-2 py-0.5 rounded-full border border-accent/40 text-accent">DEMO DATA</div>}
      </div>
    </aside>
  );
}
