import { useEffect, useRef, useState } from "react";
import { api } from "../api";
import { readDocument } from "./FileView";

export const dirty = (doc) => doc?.text !== doc?.saved;

export function replaceDocument(old, fresh) {
  if (old.text === undefined || fresh.text === undefined) return fresh;
  return { ...fresh, preview: old.preview };
}

export default function useFileSync({
  visible,
  pending,
  tabs,
  setTabs,
  setFolder,
}) {
  const [items, setItems] = useState([]);
  const [offline, setOffline] = useState(false);
  const snapshot = useRef({ revision: "", files: new Map() });
  const opened = useRef(tabs);
  useEffect(() => {
    opened.current = tabs;
  }, [tabs]);

  async function reload(signal) {
    const data = await api.files(snapshot.current.revision, signal);
    if (signal?.aborted || !data.items) return;
    const list = data.items.sort(
      (a, b) =>
        Number(b.dir) - Number(a.dir) ||
        a.path.localeCompare(b.path, "ru", { numeric: true }),
    );
    const files = new Map(list.map((item) => [item.path, item]));
    snapshot.current = { revision: data.revision, files };
    setItems(list);
    setFolder((prev) => (files.get(prev)?.dir ? prev : "/me"));
  }

  useEffect(() => {
    if (!visible || pending) return;
    const controller = new AbortController();
    const { signal } = controller;
    let running = false;
    async function check() {
      if (document.hidden || running || signal.aborted) return;
      running = true;
      try {
        await reload(signal);
        if (signal.aborted) return;
        // Check even on an unchanged tree: the user may have undone their
        // edits, or a previous content request raced a second write.
        const reads = opened.current.map(async (tab) => {
          const item = snapshot.current.files.get(tab.path);
          if (!item || item.dir || dirty(tab) || tab.revision === item.revision)
            return;
          const fresh = await readDocument(item, signal);
          if (signal.aborted) return;
          setTabs((prev) =>
            prev.map((current) =>
              current.path === tab.path &&
              current.revision === tab.revision &&
              !dirty(current)
                ? replaceDocument(current, fresh)
                : current,
            ),
          );
        });
        const results = await Promise.allSettled(reads);
        if (!signal.aborted)
          setOffline(
            results.some(
              (r) =>
                r.status === "rejected" &&
                ![404, 409].includes(r.reason.status),
            ),
          );
      } catch {
        if (!signal.aborted) setOffline(true);
      } finally {
        running = false;
      }
    }
    check();
    const timer = setInterval(check, 1000);
    document.addEventListener("visibilitychange", check);
    return () => {
      controller.abort();
      clearInterval(timer);
      document.removeEventListener("visibilitychange", check);
    };
  }, [visible, pending, setTabs, setFolder]);

  return { items, reload, offline, files: snapshot.current.files };
}
