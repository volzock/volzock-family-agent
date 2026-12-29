import { useState } from "react";
import {
  ChevronRight,
  Wrench,
  CircleStop,
  LoaderCircle,
  Bot,
  Globe,
  SquareCheckBig,
  CalendarDays,
  List,
  Search,
  FileText,
  Clock,
  Terminal,
  Brain,
  TriangleAlert,
} from "lucide-react";
import { api } from "../api";

const labels = {
  running: "В работе",
  done: "Готово",
  failed: "Ошибка",
  denied: "Нет доступа",
  limited: "Лимит шагов",
  cancelled: "Остановлено",
  interrupted: "Прервано",
};
function Report({ run }) {
  if (run.agent_id !== "explore") return <p>{run.answer}</p>;
  let data;
  try {
    data = JSON.parse(run.answer);
  } catch {
    return <p>{run.answer}</p>;
  }
  return (
    <>
      {data.facts?.length
        ? data.facts.map((f, i) => <p key={i}>{f}</p>)
        : data.deep === false ? "Результаты поиска" : "Подтверждённых фактов нет"}
      {data.gaps && <p>{data.gaps}</p>}
      {data.sources?.map((s) => (
        <p key={s.url}>
          <a href={s.url} target="_blank" rel="noopener noreferrer">
            {s.title || s.url}
          </a>
        </p>
      ))}
    </>
  );
}
const tools = {
  research_plan: ["План исследования", Search],
  research_rank: ["Отбор источников", List],
  research_write: ["Сопоставление данных", FileText],
  web_search: ["Поиск в интернете", Globe],
  web_extract: ["Чтение страницы", Globe],
  list_tasks: ["Просмотр задач", SquareCheckBig],
  add_task: ["Создание задачи", SquareCheckBig],
  update_task: ["Изменение задачи", SquareCheckBig],
  complete_task: ["Завершение задачи", SquareCheckBig],
  list_epics: ["Просмотр эпиков", SquareCheckBig],
  list_events: ["Просмотр календаря", CalendarDays],
  add_event: ["Создание события", CalendarDays],
  update_event: ["Изменение события", CalendarDays],
  delete_event: ["Удаление события", CalendarDays],
  list_lists: ["Просмотр списков", List],
  get_list: ["Чтение списка", List],
  create_list: ["Создание списка", List],
  rename_list: ["Переименование списка", List],
  delete_list: ["Удаление списка", List],
  update_item: ["Изменение пункта", List],
  move_item: ["Перенос пункта", List],
  remove_item: ["Удаление пункта", List],
  set_item_done: ["Отметка в списке", List],
  check_shopping_item: ["Отметка покупки", List],
  list_reminders: ["Просмотр напоминаний", Clock],
  cancel_reminder: ["Отмена напоминания", Clock],
  list_notifications: ["Просмотр уведомлений", Clock],
  list_shopping: ["Список покупок", List],
  add_item: ["Добавление в список", List],
  add_shopping_item: ["Добавление покупки", List],
  set_reminder: ["Создание напоминания", Clock],
  search_memory: ["Поиск в памяти", Search],
  read_memory: ["Чтение памяти", Brain],
  write_memory: ["Обновление памяти", Brain],
  append_memory: ["Дополнение памяти", Brain],
  subagent: ["Передача поручения", Bot],
  list_agents: ["Выбор агента", Bot],
  send_file: ["Отправка файла", FileText],
  skill: ["Загрузка навыка", FileText],
  bash: ["Выполнение команды", Terminal],
};
const outcomes = {
  running: "Выполняется", waiting: "Ждёт подтверждения", done: "Выполнено",
  failed: "Ошибка", denied: "Отклонено", expired: "Время вышло",
  sent: "Поручение передано", started: "Запущено в фоне",
};
export function tool(name) {
  return tools[name.split(".").at(-1)] || [name, Wrench];
}
function duration(run) {
  const seconds = Math.max(
    0,
    Math.round((run.finished || Date.now() / 1000) - run.started),
  );
  return seconds ? seconds + " с" : "< 1 с";
}

