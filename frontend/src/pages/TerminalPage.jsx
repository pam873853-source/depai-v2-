import { useEffect, useState } from "react";
import { SquareTerminal } from "lucide-react";
import { api } from "../services/api";
import RealTerminal from "../components/RealTerminal";

/** Terminal AI real-time: shell sungguhan di server + asisten AI yang membaca output nyata. */
export default function TerminalPage() {
  const [projects, setProjects] = useState([]);
  const [pid, setPid] = useState(() => localStorage.getItem("depai.terminal.project") || "");
  useEffect(() => { api.get("/api/projects").then((d) => setProjects((d.items || []).filter((p) => p.description !== "depai:terminal"))).catch(() => {}); }, []);
  const choose = (v) => { setPid(v); localStorage.setItem("depai.terminal.project", v); };
  return (
    <div className="h-full flex flex-col p-3 sm:p-5 gap-3 min-h-0">
      <div className="flex flex-wrap items-center gap-3">
        <SquareTerminal size={20} className="text-accent" />
        <div className="min-w-0">
          <h1 className="text-lg font-semibold leading-tight">Terminal AI</h1>
          <p className="text-xs text-mute">Shell bash sungguhan di server — output tampil langsung saat perintah berjalan. Bukan simulasi.</p>
        </div>
        <label className="ml-auto flex items-center gap-2 text-xs text-mute">
          Folder kerja
          <select className="input h-9 w-56 text-sm" value={pid} onChange={(e) => choose(e.target.value)} aria-label="Pilih project untuk terminal">
            <option value="">Terminal DEPAI (pribadi)</option>
            {projects.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
          </select>
        </label>
      </div>
      <div className="flex-1 min-h-0"><RealTerminal key={pid || "personal"} projectId={pid || null} /></div>
    </div>
  );
}
