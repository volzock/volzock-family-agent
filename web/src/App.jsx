import { useEffect, useState } from "react";
import { api } from "./api.js";
import TaskBoard from "./TaskBoard.jsx";
import CalendarView from "./CalendarView.jsx";
import PersonAvatar from "./PersonAvatar.jsx";

function formatChatTime(value) {
  if (!value) return "";
  const date = new Date(value.includes("T") ? value : `${value.replace(" ", "T")}Z`);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleString("ru-RU", {
    day: "2-digit",
    month: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  });
}

const EMPTY_DRAFT = {
  id: "",
  description: "",
  mode: "primary",
  system: "",
  scope: "personal",
  skills: [],
  mcp: [],
  tools: [],
  color: "#2f5d50",
};

function PaperclipIcon() {
  return (
    <svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true">
      <path
        fill="currentColor"
        d="M16.5 6.5v10.2a4.5 4.5 0 0 1-9 0V5.8a3 3 0 0 1 6 0v9.4a1.5 1.5 0 1 1-3 0V7.5h-1.5v7.7a3 3 0 1 0 6 0V5.8a4.5 4.5 0 0 0-9 0v10.9a6 6 0 0 0 12 0V6.5z"
      />
    </svg>
  );
}

function AgentIcon() {
  return (
    <svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true">
      <path
        fill="currentColor"
        d="M12 12a4 4 0 1 0-4-4 4 4 0 0 0 4 4zm0 2c-4 0-7 2-7 4.5V20h14v-1.5C19 16 16 14 12 14z"
      />
    </svg>
  );
}

function SearchIcon() {
  return (
    <svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true">
      <path
        fill="currentColor"
        d="M10.5 4a6.5 6.5 0 1 1 0 13 6.5 6.5 0 0 1 0-13zm0 2a4.5 4.5 0 1 0 0 9 4.5 4.5 0 0 0 0-9zm6.2 9.1 3.6 3.6-1.4 1.4-3.6-3.6z"
      />
    </svg>
  );
}

function PencilIcon() {
  return (
    <svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true">
      <path
        fill="currentColor"
        d="M4 17.2V20h2.8l8.3-8.3-2.8-2.8zm14.7-9.6a1 1 0 0 0 0-1.4l-1.9-1.9a1 1 0 0 0-1.4 0l-1.5 1.5 3.3 3.3z"
      />
    </svg>
  );
}

function canEdit(agent, me) {
  return agent.owner === "family" || agent.owner === me.id;
}

