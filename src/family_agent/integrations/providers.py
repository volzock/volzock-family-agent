"""Member-owned, OpenAI-compatible model connections."""

from uuid import uuid4

import httpx
from fastapi import HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from family_agent.agents.extensions import endpoint
from family_agent.config.io import atomic_write, config_lock


class Provider(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=80)
    url: str = Field(min_length=1, max_length=1024)
    key: str = Field(default="", pattern=r"^[!-~]*$", max_length=4096, repr=False)
    models: list[str] = Field(default_factory=list, max_length=1000)


class Preferences(BaseModel):
    providers: dict[str, Provider] = Field(default_factory=dict)
    default: str = ""

    def public(self):
        return {
            "default": self.default,
            "providers": [
                {"id": uid, **p.model_dump(exclude={"key"}), "has_key": bool(p.key)}
                for uid, p in self.providers.items()
            ],
        }


def path(settings, member):
    base = settings.users_dir / member
    file = base / "providers.json"
    if base.is_symlink() or file.is_symlink():
        raise ValueError("Недопустимый путь настроек моделей")
    return file


def load(settings, member):
    file = path(settings, member)
    try:
        return Preferences.model_validate_json(file.read_bytes())
    except FileNotFoundError:
        return Preferences()
    except (OSError, ValidationError):
        raise ValueError("Не удалось прочитать настройки моделей") from None


def valid_model(name):
    return (
        isinstance(name, str)
        and 0 < len(name) <= 256
        and name.isprintable()
        and not any(c.isspace() for c in name)
    )


def resolve(settings, member, selection):
    if not selection or selection == "@app":
        return None, settings.openai_model
    if not selection.startswith("@"):
        return None, selection
    uid, _, model = selection[1:].partition("/")
    if uid == "app" and valid_model(model):
        return None, model
    provider = load(settings, member).providers.get(uid)
    if not provider or model not in provider.models:
        raise ValueError("Выбранная модель недоступна. Выберите другую модель в чате.")
    return provider, model


def provider_target(provider, route):
    """Pin each connection to the validated public IP. Never forward redirects."""
    origin, address = endpoint(provider.url.rstrip("/") + "/" + route)
    headers = {"Host": origin.netloc.decode("ascii")}
    if provider.key:
        headers["Authorization"] = "Bearer " + provider.key
    return str(origin.copy_with(host=address)), {
        "headers": headers,
        "extensions": {"sni_hostname": origin.host},
    }


async def stream_provider(provider, payload, handler):
    url, options = provider_target(provider, "chat/completions")
    async with (
        httpx.AsyncClient(timeout=120, trust_env=False, follow_redirects=False) as client,
        client.stream("POST", url, json=payload, **options) as response,
    ):
        if not response.is_success:
            raise ValueError(f"Провайдер вернул HTTP {response.status_code}. Проверьте адрес, ключ и модель.")
        return await handler(response)


def request_provider(provider, route, payload=None):
    url, options = provider_target(provider, route)
    try:
        with httpx.Client(
            timeout=12 if payload is None else 120,
            trust_env=False,
            follow_redirects=False,
        ) as client:
            response = client.request("GET" if payload is None else "POST", url, json=payload, **options)
            response.raise_for_status()
            return response.json()
    except httpx.HTTPStatusError as exc:
        raise ValueError(
            f"Провайдер вернул HTTP {exc.response.status_code}. Проверьте адрес, ключ и модель."
        ) from None
    except (httpx.HTTPError, ValueError):
        raise ValueError("Провайдер недоступен или вернул неверный ответ") from None


def prepare(data, prefs):
    uid = data.get("id")
    old = prefs.providers.get(uid) if isinstance(uid, str) else None
    if uid is not None and not old:
        raise ValueError("Провайдер не найден")
    try:
        provider = Provider.model_validate(
            {k: v for k, v in data.items() if k not in ("id", "clear_key")}
        )
    except ValidationError:
        raise ValueError("Проверьте название, адрес, ключ и список моделей") from None
    if (
        not provider.name.isprintable()
        or "/" in provider.name
        or provider.name.casefold() == "app"
    ):
        raise ValueError("Выберите название без косой черты. Имя app зарезервировано.")
    provider.url = provider.url.rstrip("/")
    if old and old.url != provider.url:
        raise ValueError("Для другого адреса создайте новое подключение")
    if old and not provider.key and data.get("clear_key") is not True:
        provider.key = old.key
    endpoint(provider.url)
    provider.models = list(dict.fromkeys(provider.models))
    return provider


