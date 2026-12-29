import { useEffect, useState } from "react";
import {
  Pencil,
  Power,
  RefreshCw,
  ShieldCheck,
  Trash2,
  UserPlus,
} from "lucide-react";
import { Panel } from "../ui/Ui";
import PersonAvatar from "../ui/PersonAvatar";
import { api } from "../api";

const roles = { parent: "Родитель", child: "Ребёнок", member: "Участник" };

export function ProfileEditor({
  user = {},
  personal = false,
  own = false,
  close,
  saved,
}) {
  const creating = !user.id;
  const [enabled, setEnabled] = useState(user.morning_digest_enabled ?? true);
  const [pin, setPin] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  async function submit(event) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    const fields = {
      name: data.get("name").trim(),
      morning_digest_enabled: enabled,
      morning_digest_time: data.get("time") || null,
      revision: user.revision,
      pin: pin || null,
    };
    if (!fields.name) {
      setError("Укажите имя");
      return;
    }
    setBusy(true);
    setError("");
    try {
      if (personal)
        saved(
          await api.editProfile({
            ...fields,
            current_pin: data.get("current_pin"),
          }),
        );
      else
        saved(
          await api.saveAccount(user.id, {
            ...fields,
            role: data.get("role"),
            telegram_user_id: data.get("telegram")
              ? Number(data.get("telegram"))
              : null,
            is_admin: own || data.has("admin"),
          }),
        );
    } catch (e) {
      setError(e.message);
      setBusy(false);
    }
  }
  return (
    <Panel
      title={
        personal
          ? "Мой профиль"
          : creating
            ? "Новый пользователь"
            : "Изменить профиль"
      }
      close={busy ? () => {} : close}
    >
      <form className="account-form" onSubmit={submit}>
        {personal && (
          <div className="account-name">
            <PersonAvatar member={user} size={44} />
            {roles[user.role] || user.role}
            {user.is_admin && " · Администратор"}
          </div>
        )}
        <label>
          Имя
          <input
            name="name"
            required
            maxLength={80}
            defaultValue={user.name}
            autoComplete="off"
          />
        </label>
        {!personal && (
          <>
            <label>
              Роль в семье
              <select name="role" defaultValue={user.role || "member"}>
                {Object.entries(roles).map(([v, label]) => (
                  <option key={v} value={v}>
                    {label}
                  </option>
                ))}
              </select>
            </label>
            <label>
              Telegram ID
              <input
                name="telegram"
                inputMode="numeric"
                pattern="[1-9][0-9]{0,15}"
                defaultValue={user.telegram_user_id ?? ""}
                placeholder="Не привязан"
              />
            </label>
            {own && (
              <small>
                После изменения Telegram ID потребуется повторный вход.
              </small>
            )}
            <label className="check">
              <input
                type="checkbox"
                name="admin"
                disabled={own}
                defaultChecked={user.is_admin}
              />
              Права администратора
            </label>
          </>
        )}
        <fieldset>
          <legend>Утренняя сводка</legend>
          <label className="check">
            <input
              type="checkbox"
              checked={enabled}
              onChange={(e) => setEnabled(e.target.checked)}
            />
            Получать сводку
          </label>
          <label>
            Время
            <input
              type="time"
              name="time"
              readOnly={!enabled}
              defaultValue={user.morning_digest_time || ""}
            />
          </label>
          <small>Если поле пустое, действует семейное расписание.</small>
        </fieldset>
        {!own && (
          <>
            <label>
              {creating ? "PIN" : "Новый PIN"}
              <input
                type="password"
                autoComplete="new-password"
                inputMode="numeric"
                pattern="[0-9]{4,12}"
                required={creating}
                placeholder={
                  creating
                    ? "От 4 до 12 цифр"
                    : "Оставьте пустым, чтобы сохранить"
                }
                value={pin}
                onChange={(e) => setPin(e.target.value)}
              />
            </label>
            {personal && pin && (
              <label>
                Текущий PIN
                <input
                  name="current_pin"
                  type="password"
                  autoComplete="current-password"
                  inputMode="numeric"
                  required
                />
              </label>
            )}
          </>
        )}
        {error && <div role="alert">{error}</div>}
        <button className="primary" disabled={busy}>
          {creating ? "Создать" : "Сохранить"}
        </button>
      </form>
    </Panel>
  );
}