function WebProgress({ actions, details }) {
  const last = actions.length - 1;
  return (
    <div className="run-progress" role="status" aria-label="Поисковые запросы">
      {actions.map((name, i) => {
        if (!details[i] || (name !== "web_search" && i !== last)) return null;
        const Icon = name === "web_search" ? Search : Globe;
        return (
          <div key={i} className={i === last ? "current" : ""}>
            <Icon aria-hidden="true" />
            <span>{details[i]}</span>
          </div>
        );
      })}
    </div>
  );
}

function Card({ run, parent, send, chatId, busy, notify, streaming }) {
  const [text, setText] = useState("");
  const live = run.status === "running";
  const child = Boolean(run.parent_id);
  const last = run.actions.at(-1);
  const details = run.action_details || [];
  const showProgress = live && details.some(Boolean);
  if (!child && !last && (run.status === "done" || (live && streaming)))
    return null;
  const Icon = live
    ? LoaderCircle
    : run.status === "failed"
      ? TriangleAlert
      : run.status === "cancelled"
        ? CircleStop
        : child
          ? Bot
          : Wrench;
  const lastState = run.action_states?.at(-1);
  const heading = child && lastState
    ? [parent?.agent_id, run.agent_id, tool(last)[0]].filter(Boolean).join(" → ") +
      " · " + (outcomes[lastState] || labels[run.status])
    : child
    ? run.actions.includes("research_plan")
      ? "Исследование · " + (live ? tool(last)[0] : labels[run.status])
      : showProgress
        ? tool(last)[0]
        : run.agent_id + " · " + labels[run.status]
    : live
      ? last && !streaming
        ? tool(last)[0]
        : "Агент работает…"
      : run.status !== "done"
        ? labels[run.status]
        : run.actions.length === 1
          ? tool(last)[0]
          : "Ход работы";
  async function submit(e) {
    e.preventDefault();
    if (!text.trim()) return;
    if (live) {
      await api.control(chatId, run.id, text.trim());
      notify("Уточнение передано");
    } else
      await send(e, {
        message: "@" + run.agent_id + " " + text.trim(),
        session: run.session_id,
      });
    setText("");
  }
  return (
    <>
      <details className={"run-card " + run.status}>
        <summary>
          <Icon className={live ? "spin" : undefined} />
          <span>{heading}</span>
          {run.actions.length > 1 && (
            <span className="run-count">{run.actions.length}</span>
          )}
          <time>{duration(run)}</time>
          <ChevronRight className="run-chevron" />
        </summary>
        <div className="run-info">
          {child && <p>{run.prompt}</p>}
          {run.actions.length > 0 && (
            <ol>
              {run.actions.map((name, i) => {
                const [label, ToolIcon] = tool(name);
                return (
                  <li key={i} title={name}>
                    <ToolIcon />
                    <span>
                      {label}
                      {run.action_states?.[i] && <small>{outcomes[run.action_states[i]]}</small>}
                      {details[i] && <span className="run-detail">{details[i]}</span>}
                    </span>
                  </li>
                );
              })}
            </ol>
          )}
          {child && run.answer && <Report run={run} />}
          <small>
            {run.model} {run.tokens > 0 && " · " + run.tokens + " токенов"}
          </small>
          {(live ||
            (!busy && run.status === "done" && run.parent_id === chatId)) && (
            <form onSubmit={submit} className="row">
              <input
                aria-label={"Уточнение для " + run.agent_id}
                placeholder="Уточнить поручение…"
                value={text}
                onChange={(e) => setText(e.target.value)}
              />
              <button disabled={!text.trim()}>Отправить</button>
              {live && child && (
                <button type="button" onClick={() => api.control(chatId, run.id)}>
                  Остановить
                </button>
              )}
            </form>
          )}
        </div>
      </details>
      {showProgress && <WebProgress actions={run.actions} details={details} />}
    </>
  );
}
export default function RunCards({ runs, ...props }) {
  const cards = runs.filter(
    (r) => r.parent_id || r.actions.length || r.status !== "done",
  );
  if (!cards.length) return null;
  return (
    <section className="run-activity" aria-label="Ход работы">
      {cards.map((run) => (
        <Card key={run.id} run={run}
          parent={runs.find((p) => p.session_id === run.parent_id && p.turn_id === run.turn_id)}
          {...props} />
      ))}
    </section>
  );
}
