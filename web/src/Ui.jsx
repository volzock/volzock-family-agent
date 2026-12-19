import { useEffect, useRef } from "react";
import {
  X,
  HouseHeart,
  MessageSquare,
  CalendarDays,
  SquareCheckBig,
  Sun,
  PanelLeft,
  Plus,
  Moon,
  LogOut,
  History,
  ChevronRight,
} from "lucide-react";
import { api } from "./api";
import PersonAvatar from "./PersonAvatar";

export function dayKey(date = new Date()) {
  return [
    date.getFullYear(),
    String(date.getMonth() + 1).padStart(2, "0"),
    String(date.getDate()).padStart(2, "0"),
  ].join("-");
}
export function prettyDay(key) {
  return new Date(key + "T12:00").toLocaleDateString("ru-RU", {
    day: "numeric",
    month: "long",
    weekday: "long",
  });
}
export function Panel({ title, close, children }) {
  const ref = useRef(null);
  useEffect(() => {
    const el = ref.current;
    el.showModal();
    return () => el.close();
  }, []);
  return (
    <dialog
      ref={ref}
      aria-label={title}
      onCancel={close}
      onClick={(e) => {
        if (e.target === ref.current) close();
      }}
    >
      <div className="sheet">
        <div className="row">
          <h2>{title}</h2>
          <button aria-label="Закрыть" onClick={close}>
            <X />
          </button>
        </div>
        {children}
      </div>
    </dialog>
  );
}
export function useDismiss(open, close) {
  const ref = useRef(null);
  useEffect(() => {
    if (!open) return;
    function dismiss(e) {
      if (
        e.type === "keydown"
          ? e.key === "Escape"
          : !ref.current?.contains(e.target)
      )
        close();
    }
    document.addEventListener("pointerdown", dismiss);
    document.addEventListener("keydown", dismiss);
    return () => {
      document.removeEventListener("pointerdown", dismiss);
      document.removeEventListener("keydown", dismiss);
    };
  }, [open, close]);
  return ref;
}
export const sections = {
  today: ["Сегодня", Sun],
  chat: ["Чат", MessageSquare],
  tasks: ["Задачи", SquareCheckBig],
  calendar: ["Календарь", CalendarDays],
};
export function Brand() {
  return (
    <div className="brand">
      <b>
        <HouseHeart />
      </b>
      <strong>Семейный агент</strong>
    </div>
  );
}
export function Navigation({
  me,
  tab,
  go,
  chats,
  chatId,
  open,
  newChat,
  busy,
  dark,
  toggle,
  collapse,
  history,
  setHistory,
}) {
  const recent = (
    <>
      <button
        title="Новый чат"
        className="new"
        disabled={busy}
        onClick={newChat}
      >
        <Plus />
        <span>Новый чат</span>
      </button>
      <small>Недавние чаты</small>
      <div className="recent">
        {chats.map((c) => (
          <button
            key={c.id}
            title={c.title}
            disabled={busy}
            className={tab === "chat" && chatId === c.id ? "active" : ""}
            onClick={() => open(c.id)}
          >
            <MessageSquare />
            <span>{c.title}</span>
          </button>
        ))}
      </div>
    </>
  );
  const logout = (
    <button
      title="Выйти"
      onClick={async () => {
        await api.logout();
        location.reload();
      }}
    >
      <LogOut />
    </button>
  );
  const theme = (
    <button title={dark ? "Светлая тема" : "Тёмная тема"} onClick={toggle}>
      {dark ? <Sun /> : <Moon />}
      <span>{dark ? "Светлая тема" : "Тёмная тема"}</span>
    </button>
  );
  return (
    <>
      <aside className="sidebar">
        <Brand />

        <nav>
          {Object.entries(sections).map(([id, [label, Icon]]) => (
            <button
              key={id}
              title={label}
              aria-current={tab === id ? "page" : undefined}
              onClick={() => go(id)}
            >
              <Icon />
              <span>{label}</span>
            </button>
          ))}
        </nav>
        <div className="desktop">{recent}</div>
        <div className="bottom">
          {theme}
          <div className="profile">
            <PersonAvatar member={me} size={30} />
            <strong>{me.name}</strong>
            {logout}
          </div>
        </div>
      </aside>
      <header>
        <button title="Свернуть или развернуть панель" onClick={collapse}>
          <PanelLeft />
        </button>
        <span>Семья</span>
        <ChevronRight />
        {sections[tab][0]}
        <button
          className="mobile"
          title="История и тема"
          onClick={() => setHistory(true)}
        >
          <History />
        </button>
        {tab === "chat" && (
          <button className="mobile" disabled={busy} onClick={newChat}>
            <Plus />
            <span>Новый чат</span>
          </button>
        )}
      </header>
      {history && (
        <Panel title={me.name} close={() => setHistory(false)}>
          <div className="row">
            {theme}
            {logout}
          </div>
          {recent}
        </Panel>
      )}
    </>
  );
}
