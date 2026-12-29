import { useEffect, useState } from "react";
import { FileCode2, RefreshCw, Save } from "lucide-react";
import { Panel } from "../ui/Ui";
import { api } from "../api";

const scopes = { me: "Личные", family: "Семейные", preset: "Встроенные" };
const formats = {
  config: "JSON",
  mcp: "JSON",
  agent: "Markdown",
  skill: "Markdown",
};

export function SourceEditor({ file, files, close, changed }) {
  const [saved, setSaved] = useState(null);
  const [source, setSource] = useState("");
  const [token, setToken] = useState("");
  const [remove, setRemove] = useState(false);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [attempt, reload] = useState(0);
  const current = files.find((x) => x.id === file.id);
  const stale = saved && current?.revision !== saved.revision;
  const dirty = saved && (source !== saved.source || token || remove);
  useEffect(() => {
    let active = true;
    setError("");
    setSaved(null);
    setToken("");
    setRemove(false);
    api
      .readConfig(file.id)
      .then((result) => {
        if (!active) return;
        setSaved(result);
        setSource(result.source);
      })
      .catch((e) => {
        if (active) setError(e.message);
      });
    return () => {
      active = false;
    };
  }, [file.id, attempt]);
  function discard() {
    return (
      !busy && (!dirty || window.confirm("Отменить несохранённые изменения?"))
    );
  }
  async function save(event) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      await api.saveConfig(file.id, {
        revision: saved.revision,
        source,
        token: remove ? "" : token || undefined,
      });
      changed();
    } catch (e) {
      setError(e.message);
      setBusy(false);
    }
  }
  return (
    <Panel
      title="Редактор файла"
      close={() => {
        if (discard()) close();
      }}
    >
      <form className="source-editor" onSubmit={save}>
        <strong>{file.name}</strong>
        <small>
          {file.scope === "preset"
            ? "Сохранение создаст личную копию."
            : file.scope === "family"
              ? "Изменения затронут всю семью."
              : "Личный файл."}{" "}
          Новые настройки применятся со следующего запроса.
        </small>
        {file.kind === "config" && (
          <p>
            Здесь доступны agents и default_agent. Остальные разделы сохраняются
            на сервере без изменений.
          </p>
        )}
        {saved ? (
          <>
            <textarea
              aria-label="Содержимое файла"
              autoCapitalize="off"
              autoCorrect="off"
              spellCheck={false}
              value={source}
              onChange={(e) => setSource(e.target.value)}
              disabled={busy}
            />
            {file.kind === "mcp" && (
              <>
                <label>
                  Новый токен
                  <input
                    type="password"
                    autoComplete="new-password"
                    value={token}
                    disabled={remove || busy}
                    onChange={(e) => setToken(e.target.value)}
                    placeholder={
                      saved.protected ? "Оставить прежний" : "Необязательно"
                    }
                  />
                </label>
                {saved.protected && (
                  <label className="row">
                    <input
                      type="checkbox"
                      checked={remove}
                      onChange={(e) => setRemove(e.target.checked)}
                    />
                    Удалить прежний токен
                  </label>
                )}
              </>
            )}
            {stale && (
              <div role="alert">
                Файл изменился на диске. Скопируйте нужные правки перед
                перезагрузкой.
              </div>
            )}
          </>
        ) : (
          !error && "Загрузка…"
        )}
        {error && <div role="alert">{error}</div>}
        <div className="row">
          <button
            type="submit"
            className="primary"
            disabled={!dirty || busy || stale}
          >
            <Save />
            Сохранить файл
          </button>
          <button
            type="button"
            disabled={busy}
            onClick={() => {
              if (discard()) reload((v) => v + 1);
            }}
          >
            <RefreshCw />
            Перечитать
          </button>
        </div>
      </form>
    </Panel>
  );
}

export default function ConfigFiles({ files, edit }) {
  const [query, setQuery] = useState("");
  return (
    <div className="source-list">
      <input
        aria-label="Найти файл"
        placeholder="Поиск по имени файла"
        value={query}
        onChange={(e) => setQuery(e.target.value)}
      />
      {Object.entries(scopes).map(([scope, title]) => {
        const items = files.filter(
          (f) =>
            f.scope === scope &&
            f.name.toLowerCase().includes(query.trim().toLowerCase()),
        );
        return (
          items.length > 0 && (
            <section key={scope}>
              <h2>{title}</h2>
              {items.map((file) => (
                <button type="button" key={file.id} onClick={() => edit(file)}>
                  <FileCode2 />
                  <span>{file.name}</span>
                  <small>
                    {file.invalid ? "Ошибка формата" : formats[file.kind]}
                  </small>
                </button>
              ))}
            </section>
          )
        );
      })}
    </div>
  );
}
