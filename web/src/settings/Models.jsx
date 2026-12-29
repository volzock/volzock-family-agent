import { createPortal } from "react-dom";
import { useState } from "react";
import {
  Cpu,
  Check,
  Plus,
  ChevronDown,
  Settings2,
  RefreshCw,
  Trash2,
  Server,
} from "lucide-react";
import { api } from "../api";
import { Panel } from "../ui/Ui";
import "./models.css";

export function choices(pack, base) {
  return [
    { value: "@app", name: base, provider: "Приложение" },
    ...pack.providers.flatMap((p) =>
      p.models.map((name) => ({
        value: "@" + p.id + "/" + name,
        name,
        provider: p.name,
        url: p.url,
      })),
    ),
  ];
}
export function displayModel(value, pack, base) {
  if (!value) return base;
  if (value.startsWith("@app/")) return value.slice(5);
  if (!value.startsWith("@")) return value;
  return (
    choices(pack, base).find((row) => row.value === value)?.name ||
    "Модель недоступна"
  );
}

function ProviderForm({ item, close, saved }) {
  const [name, setName] = useState(item.name || "");
  const [url, setUrl] = useState(item.url || "");
  const [key, setKey] = useState("");
  const [clear, setClear] = useState(false);
  const [models, setModels] = useState(item.models?.join("\n") || "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [found, setFound] = useState("");
  const body = {
    id: item.id,
    name: name.trim(),
    url: url.trim(),
    key,
    clear_key: clear,
    models: models.split(/[\s,]+/).filter(Boolean),
  };
  async function run(action) {
    setBusy(true);
    setError("");
    setFound("");
    try {
      if (action === "discover") {
        const rows = await api.discoverModels({
          ...body,
          name: body.name || "API",
          models: [],
        });
        setModels([...new Set([...body.models, ...rows])].join("\n"));
        setFound("Получено моделей — " + rows.length);
      } else if (action === "remove") {
        if (
          confirm(
            "Удалить подключение? В чатах с этим провайдером потребуется выбрать другую модель.",
          )
        )
          saved(await api.deleteProvider(item.id));
      } else saved(await api.saveProvider(body));
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <Panel
      title={item.id ? "Настройки провайдера" : "Новый провайдер"}
      close={close}
    >
      <form
        className="model-form"
        onSubmit={(e) => {
          e.preventDefault();
          run("save");
        }}
      >
        <small>Личное подключение · OpenAI Chat Completions</small>
        <label>
          Название
          <input
            required
            maxLength={80}
            value={name}
            onChange={(e) => setName(e.target.value)}
            placeholder="Мой провайдер"
          />
        </label>
        <label>
          Базовый URL
          <input
            required
            type="url"
            readOnly={!!item.id}
            placeholder="https://api.example.com/v1"
            value={url}
            onChange={(e) => setUrl(e.target.value)}
          />
        </label>
        <small>
          {item.id
            ? "Для смены адреса создайте новое подключение."
            : "Публичный HTTPS-адрес без /chat/completions и параметров."}
        </small>
        <label>
          API-ключ
          <input
            type="password"
            autoComplete="new-password"
            value={key}
            disabled={clear}
            onChange={(e) => setKey(e.target.value)}
            placeholder={
              item.has_key
                ? "Сохранён · оставьте пустым, чтобы не менять"
                : "Если нужен для доступа"
            }
          />
        </label>
        {item.has_key && (
          <label className="row">
            <input
              type="checkbox"
              checked={clear}
              onChange={(e) => {
                setClear(e.target.checked);
                setKey("");
              }}
            />
            Удалить сохранённый ключ
          </label>
        )}
        <button
          type="button"
          className="outline"
          disabled={busy || !url.trim()}
          onClick={() => run("discover")}
        >
          <RefreshCw />
          Получить модели
        </button>
        {found && <small role="status">{found}</small>}
        <label>
          ID моделей
          <textarea
            required
            rows={5}
            value={models}
            onChange={(e) => setModels(e.target.value)}
            placeholder="По одному ID в строке"
          />
        </label>
        <small>
          Оставьте нужные модели или введите их вручную. При выборе модели этому
          серверу передаются история диалога и контекст агента.
        </small>
        {error && (
          <p role="alert" className="error">
            {error}
          </p>
        )}
        <button className="primary" disabled={busy}>
          Сохранить провайдера
        </button>
        {item.id && (
          <button type="button" disabled={busy} onClick={() => run("remove")}>
            <Trash2 />
            Удалить провайдера
          </button>
        )}
      </form>
    </Panel>
  );
}

export function Providers({ pack, setPack, base, notify }) {
  const [item, edit] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function setDefault(value) {
    setBusy(true);
    setError("");
    try {
      setPack(await api.defaultModel(value));
      notify("Настройки новых чатов обновлены");
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="model-settings">
      <div className="account-bar">
        <h2>Мои провайдеры</h2>
        <button className="outline" onClick={() => edit({})}>
          <Plus />
          Добавить провайдера
        </button>
      </div>
      <div className="model-service">
        <Server />
        <div>
          <strong>Приложение</strong>
          <small>{base}</small>
        </div>
      </div>
      {pack.providers.map((p) => (
        <button
          key={p.id}
          className="model-service"
          aria-label={"Настроить провайдера " + p.name}
          onClick={() => edit(p)}
        >
          <Server />
          <div>
            <strong>{p.name}</strong>
            <small>
              {p.url} · моделей {p.models.length}
            </small>
          </div>
          <Settings2 />
        </button>
      ))}
      <label>
        Модель для новых чатов
        <select
          disabled={busy}
          value={pack.default}
          onChange={(e) => setDefault(e.target.value)}
        >
          <option value="">По настройкам агента</option>
          {choices(pack, base).map((row) => (
            <option key={row.value} value={row.value}>
              {row.provider} · {row.name}
            </option>
          ))}
        </select>
      </label>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      {item && (
        <ProviderForm
          item={item}
          close={() => edit(null)}
          saved={(next) => {
            setPack(next);
            edit(null);
            notify("Провайдеры обновлены");
          }}
        />
      )}
    </div>
  );
}

export function ModelPicker({
  pack,
  setPack,
  base,
  notify,
  agentModel,
  selected,
  disabled,
  choose,
}) {
  const [page, setPage] = useState("");
  const [query, search] = useState("");
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);
  const current = displayModel(selected || agentModel, pack, base);
  const rows = [
    {
      value: "",
      name: "По настройкам агента",
      provider: displayModel(agentModel, pack, base),
    },
    ...choices(pack, base),
  ];
  if (selected.startsWith("@app/"))
    rows.push({
      value: selected,
      name: selected.slice(5),
      provider: "Приложение",
    });
  async function pick(value) {
    setSaving(true);
    setError("");
    try {
      await choose(value);
      setPage("");
    } catch (e) {
      setError(e.message);
    } finally {
      setSaving(false);
    }
  }
  return (
    <>
      <button
        className="model-trigger"
        type="button"
        aria-label="Модель чата"
        title={current}
        disabled={disabled}
        onClick={() => {
          search("");
          setError("");
          setPage("pick");
        }}
      >
        <Cpu />
        <span>{current}</span>
        <ChevronDown />
      </button>
      {page &&
        createPortal(
          <div onSubmit={(e) => e.stopPropagation()}>
            {page === "pick" && (
              <Panel title="Модель чата" close={() => setPage("")}>
                <div className="model-form">
                  <input
                    aria-label="Поиск модели"
                    placeholder="Поиск по модели или провайдеру"
                    value={query}
                    onChange={(e) => search(e.target.value)}
                  />
                  <small>
                    Выбор действует в этом чате со следующего сообщения.
                    Провайдер получит историю и контекст агента.
                  </small>
                  {error && (
                    <p className="error" role="alert">
                      {error}
                    </p>
                  )}
                  <button
                    className="outline"
                    onClick={() => setPage("settings")}
                  >
                    <Settings2 />
                    Настроить провайдеров
                  </button>
                  <div>
                    {rows
                      .filter((r) =>
                        (r.name + " " + r.provider)
                          .toLowerCase()
                          .includes(query.trim().toLowerCase()),
                      )
                      .map((r) => (
                        <button
                          className="model-service"
                          key={r.value}
                          aria-pressed={selected === r.value}
                          disabled={saving}
                          onClick={() => pick(r.value)}
                        >
                          <div>
                            <strong>{r.name}</strong>
                            <small>
                              {r.provider}
                              {r.url ? " · " + r.url : ""}
                            </small>
                          </div>
                          {selected === r.value && <Check />}
                        </button>
                      ))}
                  </div>
                  {query.trim() &&
                    !/\s/.test(query.trim()) &&
                    query.trim().length <= 256 && (
                      <button
                        disabled={saving}
                        onClick={() => pick("@app/" + query.trim())}
                      >
                        Использовать «{query.trim()}» через API приложения
                      </button>
                    )}
                </div>
              </Panel>
            )}
            {page === "settings" && (
              <Panel title="Настройки моделей" close={() => setPage("pick")}>
                <Providers {...{ pack, setPack, base, notify }} />
                <button className="primary" onClick={() => setPage("pick")}>
                  К выбору модели
                </button>
              </Panel>
            )}
          </div>,
          document.body,
        )}
    </>
  );
}
