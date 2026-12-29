import { Providers, displayModel } from "./Models";
import { useEffect, useState } from "react";
import {
  FileCode2,
  Bot,
  Cpu,
  Pencil,
  BookOpen,
  Cable,
  Plus,
  Trash2,
  Upload,
} from "lucide-react";
import ConfigFiles, { SourceEditor } from "./ConfigFiles";
import { Panel } from "../ui/Ui";
import { api } from "../api";

function ExtensionForm({ kind, remove, close, changed }) {
  const remote = kind === "mcp";
  const [id, setId] = useState("");
  const [description, setDescription] = useState("");
  const [body, setBody] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const title = remove
    ? "Подтвердите удаление"
    : remote
      ? "Добавить MCP-сервер"
      : "Добавить навык";
  async function importSkill(event) {
    const file = event.target.files[0];
    if (!file) return;
    event.target.value = "";
    if (file.size > 256000) {
      setError("Файл слишком большой");
      return;
    }
    try {
      const text = (await file.text()).replace(/\r\n?/g, "\n");
      const match = text.match(/^---\n([\s\S]*?)\n---\n([\s\S]*)$/);
      const meta = match?.[1] || "";
      const field = (key) =>
        meta
          .split("\n")
          .find((line) => line.startsWith(key + ":"))
          ?.slice(key.length + 1)
          .trim()
          .replace(/^["']|["']$/g, "") || "";
      setId(
        field("name") ||
          (file.name === "SKILL.md" ? "" : file.name.replace(/\.md$/i, "")),
      );
      setDescription(field("description"));
      setBody((match?.[2] ?? text).trim());
      setError("");
    } catch {
      setError("Не удалось прочитать файл");
    }
  }
  async function submit(e) {
    e.preventDefault();
    const data = new FormData(e.currentTarget);
    setBusy(true);
    setError("");
    try {
      if (remove) await api.removeExtension(kind, remove.id);
      else
        await api.addExtension(
          kind,
          remote
            ? { id, url: data.get("url"), token: data.get("token") }
            : { id, description, body },
        );
      changed();
    } catch (err) {
      setError(err.message);
      setBusy(false);
    }
  }
  return (
    <Panel title={title} close={busy ? () => {} : close}>
      <form className="account-form extension-form" onSubmit={submit}>
        {remove ? (
          <p>
            Удалить {remote ? "MCP-сервер" : "навык"} «{remove.id}» из личного
            каталога? Агенты потеряют доступ к нему.
          </p>
        ) : (
          <>
            {!remote && (
              <label>
                <span>
                  <Upload /> Загрузить SKILL.md
                </span>
                <input
                  type="file"
                  accept=".md,text/markdown"
                  onChange={importSkill}
                />
              </label>
            )}
            <label>
              Идентификатор
              <input
                required
                maxLength={64}
                pattern="[a-zA-Z0-9][a-zA-Z0-9_\-]{0,63}"
                placeholder={remote ? "notes" : "weekly-review"}
                value={id}
                onChange={(e) => setId(e.target.value)}
              />
            </label>
            <small>
              Начните с латинской буквы или цифры. Допустимы дефис и
              подчёркивание.
            </small>
            {remote ? (
              <>
                <label>
                  Адрес сервера
                  <input
                    name="url"
                    required
                    type="url"
                    placeholder="https://example.org/mcp"
                    maxLength={2048}
                  />
                </label>
                <small>
                  Streamable HTTP по HTTPS. Используйте публичный адрес без
                  параметров.
                </small>
                <label>
                  Bearer-токен
                  <input
                    name="token"
                    autoComplete="new-password"
                    type="password"
                    maxLength={4096}
                    placeholder="Необязательно"
                  />
                </label>
                <small>
                  Подключайте только доверенные серверы. Агент получает список
                  инструментов автоматически и запрашивает подтверждение перед
                  вызовом.
                </small>
              </>
            ) : (
              <>
                <label>
                  Описание
                  <input
                    required
                    maxLength={300}
                    value={description}
                    onChange={(e) => setDescription(e.target.value)}
                    placeholder="Когда использовать навык"
                  />
                </label>
                <label>
                  Инструкции
                  <textarea
                    required
                    rows={10}
                    maxLength={64000}
                    value={body}
                    onChange={(e) => setBody(e.target.value)}
                    placeholder="Опишите шаги в Markdown"
                  />
                </label>
              </>
            )}
          </>
        )}
        {error && <div role="alert">{error}</div>}
        <button
          disabled={busy}
          className={remove ? "primary remove-user" : "primary"}
        >
          {remove ? "Удалить" : "Сохранить"}
        </button>
      </form>
    </Panel>
  );
}

export default function Extensions({
  notify,
  config,
  reloadConfig,
  agents,
  me,
  startEdit,
  startAdd,
  canEdit,
  catalog,
  pack,
  setPack,
}) {
  const [source, edit] = useState(null);
  const [kind, setKind] = useState("agents");
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [dialog, setDialog] = useState(null);
  const [version, setVersion] = useState(0);
  useEffect(() => {
    let stopped = false;
    api
      .extensions()
      .then((list) => {
        if (stopped) return;
        setData(list);
        setError("");
      })
      .catch((e) => {
        if (!stopped) setError(e.message);
      });
    return () => {
      stopped = true;
    };
  }, [version, config.revision]);
  const remote = kind === "mcp",
    Icon = remote ? Cable : BookOpen;
  function agentFile(agent) {
    if (!canEdit(agent, me)) return;
    const scope = agent.owner === me.id ? "me" : "family";
    const name = "agents/" + agent.id + ".md";
    return (
      config.files.find((f) => f.scope === scope && f.name === name) ||
      config.files.find((f) => f.scope === "preset" && f.name === name)
    );
  }
  function entryFile(item) {
    const name = remote
      ? "extensions/mcp/" + item.id + ".json"
      : "extensions/skills/" + item.id + "/SKILL.md";
    return config.files.find((f) => f.scope === "me" && f.name === name);
  }
  return (
    <section className="accounts extensions">
      <div>
        <h1>Агенты и инструменты</h1>
        <p>
          Выберите исполнителя в чате или начните строку с @имя, чтобы поручить
          ему часть работы.
        </p>
      </div>
      <div className="tabs">
        <button
          aria-pressed={kind === "agents"}
          onClick={() => setKind("agents")}
        >
          <Bot />
          Агенты
        </button>
        <button
          aria-pressed={kind === "models"}
          onClick={() => setKind("models")}
        >
          <Cpu />
          Модели
        </button>
        <button aria-pressed={remote} onClick={() => setKind("mcp")}>
          <Cable />
          MCP-серверы
        </button>
        <button
          aria-pressed={kind === "skills"}
          onClick={() => setKind("skills")}
        >
          <BookOpen />
          Навыки
        </button>
        <button
          aria-pressed={kind === "files"}
          onClick={() => setKind("files")}
        >
          <FileCode2 />
          Конфигурации
        </button>
      </div>
      {config.error && <div role="alert">{config.error}</div>}
      {kind === "files" ? (
        <ConfigFiles files={config.files} edit={edit} />
      ) : kind === "agents" || kind === "models" ? (
        <>
          {kind === "models" && (
            <Providers {...{ pack, setPack, notify }} base={catalog.model} />
          )}
          <div className="account-bar">
            <h2>{kind === "agents" ? "Исполнители" : "Модели агентов"}</h2>
            {kind === "agents" && (
              <button className="primary" onClick={startAdd}>
                <Plus />
                Создать агента
              </button>
            )}
          </div>
          {kind === "models" && (
            <p>
              Модель приложения — {catalog.model}. Если модель не задана,
              субагент наследует её от основного агента.
            </p>
          )}
          {agents.map((a) => (
            <div key={a.id} className="account-bar extension-row">
              <div className="account-name">
                <Bot style={{ color: a.color }} />
                <div>
                  <strong>{a.id}</strong>
                  <small>
                    {kind === "agents"
                      ? a.description
                      : a.model
                        ? displayModel(a.model, pack, catalog.model)
                        : "Наследовать"}
                  </small>
                  <small>
                    {
                      {
                        primary: "Основной",
                        all: "Основной и субагент",
                        subagent: "Субагент",
                      }[a.mode]
                    }{" "}
                    ·{" "}
                    {a.owner === "family"
                      ? "Семейный"
                      : a.owner === me.id
                        ? "Личный"
                        : "Общий"}
                  </small>
                </div>
              </div>
              {kind === "agents" && agentFile(a) && (
                <button
                  aria-label={"Открыть файл " + a.id}
                  onClick={() => edit(agentFile(a))}
                >
                  <FileCode2 />
                </button>
              )}
              {canEdit(a, me) && (
                <button
                  aria-label={"Настроить " + a.id}
                  onClick={() => startEdit(a)}
                >
                  <Pencil />
                </button>
              )}
            </div>
          ))}
        </>
      ) : (
        <>
          <div className="account-bar">
            <h2>{remote ? "Мои серверы" : "Мои навыки"}</h2>
            <button className="primary" onClick={() => setDialog({})}>
              <Plus />
              {remote ? "Добавить сервер" : "Добавить навык"}
            </button>
          </div>
          {error ? (
            <div role="alert">
              {error}
              <button onClick={() => setVersion((v) => v + 1)}>
                Повторить
              </button>
            </div>
          ) : !data ? (
            "Загрузка…"
          ) : !data[kind].length ? (
            <div className="list-empty">
              <Icon />
              <strong>
                {remote ? "Нет личных серверов" : "Нет личных навыков"}
              </strong>
              <p>
                {remote
                  ? "Добавьте адрес MCP-сервера, чтобы подключить внешние инструменты."
                  : "Загрузите SKILL.md или напишите инструкции для агента."}
              </p>
            </div>
          ) : (
            data[kind].map((item) => (
              <div key={item.id} className="account-bar extension-row">
                <div className="account-name">
                  <Icon />
                  <div>
                    <strong>{item.id}</strong>
                    <small>{remote ? item.url : item.description}</small>
                    {item.authenticated && <small>Токен задан</small>}
                    {!remote && (
                      <details>
                        <summary>Инструкции</summary>
                        <pre>{item.body}</pre>
                      </details>
                    )}
                  </div>
                </div>
                {entryFile(item) && (
                  <button
                    aria-label={"Изменить файл " + item.id}
                    onClick={() => edit(entryFile(item))}
                  >
                    <Pencil />
                  </button>
                )}
                <button
                  title={"Удалить " + item.id}
                  onClick={() => setDialog({ remove: item })}
                >
                  <Trash2 />
                </button>
              </div>
            ))
          )}
          {remote && (
            <small>
              Задачи, календарь, уведомления и списки подключены отдельно через
              встроенные MCP-серверы.
            </small>
          )}
        </>
      )}
      {source && (
        <SourceEditor
          file={source}
          files={config.files}
          close={() => edit(null)}
          changed={() => {
            edit(null);
            reloadConfig((v) => v + 1);
            notify("Файл сохранён");
          }}
        />
      )}
      {dialog && (
        <ExtensionForm
          kind={kind}
          {...dialog}
          close={() => setDialog(null)}
          changed={() => {
            notify(
              dialog.remove ? "Расширение удалено" : "Расширение добавлено",
            );
            setDialog(null);
            reloadConfig((v) => v + 1);
            setVersion((v) => v + 1);
          }}
        />
      )}
    </section>
  );
}
