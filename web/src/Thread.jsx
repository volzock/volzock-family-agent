import { useEffect, useRef } from "react";
import Markdown from "react-markdown";
import gfm from "remark-gfm";
import {
  Copy,
  Sparkles,
  CalendarDays,
  ShoppingBasket,
  SquareCheckBig,
  CalendarRange,
  LoaderCircle,
} from "lucide-react";
import RunCards from "./RunCards";
const prompts = [
  [CalendarDays, "План на день", "Расскажи о планах на сегодня"],
  [SquareCheckBig, "Мои задачи", "Какие задачи у меня остались?"],
  [ShoppingBasket, "Что купить?", "Покажи список покупок"],
  [CalendarRange, "План недели", "Помоги спланировать неделю"],
];
export default function Thread({
  messages,
  busy,
  fill,
  notify,
  me,
  runs,
  send,
  chatId,
}) {
  const ref = useRef(null);
  useEffect(() => {
    ref.current.scrollTop = ref.current.scrollHeight;
  }, [messages, busy]);
  return (
    <div ref={ref} className="thread">
      {!messages.length && !busy && (
        <div className="welcome">
          <Sparkles />
          <h1>Чем помочь, {me.name}?</h1>
          <div>
            {prompts.map(([Icon, title, text]) => (
              <button key={title} onClick={() => fill(text)}>
                <Icon />
                {title}
              </button>
            ))}
          </div>
        </div>
      )}
      {messages.map((m, i) => (
        <article className={m.role} key={m.id || i}>
          {m.role === "user" ? (
            <div>{m.content}</div>
          ) : (
            <Markdown
              remarkPlugins={[gfm]}
              skipHtml
              components={{ img: ({ alt }) => <span>{alt}</span> }}
            >
              {m.content}
            </Markdown>
          )}
          {m.files?.map((f) => (
            <a key={f.id} href={f.url}>
              Скачать {f.name}
            </a>
          ))}
          {m.role === "assistant" && (
            <RunCards
              {...{ send, chatId, busy, notify }}
              runs={runs.filter((r) => r.message_id === m.id)}
            />
          )}
          <footer>
            {m.created_at && (
              <time>
                {new Date(
                  m.created_at.includes("T")
                    ? m.created_at
                    : m.created_at.replace(" ", "T") + "Z",
                ).toLocaleString("ru-RU", {
                  day: "numeric",
                  month: "short",
                  hour: "2-digit",
                  minute: "2-digit",
                })}
              </time>
            )}
            <button
              title="Копировать"
              onClick={async () => {
                await navigator.clipboard.writeText(m.content);
                notify("Скопировано");
              }}
            >
              <Copy />
            </button>
          </footer>
        </article>
      ))}
      <RunCards
        {...{ send, chatId, busy, notify }}
        runs={runs.filter((r) => !r.message_id)}
      />
      {busy && (
        <p role="status" className="row">
          <LoaderCircle className="spin" />
          Агент работает…
        </p>
      )}
    </div>
  );
}
