import Subtasks, { Progress } from "./Subtasks";
import { Panel, useDismiss, dayKey } from "../ui/Ui";
import {
  Plus,
  Columns3,
  List,
  CalendarDays,
  Lock,
  Layers,
  ChevronDown,
  Search,
} from "lucide-react";
import { useMemo, useState } from "react";
import { api } from "../api.js";
import PersonAvatar, { personColor } from "../ui/PersonAvatar.jsx";

const COLUMNS = [
  { id: "todo", title: "Сделать" },
  { id: "doing", title: "В работе" },
  { id: "done", title: "Готово" },
];

function timeLabel(task) {
  if (task.start && task.end) return `${task.start}–${task.end}`;
  if (task.start) return `с ${task.start}`;
  if (task.end) return `до ${task.end}`;
  return "без времени";
}

function dueLabel(due) {
  if (!due) return "";
  if (due === dayKey()) return "Сегодня";
  const [year, month, day] = due.split("-").map(Number);
  if (!year || !month || !day) return due;
  return new Date(year, month - 1, day).toLocaleDateString("ru-RU", {
    day: "numeric",
    month: "short",
  });
}

function scheduleLabel(task) {
  const parts = [];
  if (task.due) parts.push(dueLabel(task.due));
  if (task.start || task.end) parts.push(timeLabel(task));
  return parts.join(" · ");
}

function epicText(epic) {
  return (epic?.description || epic?.note || "").trim();
}

function memberById(members, id) {
  if (!id) return null;
  return members.find((member) => member.id === id) || { id, name: id };
}

