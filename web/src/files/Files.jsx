import { useEffect, useRef, useState } from "react";
import {
  ChevronRight,
  ChevronDown,
  Folder,
  FolderOpen,
  FileText,
  FilePlus2,
  FolderPlus,
  Upload,
  Download,
  RefreshCw,
  Ellipsis,
  MessageSquare,
  Send,
  X,
  Save,
  Eye,
  Pencil,
  PanelLeft,
  Trash2,
  FolderInput,
  LockKeyhole,
  UsersRound,
  Files as FilesIcon,
} from "lucide-react";
import { Panel } from "../ui/Ui";
import Thread, { SendButton } from "../chat/Thread";
import { api } from "../api";
import FileView, { readDocument, extension } from "./FileView";
import useFileSync, { dirty, replaceDocument } from "./useFileSync";
import "./files.css";

const nameOf = (path) => path.split("/").pop();
const parent = (path) => path.slice(0, path.lastIndexOf("/"));
const within = (path, root) => path === root || path.startsWith(root + "/");
const roots = { "/me": "Личные", "/family": "Семейные" };
const titles = {
  mkdir: "Новая папка",
  create: "Новый файл",
  move: "Переместить",
  rename: "Переименовать",
  delete: "Удалить",
};
const dragType = "application/x-family-file";

function Tool({ title, icon: Icon, ...props }) {
  return (
    <button type="button" title={title} aria-label={title} {...props}>
      <Icon />
    </button>
  );
}
function DownloadFile({ item }) {
  return (
    <a
      title="Скачать"
      aria-label="Скачать"
      download={nameOf(item.path)}
      href={api.fileUrl(item)}
    >
      <Download />
    </a>
  );
}

