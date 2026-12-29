import { useEffect, useRef, useState } from "react";
import {
  ListChecks,
  X,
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
import { Panel } from "../ui/Ui";
import { api } from "../api";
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
  const recent = useRef(null);
  const [folded, setFolded] = useState([]);
  const [menu, setMenu] = useState(null);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");
  const [selected, setSelected] = useState(null);
  const picked = selected && chats.filter((c) => selected.has(c.id));
  const [target, setTarget] = useState(null);
  const disabled = busy || pending;
  const showGroups = folders.length > 0 || !!selected;
  const current = chats.find((c) => c.id === chatId)?.folder_id;
  const reveal = (id) => setFolded((prev) => prev.filter((f) => f !== id));
  useEffect(() => {
    reveal(current);
    const frame = requestAnimationFrame(() => {
      recent.current
        ?.querySelector(".current")
        ?.scrollIntoView({ block: "nearest" });
    });
    return () => cancelAnimationFrame(frame);
  }, [current, chatId]);
  const groups = new Map([...folders, root].map((f) => [f.id, []]));
  for (const chat of chats)
    (groups.get(chat.folder_id) || groups.get("")).push(chat);
  function toggleSelection(list) {
    setSelected((prev) => {
      const next = new Set(prev);
      const all = list.every((c) => next.has(c.id));
      for (const c of list) {
        if (all) next.delete(c.id);
        else next.add(c.id);
      }
      return next;
    });
  }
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
    const removing =
      action === "deleteChat" ? (Array.isArray(item) ? item : [item]) : [];
    async function submit(data, withChat) {
      if (action === "move") return move(item, data.get("folder"));
      if (action === "deleteChat") {
        const ids = removing.map((c) => c.id);
        if (ids.length === 1) await api.deleteChat(ids[0]);
        else await api.deleteChats(ids);
        setSelected(null);
        show(null);
        return refreshHistory(ids.includes(chatId) ? chatId : undefined);
      }
      if (action === "deleteFolder") await api.deleteChatFolder(item.id);
      else {
        const saved = await api.saveChatFolder(
          item?.id,
          data.get("name").trim(),
        );
        reveal(saved.id);
        if (withChat) {
          try {
            await newChat(saved.id);
          } catch (e) {
            show("folder", saved);
            await refreshHistory();
            throw e;
          }
          return;
        }
      }
      await refreshHistory();
    }
    return (
      <Panel
        title={
          removing.length > 1
            ? "Удалить выбранные чаты?"
            : titles[action] || item.title || item.name
        }
        close={() => !pending && show(null)}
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
              const withChat = e.nativeEvent.submitter?.value === "with-chat";
              run(() => submit(data, withChat));
            }}
          >
            {action === "deleteFolder" ? (
              <p>
                Папка «{item.name}» исчезнет. Все её чаты останутся в разделе
                «Без папки».
              </p>
            ) : action === "deleteChat" ? (
              <div className="chat-confirm">
                <ul>
                  {removing.map((chat) => (
                    <li key={chat.id}>
                      <strong>{chat.title}</strong>
                      <small>
                        {folders.find((f) => f.id === chat.folder_id)?.name ||
                          root.name}{" "}
                        · {chat.agent_id}
                      </small>
                    </li>
                  ))}
                </ul>
                <p>
                  Переписку и историю запусков нельзя будет восстановить. Файлы
                  останутся в проводнике.
                </p>
              </div>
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
              {action !== "create" && (
                <button
                  type="button"
                  disabled={pending}
                  onClick={() => show(null)}
                >
                  Отмена
                </button>
              )}
              <button
                type="submit"
                className={deleting ? "history-delete" : "primary"}
                disabled={disabled}
              >
                {removing.length > 1
                  ? "Удалить (" + removing.length + ")"
                  : deleting
                    ? "Удалить"
                    : action === "move"
                      ? "Переместить"
                      : action === "create"
                        ? "Создать"
                        : "Сохранить"}
              </button>
              {action === "create" && (
                <button
                  type="submit"
                  className="outline"
                  value="with-chat"
                  disabled={disabled}
                >
                  <MessageSquare /> Создать с чатом
                </button>
              )}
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
        disabled={disabled || !!selected}
        onClick={() => run(() => newChat())}
      >
        <Plus />
        <span>Новый чат</span>
      </button>
      {selected ? (
        <div className="history-heading history-selection">
          <strong aria-live="polite">Выбрано {picked.length}</strong>
          <button
            className="history-add history-trash"
            aria-label="Удалить выбранные"
            title="Удалить выбранные"
            disabled={disabled || !picked.length}
            onClick={() => show("deleteChat", picked)}
          >
            <Trash2 />
          </button>
          <button
            className="history-add"
            aria-label="Отменить выбор"
            title="Отменить выбор"
            disabled={pending}
            onClick={() => setSelected(null)}
          >
            <X />
          </button>
        </div>
      ) : (
        <div className="history-heading">
          <strong>Чаты</strong>
          <button
            className="history-add"
            title="Выбрать чаты"
            aria-label="Выбрать чаты"
            disabled={disabled}
            onClick={() => setSelected(new Set())}
          >
            <ListChecks />
          </button>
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
      )}
      {!menu && failure}
      <div className="recent" ref={recent}>
        {[...folders, root].map((f) => {
          const list = groups.get(f.id);
          const expanded = !folded.includes(f.id);
          return (
            <div
              key={f.id}
              {...(selected ? {} : drop(f.id))}
              className={target === f.id ? "history-drop" : ""}
            >
              {showGroups && (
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
                  {selected && list.length > 0 && (
                    <input
                      type="checkbox"
                      aria-label={"Выбрать все чаты · " + f.name}
                      disabled={disabled}
                      checked={list.every((c) => selected.has(c.id))}
                      onChange={() => toggleSelection(list)}
                    />
                  )}
                  {f.id && !selected && (
                    <button
                      className="history-create"
                      title={"Новый чат в папке «" + f.name + "»"}
                      aria-label={"Новый чат в папке «" + f.name + "»"}
                      disabled={disabled}
                      onClick={() => run(() => newChat(f.id))}
                    >
                      <Plus />
                    </button>
                  )}
                  {f.id && !selected && (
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
              {(expanded || !showGroups) &&
                list.map((c) => (
                  <div
                    key={c.id}
                    draggable={!disabled && !selected}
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
                      if (!disabled && !selected) show("chat", c);
                    }}
                  >
                    {selected ? (
                      <label className="history-check">
                        <input
                          type="checkbox"
                          checked={selected.has(c.id)}
                          disabled={disabled}
                          onChange={() => toggleSelection([c])}
                        />
                        <span>{c.title}</span>
                      </label>
                    ) : (
                      <>
                        <button
                          className="history-name chat-link"
                          onKeyDown={(e) => {
                            if (e.key === "Delete") {
                              e.preventDefault();
                              show("deleteChat", c);
                            }
                          }}
                          title={c.title}
                          aria-current={
                            chatId === c.id && tab === "chat"
                              ? "page"
                              : undefined
                          }
                          disabled={disabled}
                          onClick={() => open(c.id)}
                        >
                          <MessageSquare />
                          <span>{c.title}</span>
                        </button>
                        <button
                          className="history-more history-trash"
                          disabled={disabled}
                          title="Удалить чат"
                          aria-label={"Удалить чат «" + c.title + "»"}
                          onClick={() => show("deleteChat", c)}
                        >
                          <Trash2 />
                        </button>
                        <button
                          className="history-more chat-options"
                          aria-label={"Меню чата " + c.title}
                          disabled={disabled}
                          onClick={() => show("chat", c)}
                        >
                          <Ellipsis />
                        </button>
                      </>
                    )}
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
