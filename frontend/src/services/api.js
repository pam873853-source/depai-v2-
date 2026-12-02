// Klien API DEPAI. Autentikasi memakai cookie httpOnly — API key tidak pernah disimpan di browser.
const BASE = import.meta.env.VITE_API_BASE || "";

export class ApiError extends Error {
  constructor(message, { status, code, retryable } = {}) {
    super(message);
    this.status = status;
    this.code = code;
    this.retryable = retryable;
  }
}

async function request(method, path, body, opts = {}) {
  const headers = { "X-DEPAI-Client": "web", ...(opts.headers || {}) };
  let payload = body;
  if (body && !(body instanceof FormData)) {
    headers["Content-Type"] = "application/json";
    payload = JSON.stringify(body);
  }
  let res;
  try {
    res = await fetch(BASE + path, { method, headers, body: payload, credentials: "include", signal: opts.signal });
  } catch (e) {
    if (e.name === "AbortError") throw e;
    throw new ApiError("Tidak dapat terhubung ke server DEPAI. Periksa koneksi internet.", { code: "network_error", retryable: true });
  }
  const ct = res.headers.get("content-type") || "";
  const data = ct.includes("application/json") ? await res.json().catch(() => ({})) : null;
  if (!res.ok) {
    const err = data?.error || {};
    throw new ApiError(err.message || `Permintaan gagal (${res.status})`, { status: res.status, code: err.code, retryable: err.retryable });
  }
  return data;
}

export const api = {
  get: (p, o) => request("GET", p, undefined, o),
  post: (p, b, o) => request("POST", p, b ?? {}, o),
  put: (p, b, o) => request("PUT", p, b, o),
  patch: (p, b, o) => request("PATCH", p, b, o),
  del: (p, o) => request("DELETE", p, undefined, o),
  upload: (p, files, extra = {}) => {
    const fd = new FormData();
    [...files].forEach((f) => fd.append("files", f));
    Object.entries(extra).forEach(([k, v]) => v != null && fd.append(k, v));
    return request("POST", p, fd);
  },
  url: (p) => BASE + p,
};

/** Streaming chat via Server-Sent Events (fetch + ReadableStream). */
export async function streamChat(payload, onEvent, signal) {
  let res;
  try {
    res = await fetch(BASE + "/api/chat/stream", {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-DEPAI-Client": "web" },
      credentials: "include",
      body: JSON.stringify(payload),
      signal,
    });
  } catch (e) {
    if (e.name === "AbortError") return;
    onEvent({ type: "error", message: "Koneksi ke server terputus.", code: "network_error", retryable: true });
    return;
  }
  if (!res.ok) {
    const data = await res.json().catch(() => ({}));
    onEvent({ type: "error", message: data?.error?.message || `Gagal (${res.status})`, code: data?.error?.code, retryable: true });
    return;
  }
  const reader = res.body.getReader();
  const dec = new TextDecoder();
  let buf = "";
  let gotDone = false;
  try {
    for (;;) {
      const { value, done } = await reader.read();
      if (done) break;
      buf += dec.decode(value, { stream: true });
      let idx;
      while ((idx = buf.indexOf("\n\n")) >= 0) {
        const raw = buf.slice(0, idx);
        buf = buf.slice(idx + 2);
        for (const line of raw.split("\n")) {
          if (!line.startsWith("data: ")) continue;
          try {
            const ev = JSON.parse(line.slice(6));
            if (ev.type === "done") gotDone = true;
            onEvent(ev);
          } catch { /* abaikan baris rusak */ }
        }
      }
    }
  } catch (e) {
    if (e.name !== "AbortError") onEvent({ type: "error", message: "Streaming terputus. Coba lagi.", code: "stream_interrupted", retryable: true });
    return;
  }
  if (!gotDone && !signal?.aborted) onEvent({ type: "error", message: "Streaming berakhir sebelum selesai.", code: "stream_interrupted", retryable: true });
}

export function formatBytes(n) {
  if (n == null) return "";
  if (n < 1024) return `${n} B`;
  if (n < 1024 ** 2) return `${(n / 1024).toFixed(1)} KB`;
  return `${(n / 1024 ** 2).toFixed(1)} MB`;
}

