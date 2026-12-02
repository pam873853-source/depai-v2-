import { useEffect, useMemo, useState } from "react";
import { BarChart3, Clock, Coins, Loader2, MessageSquare, RefreshCw, Zap } from "lucide-react";
import { api } from "../services/api";
import { useApp } from "../hooks/useApp";

const fmt = (n) => Number(n || 0).toLocaleString("id-ID");
const usd = (n) => (n == null ? "—" : `$${Number(n).toFixed(Number(n) < 1 ? 4 : 2)}`);
const PURPOSE = {
  chat: "Chat", agent_step: "Chat + tools / Computer Mode", agent: "Computer Mode", playground: "AI Playground", code_studio: "AI Code Studio", github: "GitHub AI",
  title: "Judul otomatis", voice: "Panggilan suara", summary: "Ringkasan", image: "Gambar",
};

function Stat({ icon: Icon, label, value, sub }) {
  return (
    <div className="card p-4">
      <p className="text-xs text-mute flex items-center gap-1.5"><Icon size={13} /> {label}</p>
      <p className="text-xl font-semibold mt-1 tabular-nums">{value}</p>
      {sub && <p className="text-[11px] text-mute mt-0.5">{sub}</p>}
    </div>
  );
}

/** Grafik batang bertumpuk (prompt + completion) per hari, SVG murni. */
function DailyChart({ rows, days }) {
  const [hover, setHover] = useState(null);
  const data = useMemo(() => {
    const map = Object.fromEntries((rows || []).map((r) => [r.day.slice(0, 10), r]));
    const out = [];
    for (let i = days - 1; i >= 0; i--) {
      const d = new Date(); d.setHours(0, 0, 0, 0); d.setDate(d.getDate() - i);
      const k = new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 10);
      const r = map[k] || Object.values(map).find((x) => new Date(x.day).toDateString() === d.toDateString());
      out.push({ k, d, p: Number(r?.prompt_tokens || 0), c: Number(r?.completion_tokens || 0), req: Number(r?.requests || 0), cost: r?.cost_usd });
    }
    return out;
  }, [rows, days]);
  const max = Math.max(1, ...data.map((x) => x.p + x.c));
  const W = 720, H = 200, pad = 28, bw = (W - pad) / data.length;
  return (
    <div className="relative">
      <svg viewBox={`0 0 ${W} ${H + 22}`} className="w-full h-auto" role="img" aria-label="Token per hari">
        {[0, 0.5, 1].map((t) => (
          <g key={t}>
            <line x1={pad} x2={W} y1={H - t * (H - 10)} y2={H - t * (H - 10)} className="stroke-line" strokeDasharray="3 3" />
            <text x={pad - 4} y={H - t * (H - 10) + 3} textAnchor="end" className="fill-mute" fontSize="9">{t ? (max * t >= 10000 ? fmt(Math.round(max * t / 1000)) + "k" : fmt(Math.round(max * t))) : "0"}</text>
          </g>
        ))}
        {data.map((x, i) => {
          const hp = (x.p / max) * (H - 10), hc = (x.c / max) * (H - 10), xx = pad + i * bw + bw * 0.15, w = bw * 0.7;
          return (
            <g key={x.k} onMouseEnter={() => setHover(i)} onMouseLeave={() => setHover(null)} onClick={() => setHover(i)}>
              <rect x={pad + i * bw} y={0} width={bw} height={H} fill="transparent" />
              <rect x={xx} y={H - hp} width={w} height={hp} rx="1.5" className="fill-accent/40" />
              <rect x={xx} y={H - hp - hc} width={w} height={hc} rx="1.5" className="fill-accent" />
              {(data.length <= 14 || i % Math.ceil(data.length / 10) === 0) && (
                <text x={xx + w / 2} y={H + 14} textAnchor="middle" className="fill-mute" fontSize="9">{x.d.getDate()}/{x.d.getMonth() + 1}</text>
              )}
            </g>
          );
        })}
      </svg>
      {hover != null && (
        <div className="absolute top-0 right-0 card px-3 py-2 text-xs shadow pointer-events-none">
          <p className="font-medium">{data[hover].d.toLocaleDateString("id-ID", { weekday: "short", day: "numeric", month: "short" })}</p>
          <p className="text-mute">{fmt(data[hover].req)} permintaan</p>
          <p>Prompt: {fmt(data[hover].p)} · Output: {fmt(data[hover].c)}</p>
          <p className="text-mute">Biaya: {usd(data[hover].cost)}</p>
        </div>
      )}
      <div className="flex gap-4 text-[11px] text-mute mt-1">
        <span className="flex items-center gap-1"><span className="h-2 w-2 rounded-sm bg-accent/40" /> Token prompt</span>
        <span className="flex items-center gap-1"><span className="h-2 w-2 rounded-sm bg-accent" /> Token output</span>
      </div>
    </div>
  );
}

function Bars({ rows, label, total }) {
  if (!rows?.length) return <p className="text-sm text-mute">Belum ada data.</p>;
  const max = Math.max(1, ...rows.map((r) => Number(r.tokens || 0)));
  return (
    <div className="space-y-2">
      {rows.map((r) => (
        <div key={label(r)}>
          <div className="flex justify-between gap-2 text-xs">
            <span className="truncate font-mono">{label(r)}</span>
            <span className="text-mute tabular-nums shrink-0">{fmt(r.requests)} req · {fmt(r.tokens)} tok · {usd(r.cost_usd)}</span>
          </div>
          <div className="h-1.5 rounded-full bg-panel mt-1 overflow-hidden">
            <div className="h-full bg-accent rounded-full" style={{ width: `${(Number(r.tokens || 0) / max) * 100}%` }} />
          </div>
          {total > 0 && <p className="text-[10px] text-mute text-right">{((Number(r.tokens || 0) / total) * 100).toFixed(1)}%</p>}
        </div>
      ))}
    </div>
  );
}

