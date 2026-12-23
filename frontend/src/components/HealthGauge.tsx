export default function HealthGauge({ score }: { score: number | null }) {
  const known = score !== null;
  const value = score ?? 0;
  const color = !known ? "#475569" : value >= 80 ? "#4ade80" : value >= 50 ? "#fbbf24" : "#f87171";
  const circumference = 2 * Math.PI * 54;
  const offset = circumference - (value / 100) * circumference;

  return (
    <div className="relative w-36 h-36">
      <svg viewBox="0 0 120 120" className="w-full h-full -rotate-90">
        <circle cx="60" cy="60" r="54" fill="none" stroke="#252a36" strokeWidth="10" />
        {known && (
          <circle cx="60" cy="60" r="54" fill="none" stroke={color} strokeWidth="10" strokeLinecap="round"
                  strokeDasharray={circumference} strokeDashoffset={offset} />
        )}
      </svg>
      <div className="absolute inset-0 flex flex-col items-center justify-center">
        <span className="text-3xl font-bold">{known ? `${value}%` : "—"}</span>
        <span className="text-[10px] text-slate-400 uppercase tracking-wide">{known ? "Health" : "Not checked"}</span>
      </div>
    </div>
  );
}
