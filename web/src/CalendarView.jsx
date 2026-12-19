import { useEffect, useMemo, useState } from "react";
import { api } from "./api.js";

const WEEKDAYS = ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"];
const MONTHS = [
  "Январь",
  "Февраль",
  "Март",
  "Апрель",
  "Май",
  "Июнь",
  "Июль",
  "Август",
  "Сентябрь",
  "Октябрь",
  "Ноябрь",
  "Декабрь",
];

function monthKey(date) {
  return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, "0")}`;
}

function isoDay(date) {
  return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, "0")}-${String(date.getDate()).padStart(2, "0")}`;
}

function buildCells(cursor) {
  const first = new Date(cursor.getFullYear(), cursor.getMonth(), 1);
  const startOffset = (first.getDay() + 6) % 7;
  const start = new Date(first);
  start.setDate(1 - startOffset);
  return Array.from({ length: 42 }, (_, index) => {
    const day = new Date(start);
    day.setDate(start.getDate() + index);
    return day;
  });
}

function sourceKey(event, memberId) {
  if (event.scope === "family" || event.owner === "family") return "family";
  if (!event.owner || event.owner === memberId) return "me";
  return event.owner;
}

export default function CalendarView({ me, members }) {
  const today = isoDay(new Date());
  const [cursor, setCursor] = useState(() => new Date());
  const [selected, setSelected] = useState(today);
  const [events, setEvents] = useState([]);
  const [access, setAccess] = useState({ viewable: [], grants: [] });
  const [visible, setVisible] = useState(["family", "me"]);
  const [menuOpen, setMenuOpen] = useState(false);
  const [title, setTitle] = useState("");
  const [time, setTime] = useState("");
  const [scope, setScope] = useState("family");
  const [error, setError] = useState("");

  const month = monthKey(cursor);

  async function load(nextMonth = month) {
    const accessInfo = await api.calendarAccess();
    setAccess(accessInfo);
    const own = await api.calendar(nextMonth);
    const shared = [];
    for (const item of accessInfo.viewable) {
      if (!item.allowed) continue;
      shared.push(...(await api.calendar(nextMonth, item.id)));
    }
    setEvents([...own, ...shared]);
  }

  useEffect(() => {
    load().catch((err) => setError(String(err.message || err)));
  }, [month]);

  const shown = useMemo(
    () => events.filter((event) => visible.includes(sourceKey(event, me.id))),
    [events, visible, me.id],
  );

  const byDay = useMemo(() => {
    const map = {};
    for (const event of shown) {
      (map[event.date] ||= []).push(event);
    }
    return map;
  }, [shown]);

  const dayEvents = byDay[selected] || [];
  const cells = buildCells(cursor);
  const options = [
    { id: "family", name: "Семейный", allowed: true },
    { id: "me", name: "Мой", allowed: true },
    ...access.viewable,
  ];
  const visibleLabel = options
    .filter((item) => visible.includes(item.id))
    .map((item) => item.name)
    .join(", ");

  function toggleSource(id, allowed) {
    if (!allowed) return;
    setVisible((current) =>
      current.includes(id) ? current.filter((item) => item !== id) : [...current, id],
    );
  }

  function sourceName(event) {
    const key = sourceKey(event, me.id);
    return options.find((item) => item.id === key)?.name || key;
  }

  return (
    <section className="calendar">
      <div className="calendar-toolbar">
        <div className="row">
          <button
            className="ghost"
            onClick={() => setCursor(new Date(cursor.getFullYear(), cursor.getMonth() - 1, 1))}
          >
            Назад
          </button>
          <strong>
            {MONTHS[cursor.getMonth()]} {cursor.getFullYear()}
          </strong>
          <button
            className="ghost"
            onClick={() => setCursor(new Date(cursor.getFullYear(), cursor.getMonth() + 1, 1))}
          >
            Вперёд
          </button>
        </div>
        <div className="calendar-filter">
          <button type="button" className="ghost" aria-expanded={menuOpen} onClick={() => setMenuOpen((value) => !value)}>
            {visibleLabel || "Календари"}
          </button>
          {menuOpen ? (
            <div className="popover calendar-menu" role="listbox" aria-label="Какие календари показывать">
              {options.map((item) => (
                <label key={item.id}>
                  <input
                    type="checkbox"
                    checked={visible.includes(item.id)}
                    disabled={!item.allowed}
                    onChange={() => toggleSource(item.id, item.allowed)}
                  />
                  <span>{item.name}</span>
                  {item.id !== "family" && item.id !== "me" ? (
                    <em>{item.allowed ? "просмотр" : item.pending ? "ждём ответа" : "закрыт"}</em>
                  ) : null}
                  {item.id !== "family" && item.id !== "me" && !item.allowed && !item.pending ? (
                    <button
                      type="button"
                      className="ghost"
                      onClick={async (event) => {
                        event.preventDefault();
                        event.stopPropagation();
                        await api.requestCalendar(item.id);
                        await load();
                      }}
                    >
                      Попросить
                    </button>
                  ) : null}
                </label>
              ))}
            </div>
          ) : null}
        </div>
      </div>

      {error ? <p className="error">{error}</p> : null}

      <>
          <div className="calendar-grid">
            {WEEKDAYS.map((day) => (
              <div key={day} className="calendar-weekday">
                {day}
              </div>
            ))}
            {cells.map((day) => {
              const key = isoDay(day);
              const inMonth = day.getMonth() === cursor.getMonth();
              return (
                <button
                  key={key}
                  className={[
                    "calendar-day",
                    inMonth ? "" : "muted",
                    key === selected ? "selected" : "",
                    key === today ? "today" : "",
                  ]
                    .filter(Boolean)
                    .join(" ")}
                  onClick={() => setSelected(key)}
                >
                  <span>{day.getDate()}</span>
                  {(byDay[key] || []).slice(0, 3).map((event) => (
                    <em key={event.id} className={sourceKey(event, me.id) === "me" ? "mine" : sourceKey(event, me.id) === "family" ? "family" : "other"}>
                      {event.time ? `${event.time} ` : ""}
                      {event.title}
                    </em>
                  ))}
                </button>
              );
            })}
          </div>

          <section className="calendar-day-panel">
            <h2>{selected}</h2>
            {dayEvents.length === 0 ? <p className="empty">В этот день событий нет.</p> : null}
            {dayEvents.map((event) => (
              <article key={event.id} className="task">
                <strong>
                  {event.time ? `${event.time} · ` : ""}
                  {event.title}
                </strong>
                <p>
                  {sourceName(event)}
                  {event.participants?.length ? ` · ${event.participants.join(", ")}` : ""}
                </p>
                {event.editable ? (
                  <button
                    className="ghost"
                    onClick={async () => {
                      await api.deleteEvent(event.id);
                      await load();
                    }}
                  >
                    Удалить
                  </button>
                ) : (
                  <p className="empty">Только просмотр</p>
                )}
              </article>
            ))}

            <form
                className="calendar-form"
                onSubmit={async (event) => {
                  event.preventDefault();
                  if (!title.trim()) return;
                  await api.addEvent({
                    title: title.trim(),
                    date: selected,
                    time,
                    scope,
                  });
                  setTitle("");
                  setTime("");
                  await load();
                }}
              >
                <input
                  value={title}
                  onChange={(e) => setTitle(e.target.value)}
                  placeholder="Новое событие"
                />
                <input value={time} onChange={(e) => setTime(e.target.value)} placeholder="ЧЧ:ММ" />
                <select value={scope} onChange={(e) => setScope(e.target.value)}>
                  <option value="family">Семейный</option>
                  <option value="personal">Личный</option>
                </select>
                <button type="submit">Добавить</button>
              </form>
          </section>
      </>

      {access.grants.length ? (
        <section className="card">
          <p>Сейчас ваш календарь открыт для просмотра:</p>
          {access.grants.map((grant, index) => {
            const names = grant.family
              ? ["вся семья"]
              : (grant.viewers || []).map(
                  (id) => members.find((member) => member.id === id)?.name || id,
                );
            return (
              <div key={`${grant.owner}-${index}`} className="row">
                <span>{names.join(", ")}</span>
                {(grant.viewers || []).map((viewer) => (
                  <button
                    key={viewer}
                    className="ghost"
                    onClick={async () => {
                      await api.revokeCalendar(viewer);
                      await load();
                    }}
                  >
                    Закрыть для {members.find((member) => member.id === viewer)?.name || viewer}
                  </button>
                ))}
              </div>
            );
          })}
        </section>
      ) : null}
      <p className="empty">Вы вошли как {me.name}. Чужой календарь можно только смотреть после разрешения.</p>
    </section>
  );
}
