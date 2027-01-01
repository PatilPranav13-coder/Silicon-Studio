import { useRef, useState, useEffect } from "react";
import type { diagnostics } from "./analysis";
export default function Editor({
  issues,
  jump,
  value,
  update,
  light,
}: {
  issues: ReturnType<typeof diagnostics>;
  jump?: { line: number; column: number };
  value: string;
  update: (s: string) => void;
  light: boolean;
}) {
  const ref = useRef<HTMLDivElement>(null);
  const [instance, ready] = useState<any>();
  useEffect(() => {
    if (!instance || !instance.getModel()) return;
    const m = (window as any).monaco;
    m.editor.setModelMarkers(
      instance.getModel(),
      "eda",
      issues.map((i) => ({
        startLineNumber: i.line,
        endLineNumber: i.line,
        startColumn: i.column,
        endColumn: i.column + 1,
        message: i.message,
        severity: i.warning ? m.MarkerSeverity.Warning : m.MarkerSeverity.Error,
      })),
    );
  }, [instance, issues]);
  useEffect(() => {
    if (instance && jump && instance.getModel()) {
      instance.setPosition({ lineNumber: jump.line, column: jump.column });
      instance.revealLineInCenter(jump.line);
      instance.focus();
    }
  }, [instance, jump]);
  useEffect(() => {
    let gone = false,
      editor: any;
    const w = window as any;
    function start() {
      w.require.config({ paths: { vs: "/vs" } });
      w.require(["vs/editor/editor.main"], () => {
        if (gone) return;
        const m = w.monaco;
        if (!w.hdl) {
          w.hdl = true;
          m.languages.register({ id: "hdl" });
          m.languages.setMonarchTokensProvider("hdl", {
            tokenizer: {
              root: [
                [/\/\/.*/, "comment"],
                [
                  /\b(module|endmodule|always|always_ff|initial|begin|end|if|else|posedge|negedge|assign|input|output|reg|wire|logic|parameter|for|case|endcase)\b/,
                  "keyword",
                ],
                [/\d+('[bhdo]\w+)?/, "number"],
                [/".*?"/, "string"],
              ],
            },
          });
          m.editor.defineTheme("studio", {
            base: "vs-dark",
            inherit: true,
            rules: [
              { token: "keyword", foreground: "bf99ff" },
              { token: "number", foreground: "ffbc83" },
              { token: "comment", foreground: "789a96" },
            ],
            colors: {
              "editor.background": "#10151e",
              "editor.lineHighlightBackground": "#18202d",
              "editorLineNumber.foreground": "#56657a",
            },
          });
        }
        editor = m.editor.create(ref.current, {
          value,
          language: "hdl",
          theme: light ? "vs" : "studio",
          automaticLayout: true,
          minimap: { enabled: false },
          fontSize: 14,
          lineHeight: 22,
          padding: { top: 14 },
          scrollBeyondLastLine: false,
        });
        ready(editor);
        editor.onDidChangeModelContent(() => update(editor.getValue()));
      });
    }
    if (w.require?.config) start();
    else if (w.loading) w.loading.then(() => !gone && start());
    else {
      const script = document.createElement("script");
      script.src = "/vs/loader.js";
      w.loading = new Promise((resolve) => (script.onload = resolve));
      w.loading.then(() => !gone && start());
      document.head.append(script);
    }
    return () => {
      gone = true;
      const model = editor?.getModel();
      editor?.dispose();
      model?.dispose();
    };
  }, []);
  return <div ref={ref} style={{ flex: 1, minHeight: 0 }} />;
}