export default function App() {
  const [members, setMembers] = useState([]);
  const [me, setMe] = useState(null);
  const [memberId, setMemberId] = useState("papa");
  const [pin, setPin] = useState("");
  const [error, setError] = useState("");
  const [messages, setMessages] = useState([]);
  const [chats, setChats] = useState([]);
  const [chatId, setChatId] = useState("");
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [hitl, setHitl] = useState([]);
  const [calendarRequests, setCalendarRequests] = useState([]);
  const [tasks, setTasks] = useState([]);
  const [epics, setEpics] = useState([]);
  const [mine, setMine] = useState(false);
  const [tab, setTab] = useState("chat");
  const [agents, setAgents] = useState([]);
  const [agentId, setAgentId] = useState("");
  const [catalog, setCatalog] = useState({ skills: [], mcp: [], tools: [] });
  const [adding, setAdding] = useState(false);
  const [editingId, setEditingId] = useState("");
  const [agentMenu, setAgentMenu] = useState(false);
  const [webMenu, setWebMenu] = useState(false);
  const [webSearch, setWebSearch] = useState(true);
  const [draft, setDraft] = useState(EMPTY_DRAFT);

  useEffect(() => {
    api.members().then(setMembers).catch(() => setMembers([]));
    api
      .me()
      .then((user) => {
        setMe(user);
      })
      .catch(() => setMe(null));
  }, []);

  useEffect(() => {
    if (!me) return undefined;
    refreshAll();
    const timer = setInterval(() => {
      api.hitl().then(setHitl).catch(() => {});
      api.calendarRequests().then(setCalendarRequests).catch(() => {});
    }, 1000);
    return () => clearInterval(timer);
  }, [me, mine]);

  async function refreshAll(nextChatId = chatId, nextAgentId = agentId) {
    const [agentPack, taskList, epicList, pending, requests] = await Promise.all([
      api.agents(),
      api.tasks(mine),
      api.epics(),
      api.hitl(),
      api.calendarRequests(),
    ]);
    const selected = nextAgentId || agentPack.selected || "family";
    const chatList = await api.chats(selected);
    setAgents(agentPack.agents || []);
    setAgentId(selected);
    setCatalog({
      skills: agentPack.skills || [],
      mcp: agentPack.mcp || [],
      tools: agentPack.tools || [],
    });
    const activeId = nextChatId && chatList.some((chat) => chat.id === nextChatId)
      ? nextChatId
      : chatList[0]?.id || "";
    const activeChat = chatList.find((chat) => chat.id === activeId);
    const history = activeId ? (await api.chatHistory(activeId)).messages : [];
    setChats(chatList);
    setChatId(activeId);
    setMessages(history);
    setWebSearch(activeChat ? Boolean(activeChat.web_search) : true);
    setTasks(taskList);
    setEpics(epicList);
    setHitl(pending);
    setCalendarRequests(requests);
  }

  async function login(event) {
    event.preventDefault();
    setError("");
    try {
      const user = await api.login(memberId, pin);
      setMe(user);
    } catch (err) {
      setError("Не удалось войти. Проверьте PIN.");
    }
  }

  async function send(event) {
    event.preventDefault();
    if (!text.trim() || busy) return;
    setBusy(true);
    try {
      const reply = await api.chat(text.trim(), chatId, agentId, webSearch);
      setText("");
      await refreshAll(reply.chat_id || chatId);
      if (reply.files?.length) {
        setMessages((prev) => [
          ...prev,
          { role: "assistant", content: reply.text, files: reply.files },
        ]);
      }
    } catch (err) {
      setError(String(err.message || err));
    } finally {
      setBusy(false);
    }
  }

  async function onFile(event) {
    const file = event.target.files?.[0];
    if (!file) return;
    setBusy(true);
    try {
      const reply = await api.upload(file, chatId);
      await refreshAll(reply.chat_id || chatId);
    } finally {
      setBusy(false);
      event.target.value = "";
    }
  }

  function startEdit(agent) {
    setEditingId(agent.id);
    setAdding(true);
    setAgentMenu(false);
    setDraft({
      id: agent.id,
      description: agent.description || "",
      mode: agent.mode || "primary",
      system: agent.system || "",
      scope: agent.owner === "family" ? "family" : "personal",
      skills: agent.skills || [],
      mcp: agent.mcp || [],
      tools: agent.tools || [],
      color: agent.color || "#2f5d50",
    });
  }

  function startAdd() {
    setEditingId("");
    setAdding(true);
    setAgentMenu(false);
    setDraft(EMPTY_DRAFT);
  }

  async function saveAgent(event) {
    event.preventDefault();
    setError("");
    try {
      if (editingId) {
        await api.updateAgent(editingId, draft);
      } else {
        await api.addAgent(draft);
      }
      setAdding(false);
      setEditingId("");
      setDraft(EMPTY_DRAFT);
      await refreshAll();
    } catch (err) {
      setError(String(err.message || err));
    }
  }

  async function chooseAgent(nextId) {
    const selected = await api.selectAgent(nextId);
    setAgentMenu(false);
    await refreshAll(selected.chat.id, nextId);
  }

  async function toggleWeb(next) {
    setWebSearch(next);
    setWebMenu(false);
    if (chatId) {
      await api.patchChat(chatId, { web_search: next });
    }
  }

  if (!me) {
    return (
      <main className="login">
        <h1>Семейный агент</h1>
        <form onSubmit={login}>
          <label>
            Кто вы
            <select value={memberId} onChange={(e) => setMemberId(e.target.value)}>
              {members.map((member) => (
                <option key={member.id} value={member.id}>
                  {member.name}
                </option>
              ))}
            </select>
          </label>
          <label>
            PIN
            <input value={pin} onChange={(e) => setPin(e.target.value)} type="password" />
          </label>
          <button type="submit">Войти</button>
          {error ? <p className="error">{error}</p> : null}
        </form>
      </main>
    );
  }

  const currentAgent = agents.find((agent) => agent.id === agentId);
  const primaryAgents = agents.filter((agent) => agent.mode !== "subagent");
  const subagents = agents.filter((agent) => agent.mode === "subagent" || agent.mode === "all");

  return (
    <div className="shell">
      <header>
        <div>
          <strong>Семейный агент</strong>
          <span className="me-chip">
            <PersonAvatar member={me} size={24} />
            {me.name}
          </span>
        </div>
        <nav>
          <button className={tab === "chat" ? "active" : ""} onClick={() => setTab("chat")}>
            Чат
          </button>
          <button className={tab === "tasks" ? "active" : ""} onClick={() => setTab("tasks")}>
            Задачи
          </button>
          <button className={tab === "calendar" ? "active" : ""} onClick={() => setTab("calendar")}>
            Календарь
          </button>
        </nav>
      </header>

      {error ? <p className="error">{error}</p> : null}

      {hitl.map((item) => (
        <section key={item.id} className="card">
          <p>
            {item.kind === "bash"
              ? "Подтвердите изменение файлов"
              : item.kind === "agent"
                ? "Подтвердите добавление семейного агента"
                : "Подтвердите вызов MCP"}
          </p>
          <pre>{JSON.stringify(item.payload, null, 2)}</pre>
          <div className="row">
            <button onClick={() => api.resolveHitl(item.id, true)}>Разрешить</button>
            <button className="ghost" onClick={() => api.resolveHitl(item.id, false)}>
              Отклонить
            </button>
          </div>
        </section>
      ))}

      {calendarRequests.map((item) => (
        <section key={item.id} className="card">
          <p>
            {item.requester} просит посмотреть ваш календарь. Разрешить только просмотр?
          </p>
          <div className="row">
            <button
              onClick={async () => {
                await api.decideCalendar(item.requester, true);
                await refreshAll();
              }}
            >
              Разрешить
            </button>
            <button
              className="ghost"
              onClick={async () => {
                await api.decideCalendar(item.requester, false);
                await refreshAll();
              }}
            >
              Отклонить
            </button>
          </div>
        </section>
      ))}

      {tab === "chat" ? (
        <section className="chat-layout">
          <aside className="chat-list">
            <button
              onClick={async () => {
                const created = await api.createChat(agentId);
                await refreshAll(created.id);
              }}
            >
              Новый чат
            </button>
            {chats.map((chat) => (
              <button
                key={chat.id}
                className={chat.id === chatId ? "chat-item active" : "chat-item"}
                onClick={() => refreshAll(chat.id)}
              >
                <strong>{chat.title}</strong>
                <span>{formatChatTime(chat.updated_at)}</span>
              </button>
            ))}
          </aside>
          <div className="chat">
            <div className="thread">
              {messages.length === 0 ? <p className="empty">Пока нет сообщений. Напишите первое.</p> : null}
              {messages.map((message) => (
                <article key={message.id || message.content} className={message.role}>
                  <p>{message.content}</p>
                  {message.created_at ? <time>{formatChatTime(message.created_at)}</time> : null}
                  {(message.files || []).map((file) => (
                    <a key={file.id} href={file.url}>
                      Скачать {file.name}
                    </a>
                  ))}
                </article>
              ))}
            </div>
            {adding ? (
              <form className="agent-form composer-form" onSubmit={saveAgent}>
                <strong>{editingId ? `Изменить ${editingId}` : "Новый агент"}</strong>
                <input
                  placeholder="id латиницей"
                  value={draft.id}
                  disabled={Boolean(editingId)}
                  onChange={(e) => setDraft({ ...draft, id: e.target.value })}
                />
                <input
                  placeholder="Описание"
                  value={draft.description}
                  onChange={(e) => setDraft({ ...draft, description: e.target.value })}
                />
                <select value={draft.mode} onChange={(e) => setDraft({ ...draft, mode: e.target.value })}>
                  <option value="primary">основной</option>
                  <option value="subagent">субагент</option>
                  <option value="all">оба режима</option>
                </select>
                <select value={draft.scope} onChange={(e) => setDraft({ ...draft, scope: e.target.value })}>
                  <option value="personal">личный</option>
                  <option value="family">семейный</option>
                </select>
                <textarea
                  placeholder="Системная инструкция"
                  value={draft.system}
                  onChange={(e) => setDraft({ ...draft, system: e.target.value })}
                />
                <fieldset>
                  <legend>Навыки</legend>
                  {catalog.skills.map((skill) => (
                    <label key={skill}>
                      <input
                        type="checkbox"
                        checked={draft.skills.includes(skill)}
                        onChange={(e) =>
                          setDraft({
                            ...draft,
                            skills: e.target.checked
                              ? [...draft.skills, skill]
                              : draft.skills.filter((item) => item !== skill),
                          })
                        }
                      />
                      {skill}
                    </label>
                  ))}
                </fieldset>
                <fieldset>
                  <legend>MCP</legend>
                  {catalog.mcp.length === 0 ? <span>нет серверов</span> : null}
                  {catalog.mcp.map((server) => (
                    <label key={server}>
                      <input
                        type="checkbox"
                        checked={draft.mcp.includes(server)}
                        onChange={(e) =>
                          setDraft({
                            ...draft,
                            mcp: e.target.checked
                              ? [...draft.mcp, server]
                              : draft.mcp.filter((item) => item !== server),
                          })
                        }
                      />
                      {server}
                    </label>
                  ))}
                </fieldset>
                <fieldset>
                  <legend>Инструменты</legend>
                  <span>Пустой список оставляет все инструменты агента.</span>
                  {catalog.tools.map((tool) => (
                    <label key={tool}>
                      <input
                        type="checkbox"
                        checked={draft.tools.includes(tool)}
                        onChange={(e) =>
                          setDraft({
                            ...draft,
                            tools: e.target.checked
                              ? [...draft.tools, tool]
                              : draft.tools.filter((item) => item !== tool),
                          })
                        }
                      />
                      {tool}
                    </label>
                  ))}
                </fieldset>
                <div className="row">
                  <button type="submit">Сохранить агента</button>
                  <button
                    type="button"
                    className="ghost"
                    onClick={() => {
                      setAdding(false);
                      setEditingId("");
                    }}
                  >
                    Отмена
                  </button>
                </div>
              </form>
            ) : null}
            <form onSubmit={send} className="composer">
              <div className="composer-menu">
                <button
                  type="button"
                  className="icon"
                  aria-label="Агент"
                  aria-expanded={agentMenu}
                  onClick={() => {
                    setAgentMenu((value) => !value);
                    setWebMenu(false);
                  }}
                >
                  <AgentIcon />
                  <span>{currentAgent?.id || agentId}</span>
                </button>
                {agentMenu ? (
                  <div className="popover" role="menu">
                    {primaryAgents.map((agent) => (
                      <div key={agent.id} className={agent.id === agentId ? "agent-card active" : "agent-card"}>
                        <button
                          type="button"
                          className="agent-pick"
                          onClick={() => chooseAgent(agent.id)}
                        >
                          <i style={{ background: agent.color || "#2f5d50" }} />
                          <span>
                            <strong>{agent.id}</strong>
                            <em>{agent.description}</em>
                          </span>
                        </button>
                        {canEdit(agent, me) ? (
                          <button
                            type="button"
                            className="icon ghost"
                            aria-label={`Изменить ${agent.id}`}
                            onClick={() => startEdit(agent)}
                          >
                            <PencilIcon />
                          </button>
                        ) : null}
                      </div>
                    ))}
                    {subagents.filter((agent) => agent.mode === "subagent").length ? (
                      <p className="agent-subhead">Субагентов вызывает агент</p>
                    ) : null}
                    {subagents
                      .filter((agent) => agent.mode === "subagent")
                      .map((agent) => (
                        <div key={`sub-${agent.id}`} className="agent-card muted">
                          <span>
                            <strong>{agent.id}</strong>
                            <em>{agent.description}</em>
                          </span>
                          {canEdit(agent, me) ? (
                            <button
                              type="button"
                              className="icon ghost"
                              aria-label={`Изменить ${agent.id}`}
                              onClick={() => startEdit(agent)}
                            >
                              <PencilIcon />
                            </button>
                          ) : null}
                        </div>
                      ))}
                    <button type="button" className="ghost" onClick={startAdd}>
                      Добавить агента
                    </button>
                  </div>
                ) : null}
              </div>
              <div className="composer-menu">
                <button
                  type="button"
                  className={webSearch ? "icon on" : "icon"}
                  aria-label="Поиск в интернете"
                  aria-expanded={webMenu}
                  aria-pressed={webSearch}
                  onClick={() => {
                    setWebMenu((value) => !value);
                    setAgentMenu(false);
                  }}
                >
                  <SearchIcon />
                  <span className="sr-only">{webSearch ? "Поиск вкл" : "Поиск выкл"}</span>
                </button>
                {webMenu ? (
                  <div className="popover compact" role="menu">
                    <button type="button" className={webSearch ? "chat-item active" : "chat-item"} onClick={() => toggleWeb(true)}>
                      Включить поиск
                    </button>
                    <button type="button" className={!webSearch ? "chat-item active" : "chat-item"} onClick={() => toggleWeb(false)}>
                      Выключить поиск
                    </button>
                  </div>
                ) : null}
              </div>
              <input
                value={text}
                onChange={(e) => setText(e.target.value)}
                placeholder="Напишите семье или агенту"
              />
              <label className="icon file" aria-label="Файл" title="Файл">
                <PaperclipIcon />
                <input type="file" onChange={onFile} />
              </label>
              <button disabled={busy} type="submit">
                Отправить
              </button>
            </form>
          </div>
        </section>
      ) : tab === "tasks" ? (
        <TaskBoard
          tasks={tasks}
          epics={epics}
          members={members}
          mine={mine}
          onMine={setMine}
          onReload={refreshAll}
        />
      ) : (
        <CalendarView me={me} members={members} />
      )}
    </div>
  );
}
