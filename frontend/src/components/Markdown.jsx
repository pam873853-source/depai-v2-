import { memo, useState } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import rehypeHighlight from "rehype-highlight";
import { Check, Copy, Download } from "lucide-react";
import { api } from "../services/api";

const EXT = { javascript: "js", js: "js", typescript: "ts", ts: "ts", jsx: "jsx", tsx: "tsx", python: "py", py: "py", html: "html", css: "css",
  json: "json", bash: "sh", sh: "sh", shell: "sh", sql: "sql", php: "php", java: "java", go: "go", rust: "rs", yaml: "yml", yml: "yml",
  markdown: "md", md: "md", c: "c", cpp: "cpp", csharp: "cs", ruby: "rb", kotlin: "kt", swift: "swift", dockerfile: "Dockerfile", xml: "xml" };

function textOf(node) {
  if (typeof node === "string") return node;
  if (Array.isArray(node)) return node.map(textOf).join("");
  if (node?.props?.children) return textOf(node.props.children);
  return "";
}

export async function copyText(t) {
  try { await navigator.clipboard.writeText(t); return true; }
  catch {
    const ta = document.createElement("textarea"); ta.value = t; document.body.appendChild(ta); ta.select();
    let ok = false; try { ok = document.execCommand("copy"); } catch { /* */ } ta.remove(); return ok;
  }
}

function CodeBlock({ children, className }) {
  const [copied, setCopied] = useState(false);
  const lang = (/language-([\w+#-]+)/.exec(className || "")?.[1] || "").toLowerCase();
  const code = textOf(children).replace(/\n$/, "");
  const download = () => {
    const ext = EXT[lang] || "txt";
    const name = ext === "Dockerfile" ? "Dockerfile" : `depai-code.${ext}`;
    const url = URL.createObjectURL(new Blob([code], { type: "text/plain" }));
    const a = document.createElement("a"); a.href = url; a.download = name; a.click(); setTimeout(() => URL.revokeObjectURL(url), 1000);
  };
  return (
    <div className="code-block my-3 rounded-xl border border-line overflow-hidden bg-panel">
      <div className="flex items-center justify-between h-9 px-3 text-xs text-mute border-b border-line">
        <span className="font-mono">{lang || "text"}</span>
        <div className="flex items-center gap-1">
          <button className="inline-flex items-center gap-1 h-7 px-2 rounded-md hover:bg-elev hover:text-ink" onClick={download} aria-label="Download kode"><Download size={13} /> Download</button>
          <button className="inline-flex items-center gap-1 h-7 px-2 rounded-md hover:bg-elev hover:text-ink"
            onClick={async () => { if (await copyText(code)) { setCopied(true); setTimeout(() => setCopied(false), 1500); } }} aria-label="Copy kode">
            {copied ? <Check size={13} className="text-accent" /> : <Copy size={13} />} {copied ? "Tersalin" : "Copy"}
          </button>
        </div>
      </div>
      <pre className="overflow-x-auto p-4 text-[13px] leading-relaxed font-mono"><code className={className}>{children}</code></pre>
    </div>
  );
}

function GeneratedImage({ src, alt }) {
  const [err, setErr] = useState(false);
  const url = src?.startsWith("/api/") ? api.url(src) : src;
  const own = src?.startsWith("/api/images/");
  if (err) return <span className="block my-3 rounded-xl border border-line px-3 py-6 text-center text-sm text-mute">Gambar tidak dapat dimuat.</span>;
  return (
    <span className="block my-3 max-w-md">
      <a href={url} target="_blank" rel="noopener noreferrer" className="block">
        <img src={url} alt={alt || "Gambar"} loading="lazy" onError={() => setErr(true)}
          className="w-full h-auto rounded-xl border border-line bg-panel" />
      </a>
      {own && (
        <span className="flex gap-2 mt-2">
          <a href={`${url}?download=true`} className="btn-outline h-8 text-xs !no-underline !text-ink"><Download size={13} /> Download</a>
        </span>
      )}
    </span>
  );
}

const components = {
  pre: ({ children }) => <>{children}</>,
  code: ({ inline, className, children, node, ...rest }) => {
    const isBlock = !inline && (/language-/.test(className || "") || String(textOf(children)).includes("\n"));
    if (isBlock) return <CodeBlock className={className}>{children}</CodeBlock>;
    return <code className="px-1.5 py-0.5 rounded-md bg-panel text-[0.88em] font-mono" {...rest}>{children}</code>;
  },
  a: ({ href, children }) => <a href={href} target="_blank" rel="noopener noreferrer" className="text-accent underline underline-offset-2">{children}</a>,
  img: ({ src, alt }) => <GeneratedImage src={src} alt={alt} />,
  table: ({ children }) => <div className="overflow-x-auto my-3"><table>{children}</table></div>,
};

function Markdown({ text }) {
  return (
    <div className="prose-depai">
      <ReactMarkdown remarkPlugins={[remarkGfm]} rehypePlugins={[[rehypeHighlight, { ignoreMissing: true, detect: false }]]} components={components}>
        {text || ""}
      </ReactMarkdown>
    </div>
  );
}
export default memo(Markdown);
