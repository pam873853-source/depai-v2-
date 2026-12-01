// Kredensial owner/admin (disimpan di localStorage sesuai permintaan owner) + penyisipan header admin
// otomatis ke semua request /api — supaya owner tetap bisa memakai DEPAI saat mode maintenance.
const ADMIN_KEY = "depai-admin";

export const loadAdmin = () => { try { return JSON.parse(localStorage.getItem(ADMIN_KEY) || "null"); } catch { return null; } };
export const saveAdmin = (v) => {
  try { v ? localStorage.setItem(ADMIN_KEY, JSON.stringify(v)) : localStorage.removeItem(ADMIN_KEY); } catch { /* */ }
  window.dispatchEvent(new CustomEvent("depai:admin", { detail: !!v }));
};
export const adminHeaders = (c = loadAdmin()) => ({
  "X-DEPAI-Admin-User": encodeURIComponent(c?.username || ""),
  "X-DEPAI-Admin-Pass": encodeURIComponent(c?.password || ""),
});

const isApi = (url) => {
  try { const u = new URL(url, window.location.href); return u.origin === window.location.origin && u.pathname.startsWith("/api/"); }
  catch { return false; }
};

let installed = false;
export function installAdminFetch() {
  if (installed || typeof window === "undefined" || !window.fetch) return;
  installed = true;
  const orig = window.fetch.bind(window);
  window.fetch = async (input, init = {}) => {
    const url = typeof input === "string" ? input : input?.url || String(input);
    if (!isApi(url)) return orig(input, init);
    const cred = loadAdmin();
    if (cred?.username && cred?.password) {
      const h = new Headers(init.headers || (typeof input !== "string" ? input.headers : undefined));
      for (const [k, v] of Object.entries(adminHeaders(cred))) if (!h.has(k)) h.set(k, v);
      init = { ...init, headers: h };
    }
    const res = await orig(input, init);
    if (res.status === 503) {
      res.clone().json().then((d) => {
        if (d?.error?.code === "maintenance") window.dispatchEvent(new CustomEvent("depai:maintenance", { detail: d.maintenance || { enabled: true } }));
      }).catch(() => {});
    }
    return res;
  };
}
