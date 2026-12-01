import { useMemo } from "react";
import CodeMirror from "@uiw/react-codemirror";
import { javascript } from "@codemirror/lang-javascript";
import { python } from "@codemirror/lang-python";
import { html } from "@codemirror/lang-html";
import { css } from "@codemirror/lang-css";
import { json } from "@codemirror/lang-json";
import { markdown } from "@codemirror/lang-markdown";
import { php } from "@codemirror/lang-php";
import { sql } from "@codemirror/lang-sql";
import { EditorView } from "@codemirror/view";

function langFor(path = "") {
  const ext = path.split(".").pop().toLowerCase();
  if (["js", "mjs", "cjs"].includes(ext)) return javascript();
  if (ext === "jsx") return javascript({ jsx: true });
  if (ext === "ts") return javascript({ typescript: true });
  if (ext === "tsx") return javascript({ typescript: true, jsx: true });
  if (ext === "py") return python();
  if (["html", "htm", "vue", "svelte"].includes(ext)) return html();
  if (["css", "scss", "less"].includes(ext)) return css();
  if (ext === "json") return json();
  if (["md", "markdown"].includes(ext)) return markdown();
  if (ext === "php") return php();
  if (ext === "sql") return sql();
  return null;
}

export default function CodeEditor({ path, value, onChange, dark, readOnly }) {
  const extensions = useMemo(() => {
    const l = langFor(path);
    return [EditorView.lineWrapping, ...(l ? [l] : [])];
  }, [path]);
  return (
    <CodeMirror value={value} onChange={onChange} extensions={extensions} theme={dark ? "dark" : "light"} readOnly={readOnly}
      height="100%" className="h-full text-[13px]" basicSetup={{ foldGutter: true, highlightActiveLine: true }} />
  );
}