function Confirm({ user, remove, close, saved }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const verb = remove ? "Удалить" : user.active ? "Отключить" : "Активировать";
  async function confirm() {
    setBusy(true);
    try {
      if (remove) {
        await api.deleteAccount(user);
        saved();
      } else saved(await api.setAccess(user));
    } catch (e) {
      setError(e.message);
      setBusy(false);
    }
  }
  return (
    <Panel title={verb + " профиль?"} close={busy ? () => {} : close}>
      <div className="account-form">
        <div className="account-name">
          <PersonAvatar member={user} size={40} />
          <strong>{user.name}</strong>
        </div>
        <p>
          {remove
            ? "Вход станет недоступен. Профиль и привязка Telegram будут удалены без возможности восстановления. Файлы и история останутся на сервере."
            : user.active
              ? "Текущие сеансы завершатся. Доступ можно будет вернуть в любой момент."
              : "Пользователь снова сможет войти со своим PIN."}
        </p>
        {error && <div role="alert">{error}</div>}
        <button
          className={remove ? "primary remove-user" : "primary"}
          disabled={busy}
          onClick={confirm}
        >
          {verb}
        </button>
        <button onClick={close} disabled={busy}>
          Отмена
        </button>
      </div>
    </Panel>
  );
}

export function Admin({ me, setMe, setMembers, notify }) {
  const [users, setUsers] = useState(null);
  const [query, setQuery] = useState("");
  const [dialog, setDialog] = useState(null);
  const [error, setError] = useState("");
  const [reload, setReload] = useState(0);
  function refresh() {
    setReload((v) => v + 1);
  }
  useEffect(() => {
    let stopped = false,
      timer;
    async function load() {
      try {
        const list = await api.accounts();
        if (stopped) return;
        setError("");
        setUsers(list);
        setMembers(
          list
            .filter((u) => u.active)
            .map(({ id, name, avatar, role }) => ({ id, name, avatar, role })),
        );
        if (list.some((u) => u.pending)) timer = setTimeout(load, 1500);
      } catch (e) {
        if (!stopped) setError(e.message);
      }
    }
    load();
    return () => {
      stopped = true;
      clearTimeout(timer);
    };
  }, [reload, me, setMembers]);
  function saved(result) {
    if (result?.id === me.id) setMe({ ...me, ...result });
    if (result?.pending) setQuery("");
    else if (dialog.remove)
      setUsers((list) => list.filter((u) => u.id !== dialog.user.id));
    else setUsers((list) => list.map((u) => (u.id === result.id ? result : u)));
    setDialog(null);
    refresh();
    notify(result?.pending ? "Подготавливаем профиль" : "Изменения сохранены");
  }
  const filtered = users?.filter((u) =>
    u.name.toLowerCase().includes(query.trim().toLowerCase()),
  );
  return (
    <section className="accounts">
      <div className="account-bar">
        <div>
          <h1>Пользователи</h1>
          {users && (
            <small>
              Всего {users.length} · Активны{" "}
              {users.filter((x) => x.active).length}
            </small>
          )}
        </div>
        <button className="primary" onClick={() => setDialog({ edit: true })}>
          <UserPlus />
          Добавить
        </button>
      </div>
      <div className="row">
        <input
          type="search"
          aria-label="Поиск по имени"
          placeholder="Поиск по имени"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
        />
        <button title="Обновить пользователей" onClick={refresh}>
          <RefreshCw />
        </button>
      </div>
      {error && <div role="alert">{error}</div>}
      {!users && !error && "Загрузка…"}
      {filtered?.length === 0 && <p>Пользователи не найдены</p>}
      {filtered?.map((u) => (
        <div key={u.id} className="account-row">
          <div className="account-name">
            <PersonAvatar member={u} size={42} />
            <div>
              <strong>
                {u.name}
                {me.id === u.id && " (вы)"}
              </strong>
              <small>
                {roles[u.role] || u.role}
                {u.is_admin && (
                  <>
                    <ShieldCheck />
                    Администратор
                  </>
                )}
              </small>
            </div>
          </div>
          <span
            className={u.active ? "account-status enabled" : "account-status"}
          >
            {u.pending ? "Подготовка" : u.active ? "Активен" : "Отключён"}
          </span>
          <div className="account-actions">
            <button
              title={"Изменить профиль " + u.name}
              disabled={u.pending}
              onClick={() => setDialog({ edit: true, user: u })}
            >
              <Pencil />
            </button>
            {u.id !== me.id && (
              <>
                <button
                  title={(u.active ? "Отключить " : "Активировать ") + u.name}
                  disabled={u.pending}
                  onClick={() => setDialog({ user: u })}
                >
                  <Power />
                </button>
                <button
                  title={"Удалить " + u.name}
                  disabled={u.pending}
                  onClick={() => setDialog({ user: u, remove: true })}
                >
                  <Trash2 />
                </button>
              </>
            )}
          </div>
        </div>
      ))}
      {dialog &&
        (dialog.edit ? (
          <ProfileEditor
            user={dialog.user}
            own={dialog.user?.id === me.id}
            close={() => setDialog(null)}
            saved={saved}
          />
        ) : (
          <Confirm {...dialog} close={() => setDialog(null)} saved={saved} />
        ))}
    </section>
  );
}
