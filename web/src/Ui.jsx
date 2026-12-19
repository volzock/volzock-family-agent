import { useEffect, useRef, useState } from "react";
import {
  X,
  HouseHeart,
  UserRound,
  Camera,
  Blocks,
  UsersRound,
  ChevronsUpDown,
  MessageSquare,
  CalendarDays,
  ListChecks,
  Bell,
  Check,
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
  lists: ["Списки", ListChecks],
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
function Notifications() {
  const [items, setItems] = useState([]);
  const [open, setOpen] = useState(false);
  const [error, setError] = useState("");
  useEffect(() => {
    let live = true;
    async function refresh() {
      try {
        const data = await api.notifications();
        if (live) {
          setItems(data);
          setError("");
        }
      } catch (e) {
        if (live) setError(e.message);
      }
    }
    refresh();
    const timer = setInterval(refresh, 20000);
    return () => {
      live = false;
      clearInterval(timer);
    };
  }, [open]);
  return (
    <>
      <button
        className="notice-button"
        title="Уведомления"
        onClick={() => setOpen(true)}
      >
        <Bell />
        {items.length || null}
      </button>
      {open && (
        <Panel title="Уведомления" close={() => setOpen(false)}>
          {error ? (
            <p role="alert" className="error">
              {error}
            </p>
          ) : !items.length ? (
            <p className="empty">Новых уведомлений нет</p>
          ) : (
            items.map((item) => (
              <div key={item.id} className="row">
                <p style={{ whiteSpace: "pre-wrap" }}>{item.text}</p>
                <button
                  title="Прочитано"
                  onClick={async () => {
                    await api.markRead(item.id);
                    setItems((old) => old.filter((x) => x.id !== item.id));
                  }}
                >
                  <Check />
                </button>
              </div>
            ))
          )}
        </Panel>
      )}
    </>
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
  avatar,
  editProfile,
}) {
  const input = useRef(null);
  const [menu, setMenu] = useState(false);
  const profile = me.services ? (
    <button
      className="user-trigger"
      title="Меню пользователя"
      aria-label="Меню пользователя"
      aria-haspopup="dialog"
      aria-expanded={menu}
      onClick={() => {
        setHistory(false);
        setMenu(true);
      }}
    >
      <PersonAvatar member={me} size={30} />
      <strong>{me.name}</strong>
      <ChevronsUpDown />
    </button>
  ) : (
    <PersonAvatar member={me} size={30} />
  );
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
      <input
        type="file"
        hidden
        ref={input}
        accept="image/png,image/webp,image/jpeg"
        onChange={(e) => {
          if (e.target.files[0]) avatar(e.target.files[0]);
          e.target.value = "";
        }}
      />
      <aside className="sidebar">
        <Brand />

        <nav>
          {Object.entries(sections)
            .filter(([id]) => id !== "lists" || me.services)
            .map(([id, [label, Icon]]) => (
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
            {profile}
            {!me.services && <strong>{me.name}</strong>}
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
        {tab === "extensions"
          ? "Агенты и инструменты"
          : tab === "admin"
            ? "Пользователи"
            : sections[tab][0]}
        {me.services && <Notifications />}
        {me.services && (
          <button
            className="mobile"
            title="Меню пользователя"
            onClick={() => setMenu(true)}
          >
            <PersonAvatar member={me} size={26} />
          </button>
        )}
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
      {menu && (
        <Panel title="Меню пользователя" close={() => setMenu(false)}>
          <div className="account-menu">
            <div className="account-name">
              <PersonAvatar member={me} size={46} />
              <div>
                <strong>{me.name}</strong>
                <small>
                  {me.is_admin ? "Администратор" : "Участник семьи"}
                </small>
              </div>
            </div>
            <button
              onClick={() => {
                setMenu(false);
                editProfile();
              }}
            >
              <UserRound />
              Мой профиль
            </button>
            <button
              onClick={() => {
                setMenu(false);
                input.current.click();
              }}
            >
              <Camera />
              Изменить аватар
            </button>
            <button
              onClick={() => {
                setMenu(false);
                go("extensions");
              }}
            >
              <Blocks />
              Агенты и инструменты
            </button>
            {me.is_admin && (
              <button
                onClick={() => {
                  setMenu(false);
                  go("admin");
                }}
              >
                <UsersRound />
                Пользователи
              </button>
            )}
            {theme}
            <button
              onClick={async () => {
                await api.logout();
                location.reload();
              }}
            >
              <LogOut />
              Выйти
            </button>
          </div>
        </Panel>
      )}
      {history && (
        <Panel title={me.name} close={() => setHistory(false)}>
          <div className="row">
            <PersonAvatar member={me} size={30} />
            {theme}
            {logout}
          </div>
          {recent}
        </Panel>
      )}
    </>
  );
}
