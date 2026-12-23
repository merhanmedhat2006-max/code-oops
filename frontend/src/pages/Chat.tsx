import { useState, useRef, useEffect } from "react";
import Sidebar from "../components/Sidebar";
import { api } from "../services/api";
import { ChatMessage, ChatSource } from "../types";
import { useRepoRef } from "../hooks/useRepoRef";

const SUGGESTIONS = [
  "How does authentication work?",
  "Where is the payment logic?",
  "Why was OTP added?",
  "What database does this project use?",
];

function sourceLabel(s: ChatSource) {
  const lines = s.start_line ? `:${s.start_line}${s.end_line && s.end_line !== s.start_line ? `-${s.end_line}` : ""}` : "";
  return `${s.file}${lines}${s.symbol ? ` (${s.symbol})` : ""}`;
}

export default function Chat() {
  const ref = useRepoRef();
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const bottomRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages]);

  async function send(question: string) {
    if (!question.trim() || !ref.repo || loading) return;
    const prior = messages;
    setMessages((m) => [...m, { role: "user", content: question }]);
    setInput("");
    setLoading(true);
    setError(null);
    try {
      const res = await api.ask(ref, question, prior);
      setMessages((m) => [...m, { role: "assistant", content: res.answer, sources: res.sources, status: res.status }]);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to get an answer.");
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="flex min-h-screen">
      <Sidebar />
      <main className="flex-1 px-8 py-8 max-w-3xl flex flex-col">
        <h1 className="text-2xl font-semibold mb-1">Ask Code Oops {ref.mode === "demo" && <span className="text-sm text-accent">· Demo</span>}</h1>
        <p className="text-slate-400 mb-6">
          Limited to questions about this repository. Answers come only from retrieved code, docs, commits, PRs and issues, with sources.
        </p>

        {messages.length === 0 && (
          <div className="flex flex-wrap gap-2 mb-6">
            {SUGGESTIONS.map((s) => (
              <button key={s} onClick={() => send(s)}
                className="text-xs px-3 py-1.5 rounded-full border border-line text-slate-400 hover:bg-white/5">
                {s}
              </button>
            ))}
          </div>
        )}

        <div className="flex-1 space-y-4 mb-6">
          {messages.map((m, i) => {
            const muted = m.status === "out_of_scope" || m.status === "insufficient_evidence" || m.status === "history_unavailable";
            return (
              <div key={i} className={m.role === "user" ? "text-right" : ""}>
                <div className={`inline-block max-w-[85%] text-left rounded-xl px-4 py-3 text-sm ${
                    m.role === "user" ? "bg-accent/20 text-slate-100"
                      : muted ? "bg-panel border border-dashed border-line text-slate-400"
                      : "bg-panel border border-line text-slate-200"}`}>
                  <p className="whitespace-pre-wrap">{m.content}</p>
                  {m.sources && m.sources.length > 0 && (
                    <div className="mt-2 pt-2 border-t border-line/60 text-xs text-slate-400">
                      Sources:
                      <ul className="mt-1 space-y-1 font-mono">
                        {m.sources.map((s, k) => (
                          <li key={`${s.file}-${k}`}>
                            • {sourceLabel(s)} <span className="text-slate-600">[{s.type.replace("_", " ")}]</span>
                            {s.snippet && <div className="text-slate-500 whitespace-pre-wrap pl-3 font-normal">“{s.snippet}”</div>}
                          </li>
                        ))}
                      </ul>
                    </div>
                  )}
                </div>
              </div>
            );
          })}
          {loading && <p className="text-slate-500 text-sm">Searching the repository…</p>}
          {error && <p className="text-red-400 text-sm">{error}</p>}
          <div ref={bottomRef} />
        </div>

        <form onSubmit={(e) => { e.preventDefault(); send(input); }} className="flex gap-2">
          <input value={input} onChange={(e) => setInput(e.target.value)} maxLength={800}
            placeholder="Ask about this repository..."
            className="flex-1 px-4 py-2.5 rounded-lg bg-panel border border-line focus:outline-none focus:border-accent text-sm" />
          <button type="submit" disabled={loading}
            className="px-4 py-2.5 rounded-lg bg-accent hover:bg-accent/90 transition-colors text-sm disabled:opacity-50">
            Ask
          </button>
        </form>
      </main>
    </div>
  );
}
