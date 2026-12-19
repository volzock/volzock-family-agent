import { useState } from "react";
import { api } from "./api";

const labels = {
  running: "В работе",
  done: "Готово",
  failed: "Ошибка",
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
        : "Подтверждённых фактов нет"}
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
function Card({ run, send, chatId, busy, notify }) {
  const [text, setText] = useState("");
  const live = run.status === "running";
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
    <details className="run-card" open={live || undefined}>
      <summary>
        {run.agent_id} · {labels[run.status]} ·{" "}
        {Math.max(
          0,
          Math.round((run.finished || Date.now() / 1000) - run.started),
        )}{" "}
        с
      </summary>
      <p>{run.prompt}</p>
      <small>
        {run.model} {run.tokens > 0 && " · " + run.tokens + " токенов"}{" "}
        {run.actions.length > 0 && " · " + run.actions.join(", ")}
      </small>
      {run.answer && <Report run={run} />}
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
          {live && (
            <button type="button" onClick={() => api.control(chatId, run.id)}>
              Остановить
            </button>
          )}
        </form>
      )}
    </details>
  );
}
export default function RunCards({ runs, ...props }) {
  const cards = runs.filter((r) => r.parent_id || r.status !== "done");
  if (!cards.length) return null;
  return (
    <section aria-label="Поручения">
      {cards.map((run) => (
        <Card key={run.id} {...{ run, ...props }} />
      ))}
    </section>
  );
}
