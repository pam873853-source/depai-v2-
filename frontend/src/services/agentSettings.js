// Pengaturan Computer Mode yang disimpan di browser (localStorage).
// GitHub token hanya dikirim ke backend DEPAI saat menjalankan agent dan tidak pernah ditampilkan lagi di UI.
// Jika kosong, backend memakai env GITHUB_TOKEN di server.
const KEY = "depai-agent-settings";
export const DEFAULT_REPO_URL = "https://github.com/gabriel-chiang-111/DEPAI-AI";
const DEFAULTS = { github_token: "", repo_url: DEFAULT_REPO_URL, workspace_path: "" };

export function loadAgentSettings() {
  try { return { ...DEFAULTS, ...JSON.parse(localStorage.getItem(KEY) || "{}") }; } catch { return { ...DEFAULTS }; }
}
export function saveAgentSettings(patch) {
  const next = { ...loadAgentSettings(), ...patch };
  try { localStorage.setItem(KEY, JSON.stringify(next)); } catch { /* storage penuh/diblokir */ }
  window.dispatchEvent(new Event("depai:agent-settings"));
  return next;
}
export const getChatMode = () => { try { return localStorage.getItem("depai-chat-mode") === "computer" ? "computer" : "chat"; } catch { return "chat"; } };
export const setChatModeStored = (m) => { try { localStorage.setItem("depai-chat-mode", m); } catch { /* */ } };
