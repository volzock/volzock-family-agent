import { lazy, Suspense, useEffect, useMemo, useState } from "react";
import Markdown from "react-markdown";
import gfm from "remark-gfm";
import Papa from "papaparse";
import { api } from "../api";

const formats = {
  png: "image/png",
  jpg: "image/jpeg",
  jpeg: "image/jpeg",
  gif: "image/gif",
  webp: "image/webp",
  pdf: "application/pdf",
};
const Editor = lazy(() => import("./FileEditor"));
export const extension = (path) => path.split(".").pop().toLowerCase();
export async function readDocument(item, signal) {
  const ext = extension(item.path);
  const type = Object.hasOwn(formats, ext) && formats[ext];
  if (!type && item.size > 2 * 1024 * 1024) return item;
  const bytes = await api.fileContent(item, signal);
  if (type) return { ...item, blob: new Blob([bytes], { type }) };
  try {
    const raw = new TextDecoder("utf-8", {
      fatal: true,
      ignoreBOM: true,
    }).decode(bytes);
    if (raw.includes("\0")) return item;
    const text = raw.replace(/\r\n?/g, "\n");
    return {
      ...item,
      text,
      saved: text,
      crlf: raw.includes("\r\n"),
      preview: !!text && ["md", "markdown", "csv"].includes(ext),
    };
  } catch {
    return item;
  }
}

function Media({ blob, path }) {
  const [url, setUrl] = useState();
  useEffect(() => {
    const src = URL.createObjectURL(blob);
    setUrl(src);
    return () => URL.revokeObjectURL(src);
  }, [blob]);
  return blob.type === "application/pdf" ? (
    <iframe title={path} src={url} />
  ) : (
    <img src={url} alt={path} />
  );
}

function Table({ text }) {
  const rows = useMemo(
    () => Papa.parse(text, { preview: 501, skipEmptyLines: true }).data,
    [text],
  );
  return (
    <div className="file-preview">
      {rows.length > 500 && <p>Первые 500 строк</p>}
      {rows.some((r) => r.length > 100) && <p>Первые 100 столбцов</p>}
      <table>
        <tbody>
          {rows.slice(0, 500).map((row, i) => (
            <tr key={i}>
              {row.slice(0, 100).map((cell, j) => (
                <td key={j}>{cell}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export default function FileView({ doc, patch, dark, editor }) {
  const ext = extension(doc.path);

  if (doc.blob) return <Media {...doc} />;
  if (doc.text === undefined)
    return (
      <div className="file-empty">
        Предпросмотр недоступен. Скачайте файл для открытия.
      </div>
    );
  if (doc.preview)
    return ext === "csv" ? (
      <Table text={doc.text} />
    ) : (
      <div className="file-preview">
        <Markdown
          remarkPlugins={[gfm]}
          skipHtml
          components={{
            img: ({ alt }) => <span>{alt}</span>,
            a: ({ href, children }) => (
              <a href={href} target="_blank" rel="noopener noreferrer">
                {children}
              </a>
            ),
          }}
        >
          {doc.text}
        </Markdown>
      </div>
    );
  return (
    <Suspense fallback={<p>Загружаем редактор…</p>}>
      <Editor {...{ editor, doc, patch, dark, ext }} />
    </Suspense>
  );
}