export default function UsagePage() {
  const { toast } = useApp();
  const [days, setDays] = useState(30);
  const [d, setD] = useState(null);
  const [loading, setLoading] = useState(false);
  const load = () => {
    setLoading(true);
    api.get(`/api/settings/usage?days=${days}`).then(setD).catch((e) => toast(e.message, "error")).finally(() => setLoading(false));
  };
  useEffect(load, [days]);

  const p = d?.period, t = d?.totals, cr = d?.openrouter_credits;
  const ptotal = Number(p?.total_tokens || 0);
  return (
    <div className="h-full overflow-y-auto">
      <div className="max-w-5xl mx-auto px-4 py-6 space-y-5">
        <div className="flex flex-wrap items-end justify-between gap-3">
          <div>
            <h1 className="text-2xl font-semibold tracking-tight flex items-center gap-2"><BarChart3 size={22} /> Usage Statistics</h1>
            <p className="text-sm text-mute mt-1">Data nyata dari setiap permintaan AI kamu (token, biaya, model, fitur) yang tercatat di server.</p>
          </div>
          <div className="flex items-center gap-1">
            {[7, 30, 90].map((n) => <button key={n} onClick={() => setDays(n)} className={`h-8 px-3 rounded-full text-xs ${days === n ? "bg-ink text-bg" : "text-mute hover:bg-panel"}`}>{n} hari</button>)}
            <button className="icon-btn h-8 w-8" onClick={load} aria-label="Muat ulang">{loading ? <Loader2 size={14} className="animate-spin" /> : <RefreshCw size={14} />}</button>
          </div>
        </div>
        {!d ? <div className="py-16 grid place-items-center"><Loader2 className="animate-spin text-mute" /></div> : (
          <>
            <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
              <Stat icon={MessageSquare} label={`Permintaan (${days} hari)`} value={fmt(p.requests)} sub={`${fmt(p.conversations)} percakapan · total ${fmt(t.requests)}`} />
              <Stat icon={Zap} label="Token" value={fmt(p.total_tokens)} sub={`prompt ${fmt(p.prompt_tokens)} · output ${fmt(p.completion_tokens)}`} />
              <Stat icon={Coins} label="Biaya" value={usd(p.cost_usd)} sub={`sepanjang waktu ${usd(t.cost_usd)}`} />
              <Stat icon={Clock} label="Rata-rata latensi" value={p.avg_latency_ms ? `${(p.avg_latency_ms / 1000).toFixed(1)} dtk` : "—"} sub="waktu respons model" />
            </div>
            {cr && (
              <div className="card p-4">
                <div className="flex justify-between text-sm"><span className="font-medium">Kredit OpenRouter</span>
                  <span className="tabular-nums text-mute">terpakai {usd(cr.total_usage)} dari {usd(cr.total_credits)}</span></div>
                <div className="h-2 rounded-full bg-panel mt-2 overflow-hidden">
                  <div className="h-full bg-accent" style={{ width: `${Math.min(100, (Number(cr.total_usage || 0) / Math.max(0.0001, Number(cr.total_credits || 0))) * 100)}%` }} />
                </div>
                <p className="text-xs text-mute mt-1.5">Sisa: {usd(Math.max(0, Number(cr.total_credits || 0) - Number(cr.total_usage || 0)))} · langsung dari API OpenRouter</p>
              </div>
            )}
            <div className="card p-4">
              <h2 className="text-sm font-medium mb-3">Token per hari</h2>
              <DailyChart rows={d.daily} days={days} />
            </div>
            <div className="grid lg:grid-cols-2 gap-3">
              <div className="card p-4"><h2 className="text-sm font-medium mb-3">Per fitur</h2>
                <Bars rows={d.by_purpose} total={ptotal} label={(r) => PURPOSE[r.purpose] || r.purpose || "lainnya"} /></div>
              <div className="card p-4"><h2 className="text-sm font-medium mb-3">Per model</h2>
                <Bars rows={d.by_model} total={ptotal} label={(r) => r.model_id || "—"} /></div>
            </div>
            <div className="card p-4">
              <h2 className="text-sm font-medium mb-3">Aktivitas terbaru</h2>
              {!d.recent?.length ? <p className="text-sm text-mute">Belum ada aktivitas.</p> : (
                <div className="overflow-x-auto">
                  <table className="w-full text-xs">
                    <thead className="text-mute text-left"><tr><th className="py-1.5 pr-3 font-normal">Waktu</th><th className="pr-3 font-normal">Fitur</th><th className="pr-3 font-normal">Model</th><th className="pr-3 font-normal text-right">Token</th><th className="pr-3 font-normal text-right">Biaya</th><th className="font-normal text-right">Latensi</th></tr></thead>
                    <tbody>
                      {d.recent.map((r, i) => (
                        <tr key={i} className="border-t border-line">
                          <td className="py-1.5 pr-3 whitespace-nowrap">{new Date(r.created_at).toLocaleString("id-ID", { dateStyle: "short", timeStyle: "short" })}</td>
                          <td className="pr-3 whitespace-nowrap">{PURPOSE[r.purpose] || r.purpose || r.mode}</td>
                          <td className="pr-3 font-mono truncate max-w-[200px]">{r.model_id}</td>
                          <td className="pr-3 text-right tabular-nums">{fmt(r.total_tokens)}</td>
                          <td className="pr-3 text-right tabular-nums">{usd(r.cost_usd)}</td>
                          <td className="text-right tabular-nums">{r.latency_ms ? `${(r.latency_ms / 1000).toFixed(1)}s` : "—"}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          </>
        )}
      </div>
    </div>
  );
}
