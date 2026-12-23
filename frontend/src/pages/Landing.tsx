import { useNavigate } from "react-router-dom";
import { api } from "../services/api";

export default function Landing() {
  const navigate = useNavigate();

  return (
    <div className="min-h-screen">
      <header className="max-w-6xl mx-auto px-6 py-6 flex items-center justify-between">
        <span className="text-lg font-semibold tracking-tight">
          Code <span className="text-accent">Oops</span>
        </span>
        <button
          onClick={() => (window.location.href = api.githubLoginUrl())}
          className="text-sm px-4 py-2 rounded-lg border border-line hover:bg-white/5 transition-colors"
        >
          Continue with GitHub
        </button>
      </header>

      <main className="max-w-4xl mx-auto px-6 pt-20 pb-24 text-center">
        <h1 className="text-5xl font-bold tracking-tight mb-4">Code Oops</h1>
        <p className="text-2xl text-slate-300 mb-2">Your code changed.</p>
        <p className="text-2xl text-slate-300 mb-8">Did your docs get the memo?</p>
        <p className="text-slate-400 max-w-xl mx-auto mb-10">
          Code Oops connects to your GitHub repository, understands your codebase and documentation, and finds
          where they no longer agree.
        </p>
        <div className="flex items-center justify-center gap-4">
          <button
            onClick={() => (window.location.href = api.githubLoginUrl())}
            className="px-6 py-3 rounded-lg bg-accent hover:bg-accent/90 transition-colors font-medium"
          >
            Continue with GitHub
          </button>
          <button
            onClick={() => navigate("/demo")}
            className="px-6 py-3 rounded-lg border border-line hover:bg-white/5 transition-colors font-medium"
          >
            Try Demo
          </button>
        </div>
        <a href="#how-it-works" className="block mt-6 text-sm text-slate-400 underline underline-offset-4">
          See how it works
        </a>
      </main>

      <section id="how-it-works" className="max-w-5xl mx-auto px-6 pb-24 grid md:grid-cols-3 gap-6">
        <FeatureCard
          title="Detect"
          body="Find possible inconsistencies between code and documentation."
        />
        <FeatureCard title="Understand" body="Use RAG to answer questions using the actual repository." />
        <FeatureCard title="Explain" body="Use GitHub history to understand when and why things changed." />
      </section>
    </div>
  );
}

function FeatureCard({ title, body }: { title: string; body: string }) {
  return (
    <div className="rounded-xl border border-line bg-panel p-6 text-left">
      <h3 className="font-semibold mb-2">{title}</h3>
      <p className="text-sm text-slate-400">{body}</p>
    </div>
  );
}
