import { choices, ModelPicker } from "./settings/Models";
import AgentCapabilities from "./settings/AgentCapabilities";
import Extensions from "./settings/Extensions";
import { Admin, ProfileEditor } from "./settings/Accounts";
import { lazy, Suspense, useEffect, useState, useRef } from "react";
import { api } from "./api.js";
import TaskBoard from "./tasks/TaskBoard.jsx";
import Lists from "./lists/Lists";
import CalendarView from "./calendar/CalendarView.jsx";
import PersonAvatar from "./ui/PersonAvatar.jsx";

import { Info, Paperclip, Globe, Telescope, Bot, Pencil, ChevronDown, X } from "lucide-react";
import { Brand, Navigation, Panel, useDismiss } from "./ui/Ui";
import Today from "./today/Today";
import Thread, { SendButton } from "./chat/Thread";

const Files = lazy(() => import("./files/Files"));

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
  steps: 8,
  model: "",
  permissions: "[]",
};

function canEdit(agent, me) {
  return agent.owner === "family" || agent.owner === me.id;
}

export default function App() {
  const [members, setMembers] = useState([]);
  const [editing, setEditing] = useState(false);
  const [me, setMe] = useState(null);
  const [memberId, setMemberId] = useState("");
  const [pin, setPin] = useState("");
  const [error, setError] = useState("");
  const [messages, setMessages] = useState([]);
  const [runs, setRuns] = useState([]);
  const [folders, setFolders] = useState([]);
  const [chats, setChats] = useState([]);
  const [chatId, setChatId] = useState("");
  const [text, setText] = useState("");
  const [webSearch, setWebSearch] = useState(true);
  const research = /^@research(\s|$)/.test(text);
  const searchDraft = text.replace(/^@research(?:\s+|$)/, "");
  const scope = searchDraft.match(/^@(maps|afisha)(?:\s|$)/)?.[1] || "";
  const topic = scope ? searchDraft.replace(/^@(maps|afisha)\s*/, "") : searchDraft;
  const searchMode = research || Boolean(scope);
  const invalidSearch = searchMode && (!webSearch || !topic.trim() || topic.trim().length > 1024);
  function chooseScope(next) {
    fill((research ? "@research " : "") + (next ? "@" + next + " " : "") + topic);
  }
  const activeTurn = useRef(null);
  const [stopping, setStopping] = useState(false);
  const [live, setLive] = useState(null);
  const [busy, setBusy] = useState(false);
  const [hitl, setHitl] = useState([]);
  const [calendarRequests, setCalendarRequests] = useState([]);
  const [tasks, setTasks] = useState([]);
  const [epics, setEpics] = useState([]);
  const [mine, setMine] = useState(false);
  const [visitedFiles, setVisitedFiles] = useState(false);
  const [tab, setTab] = useState("today");
  const [inspected, setInspected] = useState(null);
  const [agents, setAgents] = useState([]);
  const [agentId, setAgentId] = useState("");
  const [pack, setPack] = useState({ providers: [], default: "" });
  const [catalog, setCatalog] = useState({ skills: [], mcp: [], tools: [] });
  const [config, setConfig] = useState({ files: [], revision: "" });
  const [reloadId, reloadConfig] = useState(0);
  const [adding, setAdding] = useState(false);
  const [editingId, setEditingId] = useState("");
  const [agentMenu, setAgentMenu] = useState(false);
  const [dark, setDark] = useState(() => localStorage.theme === "dark");
  const [collapsed, setCollapsed] = useState(false);
  const [history, setHistory] = useState(false);
  const [ready, setReady] = useState(false);
  const [loaded, setLoaded] = useState(false);
  const [notice, notify] = useState("");
  const menu = useDismiss(agentMenu, () => setAgentMenu(false));
  const input = useRef(null);
  const request = useRef(0);
  useEffect(() => {
    function shortcut(e) {
      if (
        !me ||
        document.querySelector("dialog[open]") ||
        !(e.metaKey || e.ctrlKey)
      )
        return;
      const target = [
        "today",
        "chat",
        "tasks",
        "calendar",
        ...(me.services ? ["lists"] : []),
        "files",
      ][Number(e.code.replace("Digit", "")) - 1];
      if (e.shiftKey && target) {
        e.preventDefault();
        go(target);
      }
    }
    window.addEventListener("keydown", shortcut);
    return () => window.removeEventListener("keydown", shortcut);
  }, [me]);

  useEffect(() => {
    document.documentElement.dataset.theme = dark ? "dark" : "light";
    localStorage.theme = dark ? "dark" : "light";
  }, [dark]);
  useEffect(() => {
    const handle = (e) =>
      setError(e.reason?.message || "Не удалось выполнить действие");
    window.addEventListener("unhandledrejection", handle);
    return () => window.removeEventListener("unhandledrejection", handle);
  }, []);
  useEffect(() => {
    if (!notice) return;
    const timer = setTimeout(() => notify(""), 2500);
    return () => clearTimeout(timer);
  }, [notice]);
  useEffect(() => {
    const el = input.current;
    if (el) {
      el.style.height = "auto";
      el.style.height = el.scrollHeight + "px";
    }
  }, [tab, text, loaded]);
  function go(id) {
    setHistory(false);
    setAgentMenu(false);
    if (id === "files") setVisitedFiles(true);
    setTab(id);
  }
  function fill(value) {
    setText(value);
    go("chat");
    requestAnimationFrame(() => input.current?.focus());
  }
  async function open(id) {
    go("chat");
    setText("");
    await refreshAll(id);
  }
  async function newChat(folderId = "") {
    const chat = await api.createChat(agentId, folderId);
    await open(chat.id);
    requestAnimationFrame(() => input.current?.focus());
  }

  const [draft, setDraft] = useState(EMPTY_DRAFT);

  useEffect(() => {
    api
      .members()
      .then((list) => {
        setMembers(list);
        setMemberId(list[0]?.id || "");
      })
      .catch(() => setError("Нет связи с сервером. Обновите страницу."));
    api
      .me()
      .then((user) => {
        setMe(user);
      })
      .catch(() => setMe(null))
      .finally(() => setReady(true));
  }, []);

  useEffect(() => {
    if (!me) return undefined;
    api.members().then(setMembers);
    refreshAll();
    const timer = setInterval(() => {
      api
        .hitl()
        .then(setHitl)
        .catch((e) => {
          if (e.status === 401) location.reload();
        });
      api
        .calendarRequests()
        .then(setCalendarRequests)
        .catch(() => {});
    }, 1000);
    return () => clearInterval(timer);
  }, [me, mine]);

  useEffect(() => {
    if (!me) return;
    let stopped = false,
      polling = false,
      revision = "";
    async function check() {
      if (stopped || polling || document.hidden) return;
      polling = true;
      try {
        const update = await api.configFiles(revision);
        if (stopped) return;
        if (!update.files) {
          setConfig((c) => (c.error ? { ...c, error: "" } : c));
          return;
        }
        setConfig(update);
        const pack = await api.agents();
        if (stopped) return;
        revision = update.revision;
        setAgents(pack.agents);
        setAgentId((id) =>
          pack.agents.some((a) => a.primary && a.id === id)
            ? id
            : pack.default_agent,
        );
        setCatalog(pack);
      } catch (e) {
        if (!stopped)
          setConfig((c) => ({
            ...c,
            error: "Обновление конфигурации не удалось. Проверьте файлы.",
          }));
      } finally {
        polling = false;
      }
    }
    check();
    const timer = setInterval(check, 3000);
    document.addEventListener("visibilitychange", check);
    return () => {
      stopped = true;
      clearInterval(timer);
      document.removeEventListener("visibilitychange", check);
    };
  }, [me, reloadId]);

  async function refreshAll(nextChatId = chatId) {
    const version = ++request.current;
    const [agentPack, taskList, epicList, pending, requests, providers] =
      await Promise.all([
        api.agents(),
        api.tasks(mine),
        api.epics(),
        api.hitl(),
        api.calendarRequests(),
        api.providers(),
      ]);
    const [chatList, folderList] = await Promise.all([
      api.chats(),
      api.chatFolders(),
    ]);
    if (version !== request.current) return;
    const storageKey = "family.chat." + me.id;
    const preferred = nextChatId || sessionStorage.getItem(storageKey);
    const activeId =
      preferred && chatList.some((chat) => chat.id === preferred)
        ? preferred
        : chatList[0]?.id || "";
    const activeChat = chatList.find((chat) => chat.id === activeId);
    const [transcript, nextRuns] = activeId
      ? await Promise.all([api.chatHistory(activeId), api.runs(activeId)])
      : [{ messages: [] }, []];
    const history = transcript.messages;
    if (version !== request.current) return;
    setPack(providers);
    setAgents(agentPack.agents || []);
    const selected = agentPack.agents.find(
      (a) => a.primary && a.id === activeChat?.agent_id,
    );
    setAgentId(selected?.id || agentPack.default_agent);
    setRuns(nextRuns);
    setCatalog({
      model: agentPack.model,
      presets: agentPack.presets,
      skills: agentPack.skills || [],
      mcp: agentPack.mcp || [],
      tools: agentPack.tools || [],
    });
    setFolders(folderList);
    setChats(chatList);
    sessionStorage.setItem(storageKey, activeId);
    setChatId(activeId);
    setMessages(history);
    setWebSearch(activeChat ? Boolean(activeChat.web_search) : true);
    setTasks(taskList);
    setEpics(epicList);
    setHitl(pending);
    setCalendarRequests(requests);
    setLoaded(true);
  }

  async function login(event) {
    event.preventDefault();
    setError("");
    try {
      await api.login(memberId, pin);
      const user = await api.me();
      setMe(user);
      setPin("");
    } catch (err) {
      setError("Не удалось войти. Проверьте PIN.");
    }
  }

  useEffect(() => {
    if (!chatId || !["chat", "files"].includes(tab) || !me) return;
    let stopped = false;
    const poll = async () => {
      try {
        const data = await api.runs(chatId);
        if (stopped) return;
        setRuns(data);
        if (!busy && !data.some((r) => r.status === "running") && running)
          await refreshAll(chatId);
      } catch (e) {
        if (!stopped) setError(e.message);
      }
    };
    const running = runs.some((r) => r.status === "running");
    if (!busy && !running) return;
    const timer = setInterval(poll, 900);
    return () => {
      stopped = true;
      clearInterval(timer);
    };
  }, [chatId, tab, busy, me, runs.some((r) => r.status === "running")]);

  const runningRoot = runs.find(
    (r) => !r.parent_id && r.chat_id === chatId && r.status === "running",
  );
  const canStop = live?.chatId === chatId || (!busy && runningRoot);
  async function stop() {
    if (!canStop || stopping) return;
    setStopping(true);
    try {
      // A click directly after sending waits for this turn's ID, never a previous run.
      const id = activeTurn.current
        ? await activeTurn.current
        : runningRoot?.id;
      if (id) await api.control(chatId, id);
    } catch (err) {
      if (err.status !== 404) setError(err.message);
      setStopping(false);
    }
  }
  useEffect(() => {
    if (!canStop) setStopping(false);
  }, [canStop]);

  async function send(event, continuation) {
    event.preventDefault();
    const message = continuation?.message || text.trim();
    if (!message || busy || canStop || (!continuation && invalidSearch)) return;
    let started;
    activeTurn.current = new Promise((resolve) => {
      started = resolve;
    });
    let answer = "";
    let frame;
    function append(delta) {
      answer = delta ? answer + delta : "";
      if (frame == null) {
        frame = requestAnimationFrame(() => {
          frame = null;
          setLive({ chatId, message, text: answer });
        });
      }
    }
    setLive({ chatId, message, text: "" });
    setBusy(true);
    setError("");
    try {
      const reply = await api.chat(
        message,
        chatId,
        agentId,
        webSearch,
        continuation?.session,
        append,
        started,
      );
      if (!continuation?.workspace) setText("");
      await refreshAll(reply.chat_id || chatId);
      attachFiles(reply);
      return true;
    } catch (err) {
      setError(String(err.message || err));
    } finally {
      started(null);
      activeTurn.current = null;
      cancelAnimationFrame(frame);
      setLive(null);
      setBusy(false);
    }
  }

  function attachFiles(reply) {
    if (!reply.files?.length) return;
    setMessages((prev) => {
      const last = prev.at(-1);
      if (last?.role === "assistant" && last.content === reply.text)
        return [...prev.slice(0, -1), { ...last, files: reply.files }];
      return [
        ...prev,
        { role: "assistant", content: reply.text, files: reply.files },
      ];
    });
  }
  async function onFile(event) {
    const file = event.target.files?.[0];
    if (!file) return;
    setBusy(true);
    try {
      const reply = await api.upload(file, chatId);
      await refreshAll(reply.chat_id || chatId);
      attachFiles(reply);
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
      source: agent.source || "",
      description: agent.description || "",
      mode: agent.mode || "primary",
      system: agent.system || "",
      scope: "personal",
      model: agent.model || "",
      steps: agent.steps,
      permissions: JSON.stringify(agent.permissions || [], null, 2),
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
      const payload = {
        ...draft,
        source: undefined,
        permissions: JSON.parse(draft.permissions || "[]"),
      };
      if (editingId) {
        await api.updateAgent(editingId, payload);
      } else {
        await api.addAgent(payload);
      }
      await refreshAll();
      setAdding(false);
      setEditingId("");
      setDraft(EMPTY_DRAFT);
      reloadConfig((v) => v + 1);
      notify(editingId ? "Агент обновлён" : "Агент добавлен");
    } catch (err) {
      setError(String(err.message || err));
    }
  }

  async function chooseAgent(nextId) {
    const selected = await api.selectAgent(nextId, chatId);
    setAgentMenu(false);
    await refreshAll(selected.chat.id);
  }

  async function toggleWeb(next) {
    setWebSearch(next);

    if (chatId) {
      try {
        await api.patchChat(chatId, { web_search: next });
      } catch (err) {
        setWebSearch(!next);
        setError(err.message);
      }
    }
  }

  if (!ready) return <div className="skeleton" />;
  if (!me)
    return (
      <main className="login">
        <form onSubmit={login}>
          <Brand />
          <div className="loginArt" />
          <h1>Кто входит?</h1>
          <div className="people">
            {members.map((m) => (
              <button
                key={m.id}
                type="button"
                aria-pressed={memberId === m.id}
                onClick={() => {
                  setMemberId(m.id);
                  setPin("");
                  setError("");
                }}
              >
                <PersonAvatar member={m} size={39} />
                {m.name}
              </button>
            ))}
          </div>
          <label>
            PIN
            <input
              required
              autoComplete="current-password"
              type="password"
              value={pin}
              onChange={(e) => setPin(e.target.value)}
            />
          </label>
          <button className="primary" disabled={!members.length}>
            Войти
          </button>
          {error && <p className="error">{error}</p>}
        </form>
      </main>
    );
  const currentAgent = agents.find((agent) => agent.id === agentId);
  const modelPicker = (
    <ModelPicker
      key={chatId}
      {...{ pack, setPack, notify }}
      base={catalog.model}
      selected={chats.find((c) => c.id === chatId)?.model || ""}
      agentModel={currentAgent?.model}
      disabled={busy || !chatId}
      choose={async (model) => {
        const updated = await api.patchChat(chatId, { model });
        setChats((prev) => prev.map((c) => (c.id === chatId ? updated : c)));
      }}
    />
  );
  const primaryAgents = agents.filter((agent) => agent.mode !== "subagent");
  const subagents = agents.filter((agent) =>
    currentAgent?.delegates?.includes(agent.id) ??
      (agent.id !== agentId && agent.mode !== "primary")
  );
  function infoButton(agent) {
    return (
      <button type="button" className="icon ghost"
        aria-label={"Возможности " + agent.id} title="Возможности и ограничения"
        onClick={() => { setAgentMenu(false); setInspected(agent); }}>
        <Info />
      </button>
    );
  }

  return (
    <div className={collapsed ? "shell collapsed" : "shell"}>
      {inspected && <AgentCapabilities agent={inspected} webSearch={webSearch} close={() => setInspected(null)} />}
      {editing && (
        <ProfileEditor
          user={me}
          personal
          close={() => setEditing(false)}
          saved={(user) => {
            setMe(user);
            setEditing(false);
            notify("Профиль обновлён");
          }}
        />
      )}
      {adding ? (
        <Panel
          title={editingId ? "Настройки агента" : "Новый агент"}
          close={() => setAdding(false)}
        >
          <form className="agent-form" onSubmit={saveAgent}>
            {error && <p className="error">{error}</p>}
            <input
              placeholder="id латиницей"
              value={draft.id}
              disabled={Boolean(editingId)}
              onChange={(e) => setDraft({ ...draft, id: e.target.value })}
            />
            <input
              placeholder="Описание"
              value={draft.description}
              onChange={(e) =>
                setDraft({ ...draft, description: e.target.value })
              }
            />
            <select
              aria-label="Режим"
              disabled={["general", "explore"].includes(draft.id)}
              value={draft.mode}
              onChange={(e) => setDraft({ ...draft, mode: e.target.value })}
            >
              <option value="primary">основной</option>
              <option value="subagent">субагент</option>
              <option value="all">оба режима</option>
            </select>
            <select
              aria-label="Доступ"
              value={draft.scope}
              onChange={(e) => setDraft({ ...draft, scope: e.target.value })}
            >
              <option value="personal">личный</option>
              <option value="family">семейный</option>
            </select>
            <textarea
              placeholder="Системная инструкция"
              value={draft.system}
              onChange={(e) => setDraft({ ...draft, system: e.target.value })}
            />
            <label>
              Модель
              <input
                list="known-models"
                value={draft.model}
                placeholder="Наследовать"
                onChange={(e) => setDraft({ ...draft, model: e.target.value })}
              />
            </label>
            <datalist id="known-models">
              {choices(pack, catalog.model)
                .filter((row) => draft.scope === "personal" || !row.url)
                .map((row) => (
                  <option value={row.value} key={row.value}>
                    {row.provider} · {row.name}
                  </option>
                ))}
            </datalist>
            <label>
              Лимит шагов
              <input
                type="number"
                min="1"
                max="64"
                required
                value={draft.steps}
                onChange={(e) => setDraft({ ...draft, steps: e.target.value })}
              />
            </label>
            <label>
              Цвет{" "}
              <input
                type="color"
                value={draft.color}
                onChange={(e) => setDraft({ ...draft, color: e.target.value })}
              />
            </label>
            {editingId && (
              <details>
                <summary>Импорт Markdown и сброс настроек</summary>
                <p>
                  Вставьте Markdown с заголовком YAML. Примените его к форме и
                  проверьте настройки перед сохранением.
                </p>
                <textarea
                  rows={9}
                  aria-label="Исходный Markdown"
                  value={draft.source}
                  onChange={(e) =>
                    setDraft({ ...draft, source: e.target.value })
                  }
                />
                <button
                  type="button"
                  onClick={async () => {
                    try {
                      const parsed = await api.previewAgent(
                        editingId,
                        draft.source,
                      );
                      startEdit({ ...parsed, source: draft.source });
                      setError("");
                    } catch (e) {
                      setError(e.message);
                    }
                  }}
                >
                  Заполнить форму
                </button>
                {catalog.presets?.[editingId] && (
                  <button
                    type="button"
                    onClick={() => startEdit(catalog.presets[editingId])}
                  >
                    Вернуть встроенные настройки
                  </button>
                )}
              </details>
            )}
            <details>
              <summary>Разрешения и делегирование</summary>
              <p>
                Последнее совпадение определяет доступ. Пример запрета запуска
                планировщика
              </p>
              <code>
                {'[{"action":"subagent","resource":"planner","effect":"deny"}]'}
              </code>
              <textarea
                rows={7}
                aria-label="Правила доступа"
                value={draft.permissions}
                onChange={(e) =>
                  setDraft({ ...draft, permissions: e.target.value })
                }
              />
            </details>
            {draft.id === "explore" ? (
              <p>
                Изолированный поиск. Доступны только web_search и web_extract.
                Память, файлы и другие агенты отключены.
              </p>
            ) : (
              <>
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
              </>
            )}
            <div className="row">
              <button className="primary" type="submit">
                Сохранить агента
              </button>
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
        </Panel>
      ) : null}
      <Navigation
        folders={folders}
        refreshHistory={async (removed) => {
          if (removed === chatId) {
            setText("");
            setMessages([]);
            setRuns([]);
            setChatId("");
          }
          await refreshAll(removed === chatId ? "" : chatId);
        }}
        editProfile={() => setEditing(true)}
        {...{
          me,
          tab,
          go,
          chats,
          chatId,
          open,
          newChat,
          busy,
          dark,
          history,
          setHistory,
        }}
        avatar={async (file) => {
          try {
            const result = await api.avatar(file);
            setMe({ ...me, ...result });
            notify("Аватар обновлён");
          } catch (e) {
            setError(e.message);
          }
        }}
        toggle={() => setDark(!dark)}
        collapse={() => setCollapsed(!collapsed)}
      />
      <main className="workspace">
        {notice && (
          <div role="status" className="toast">
            {notice}
          </div>
        )}
        {error && (
          <div role="alert" className="error row">
            {error}
            {!loaded && (
              <button
                onClick={() => {
                  setError("");
                  refreshAll();
                }}
              >
                Повторить
              </button>
            )}
            <button onClick={() => setError("")}>
              <X />
            </button>
          </div>
        )}
        {hitl.map((item) => (
          <section key={item.id} className="card">
            <p>
              {item.kind === "bash"
                ? "Подтвердите изменение файлов"
                : item.kind === "agent"
                  ? "Подтвердите добавление семейного агента"
                  : item.kind === "permission"
                    ? "Подтвердите действие"
                    : "Подтвердите вызов MCP"}
            </p>
            <p style={{ whiteSpace: "pre-wrap" }}>
              {item.payload?.preview ||
                item.payload?.command ||
                item.payload?.name ||
                item.payload?.tool}
            </p>
            <details open>
              <summary>Подробности действия</summary>
              <pre>{JSON.stringify(item.payload, null, 2)}</pre>
            </details>
            <div className="row">
              <button onClick={() => api.resolveHitl(item.id, true)}>
                Разрешить
              </button>
              <button
                className="ghost"
                onClick={() => api.resolveHitl(item.id, false)}
              >
                Отклонить
              </button>
            </div>
          </section>
        ))}

        {calendarRequests.map((item) => (
          <section key={item.id} className="card">
            <p>
              {item.requester} просит посмотреть ваш календарь. Разрешить только
              просмотр?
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

        {visitedFiles && (
          <Suspense fallback={tab === "files" ? <p>Открываем файлы…</p> : null}>
            <Files
              key={me.id}
              visible={tab === "files"}
              modelPicker={modelPicker}
              stop={canStop ? stop : null}
              stopping={stopping}
              {...{
                dark,
                agentId,
                messages,
                live,
                busy,
                notify,
                me,
                runs,
                send,
                chatId,
              }}
            />
          </Suspense>
        )}
        {tab === "files" ? null : tab === "extensions" ? (
          <Extensions
            pack={pack}
            setPack={setPack}
            {...{
              notify,
              config,
              reloadConfig,
              agents,
              me,
              startEdit,
              startAdd,
              canEdit,
              catalog,
            }}
          />
        ) : tab === "admin" && me.is_admin ? (
          <Admin
            me={me}
            setMe={setMe}
            setMembers={setMembers}
            notify={notify}
          />
        ) : !loaded ? (
          <div className="skeleton" />
        ) : tab === "today" ? (
          <Today
            {...{ me, tasks, go, notify }}
            ask={fill}
            reload={refreshAll}
          />
        ) : tab === "chat" ? (
          <section className="chat">
            <Thread
              {...{
                messages,
                live,
                busy,
                fill,
                notify,
                me,
                runs,
                send,
                chatId,
              }}
            />
            <form onSubmit={send} className="composer">
              <textarea
                ref={input}
                rows={1}
                placeholder="Напишите агенту…"
                value={text}
                disabled={busy}
                onChange={(e) => setText(e.target.value)}
                onKeyDown={(e) => {
                  if (
                    e.key === "Enter" &&
                    !e.shiftKey &&
                    !e.nativeEvent.isComposing
                  ) {
                    e.preventDefault();
                    e.currentTarget.form.requestSubmit();
                  }
                }}
              />
              {searchMode && (
                <small className="research-note" role="status">
                  {!webSearch
                    ? "Включите поиск или снимите выбранный режим."
                    : topic.trim().length > 1024
                      ? "Сократите запрос до 1024 символов."
                      : <>
                          {scope === "maps" && "Яндекс Карты и Google Maps. Укажите место и город. "}
                          {scope === "afisha" && "Афиша.ру и Яндекс Афиша. Укажите город, событие и дату. "}
                          {research && "Explore прочитает до 6 страниц. "}
                          Используйте только публичные данные.
                        </>}
                </small>
              )}
              <div className="composer-menu" ref={menu}>
                <button
                  type="button"
                  className="icon"
                  disabled={busy}
                  aria-label="Агент"
                  aria-expanded={agentMenu}
                  onClick={() => {
                    setAgentMenu((value) => !value);
                  }}
                >
                  <Bot />
                  <span>{currentAgent?.id || agentId}</span>
                  <ChevronDown />
                </button>
                {agentMenu ? (
                  <div className="popover" role="menu">
                    {primaryAgents.map((agent) => (
                      <div
                        key={agent.id}
                        className={
                          agent.id === agentId
                            ? "agent-card active"
                            : "agent-card"
                        }
                      >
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
                        {infoButton(agent)}
                        {canEdit(agent, me) ? (
                          <button
                            type="button"
                            className="icon ghost"
                            aria-label={`Изменить ${agent.id}`}
                            onClick={() => startEdit(agent)}
                          >
                            <Pencil />
                          </button>
                        ) : null}
                      </div>
                    ))}
                    {subagents.length ? (
                      <p className="agent-subhead">Поручить через @</p>
                    ) : null}
                    {subagents.map((agent) => (
                        <div
                          key={`sub-${agent.id}`}
                          className="agent-card muted"
                        >
                          <button
                            type="button"
                            className="agent-pick"
                            disabled={!webSearch && agent.id === "explore"}
                            onClick={() => {
                              setAgentMenu(false);
                              fill("@" + agent.id + " " + text);
                            }}
                          >
                            <span>
                              <strong>@{agent.id}</strong>
                              <em>
                                {!webSearch && agent.id === "explore"
                                  ? "Поиск выключен"
                                  : agent.description}
                              </em>
                            </span>
                          </button>
                          {agent.mode === "subagent" && infoButton(agent)}
                          {agent.mode === "subagent" && canEdit(agent, me) ? (
                            <button
                              type="button"
                              className="icon ghost"
                              aria-label={`Изменить ${agent.id}`}
                              onClick={() => startEdit(agent)}
                            >
                              <Pencil />
                            </button>
                          ) : null}
                        </div>
                      ))}
                    <button type="button" className="ghost" onClick={startAdd}>
                      Добавить агента
                    </button>
                    <button
                      type="button"
                      className="ghost"
                      onClick={() => go("extensions")}
                    >
                      Агенты и инструменты
                    </button>
                  </div>
                ) : null}
              </div>
              {modelPicker}
              <button
                type="button"
                aria-label="Поиск в интернете"
                title="Поиск в интернете"
                disabled={busy}
                aria-pressed={webSearch}
                onClick={() => toggleWeb(!webSearch)}
              >
                <Globe />
              </button>
              <select
                className="search-scope"
                aria-label="Где искать"
                title="Где искать"
                value={scope}
                disabled={busy || (!webSearch && !scope)}
                onChange={(e) => chooseScope(e.target.value)}
              >
                <option value="">Везде</option>
                <option value="maps">Карты</option>
                <option value="afisha">Афиша</option>
              </select>
              <button
                type="button"
                aria-label="Глубокое исследование"
                title={webSearch ? "Глубокое исследование" : "Сначала включите поиск"}
                disabled={busy || (!webSearch && !research)}
                aria-pressed={research}
                onClick={() => fill(research ? text.replace(/^@research\s*/, "") : "@research " + text)}
              >
                <Telescope />
                <span className="searchLabel">Исследование</span>
              </button>
              <button
                type="button"
                disabled={busy}
                title="Прикрепить файл"
                onClick={(e) => e.currentTarget.nextElementSibling.click()}
              >
                <Paperclip />
              </button>
              <input hidden type="file" onChange={onFile} />
              <SendButton
                stop={canStop ? stop : null}
                stopping={stopping}
                disabled={busy || !text.trim() || invalidSearch}
              />
            </form>
          </section>
        ) : tab === "lists" ? (
          <Lists me={me} notify={notify} />
        ) : tab === "tasks" ? (
          <TaskBoard
            notify={notify}
            tasks={tasks}
            epics={epics}
            members={members}
            mine={mine}
            onMine={setMine}
            onReload={refreshAll}
          />
        ) : (
          <CalendarView notify={notify} me={me} members={members} />
        )}
      </main>
    </div>
  );
}
