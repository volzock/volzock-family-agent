import { useMemo, useState } from "react";
import { api } from "./api.js";
import PersonAvatar, { personColor } from "./PersonAvatar.jsx";

const COLUMNS = [
  { id: "todo", title: "Сделать" },
  { id: "doing", title: "В работе" },
  { id: "done", title: "Готово" },
];

const STATUS_LABEL = {
  todo: "Сделать",
  doing: "В работе",
  done: "Готово",
};

function timeLabel(task) {
  if (task.start && task.end) return `${task.start}–${task.end}`;
  if (task.start) return `с ${task.start}`;
  if (task.end) return `до ${task.end}`;
  return "без времени";
}

function dueLabel(due) {
  if (!due) return "";
  const [year, month, day] = due.split("-").map(Number);
  if (!year || !month || !day) return due;
  return new Date(year, month - 1, day).toLocaleDateString("ru-RU", { day: "numeric", month: "short" });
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

function PersonLine({ members, id, empty = "Нет исполнителя" }) {
  const member = memberById(members, id);
  return (
    <span className="task-person">
      <PersonAvatar member={member} />
      <span>{member ? member.name : empty}</span>
    </span>
  );
}

export default function TaskBoard({ tasks, epics, members = [], mine, onMine, onReload }) {
  const [taskTitle, setTaskTitle] = useState("");
  const [taskDue, setTaskDue] = useState("");
  const [taskStart, setTaskStart] = useState("");
  const [taskEnd, setTaskEnd] = useState("");
  const [epicTitle, setEpicTitle] = useState("");
  const [epicDescription, setEpicDescription] = useState("");
  const [epicQuery, setEpicQuery] = useState("");
  const [visibleEpics, setVisibleEpics] = useState(null);
  const [boardMenuOpen, setBoardMenuOpen] = useState(false);
  const [menuOpen, setMenuOpen] = useState(false);
  const [epicPickerOpen, setEpicPickerOpen] = useState(false);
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
    () => [{ id: "none", title: "Без эпика", scope: "", description: "Задачи без группы" }, ...epics],
    [epics],
  );
  const selectedEpics = visibleEpics ?? epicOptions.map((item) => item.id);
  const visibleTasks = useMemo(() => {
    return tasks.filter((task) => selectedEpics.includes(task.epic || "none"));
  }, [tasks, selectedEpics]);
  const visibleLabel = epicOptions
    .filter((item) => selectedEpics.includes(item.id))
    .map((item) => item.title)
    .join(", ");
  const allSelected = epicOptions.every((item) => selectedEpics.includes(item.id));
  const openTask = tasks.find((task) => task.id === openId) || null;
  const filteredEpicOptions = epicOptions.filter((item) => {
    const query = epicQuery.trim().toLowerCase();
    if (!query) return true;
    return `${item.title} ${epicText(item)}`.toLowerCase().includes(query);
  });

  function toggleEpic(id) {
    setVisibleEpics((current) => {
      const base = current ?? epicOptions.map((item) => item.id);
      return base.includes(id) ? base.filter((item) => item !== id) : [...base, id];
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
    setOpenId(task.id);
    setEpicPickerOpen(false);
    setDraft({
      title: task.title,
      status: task.status,
      epic: task.epic || "",
      assignee: task.assignee || "",
      due: task.due || "",
      start: task.start || "",
      end: task.end || "",
      note: task.note || "",
    });
  }

  function closePopup() {
    setOpenId("");
    setDraft(null);
    setEpicPickerOpen(false);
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

  const draftEpic = draft?.epic ? epicById[draft.epic] : null;

  return (
    <section className="board">
      {error ? <p className="error">{error}</p> : null}

      <div className="board-menus">
        <div className="calendar-filter">
          <button
            type="button"
            className="ghost"
            aria-expanded={boardMenuOpen}
            onClick={() => {
              setBoardMenuOpen((value) => !value);
              setMenuOpen(false);
            }}
          >
            Меню
          </button>
          {boardMenuOpen ? (
            <div className="popover board-menu" role="dialog" aria-label="Меню доски">
              <label>
                <input type="checkbox" checked={mine} onChange={(e) => onMine(e.target.checked)} />
                <span>Только мои</span>
              </label>
              <form
                onSubmit={async (event) => {
                  event.preventDefault();
                  if (!taskTitle.trim()) return;
                  setError("");
                  try {
                    const onlyEpic = selectedEpics.length === 1 && selectedEpics[0] !== "none" ? selectedEpics[0] : "";
                    await api.addTask({
                      title: taskTitle.trim(),
                      scope: "family",
                      epic: onlyEpic,
                      due: taskDue,
                      start: taskStart,
                      end: taskEnd,
                    });
                    setTaskTitle("");
                    setTaskDue("");
                    setTaskStart("");
                    setTaskEnd("");
                    await onReload();
                  } catch (err) {
                    setError(String(err.message || err));
                  }
                }}
              >
                <input
                  value={taskTitle}
                  onChange={(e) => setTaskTitle(e.target.value)}
                  placeholder="Новая семейная задача"
                />
                <input type="date" value={taskDue} onChange={(e) => setTaskDue(e.target.value)} />
                <input type="time" value={taskStart} onChange={(e) => setTaskStart(e.target.value)} aria-label="С" />
                <input type="time" value={taskEnd} onChange={(e) => setTaskEnd(e.target.value)} aria-label="По" />
                <button type="submit">Добавить</button>
              </form>
            </div>
          ) : null}
        </div>
        <div className="calendar-filter">
          <button
            type="button"
            className="ghost"
            aria-expanded={menuOpen}
            onClick={() => {
              setMenuOpen((value) => !value);
              setBoardMenuOpen(false);
            }}
          >
            {allSelected ? "Все эпики" : visibleLabel || "Эпики"}
          </button>
          {menuOpen ? (
            <div className="popover epic-menu" role="listbox" aria-label="Эпики">
              <input
                value={epicQuery}
                onChange={(e) => setEpicQuery(e.target.value)}
                placeholder="Найти эпик"
              />
              <div className="epic-menu-list">
                {filteredEpicOptions.map((item) => (
                  <div
                    key={item.id}
                    className={`epic-menu-item ${overKey === item.id ? "over" : ""}`}
                    onDragOver={(event) => allowDrop(event, item.id)}
                    onDragLeave={() => setOverKey("")}
                    onDrop={(event) => dropOnEpic(event, item.id === "none" ? "" : item.id)}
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
                      {item.scope ? <i>{item.scope === "personal" ? "личное" : "семья"}</i> : null}
                    </label>
                    {item.id !== "none" ? (
                      editingEpicId === item.id ? (
                        <form
                          onSubmit={async (event) => {
                            event.preventDefault();
                            await api.patchEpic(item.id, { description: editingDescription });
                            setEditingEpicId("");
                            await onReload();
                          }}
                        >
                          <textarea
                            value={editingDescription}
                            onChange={(e) => setEditingDescription(e.target.value)}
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

      <div className="columns">
        {COLUMNS.map((column) => (
          <div
            key={column.id}
            className={`column ${overKey === column.id ? "over" : ""}`}
            onDragOver={(event) => allowDrop(event, column.id)}
            onDragLeave={() => setOverKey("")}
            onDrop={(event) => dropOnColumn(event, column.id)}
          >
            <h2>
              <span className={`status-dot ${column.id}`} />
              {column.title}
              <em>{grouped[column.id].length}</em>
            </h2>
            {grouped[column.id].map((task) => {
              const epic = task.epic ? epicById[task.epic] : null;
              const schedule = scheduleLabel(task);
              return (
                <article
                  key={task.id}
                  className={`task ${draggingId === task.id ? "dragging" : ""}`}
                  draggable
                  onDragStart={(event) => onDragStart(event, task)}
                  onDragEnd={onDragEnd}
                  onClick={() => {
                    if (moved) return;
                    openPopup(task);
                  }}
                >
                  <strong className="task-title">{task.title}</strong>
                  <div className="task-props">
                    <PersonLine members={members} id={task.assignee} />
                    {schedule ? <span className="task-chip">{schedule}</span> : null}
                    {epic ? (
                      <span className="task-tag" style={{ background: `${personColor(epic.id)}22`, color: personColor(epic.id) }}>
                        {epic.title}
                      </span>
                    ) : null}
                    {task.scope === "personal" ? <span className="task-tag">личная</span> : null}
                  </div>
                </article>
              );
            })}
          </div>
        ))}
      </div>

      {openTask && draft ? (
        <div className="task-overlay" onClick={closePopup}>
          <section
            className="task-popup"
            role="dialog"
            aria-modal="true"
            aria-label={openTask.title}
            onClick={(event) => event.stopPropagation()}
          >
            <div className="task-popup-head">
              <h2>{openTask.title}</h2>
              <button type="button" className="ghost" onClick={closePopup}>
                Закрыть
              </button>
            </div>
            <dl className="task-details">
              <div>
                <dt>Статус</dt>
                <dd>{STATUS_LABEL[openTask.status] || openTask.status}</dd>
              </div>
              <div>
                <dt>Эпик</dt>
                <dd>
                  {openTask.epic && epicById[openTask.epic] ? epicById[openTask.epic].title : "без эпика"}
                  {openTask.epic && epicText(epicById[openTask.epic]) ? (
                    <em className="epic-desc">{epicText(epicById[openTask.epic])}</em>
                  ) : null}
                </dd>
              </div>
              <div>
                <dt>Исполнитель</dt>
                <dd><PersonLine members={members} id={openTask.assignee} empty="без исполнителя" /></dd>
              </div>
              <div>
                <dt>Срок</dt>
                <dd>{openTask.due || "без срока"}</dd>
              </div>
              <div>
                <dt>Время</dt>
                <dd>{timeLabel(openTask)}</dd>
              </div>
              <div>
                <dt>Тип</dt>
                <dd>{openTask.scope === "personal" ? "личная" : "семейная"}</dd>
              </div>
              <div>
                <dt>Автор</dt>
                <dd><PersonLine members={members} id={openTask.author} empty="нет" /></dd>
              </div>
              <div>
                <dt>Заметка</dt>
                <dd>{openTask.note || "нет"}</dd>
              </div>
            </dl>
            <form
              className="task-settings"
              onSubmit={async (event) => {
                event.preventDefault();
                await moveTask(openTask.id, draft);
                closePopup();
              }}
            >
              <h3>Изменить</h3>
              <input
                value={draft.title}
                onChange={(e) => setDraft({ ...draft, title: e.target.value })}
                placeholder="Название"
              />
              <select value={draft.status} onChange={(e) => setDraft({ ...draft, status: e.target.value })}>
                <option value="todo">Сделать</option>
                <option value="doing">В работе</option>
                <option value="done">Готово</option>
              </select>
              <div className="epic-picker">
                <button
                  type="button"
                  className="ghost"
                  aria-expanded={epicPickerOpen}
                  onClick={() => setEpicPickerOpen((value) => !value)}
                >
                  {draftEpic ? draftEpic.title : "без эпика"}
                </button>
                {draftEpic && epicText(draftEpic) ? <em>{epicText(draftEpic)}</em> : null}
                {epicPickerOpen ? (
                  <div className="epic-picker-list" role="listbox" aria-label="Выбор эпика">
                    <button
                      type="button"
                      className={!draft.epic ? "active" : ""}
                      onClick={() => {
                        setDraft({ ...draft, epic: "" });
                        setEpicPickerOpen(false);
                      }}
                    >
                      <strong>без эпика</strong>
                      <em>Задачи без группы</em>
                    </button>
                    {epics
                      .filter((epic) => epic.scope === openTask.scope)
                      .map((epic) => (
                        <button
                          key={epic.id}
                          type="button"
                          className={draft.epic === epic.id ? "active" : ""}
                          onClick={() => {
                            setDraft({ ...draft, epic: epic.id });
                            setEpicPickerOpen(false);
                          }}
                        >
                          <strong>{epic.title}</strong>
                          <em>{epicText(epic) || "без описания"}</em>
                        </button>
                      ))}
                  </div>
                ) : null}
              </div>
              <select
                value={draft.assignee}
                onChange={(e) => setDraft({ ...draft, assignee: e.target.value })}
              >
                <option value="">без исполнителя</option>
                {members.map((member) => (
                  <option key={member.id} value={member.id}>
                    {member.name}
                  </option>
                ))}
              </select>
              <input
                type="date"
                value={draft.due}
                onChange={(e) => setDraft({ ...draft, due: e.target.value })}
              />
              <label>
                С
                <input
                  type="time"
                  value={draft.start}
                  onChange={(e) => setDraft({ ...draft, start: e.target.value })}
                />
              </label>
              <label>
                По
                <input
                  type="time"
                  value={draft.end}
                  onChange={(e) => setDraft({ ...draft, end: e.target.value })}
                />
              </label>
              <textarea
                value={draft.note}
                onChange={(e) => setDraft({ ...draft, note: e.target.value })}
                placeholder="Заметка"
              />
              <button type="submit">Сохранить</button>
            </form>
          </section>
        </div>
      ) : null}
    </section>
  );
}
