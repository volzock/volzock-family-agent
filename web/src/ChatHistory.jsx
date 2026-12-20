import { useEffect, useState } from "react";
import {
  ChevronRight,
  ChevronDown,
  Folder,
  FolderPlus,
  MessageSquare,
  Ellipsis,
  Plus,
  Trash2,
  Pencil,
  FolderInput,
} from "lucide-react";
import { Panel } from "./Ui";
import { api } from "./api";
import "./chatHistory.css";

const format = "application/x-family-chat";
const titles = {
  create: "Новая папка чатов",
  rename: "Переименовать папку",
  deleteFolder: "Удалить папку?",
  deleteChat: "Удалить чат?",
  move: "Переместить чат",
};
const root = { id: "", name: "Без папки" };

export default function ChatHistory({
  chats,
  folders,
  chatId,
  tab,
  busy,
  open,
  newChat,
  refreshHistory,
}) {
  const [folded, setFolded] = useState([]);
  const [menu, setMenu] = useState(null);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");
  const [target, setTarget] = useState(null);
  const disabled = busy || pending;
  const current = chats.find((c) => c.id === chatId)?.folder_id;
  const reveal = (id) => setFolded((prev) => prev.filter((f) => f !== id));
  useEffect(() => {
    reveal(current);
  }, [current, chatId]);
  const groups = new Map([...folders, root].map((f) => [f.id, []]));
  for (const chat of chats)
    (groups.get(chat.folder_id) || groups.get("")).push(chat);
  function show(action, item) {
    setError("");
    setMenu(action ? { action, item } : null);
  }
  async function run(fn) {
    if (disabled) return;
    setPending(true);
    setError("");
    try {
      await fn();
      show(null);
    } catch (e) {
      setError(e.message);
    } finally {
      setPending(false);
    }
  }
  async function move(chat, id) {
    if (chat.folder_id === id) return;
    await api.patchChat(chat.id, { folder_id: id });
    reveal(id);
    await refreshHistory();
  }
  function drop(id) {
    return {
      onDragOver: (e) => {
        if (disabled || !e.dataTransfer.types.includes(format)) return;
        e.preventDefault();
        e.dataTransfer.dropEffect = "move";
        setTarget(id);
      },
      onDragLeave: (e) => {
        if (!e.currentTarget.contains(e.relatedTarget)) setTarget(null);
      },
      onDrop: (e) => {
        e.preventDefault();
        setTarget(null);
        const chat = chats.find((c) => c.id === e.dataTransfer.getData(format));
        if (chat) run(() => move(chat, id));
      },
    };
  }
  const failure = error && (
    <p role="alert" className="error">
      {error}
    </p>
  );
  function dialog() {
    const { action, item } = menu;
    const folder = action === "folder";
    const deleting = action === "deleteFolder" || action === "deleteChat";
    async function submit(data) {
      if (action === "move") return move(item, data.get("folder"));
      if (action === "deleteChat") {
        await api.deleteChat(item.id);
        return refreshHistory(item.id);
      }
      if (action === "deleteFolder") await api.deleteChatFolder(item.id);
      else {
        const saved = await api.saveChatFolder(
          item?.id,
          data.get("name").trim(),
        );
        reveal(saved.id);
      }
      await refreshHistory();
    }
    return (
      <Panel
        title={titles[action] || item.title || item.name}
        close={() => show(null)}
      >
        {failure}
        {action === "chat" || folder ? (
          <div className="history-form">
            {folder ? (
              <>
                <button
                  disabled={disabled}
                  onClick={() => run(() => newChat(item.id))}
                >
                  <Plus />
                  Новый чат в папке
                </button>
                <button onClick={() => show("rename", item)}>
                  <Pencil />
                  Переименовать
                </button>
              </>
            ) : (
              <button onClick={() => show("move", item)}>
                <FolderInput />
                Переместить
              </button>
            )}
            <button
              className="history-danger"
              onClick={() => show(folder ? "deleteFolder" : "deleteChat", item)}
            >
              <Trash2 />
              {folder ? "Удалить папку" : "Удалить чат"}
            </button>
          </div>
        ) : (
          <form
            className="history-form"
            onSubmit={(e) => {
              e.preventDefault();
              const data = new FormData(e.currentTarget);
              run(() => submit(data));
            }}
          >
            {action === "deleteFolder" ? (
              <p>
                Папка «{item.name}» исчезнет. Все её чаты останутся в разделе
                «Без папки».
              </p>
            ) : action === "deleteChat" ? (
              <p>
                История чата «{item.title}» и запуски агентов будут удалены без
                возможности восстановления. Файлы останутся в проводнике.
              </p>
            ) : action === "move" ? (
              <label>
                Куда переместить
                <select name="folder" defaultValue={item.folder_id}>
                  {[root, ...folders].map((f) => (
                    <option key={f.id} value={f.id}>
                      {f.name}
                    </option>
                  ))}
                </select>
              </label>
            ) : (
              <label>
                Название папки
                <input
                  autoFocus
                  name="name"
                  required
                  maxLength={80}
                  defaultValue={item?.name || ""}
                />
              </label>
            )}
            <div className="row">
              <button type="button" onClick={() => show(null)}>
                Отмена
              </button>
              <button
                type="submit"
                className={deleting ? "history-delete" : "primary"}
                disabled={disabled}
              >
                {deleting
                  ? "Удалить"
                  : action === "move"
                    ? "Переместить"
                    : action === "create"
                      ? "Создать"
                      : "Сохранить"}
              </button>
            </div>
          </form>
        )}
      </Panel>
    );
  }
  return (
    <>
      <button
        title="Новый чат"
        className="new"
        disabled={disabled}
        onClick={() => run(() => newChat())}
      >
        <Plus />
        <span>Новый чат</span>
      </button>
      <div className="history-heading">
        <strong>Чаты</strong>
        <button
          className="history-add"
          title="Новая папка чатов"
          aria-label="Новая папка чатов"
          disabled={disabled}
          onClick={() => show("create")}
        >
          <FolderPlus />
        </button>
      </div>
      {!menu && failure}
      <div className="recent">
        {[...folders, root].map((f) => {
          const list = groups.get(f.id);
          const expanded = !folded.includes(f.id);
          return (
            <div
              key={f.id}
              {...drop(f.id)}
              className={target === f.id ? "history-drop" : ""}
            >
              {folders.length > 0 && (
                <div className="history-row history-folder">
                  <button
                    className="history-name"
                    aria-expanded={expanded}
                    title={f.name}
                    onClick={() =>
                      expanded ? setFolded([...folded, f.id]) : reveal(f.id)
                    }
                  >
                    {expanded ? <ChevronDown /> : <ChevronRight />}
                    {f.id && <Folder />}
                    <span>{f.name}</span>
                    <em>{list.length}</em>
                  </button>
                  {f.id && (
                    <button
                      className="history-more"
                      aria-label={"Меню папки " + f.name}
                      disabled={disabled}
                      onClick={() => show("folder", f)}
                    >
                      <Ellipsis />
                    </button>
                  )}
                </div>
              )}
              {(expanded || !folders.length) &&
                list.map((c) => (
                  <div
                    key={c.id}
                    draggable={!disabled}
                    className={
                      "history-row" +
                      (f.id ? " grouped" : "") +
                      (tab === "chat" && chatId === c.id ? " current" : "")
                    }
                    onDragStart={(e) => {
                      e.dataTransfer.effectAllowed = "move";
                      e.dataTransfer.setData(format, c.id);
                    }}
                    onDragEnd={() => setTarget(null)}
                    onContextMenu={(e) => {
                      e.preventDefault();
                      if (!disabled) show("chat", c);
                    }}
                  >
                    <button
                      className="history-name chat-link"
                      title={c.title}
                      aria-current={
                        chatId === c.id && tab === "chat" ? "page" : undefined
                      }
                      disabled={disabled}
                      onClick={() => open(c.id)}
                    >
                      <MessageSquare />
                      <span>{c.title}</span>
                    </button>
                    <button
                      className="history-more"
                      aria-label={"Меню чата " + c.title}
                      disabled={disabled}
                      onClick={() => show("chat", c)}
                    >
                      <Ellipsis />
                    </button>
                  </div>
                ))}
            </div>
          );
        })}
      </div>
      {menu && dialog()}
    </>
  );
}
