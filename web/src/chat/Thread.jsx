import { memo, useEffect, useLayoutEffect, useRef, useState } from "react";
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
  ArrowUp,
  Send,
  Square,
} from "lucide-react";
import RunCards from "./RunCards";
const prompts = [
  [CalendarDays, "План на день", "Расскажи о планах на сегодня"],
  [SquareCheckBig, "Мои задачи", "Какие задачи у меня остались?"],
  [ShoppingBasket, "Что купить?", "Покажи список покупок"],
  [CalendarRange, "План недели", "Помоги спланировать неделю"],
];
// Animate the rendered words, keeping Markdown structure and layout stable.
function revealWords() {
  return (tree) => {
    const words = [];
    function split(node) {
      if (node.type !== "text") {
        if (node.children) node.children = node.children.flatMap(split);
        return node;
      }
      if (!node.value.trim()) return node;
      return node.value.split(/(?<=\s)(?=\S)/u).map((value) => {
        const properties = { className: ["reply-word"] };
        words.push(properties);
        return {
          type: "element",
          tagName: "span",
          properties,
          children: [{ type: "text", value }],
        };
      });
    }
    split(tree);
    const step = Math.min(42, 950 / Math.max(1, words.length));
    words.forEach((props, i) => {
      props.style = "animation-delay:" + Math.round(i * step) + "ms";
    });
  };
}

const Answer = memo(function Answer({ text, animate }) {
  // Avoid adding thousands of inline elements for very long replies.
  const fadeOnly = animate && text.length > 3000;
  return (
    <div className={fadeOnly ? "reply-fade" : undefined}>
      <Markdown
        remarkPlugins={[gfm]}
        rehypePlugins={animate && !fadeOnly ? [revealWords] : []}
        skipHtml
        components={{ img: ({ alt }) => <span>{alt}</span> }}
      >
        {text}
      </Markdown>
    </div>
  );
});

export function SendButton({ stop, stopping, disabled, files }) {
  if (stop) {
    return (
      <button
        key="stop"
        type="button"
        className="primary stop-generation"
        title="Остановить генерацию"
        aria-label="Остановить генерацию"
        disabled={stopping}
        onClick={stop}
      >
        {stopping ? (
          <LoaderCircle className="spin" />
        ) : (
          <Square fill="currentColor" />
        )}
        {files && (stopping ? "Останавливаю…" : "Стоп")}
      </button>
    );
  }
  return (
    <button
      key="send"
      className="primary"
      aria-label="Отправить"
      disabled={disabled}
    >
      {files ? (
        <>
          <Send />
          Отправить
        </>
      ) : (
        <ArrowUp />
      )}
    </button>
  );
}

export default function Thread({
  messages,
  live,
  busy,
  fill,
  notify,
  me,
  runs,
  send,
  chatId,
}) {
  const ref = useRef(null);
  const pending = live?.chatId === chatId ? live : null;
  const streaming = Boolean(pending?.text);
  const follow = useRef(true);
  const previous = useRef(null);
  const [arrival, setArrival] = useState(null);
  const last = messages.at(-1);
  const active = runs.filter((r) => !r.message_id && r.status === "running");
  useLayoutEffect(() => {
    const before = previous.current;
    previous.current = { chatId, id: last?.id, streaming };
    if (!before || before.chatId !== chatId || before.streaming || streaming) {
      setArrival(null);
    } else if (last?.role === "assistant" && last.id && before.id !== last.id) {
      setArrival(
        window.matchMedia("(prefers-reduced-motion: reduce)").matches
          ? null
          : last.id,
      );
    }
  }, [chatId, last?.id, last?.role, streaming]);
  useEffect(() => {
    follow.current = true;
  }, [chatId, busy]);
  useLayoutEffect(() => {
    if (follow.current || (busy && !streaming))
      ref.current.scrollTop = ref.current.scrollHeight;
  }, [messages, busy, pending]);
  const progress = active.map((run) => run.id + ":" + run.actions.length).join(",");
  useLayoutEffect(() => {
    if (follow.current && progress) ref.current.scrollTop = ref.current.scrollHeight;
  }, [progress]);
  return (
    <div
      ref={ref}
      className="thread"
      onScroll={({ currentTarget: el }) => {
        follow.current = el.scrollHeight - el.scrollTop - el.clientHeight < 72;
      }}
    >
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
      {messages.map((m, i) => {
        const steps =
          m.role === "assistant"
            ? runs.filter((r) => r.message_id === m.id)
            : [];
        const emptyStop =
          m.content === "Выполнение остановлено." &&
          steps.some((r) => !r.parent_id && r.status === "cancelled");
        return (
          <article className={m.role} key={m.id || i}>
            {m.role === "assistant" && (
              <RunCards {...{ send, chatId, busy, notify }} runs={steps} />
            )}
            {!emptyStop &&
              (m.role === "user" ? (
                <div>{m.content}</div>
              ) : (
                <Answer
                  text={m.content}
                  animate={m.id != null && m.id === arrival}
                />
              ))}
            {m.files?.map((f) => (
              <a key={f.id} href={f.url}>
                Скачать {f.name}
              </a>
            ))}
            {!emptyStop && (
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
            )}
          </article>
        );
      })}
      {pending && (
        <article className="user">
          <div>{pending.message}</div>
        </article>
      )}
      <RunCards
        {...{ send, chatId, busy, notify }}
        streaming={streaming}
        runs={runs.filter(
          (r) =>
            !r.message_id &&
            (r.status !== "done" ||
              active.some((a) => a.turn_id === r.turn_id)),
        )}
      />
      {busy && !streaming && !active.length && (
        <p role="status" className="run-wait">
          <LoaderCircle className="spin" /> Агент работает…
        </p>
      )}
      {streaming && (
        <article className="assistant" aria-busy="true">
          <Answer text={pending.text} animate={false} />
        </article>
      )}
    </div>
  );
}
