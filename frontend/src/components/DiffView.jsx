export default function DiffView({ diff, maxHeight = "60vh" }) {
  if (!diff) return <p className="text-sm text-mute">Tidak ada perbedaan.</p>;
  return (
    <pre className="text-[12px] font-mono rounded-lg border border-line bg-bg overflow-auto" style={{ maxHeight }}>
      {diff.split("\n").map((l, i) => {
        const cls = l.startsWith("+++") || l.startsWith("---") ? "text-mute font-semibold"
          : l.startsWith("@@") ? "text-accent bg-accent-soft/50"
          : l.startsWith("+") ? "bg-accent/10 text-ink" : l.startsWith("-") ? "bg-danger/10 text-ink" : "text-mute";
        return <div key={i} className={`px-3 whitespace-pre ${cls}`}>{l || " "}</div>;
      })}
    </pre>
  );
}
