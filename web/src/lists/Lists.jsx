import { useEffect, useRef, useState } from "react";
import {
  ArrowDown,
  ArrowUp,
  Check,
  ClipboardList,
  FolderPlus,
  Pencil,
  Plus,
  RefreshCw,
  Trash2,
  Users,
  Lock,
} from "lucide-react";
import { api } from "../api";
import { Panel } from "../ui/Ui";

export default function Lists({ me, notify }) {
  const [scope, setScope] = useState("personal");
  const [rows, setRows] = useState([]);
  const [active, setActive] = useState(null);
  const [dialog, setDialog] = useState(null);
  const [busy, setBusy] = useState(false);
  const [draft, setDraft] = useState("");
  const [error, setError] = useState("");
  const sequence = useRef(0);

  async function load(id, area = scope) {
    const n = ++sequence.current;
    setBusy(true);
    setError("");
    try {
      const all = (await api.lists()).filter((x) => x.scope === area);
      const next = all.find((x) => x.id === id) || all[0];
      const detail = next ? await api.list(next.id) : null;
      if (n !== sequence.current) return;
      setRows(all);
      if (detail?.id !== active?.id) setDraft("");
      setActive(detail);
    } catch (e) {
      setError(e.message);
    } finally {
      if (n === sequence.current) setBusy(false);
    }
  }
  useEffect(() => {
    load(null, scope);
  }, [scope]);

  async function change(action) {
    if (busy) return;
    setBusy(true);
    setError("");
    try {
      const result = await action();
      setDialog(null);
      if (result.items) {
        setActive(result);
        setRows((old) =>
          old.some((x) => x.id === result.id)
            ? old.map((x) => (x.id === result.id ? result : x))
            : [...old, result],
        );
      } else await load();
      return true;
    } catch (e) {
      setError(e.message);
      if (e.status === 409) {
        setDialog(null);
        notify(e.message);
        await load(active.id);
      }
      return false;
    } finally {
      setBusy(false);
    }
  }

  function edit(title, initial, save, description) {
    setError("");
    setDialog({ title, initial, save, description });
  }
  const done = active?.items.filter((x) => x.done).length || 0;
  const total = active?.items.length || 0;
  const owner = active?.owner_id === me.id;
  const create = () =>
    edit("Новый список", "", (title) => api.createList(title, scope));
  return (
    <section className="list-page">
      <div className="row">
        <h1>Списки</h1>
        <button className="primary" onClick={create} disabled={busy}>
          <FolderPlus />
          Создать список
        </button>
      </div>
      <div className="tabs">
        {Object.entries({ personal: "Мои", family: "Семейные" }).map(
          ([id, title]) => (
            <button
              key={id}
              disabled={busy}
              aria-pressed={id === scope}
              onClick={() => {
                if (id !== scope) {
                  setActive(null);
                  setRows([]);
                  setScope(id);
                }
              }}
            >
              {id === "personal" ? <Lock /> : <Users />}
              {title}
            </button>
          ),
        )}
        <button
          className="refresh"
          title="Обновить списки"
          disabled={busy}
          onClick={() => load(active?.id)}
        >
          <RefreshCw />
        </button>
      </div>
      {error && !dialog && (
        <p role="alert" className="error">
          {error}
        </p>
      )}
      {!active ? (
        <div className="list-empty">
          <ClipboardList />
          <h2>
            {busy
              ? "Загрузка…"
              : scope === "family"
                ? "Пока нет семейных списков"
                : "Пока нет личных списков"}
          </h2>
          {!busy && (
            <p>
              {scope === "family"
                ? "Создайте общий список, чтобы отмечать пункты вместе."
                : "Сохраните здесь книги, идеи или планы на поездку."}
            </p>
          )}
        </div>
      ) : (
        <div className="list-layout">
          <div className="list-picker">
            {rows.map((x) => (
              <button
                key={x.id}
                aria-pressed={active.id === x.id}
                disabled={busy}
                onClick={() => load(x.id)}
              >
                <ClipboardList />
                <span>{x.title}</span>
              </button>
            ))}
          </div>
          <article className="list-detail">
            <div className="row">
              <h2>{active.title}</h2>
              {owner && (
                <div className="tabs">
                  <button
                    disabled={busy}
                    title="Переименовать список"
                    onClick={() =>
                      edit("Переименовать список", active.title, (title) =>
                        api.renameList(active, title),
                      )
                    }
                  >
                    <Pencil />
                  </button>
                  <button
                    disabled={busy}
                    title="Удалить список"
                    onClick={() =>
                      edit(
                        "Удалить список?",
                        null,
                        () => api.deleteList(active),
                        `«${active.title}» · пунктов к удалению — ${total}`,
                      )
                    }
                  >
                    <Trash2 />
                  </button>
                </div>
              )}
            </div>
            <small>
              Выполнено {done} из {total}
            </small>
            <progress value={done} max={total || 1} />
            {active.items.map((item, index) => {
              const patch = (fields) =>
                change(() => api.patchListItem(active, item.id, fields));
              return (
                <div key={item.id} className="list-item">
                  <button
                    role="checkbox"
                    aria-checked={item.done}
                    className="item-check"
                    disabled={busy}
                    onClick={() => patch({ done: !item.done })}
                  >
                    <i>{item.done && <Check />}</i>
                    <span>{item.text}</span>
                  </button>
                  <div className="item-actions">
                    <button
                      disabled={busy || !index}
                      title="Выше"
                      onClick={() => patch({ position: index - 1 })}
                    >
                      <ArrowUp />
                    </button>
                    <button
                      disabled={busy || index === total - 1}
                      title="Ниже"
                      onClick={() => patch({ position: index + 1 })}
                    >
                      <ArrowDown />
                    </button>
                    <button
                      disabled={busy}
                      title="Изменить пункт"
                      onClick={() =>
                        edit("Изменить пункт", item.text, (text) =>
                          api.patchListItem(active, item.id, { text }),
                        )
                      }
                    >
                      <Pencil />
                    </button>
                    <button
                      disabled={busy}
                      title="Удалить пункт"
                      onClick={() =>
                        edit(
                          "Удалить пункт?",
                          null,
                          () => api.deleteListItem(active, item.id),
                          item.text,
                        )
                      }
                    >
                      <Trash2 />
                    </button>
                  </div>
                </div>
              );
            })}
            <form
              className="row"
              onSubmit={async (e) => {
                e.preventDefault();
                if (
                  draft.trim() &&
                  (await change(() => api.addListItem(active, draft)))
                )
                  setDraft("");
              }}
            >
              <input
                aria-label="Новый пункт"
                placeholder="Добавить пункт"
                value={draft}
                maxLength={2000}
                disabled={busy}
                onChange={(e) => setDraft(e.target.value)}
              />
              <button
                className="primary"
                disabled={!draft.trim() || busy}
                title="Добавить пункт"
              >
                <Plus />
              </button>
            </form>
          </article>
        </div>
      )}
      {dialog && (
        <Panel
          title={dialog.title}
          close={() => {
            if (!busy) {
              setDialog(null);
              setError("");
            }
          }}
        >
          <form
            className="list-form"
            onSubmit={(e) => {
              e.preventDefault();
              const text = e.target.elements.value?.value.trim();
              if (dialog.initial === null || text)
                change(() => dialog.save(text));
            }}
          >
            <small>
              {scope === "family" ? "Для всей семьи" : "Только для меня"}
            </small>
            {dialog.initial === null ? (
              <p>{dialog.description}</p>
            ) : (
              <input
                name="value"
                aria-label="Текст"
                autoFocus
                defaultValue={dialog.initial}
                maxLength={2000}
                required
                pattern=".*\S.*"
              />
            )}
            {error && (
              <p className="error" role="alert">
                {error}
              </p>
            )}
            <button disabled={busy} className="primary">
              {dialog.initial === null ? "Удалить" : "Сохранить"}
            </button>
          </form>
        </Panel>
      )}
    </section>
  );
}
