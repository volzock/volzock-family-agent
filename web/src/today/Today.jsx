import { Progress } from "../tasks/Subtasks";
import { useEffect, useState } from "react";
import {
  CalendarDays,
  SquareCheckBig,
  ArrowUpRight,
  Sparkles,
  ArrowUp,
  Circle,
} from "lucide-react";
import { api } from "../api";
import { prettyDay, dayKey } from "../ui/Ui";

export default function Today({ me, tasks, go, ask, reload, notify }) {
  const date = dayKey();
  const [events, setEvents] = useState(null);
  const [query, setQuery] = useState("");
  const [error, setError] = useState("");
  useEffect(() => {
    let current = true;
    api
      .calendar(date.slice(0, 7))
      .then((data) => {
        if (current)
          setEvents(
            data
              .filter((e) => e.date === date)
              .sort((a, b) => (a.time || "").localeCompare(b.time || "")),
          );
      })
      .catch((e) => setError(e.message));
    return () => {
      current = false;
    };
  }, [date]);
  const mine = tasks
    .filter(
      (t) =>
        t.status !== "done" &&
        (t.scope === "personal" || t.assignee === me.id || !t.assignee),
    )
    .sort((a, b) => (a.due || "9999").localeCompare(b.due || "9999"));
  const hour = new Date().getHours();
  return (
    <div className="today">
      <div className="banner">
        <span>{prettyDay(date)}</span>
        <h1>
          {hour < 6
            ? "Доброй ночи"
            : hour < 12
              ? "Доброе утро"
              : hour < 18
                ? "Добрый день"
                : "Добрый вечер"}
          , {me.name}!
        </h1>
      </div>
      <form
        className="ask"
        onSubmit={(e) => {
          e.preventDefault();
          ask(query);
        }}
      >
        <Sparkles />
        <input
          placeholder="Спросить семейного агента…"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
        />
        <button className="primary" aria-label="Перейти в чат">
          <ArrowUp />
        </button>
      </form>
      <div className="dashboard">
        {["calendar", "tasks"].map((id) => {
          const cal = id === "calendar";
          return (
            <section className="tile" key={id}>
              <div className="row">
                <h2>
                  {cal ? (
                    <>
                      <CalendarDays />
                      Расписание
                    </>
                  ) : (
                    <>
                      <SquareCheckBig />
                      Мои задачи
                    </>
                  )}
                </h2>
                <button
                  title={cal ? "Открыть календарь" : "Открыть задачи"}
                  onClick={() => go(id)}
                >
                  <ArrowUpRight />
                </button>
              </div>
              {cal ? (
                error ? (
                  <p className="error">{error}</p>
                ) : !events ? (
                  <div className="skeleton" />
                ) : events.length ? (
                  events.slice(0, 6).map((e) => (
                    <div key={e.id} className="entry">
                      <time>{e.time || "Весь день"}</time>
                      <i className={e.scope} />
                      {e.title}
                    </div>
                  ))
                ) : (
                  <p className="empty">На сегодня событий нет</p>
                )
              ) : mine.length ? (
                mine.slice(0, 6).map((t) => (
                  <div key={t.id} className="entry">
                    <button
                      aria-label={"Завершить " + t.title}
                      onClick={async () => {
                        await api.patchTask(t.id, { status: "done" });
                        await reload();
                        notify("Задача выполнена");
                      }}
                    >
                      <Circle />
                    </button>
                    {t.title}
                    <Progress items={t.subtasks} />
                    {t.due && (
                      <time className={t.due < date ? "late" : ""}>
                        {t.due === date
                          ? "Сегодня"
                          : t.due.split("-").reverse().slice(0, 2).join(".")}
                      </time>
                    )}
                  </div>
                ))
              ) : (
                <p className="empty">Все задачи выполнены</p>
              )}
              <button className="link" onClick={() => go(id)}>
                {cal ? "Весь календарь" : "Все задачи"}
                <ArrowUpRight />
              </button>
            </section>
          );
        })}
      </div>
    </div>
  );
}
