import { useEffect, useRef, useState } from "react";
import { ListChecks, LoaderCircle, Plus, Sparkles, X } from "lucide-react";
import { api } from "../api";

export function Progress({ items }) {
  if (!items?.length) return null;
  const done = items.filter((item) => item.done).length;
  return (
    <span
      className={"step-count" + (done === items.length ? " complete" : "")}
      title={`Выполнено подзадач: ${done} из ${items.length}`}
    >
      <ListChecks />
      {done}/{items.length}
    </span>
  );
}

export default function Subtasks({ draft, onChange }) {
  const { title, note, subtasks: items } = draft;
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [ideas, setIdeas] = useState([]);
  const controller = useRef(null);
  const list = useRef(null);
  useEffect(() => () => controller.current?.abort(), []);
  const done = items.filter((item) => item.done).length;
  function update(i, patch) {
    onChange(
      items.map((item, index) => (index === i ? { ...item, ...patch } : item)),
    );
  }
  function add() {
    const blank = items.findIndex((item) => !item.text.trim());
    if (blank < 0) onChange([...items, { text: "", done: false }]);
    requestAnimationFrame(() =>
      list.current
        ?.querySelectorAll("input[type=text]")
        [blank < 0 ? items.length : blank]?.focus(),
    );
  }
  async function generate() {
    setLoading(true);
    setError("");
    const request = new AbortController();
    controller.current = request;
    try {
      const { suggestions } = await api.suggestSubtasks(
        {
          title,
          note,
          existing: items.map((item) => item.text).filter(Boolean),
        },
        request.signal,
      );
      setIdeas(suggestions.map((text) => ({ text, selected: true })));
      if (!suggestions.length)
        setError("Новых пунктов нет. Попробуйте уточнить описание.");
    } catch (err) {
      if (!request.signal.aborted) setError(err.message);
    } finally {
      setLoading(false);
    }
  }
  const existing = new Set(items.map((item) => item.text.trim().toLowerCase()));
  const selected = ideas.filter(
    (i) => i.selected && !existing.has(i.text.toLowerCase()),
  );
  function apply() {
    onChange([
      ...items.filter((i) => i.text.trim()),
      ...selected.map(({ text }) => ({ text, done: false })),
    ]);
    setIdeas([]);
  }
  return (
    <section className="steps" aria-label="Подзадачи">
      <div className="row">
        <h3>
          Подзадачи <Progress items={items} />
        </h3>
        {loading ? (
          <button type="button" onClick={() => controller.current?.abort()}>
            <LoaderCircle className="spin" />
            Отменить
          </button>
        ) : (
          <button
            type="button"
            className="ai"
            disabled={!title.trim()}
            title="Предложить шаги по названию, описанию и текущим подзадачам"
            onClick={generate}
          >
            <Sparkles />
            {ideas.length ? "Ещё вариант" : "Разбить с ИИ"}
          </button>
        )}
      </div>
      {!!items.length && (
        <progress
          value={done}
          max={items.length}
          aria-label="Прогресс подзадач"
        />
      )}
      <div ref={list}>
        {items.map((item, i) => (
          <div className="step" key={i}>
            <input
              type="checkbox"
              checked={item.done}
              aria-label={"Выполнено: " + item.text}
              onChange={(e) => update(i, { done: e.target.checked })}
            />
            <input
              type="text"
              aria-label={"Подзадача " + (i + 1)}
              placeholder="Название подзадачи"
              value={item.text}
              onChange={(e) => update(i, { text: e.target.value })}
              onKeyDown={(e) => {
                if (e.key === "Enter" && !e.nativeEvent.isComposing) {
                  e.preventDefault();
                  add();
                }
              }}
            />
            <button
              type="button"
              title="Удалить подзадачу"
              onClick={() => onChange(items.filter((_, index) => index !== i))}
            >
              <X />
            </button>
          </div>
        ))}
      </div>
      <button type="button" className="add" onClick={add}>
        <Plus />
        Добавить подзадачу
      </button>
      {error && (
        <p role="alert" className="error">
          {error}
        </p>
      )}
      {!!ideas.length && (
        <div className="ideas">
          <h3>
            <Sparkles />
            Предложения ИИ
          </h3>
          <small>
            Выберите шаги и нажмите «Добавить». Затем их можно отредактировать
            перед сохранением.
          </small>
          {ideas.map((item, i) => (
            <label key={item.text}>
              <input
                type="checkbox"
                checked={item.selected}
                onChange={(e) =>
                  setIdeas(
                    ideas.map((idea, index) =>
                      index === i
                        ? { ...idea, selected: e.target.checked }
                        : idea,
                    ),
                  )
                }
              />
              {item.text}
            </label>
          ))}
          <div className="row">
            <button
              type="button"
              disabled={!selected.length || loading}
              className="primary"
              onClick={apply}
            >
              Добавить ({selected.length})
            </button>
            <button
              type="button"
              disabled={loading}
              onClick={() => setIdeas([])}
            >
              Отклонить
            </button>
          </div>
        </div>
      )}
    </section>
  );
}