export default function TaskBoard({
  tasks,
  epics,
  members,
  mine,
  onMine,
  onReload,
  notify,
}) {
  const [list, setList] = useState(false);
  const [query, setQuery] = useState("");
  const [saving, setSaving] = useState(false);
  const [epicTitle, setEpicTitle] = useState("");
  const [epicDescription, setEpicDescription] = useState("");
  const [epicQuery, setEpicQuery] = useState("");
  const [visibleEpics, setVisibleEpics] = useState(null);
  const [menuOpen, setMenuOpen] = useState(false);
  const menu = useDismiss(menuOpen, () => setMenuOpen(false));
  const [editingEpicId, setEditingEpicId] = useState("");
  const [editingDescription, setEditingDescription] = useState("");
  const [openId, setOpenId] = useState("");
  const [draft, setDraft] = useState(null);
  const [error, setError] = useState("");
  const [draggingId, setDraggingId] = useState("");
  const [overKey, setOverKey] = useState("");
  const [moved, setMoved] = useState(false);

  const epicById = useMemo(() => {
    const map = {};
    for (const epic of epics) map[epic.id] = epic;
    return map;
  }, [epics]);

  const epicOptions = useMemo(
    () => [
      {
        id: "none",
        title: "Без эпика",
        scope: "",
        description: "Задачи без группы",
      },
      ...epics,
    ],
    [epics],
  );
  const selectedEpics = visibleEpics ?? epicOptions.map((item) => item.id);
  const visibleTasks = useMemo(() => {
    return tasks.filter(
      (task) =>
        task.title.toLowerCase().includes(query.toLowerCase()) &&
        (visibleEpics === null || selectedEpics.includes(task.epic || "none")),
    );
  }, [tasks, selectedEpics, query, visibleEpics]);
  const visibleLabel = epicOptions
    .filter((item) => selectedEpics.includes(item.id))
    .map((item) => item.title)
    .join(", ");
  const allSelected = epicOptions.every((item) =>
    selectedEpics.includes(item.id),
  );
  const openTask = tasks.find((task) => task.id === openId) || null;
  const filteredEpicOptions = epicOptions.filter((item) => {
    const query = epicQuery.trim().toLowerCase();
    if (!query) return true;
    return `${item.title} ${epicText(item)}`.toLowerCase().includes(query);
  });

  function toggleEpic(id) {
    setVisibleEpics((current) => {
      const base = current ?? epicOptions.map((item) => item.id);
      return base.includes(id)
        ? base.filter((item) => item !== id)
        : [...base, id];
    });
  }

  const grouped = useMemo(() => {
    const map = { todo: [], doing: [], done: [] };
    for (const task of visibleTasks) {
      (map[task.status] || map.todo).push(task);
    }
    return map;
  }, [visibleTasks]);

  async function moveTask(taskId, patch) {
    setError("");
    try {
      await api.patchTask(taskId, patch);
      await onReload();
    } catch (err) {
      setError(String(err.message || err));
    }
  }

  function openPopup(task) {
    setError("");
    setOpenId(task.id);

    setDraft({
      title: task.title,
      status: task.status,
      epic: task.epic || "",
      assignee: task.assignee || "",
      due: task.due || "",
      start: task.start || "",
      end: task.end || "",
      note: task.note || "",
      subtasks: task.subtasks || [],
    });
  }

  function closePopup() {
    setError("");
    setOpenId("");
    setDraft(null);
  }

  function onDragStart(event, task) {
    event.dataTransfer.setData("text/plain", task.id);
    event.dataTransfer.effectAllowed = "move";
    setDraggingId(task.id);
    setMoved(true);
  }

  function onDragEnd() {
    setDraggingId("");
    setOverKey("");
    setTimeout(() => setMoved(false), 0);
  }

  function allowDrop(event, key) {
    event.preventDefault();
    event.dataTransfer.dropEffect = "move";
    setOverKey(key);
  }

  async function dropOnColumn(event, status) {
    event.preventDefault();
    const taskId = event.dataTransfer.getData("text/plain");
    setOverKey("");
    setDraggingId("");
    if (!taskId) return;
    const task = tasks.find((item) => item.id === taskId);
    if (!task || task.status === status) return;
    await moveTask(taskId, { status });
  }

  async function dropOnEpic(event, epicId) {
    event.preventDefault();
    const taskId = event.dataTransfer.getData("text/plain");
    setOverKey("");
    setDraggingId("");
    if (!taskId) return;
    const task = tasks.find((item) => item.id === taskId);
    if (!task) return;
    const epic = epicId ? epicById[epicId] : null;
    if (epic && epic.scope !== task.scope) return;
    if ((task.epic || "") === (epicId || "")) return;
    await moveTask(taskId, { epic: epicId || "" });
  }

  function create(status = "todo") {
    const epic = selectedEpics.length === 1 ? epicById[selectedEpics[0]] : null;
    openPopup({ id: "", title: "", status, epic: epic?.id });
    setDraft((prev) => ({ ...prev, scope: epic?.scope || "family" }));
  }
  async function save(e) {
    e.preventDefault();
    if (saving || !draft.title.trim()) return;
    setSaving(true);
    try {
      const payload = {
        ...draft,
        title: draft.title.trim(),
        subtasks: draft.subtasks.filter((item) => item.text.trim()),
      };
      if (openId && draft.subtasks === openTask?.subtasks)
        delete payload.subtasks;
      if (openId) await api.patchTask(openId, payload);
      else await api.addTask(payload);
      closePopup();
      notify(openId ? "Изменения сохранены" : "Задача создана");
      await onReload();
    } catch (err) {
      setError(err.message);
    } finally {
      setSaving(false);
    }
  }
  const field = (key) => ({
    value: draft[key],
    onChange: (e) => setDraft({ ...draft, [key]: e.target.value }),
  });
  const scope = openTask?.scope || draft?.scope;
  return (
    <section className="board">
      <div className="row">
        <h1>Задачи</h1>
        <button className="primary" onClick={() => create()}>
          <Plus />
          Создать задачу
        </button>
      </div>
      {error && !draft && <p className="error">{error}</p>}
      <div className="toolbar">
        <div className="tabs">
          <button aria-pressed={!list} onClick={() => setList(false)}>
            <Columns3 />
            Доска
          </button>
          <button aria-pressed={list} onClick={() => setList(true)}>
            <List />
            Список
          </button>
        </div>
        <label className="search">
          <Search />
          <input
            placeholder="Поиск задач"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
          />
        </label>
        <button
          className="outline"
          aria-pressed={mine}
          onClick={() => onMine(!mine)}
        >
          Только мои
        </button>
        <div className="calendar-filter" ref={menu}>
          <button
            className="outline"
            aria-expanded={menuOpen}
            onDragEnter={() => setMenuOpen(true)}
            onClick={() => setMenuOpen(!menuOpen)}
          >
            <Layers />
            <span>
              {allSelected ? "Все эпики" : visibleLabel || "Нет эпиков"}
            </span>
            <ChevronDown />
          </button>
          {menuOpen ? (
            <div
              className="popover epic-menu"
              role="listbox"
              aria-label="Эпики"
            >
              <input
                value={epicQuery}
                onChange={(e) => setEpicQuery(e.target.value)}
                placeholder="Найти эпик"
              />
              <button onClick={() => setVisibleEpics(allSelected ? [] : null)}>
                {allSelected ? "Снять выделение" : "Выбрать все"}
              </button>
              <div className="epic-menu-list">
                {filteredEpicOptions.map((item) => (
                  <div
                    key={item.id}
                    className={`epic-menu-item ${overKey === item.id ? "over" : ""}`}
                    onDragOver={(event) => allowDrop(event, item.id)}
                    onDragLeave={() => setOverKey("")}
                    onDrop={(event) =>
                      dropOnEpic(event, item.id === "none" ? "" : item.id)
                    }
                  >
                    <label>
                      <input
                        type="checkbox"
                        checked={selectedEpics.includes(item.id)}
                        onChange={() => toggleEpic(item.id)}
                      />
                      <span>
                        <strong>{item.title}</strong>
                        <em>{epicText(item) || "без описания"}</em>
                      </span>
                      {item.scope ? (
                        <i>{item.scope === "personal" ? "личное" : "семья"}</i>
                      ) : null}
                    </label>
                    {item.id !== "none" ? (
                      editingEpicId === item.id ? (
                        <form
                          onSubmit={async (event) => {
                            event.preventDefault();
                            await api.patchEpic(item.id, {
                              description: editingDescription,
                            });
                            setEditingEpicId("");
                            await onReload();
                          }}
                        >
                          <textarea
                            value={editingDescription}
                            onChange={(e) =>
                              setEditingDescription(e.target.value)
                            }
                            placeholder="Описание эпика"
                          />
                          <button type="submit">Сохранить описание</button>
                        </form>
                      ) : (
                        <button
                          type="button"
                          className="ghost"
                          onClick={() => {
                            setEditingEpicId(item.id);
                            setEditingDescription(epicText(item));
                          }}
                        >
                          Описание
                        </button>
                      )
                    ) : null}
                  </div>
                ))}
              </div>
              <form
                onSubmit={async (event) => {
                  event.preventDefault();
                  if (!epicTitle.trim()) return;
                  const created = await api.addEpic({
                    title: epicTitle.trim(),
                    description: epicDescription.trim(),
                    scope: "family",
                  });
                  setEpicTitle("");
                  setEpicDescription("");
                  setVisibleEpics([created.id]);
                  await onReload();
                }}
              >
                <input
                  value={epicTitle}
                  onChange={(e) => setEpicTitle(e.target.value)}
                  placeholder="Новый семейный эпик"
                />
                <textarea
                  value={epicDescription}
                  onChange={(e) => setEpicDescription(e.target.value)}
                  placeholder="Описание эпика"
                />
                <button type="submit">Создать эпик</button>
              </form>
            </div>
          ) : null}
        </div>
      </div>

      <div className={list ? "columns list" : "columns"}>
        {COLUMNS.map((c) => (
          <section
            key={c.id}
            className={"column " + c.id + (overKey === c.id ? " over" : "")}
            onDragOver={(e) => allowDrop(e, c.id)}
            onDragLeave={() => setOverKey("")}
            onDrop={(e) => dropOnColumn(e, c.id)}
          >
            <div className="row">
              <h3>
                <i />
                {c.title}
                <small>{grouped[c.id].length}</small>
              </h3>
              <button
                title={"Добавить в " + c.title}
                onClick={() => create(c.id)}
              >
                <Plus />
              </button>
            </div>
            {grouped[c.id].map((t) => {
              const epic = epicById[t.epic],
                schedule = scheduleLabel(t),
                person = memberById(members, t.assignee);
              return (
                <button
                  key={t.id}
                  className={"task" + (draggingId === t.id ? " dragging" : "")}
                  draggable
                  onDragStart={(e) => onDragStart(e, t)}
                  onDragEnd={onDragEnd}
                  onClick={() => {
                    if (!moved) openPopup(t);
                  }}
                >
                  {epic && (
                    <span
                      className="tag"
                      style={{ "--tag": personColor(epic.id) }}
                    >
                      {epic.title}
                    </span>
                  )}
                  <strong>{t.title}</strong>
                  <div className="props">
                    <Progress items={t.subtasks} />
                    {t.scope === "personal" && <Lock aria-label="Личная" />}
                    {schedule && (
                      <span
                        className={
                          t.status !== "done" && t.due && t.due < dayKey()
                            ? "late"
                            : t.due === dayKey()
                              ? "accent"
                              : ""
                        }
                      >
                        <CalendarDays />
                        {schedule}
                      </span>
                    )}
                    <span title={person?.name || "Без исполнителя"}>
                      <PersonAvatar member={person} />
                    </span>
                  </div>
                </button>
              );
            })}
            <button className="add" onClick={() => create(c.id)}>
              <Plus />
              Добавить
            </button>
          </section>
        ))}
      </div>
      {draft && (
        <Panel title={openId ? "Задача" : "Новая задача"} close={closePopup}>
          <form className="editor" onSubmit={save}>
            <input
              required
              autoFocus
              aria-label="Название"
              placeholder="Название задачи"
              {...field("title")}
            />
            <textarea
              placeholder="Добавить описание…"
              rows={2}
              {...field("note")}
            />
            <Subtasks
              draft={draft}
              onChange={(subtasks) =>
                setDraft((prev) => ({ ...prev, subtasks }))
              }
            />
            <label>
              Статус
              <select {...field("status")}>
                {COLUMNS.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.title}
                  </option>
                ))}
              </select>
            </label>
            <label>
              Тип
              <select
                value={scope}
                disabled={!!openId}
                onChange={(e) =>
                  setDraft({ ...draft, scope: e.target.value, epic: "" })
                }
              >
                <option value="family">Семейная</option>
                <option value="personal">Личная</option>
              </select>
            </label>
            <label>
              Исполнитель
              <select {...field("assignee")}>
                <option value="">Без исполнителя</option>
                {members.map((m) => (
                  <option key={m.id} value={m.id}>
                    {m.name}
                  </option>
                ))}
              </select>
            </label>
            <label>
              Эпик
              <select {...field("epic")}>
                <option value="">Без эпика</option>
                {epics
                  .filter((e) => e.scope === scope)
                  .map((e) => (
                    <option key={e.id} value={e.id}>
                      {e.title}
                    </option>
                  ))}
              </select>
            </label>
            {epicText(epicById[draft.epic]) && (
              <small>{epicText(epicById[draft.epic])}</small>
            )}
            <label>
              Срок
              <input type="date" {...field("due")} />
            </label>
            <label>
              Начало
              <input type="time" {...field("start")} />
            </label>
            <label>
              Конец
              <input type="time" {...field("end")} />
            </label>
            {openTask && (
              <small>
                Автор · {memberById(members, openTask.author)?.name}
              </small>
            )}
            {error && <p className="error">{error}</p>}
            <button
              className="primary"
              disabled={saving || !draft.title.trim()}
            >
              {openId ? "Сохранить" : "Создать"}
            </button>
          </form>
        </Panel>
      )}
    </section>
  );
}