def install(app, runtime, current_member):
    @app.get("/api/providers")
    def catalog(request: Request):
        return load(runtime.settings, current_member(request)).public()

    @app.post("/api/providers/models")
    def discover(request: Request, body: dict):
        try:
            provider = prepare(body, load(runtime.settings, current_member(request)))
            data = request_provider(provider, "models")
            rows = data.get("data") if isinstance(data, dict) else None
            if not isinstance(rows, list):
                rows = []
            models = sorted(
                {
                    r["id"]
                    for r in rows
                    if isinstance(r, dict) and valid_model(r.get("id"))
                }
            )
            if not models:
                raise ValueError("Список пуст. Задайте ID моделей вручную")
            return models[:1000]
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc

    @app.post("/api/providers")
    def save(request: Request, body: dict):
        member = current_member(request)
        settings = runtime.settings
        try:
            with config_lock:
                prefs = load(settings, member)
                provider = prepare(body, prefs)
                if not provider.models or not all(map(valid_model, provider.models)):
                    raise ValueError(
                        "Укажите ID моделей без пробелов, по одному в строке"
                    )
                uid = body.get("id") or uuid4().hex
                if any(
                    p.name.casefold() == provider.name.casefold() and k != uid
                    for k, p in prefs.providers.items()
                ):
                    raise ValueError("Это название уже занято")
                prefs.providers[uid] = provider
                if (
                    prefs.default.startswith("@" + uid + "/")
                    and prefs.default.split("/", 1)[1] not in provider.models
                ):
                    prefs.default = ""
                atomic_write(path(settings, member), prefs.model_dump_json(indent=2))
                return prefs.public()
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc

    @app.delete("/api/providers/{uid}")
    def remove(request: Request, uid: str):
        member = current_member(request)
        with config_lock:
            prefs = load(runtime.settings, member)
            if not prefs.providers.pop(uid, None):
                raise HTTPException(404, "Провайдер не найден")
            if prefs.default.startswith("@" + uid + "/"):
                prefs.default = ""
            atomic_write(
                path(runtime.settings, member), prefs.model_dump_json(indent=2)
            )
            return prefs.public()

    @app.patch("/api/providers")
    def preference(request: Request, body: dict):
        member = current_member(request)
        selection = body.get("default")
        try:
            with config_lock:
                validate_selection(runtime.settings, member, selection)
                prefs = load(runtime.settings, member)
                prefs.default = selection
                atomic_write(
                    path(runtime.settings, member), prefs.model_dump_json(indent=2)
                )
                return prefs.public()
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc


def validate_selection(settings, member, selection):
    if not isinstance(selection, str) or (selection and not selection.startswith("@")):
        raise ValueError("Выберите модель из списка")
    resolve(settings, member, selection)


def model_command(runtime, member, chat_id, argument):
    """Use human-readable provider/model names in both Telegram and web chats."""
    prefs = load(runtime.settings, member)
    chat = runtime.sessions.get_chat(member, chat_id)
    agent = runtime.capabilities.resolve_agent(member, chat["agent_id"])
    names = {"auto": "", "app": "@app"}
    for uid, provider in prefs.providers.items():
        for model in provider.models:
            names[f"{provider.name}/{model}"] = f"@{uid}/{model}"

    def label(value):
        if not value:
            return "по настройкам агента"
        if value == "@app":
            return "app/" + runtime.settings.openai_model
        if value.startswith("@app/"):
            return value[1:]
        if not value.startswith("@"):
            return "app/" + value
        return next(
            (name for name, ref in names.items() if ref == value), "модель недоступна"
        )

    if argument:
        if argument.startswith("app/") and valid_model(argument[4:]):
            names[argument] = "@" + argument
        if argument not in names:
            return "Модель не найдена. Посмотрите доступные варианты командой /model."
        chat = runtime.sessions.set_model(member, chat_id, names[argument])
    current = label(chat["model"] or agent.model or "@app")
    if argument:
        return f"Модель чата — {current}."
    result = f"Модель чата — {current}.\n/model auto — по агенту\n/model app — модель приложения"
    for name in list(names)[2:]:
        if len(result) + len(name) > 3200:
            return result + "\nПолный список доступен в веб-приложении."
        result += "\n/model " + name
    return result
