import { useEffect, useMemo, useState } from "react";
import CodeMirror, { EditorView } from "@uiw/react-codemirror";

const languages = {
  md: () => import("@codemirror/lang-markdown").then((m) => m.markdown()),
  json: () => import("@codemirror/lang-json").then((m) => m.json()),
  yaml: () => import("@codemirror/lang-yaml").then((m) => m.yaml()),
};

export default function FileEditor({ editor, doc, patch, dark, ext }) {
  const [language, setLanguage] = useState(null);
  useEffect(() => {
    const key = ext === "markdown" ? "md" : ext === "yml" ? "yaml" : ext;
    if (Object.hasOwn(languages, key)) languages[key]().then(setLanguage);
  }, [ext]);
  const extensions = useMemo(
    () =>
      language
        ? [EditorView.lineWrapping, language]
        : [EditorView.lineWrapping],
    [language],
  );
  return (
    <CodeMirror
      ref={editor}
      value={doc.text}
      onChange={(text) => patch({ text })}
      height="100%"
      theme={dark ? "dark" : "light"}
      extensions={extensions}
      basicSetup={{ autocompletion: false }}
    />
  );
}