export default function Files({
  visible,
  dark,
  agentId,
  modelPicker,
  stop,
  stopping,
  ...chat
}) {
  const [expanded, setExpanded] = useState(new Set(Object.keys(roots)));
  const [folder, setFolder] = useState("/me");
  const [tabs, setTabs] = useState([]);
  const [active, setActive] = useState("");
  const [menu, setMenu] = useState(null);
  const [tree, setTree] = useState(true);
  const [side, setSide] = useState(false);
  const [draft, setDraft] = useState("");
  useEffect(() => {
    setDraft("");
  }, [chat.chatId]);
  const [target, setTarget] = useState("");
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");
  const picker = useRef(),
    editor = useRef(),
    destination = useRef(),
    input = useRef();
  const doc = tabs.find((d) => d.path === active);
  const unsaved = tabs.some(dirty);
  useEffect(() => {
    if (visible)
      document
        .querySelector(".file-tabs .selected")
        ?.scrollIntoView({ block: "nearest", inline: "nearest" });
  }, [visible, active, tree]);
  const { notify, send, busy } = chat;
  const narrow = () => window.matchMedia("(max-width: 800px)").matches;
  const update = (path, values) =>
    setTabs((old) =>
      old.map((d) => (d.path === path ? { ...d, ...values } : d)),
    );
  const patch = (values) => update(active, values);
  const { items, reload, offline, files } = useFileSync({
    visible,
    pending,
    tabs,
    setTabs,
    setFolder,
  });
  const disk = files.get(active);
  const missing = doc && (!disk || disk.dir);
  const changed = doc && doc.revision !== disk?.revision;
  function readLatest() {
    if (
      !confirm(
        "Заменить черновик версией с диска? Несохранённые изменения будут потеряны.",
      )
    )
      return;
    run(async () => {
      const fresh = await readDocument(disk);
      setTabs((prev) =>
        prev.map((t) => (t === doc ? replaceDocument(t, fresh) : t)),
      );
    });
  }
  async function run(fn) {
    if (pending) return;
    setPending(true);
    setError("");
    try {
      await fn();
    } catch (err) {
      setError(err.message);
    } finally {
      setPending(false);
    }
  }
  useEffect(() => {
    if (!unsaved) return;
    function warn(e) {
      e.preventDefault();
      e.returnValue = "";
    }
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [unsaved]);
  useEffect(() => {
    if (!visible) return;
    function shortcut(e) {
      if (document.querySelector("dialog[open]")) return;
      if ((e.metaKey || e.ctrlKey) && e.code === "KeyS") {
        e.preventDefault();
        save();
      }
      if (e.key === "Escape") setSide(false);
    }
    window.addEventListener("keydown", shortcut);
    return () => window.removeEventListener("keydown", shortcut);
  });
  function reveal(path) {
    setFolder(path);
    setExpanded((prev) => {
      const next = new Set(prev);
      for (let dir = path; dir; dir = parent(dir)) next.add(dir);
      return next;
    });
  }
  async function open(item) {
    if (!tabs.some((t) => t.path === item.path)) {
      const data = await readDocument(item);
      setTabs((prev) => [...prev, data]);
    }
    setActive(item.path);
    reveal(parent(item.path));
    if (narrow()) setTree(false);
  }
  function close(item) {
    if (dirty(item) && !confirm("Закрыть без сохранения изменений?")) return;
    const rest = tabs.filter((t) => t.path !== item.path);
    setTabs(rest);
    if (active === item.path) {
      setActive(rest.at(-1)?.path || "");
      if (!rest.length) setTree(true);
    }
  }
  function save() {
    if (!dirty(doc) || changed || missing) return;
    run(async () => {
      const text = doc.crlf ? doc.text.replaceAll("\n", "\r\n") : doc.text;
      const result = await api.changeFile({
        action: "save",
        path: active,
        text,
        revision: doc.revision,
      });
      patch({
        saved: doc.text,
        revision: result.revision,
        size: new Blob([text]).size,
      });
      notify("Файл сохранён");
      await reload();
    });
  }
  function choose(path) {
    destination.current = path;
    picker.current.click();
    setMenu(null);
  }
  function upload(path, files) {
    if (!files.length) return;
    run(async () => {
      const failed = [];
      for (const file of files) {
        try {
          await api.uploadFile(path, file);
        } catch (e) {
          failed.push(file.name + " — " + e.message);
        }
      }
      reveal(path);
      await reload();
      if (failed.length) setError(failed.join(" · "));
      else notify("Загружено файлов — " + files.length);
    });
  }
  function act(action, item = { path: folder, dir: true }) {
    setError("");
    setMenu({ action, item });
  }
  function change(action, item, dest) {
    const { path, revision } = item;
    const creating = ["create", "mkdir"].includes(action);
    const moving = ["move", "rename"].includes(action);
    if (moving && dest === path) {
      setMenu(null);
      return;
    }
    const publish = moving && within(path, "/me") && within(dest, "/family");
    if (
      publish &&
      !confirm(
        "Файл или папка со всем содержимым станет доступна всей семье. Продолжить?",
      )
    )
      return;
    if (!creating && tabs.some((t) => within(t.path, path) && dirty(t))) {
      setError("Сначала сохраните или закройте изменённые файлы.");
      return;
    }
    run(async () => {
      const result = await api.changeFile({
        action: moving ? "move" : action,
        path: creating ? dest : path,
        revision,
        destination: dest,
        publish,
      });
      setMenu(null);
      if (moving) {
        const rename = (p) =>
          within(p, path) ? dest + p.slice(path.length) : p;
        setTabs((prev) =>
          prev.map((t) =>
            within(t.path, path)
              ? {
                  ...t,
                  path: rename(t.path),
                  preview:
                    extension(t.path) === extension(rename(t.path)) &&
                    t.preview,
                }
              : t,
          ),
        );
        setActive(rename);
      } else if (!creating) {
        setTabs((prev) => prev.filter((t) => t.path !== path));
        if (active === path) {
          const next = tabs.filter((t) => t.path !== path).at(-1);
          setActive(next?.path || "");
          if (!next) setTree(true);
        }
      }
      if (action !== "delete") reveal(action === "mkdir" ? dest : parent(dest));
      await reload();
      if (action === "create")
        await open({ path: dest, revision: result.revision, size: 0 });
    });
  }
  function dropZone(path) {
    return {
      onDragOver: (e) => {
        if (![dragType, "Files"].some((t) => e.dataTransfer.types.includes(t)))
          return;
        e.preventDefault();
        e.stopPropagation();
        setTarget(path);
        e.dataTransfer.dropEffect = e.dataTransfer.types.includes(dragType)
          ? "move"
          : "copy";
      },
      onDragLeave: (e) => {
        if (!e.currentTarget.contains(e.relatedTarget)) setTarget("");
      },
      onDrop: (e) => {
        if (![dragType, "Files"].some((t) => e.dataTransfer.types.includes(t)))
          return;
        e.preventDefault();
        e.stopPropagation();
        setTarget("");
        const source = e.dataTransfer.getData(dragType);
        const item = items.find((i) => i.path === source);
        if (item && parent(source) && !within(path, source))
          change("move", item, path + "/" + nameOf(source));
        else if (!source) upload(path, Array.from(e.dataTransfer.files));
      },
    };
  }
  const children = new Map();
  for (const item of items) {
    const dir = parent(item.path);
    if (!children.has(dir)) children.set(dir, []);
    children.get(dir).push(item);
  }
  function branch(path, depth = 0) {
    return children.get(path)?.map((item) => {
      const { path: p, dir } = item;
      const root = roots[p],
        opened = expanded.has(p);
      const Icon = root
        ? p === "/me"
          ? LockKeyhole
          : UsersRound
        : dir
          ? opened
            ? FolderOpen
            : Folder
          : FileText;
      return (
        <div key={p}>
          <div
            className={
              "file-node" +
              (root ? " file-root" : "") +
              (p === active || p === folder ? " selected" : "") +
              (target === p ? " drop" : "")
            }
            style={{ paddingLeft: 6 + depth * 13 }}
            draggable={!root}
            onDragStart={(e) => {
              e.dataTransfer.effectAllowed = "move";
              e.dataTransfer.setData(dragType, p);
            }}
            onDragEnd={() => setTarget("")}
            {...dropZone(dir ? p : path)}
            onContextMenu={(e) => {
              e.preventDefault();
              act("menu", item);
            }}
          >
            <button
              title={p}
              aria-expanded={dir ? opened : undefined}
              onClick={() => {
                if (!dir) return run(() => open(item));
                setFolder(p);
                const next = new Set(expanded);
                if (opened) next.delete(p);
                else next.add(p);
                setExpanded(next);
              }}
            >
              {dir ? opened ? <ChevronDown /> : <ChevronRight /> : null}
              <Icon />
              <span>{root || nameOf(p)}</span>
            </button>
            <Tool
              title={"Меню " + p}
              icon={Ellipsis}
              onClick={() => act("menu", item)}
            />
          </div>
          {dir && opened && branch(p, depth + 1)}
        </div>
      );
    });
  }
  function discuss() {
    const state = editor.current?.view?.state;
    const sel = state?.selection.main;
    const selected = sel && !sel.empty ? state.sliceDoc(sel.from, sel.to) : "";
    setDraft(
      (prev) =>
        prev +
        (prev ? "\n" : "") +
        (selected
          ? "Фрагмент из " + active + "\n" + selected
          : "Файл " + active) +
        "\n",
    );
    setSide(true);
    requestAnimationFrame(() => input.current?.focus());
  }
  const failure = error && (
    <div role="alert" className="file-failure">
      {error}
      <Tool icon={X} title="Скрыть ошибку" onClick={() => setError("")} />
    </div>
  );
  if (!visible) return null;
  return (
    <section
      className="file-space"
      aria-label="Работа с файлами"
      aria-busy={pending}
      onDragOver={(e) => e.preventDefault()}
      onDrop={(e) => {
        e.preventDefault();
        setTarget("");
      }}
    >
      <input
        type="file"
        multiple
        hidden
        ref={picker}
        onChange={(e) => {
          upload(destination.current, Array.from(e.target.files));
          e.target.value = "";
        }}
      />
      {!menu && failure}
      {offline && !error && (
        <div className="file-failure" role="status">
          Не удалось обновить файлы. Повторяем попытку…
        </div>
      )}
      {tree && (
        <div className="file-tree" {...dropZone(folder)}>
          <div className="file-bar">
            <strong>Проводник</strong>
            <Tool
              title="Новый файл"
              icon={FilePlus2}
              onClick={() => act("create")}
            />
            <Tool
              title="Новая папка"
              icon={FolderPlus}
              onClick={() => act("mkdir")}
            />
            <Tool
              title="Обновить список"
              icon={RefreshCw}
              onClick={() => run(reload)}
            />
            {doc && (
              <Tool
                title="Скрыть проводник"
                icon={X}
                onClick={() => setTree(false)}
              />
            )}
          </div>
          <div className="file-list">{branch("")}</div>
          <button
            className={"file-upload " + (target === folder ? "drop" : "")}
            onClick={() => choose(folder)}
          >
            <Upload />
            Загрузить в {folder}
          </button>
        </div>
      )}
      <div
        className={"file-main " + (tree ? "tree-shown" : "")}
        {...dropZone(folder)}
      >
        <div className="file-bar">
          {!tree && (
            <Tool
              title="Показать проводник"
              icon={PanelLeft}
              onClick={() => setTree(true)}
            />
          )}
          <div className="file-tabs">
            {tabs.map((t) => (
              <div key={t.path} className={t === doc ? "selected" : ""}>
                <button
                  title={t.path}
                  aria-pressed={t === doc}
                  onClick={() => {
                    setActive(t.path);
                    reveal(parent(t.path));
                  }}
                >
                  <span>{nameOf(t.path)}</span>
                  {!files.has(t.path) ||
                  files.get(t.path).dir ||
                  (dirty(t) && files.get(t.path).revision !== t.revision)
                    ? " ⚠"
                    : dirty(t)
                      ? " ●"
                      : ""}
                </button>
                <Tool
                  icon={X}
                  title={"Закрыть " + nameOf(t.path)}
                  onClick={() => close(t)}
                />
              </div>
            ))}
          </div>
          <Tool
            title="Чат с агентом"
            icon={MessageSquare}
            aria-pressed={side}
            onClick={() => setSide(!side)}
          />
        </div>
        {!doc ? (
          <div className="file-empty">
            <FilesIcon />
            <h2>Откройте файл</h2>
            <p>Выберите его слева или перетащите сюда</p>
            <button className="primary" onClick={() => choose(folder)}>
              <Upload />
              Загрузить в {folder}
            </button>
          </div>
        ) : (
          <>
            <div className="file-bar file-actions">
              <span title={active}>{active}</span>
              {doc.text !== undefined &&
                ["md", "markdown", "csv"].includes(extension(active)) && (
                  <Tool
                    icon={doc.preview ? Pencil : Eye}
                    title={doc.preview ? "Редактировать" : "Предпросмотр"}
                    onClick={() => patch({ preview: !doc.preview })}
                  />
                )}
              {doc.text !== undefined && (
                <Tool
                  icon={Save}
                  title="Сохранить файл"
                  disabled={!dirty(doc) || pending || changed || missing}
                  onClick={save}
                />
              )}
              {!missing && <DownloadFile item={disk} />}
              <Tool title="Обсудить в чате" icon={Send} onClick={discuss} />
              <Tool
                title="Действия с файлом"
                icon={Ellipsis}
                disabled={missing || changed}
                onClick={() => act("menu", doc)}
              />
            </div>
            {missing ? (
              <div className="file-conflict" role="status">
                Файл удалён или перемещён. Во вкладке осталась локальная копия.
              </div>
            ) : (
              changed &&
              dirty(doc) && (
                <div className="file-conflict" role="status">
                  Файл изменился на диске. Ваши правки остались в редакторе.
                  <button disabled={pending} onClick={readLatest}>
                    <RefreshCw />
                    Открыть с диска
                  </button>
                </div>
              )
            )}
            <div className="file-body" onDropCapture={dropZone(folder).onDrop}>
              <FileView key={active} {...{ doc, patch, dark, editor }} />
            </div>
            <small className="file-status">
              {missing || (changed && dirty(doc))
                ? "Локальная копия"
                : changed
                  ? "Обновляем…"
                  : dirty(doc)
                    ? "Есть изменения · Ctrl/⌘ + S"
                    : "Сохранено"}{" "}
              · {doc.text !== undefined ? "UTF-8 · " : ""}
              {doc.size.toLocaleString("ru")} Б
            </small>
          </>
        )}
        {target && <div className="file-overlay">В папку {target}</div>}
      </div>
      {side && (
        <div className="file-chat">
          <div className="file-bar">
            <strong>Чат · {agentId}</strong>
            <Tool title="Закрыть чат" icon={X} onClick={() => setSide(false)} />
          </div>
          <Thread {...chat} fill={setDraft} />
          <form
            onSubmit={async (e) => {
              e.preventDefault();
              if (
                draft.trim() &&
                (await send(e, { message: draft.trim(), workspace: true }))
              )
                setDraft("");
            }}
          >
            {modelPicker}
            <textarea
              rows={3}
              ref={input}
              placeholder="Сообщение агенту"
              disabled={busy}
              value={draft}
              onChange={(e) => setDraft(e.target.value)}
            />
            <SendButton
              files
              stop={stop}
              stopping={stopping}
              disabled={busy || !draft.trim()}
            />
          </form>
        </div>
      )}
      {menu && (
        <FileMenu
          {...{ menu, items, choose, act, change, pending, failure }}
          close={() => {
            setMenu(null);
            setError("");
          }}
        />
      )}
    </section>
  );
}

function FileMenu({
  menu,
  items,
  choose,
  act,
  change,
  pending,
  failure,
  close,
}) {
  const { item, action } = menu;
  const { path, dir } = item;
  const root = roots[path];
  const creating = ["mkdir", "create"].includes(action);
  return (
    <Panel title={titles[action] || root || nameOf(path)} close={close}>
      <small>
        {path}
        {!dir && " · " + item.size.toLocaleString("ru") + " Б"}
      </small>
      {failure}
      {action === "menu" ? (
        <div className="file-menu">
          {dir ? (
            <>
              <button onClick={() => act("create", item)}>
                <FilePlus2 />
                Новый файл
              </button>
              <button onClick={() => act("mkdir", item)}>
                <FolderPlus />
                Новая папка
              </button>
              <button onClick={() => choose(path)}>
                <Upload />
                Загрузить
              </button>
            </>
          ) : (
            <a download href={api.fileUrl(item)}>
              <Download />
              Скачать
            </a>
          )}
          {!root && (
            <>
              <button onClick={() => act("rename", item)}>
                <Pencil />
                Переименовать
              </button>
              <button onClick={() => act("move", item)}>
                <FolderInput />
                Переместить
              </button>
              <button className="file-red" onClick={() => act("delete", item)}>
                <Trash2 />
                Удалить
              </button>
            </>
          )}
        </div>
      ) : (
        <form
          className="file-menu"
          onSubmit={(e) => {
            e.preventDefault();
            const data = new FormData(e.target);
            const dest =
              action === "move"
                ? data.get("folder") + "/" + nameOf(path)
                : (creating ? path : parent(path)) + "/" + data.get("name");
            change(action, item, dest);
          }}
        >
          {action === "delete" ? (
            <p>Удалить без возможности восстановления?</p>
          ) : action === "move" ? (
            <label>
              Куда переместить
              <select name="folder" required defaultValue={parent(path)}>
                {items
                  .filter((i) => i.dir && !within(i.path, path))
                  .map((i) => (
                    <option key={i.path}>{i.path}</option>
                  ))}
              </select>
            </label>
          ) : (
            <label>
              Имя
              <input
                name="name"
                autoFocus
                required
                pattern="[^/]+"
                defaultValue={creating ? "" : nameOf(path)}
                placeholder={action === "create" ? "Заметка.md" : ""}
              />
            </label>
          )}
          <button className="primary" disabled={pending}>
            {creating ? "Создать" : titles[action]}
          </button>
        </form>
      )}
    </Panel>
  );
}