/** Computer Mode: jalankan agent (POST /api/agent/run) dengan streaming log realtime (SSE). */
export async function streamAgent(payload, onEvent, signal) {
  let res;
  try {
    res = await fetch(BASE + "/api/agent/run", {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-DEPAI-Client": "web", Accept: "text/event-stream" },
      credentials: "include",
      body: JSON.stringify({ ...payload, mode: "computer", stream: true }),
      signal,
    });
  } catch (e) {
    if (e.name !== "AbortError") onEvent({ type: "error", message: "Koneksi ke server terputus." });
    return;
  }
  if (!res.ok) {
    const data = await res.json().catch(() => ({}));
    onEvent({ type: "error", message: data?.error?.message || `Gagal (${res.status})` });
    return;
  }
  const reader = res.body.getReader();
  const dec = new TextDecoder();
  let buf = "";
  let gotDone = false;
  try {
    for (;;) {
      const { value, done } = await reader.read();
      if (done) break;
      buf += dec.decode(value, { stream: true });
      let idx;
      while ((idx = buf.indexOf("\n\n")) >= 0) {
        const raw = buf.slice(0, idx);
        buf = buf.slice(idx + 2);
        for (const line of raw.split("\n")) {
          if (!line.startsWith("data: ")) continue;
          try { const ev = JSON.parse(line.slice(6)); if (ev.type === "done") gotDone = true; onEvent(ev); } catch { /* abaikan */ }
        }
      }
    }
  } catch (e) {
    if (e.name !== "AbortError") onEvent({ type: "error", message: "Streaming log agent terputus. Cek status di /api/agent/status." });
    return;
  }
  if (!gotDone && !signal?.aborted) onEvent({ type: "error", message: "Koneksi terputus sebelum agent selesai." });
}

/** SSE generik untuk endpoint studio / github analyze. onEvent menerima {type, ...}. */
export async function streamSSE(path, payload, onEvent, signal) {
  let res;
  try {
    res = await fetch(BASE + path, {
      method: "POST", credentials: "include", signal, body: JSON.stringify(payload),
      headers: { "Content-Type": "application/json", "X-DEPAI-Client": "web", Accept: "text/event-stream" },
    });
  } catch (e) {
    if (e.name !== "AbortError") onEvent({ type: "error", message: "Tidak dapat terhubung ke server DEPAI.", code: "network_error" });
    return;
  }
  if (!res.ok) {
    const data = await res.json().catch(() => ({}));
    onEvent({ type: "error", message: data?.error?.message || `Gagal (${res.status})`, code: data?.error?.code });
    return;
  }
  const reader = res.body.getReader();
  const dec = new TextDecoder();
  let buf = "";
  try {
    for (;;) {
      const { value, done } = await reader.read();
      if (done) break;
      buf += dec.decode(value, { stream: true });
      let idx;
      while ((idx = buf.indexOf("\n\n")) >= 0) {
        const raw = buf.slice(0, idx);
        buf = buf.slice(idx + 2);
        for (const line of raw.split("\n")) {
          if (!line.startsWith("data: ")) continue;
          try { onEvent(JSON.parse(line.slice(6))); } catch { /* abaikan */ }
        }
      }
    }
  } catch (e) {
    if (e.name !== "AbortError") onEvent({ type: "error", message: "Streaming terputus. Coba lagi.", code: "stream_interrupted" });
  }
}

/** Kirim prompt ke halaman chat (dipakai GitHub / Code Studio → "Lanjutkan di chat"). */
export function seedChat(text, mode = "chat") {
  try { sessionStorage.setItem("depai-seed", JSON.stringify({ text, mode })); } catch { /* */ }
}

/** Membaca stream SSE (GET) dari server, mis. output terminal real-time. Return fungsi untuk menutup stream. */
export function openEventStream(path, onEvent) {
  const ctrl = new AbortController();
  (async () => {
    let res;
    try {
      res = await fetch(BASE + path, { headers: { "X-DEPAI-Client": "web" }, credentials: "include", signal: ctrl.signal });
    } catch (e) {
      if (e.name !== "AbortError") onEvent({ type: "error", message: "Koneksi ke server terputus." });
      return;
    }
    if (!res.ok) {
      const data = await res.json().catch(() => ({}));
      onEvent({ type: "error", message: data?.error?.message || `Gagal (${res.status})`, status: res.status });
      return;
    }
    const reader = res.body.getReader();
    const dec = new TextDecoder();
    let buf = "";
    try {
      for (;;) {
        const { value, done } = await reader.read();
        if (done) break;
        buf += dec.decode(value, { stream: true });
        let idx;
        while ((idx = buf.indexOf("\n\n")) >= 0) {
          const raw = buf.slice(0, idx);
          buf = buf.slice(idx + 2);
          for (const line of raw.split("\n")) {
            if (!line.startsWith("data: ")) continue;
            try { onEvent(JSON.parse(line.slice(6))); } catch { /* abaikan */ }
          }
        }
      }
      onEvent({ type: "closed" });
    } catch (e) {
      if (e.name !== "AbortError") onEvent({ type: "closed", error: true });
    }
  })();
  return () => ctrl.abort();
}
