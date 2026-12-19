# Семейный агент

Домашний ReAct-агент для семьи: общая и личная память в Markdown, календарь, задачи, покупки, файлы, навыки и MCP. Telegram и веб-чат ходят в один сервер. Фронт живёт в отдельном контейнере.

## Что умеет

- Помнит семейные факты в `data/memory`.
- Ведёт семейный и личные календари. В вебе есть месячная сетка. Чужой календарь можно смотреть только после разрешения владельца.
- Ведёт доску задач со статусами `todo`, `doing`, `done`. Карточки можно перетаскивать между колонками и на эпики.
- Хранит историю чатов каждого человека: можно открыть прошлый диалог или начать новый.
- Присылает утреннюю сводку в час, который человек назвал сам.
- Работает с файлами через bash только в `/family` и `/me`.
- Перед MCP и перед bash, который меняет файлы, спрашивает подтверждение.
- Ищет в интернете через `web_search` и читает страницы через `web_extract`.
- Держит несколько агентов и субагентов. Конфиг как в OpenCode: `opencode.json` и markdown в `agents/`. В вебе агент выбирается у поля ввода, субагентов вызывает сам агент. Поиск в интернете можно выключить там же.

## Запуск через Docker

```bash
cp run.yaml.example run.yaml
cp data/family.yaml.example data/family.yaml
cp .env.example .env
docker compose up --build
```

Веб-чат открывается на [http://localhost:8080](http://localhost:8080). Данные остаются в `./data` после пересоздания контейнеров.

В `data/family.yaml` задайте PIN, Telegram user id и имена. В `.env` — `OPENAI_API_KEY`, при необходимости `OPENAI_BASE_URL`, `OPENAI_MODEL` и `TELEGRAM_BOT_TOKEN`. Для поиска без ключа используется DuckDuckGo. Ключи `TAVILY_API_KEY`, `FIRECRAWL_API_KEY`, `BRAVE_SEARCH_API_KEY` или `SEARXNG_URL` включают другие поисковые бэкенды.

Агенты семьи лежат в `data/family/agents/*.md` и `data/family/opencode.json`. Личные агенты — в `data/users/<id>/agents/` и `data/users/<id>/opencode.json`. Поля как в OpenCode: `description`, `mode` (`primary`, `subagent`, `all`), `system` или тело markdown, плюс списки `skills`, `mcp` и `tools`. В вебе агента можно изменить из меню выбора у поля ввода. В Telegram список открывается командой `/agents`, выбор — `/agent family`. Поиск выключается переключателем у поля ввода.

Пути к памяти, файлам и индексу лежат в `run.yaml`. Внутри контейнера корень проекта — `/app`, поэтому относительные пути `./data/...` указывают на смонтированный том.

## Локально без Docker

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
cp .env.example .env
family-agent
```

Фронт в разработке:

```bash
cd web
npm install
npm run dev
```

Vite на порту 5173 проксирует `/api` на FastAPI `8000`.

## Вход

В примере PIN папы `1111`, PIN мамы `2222`. При первом сообщении агент спрашивает, во сколько присылать план на день.

## Тесты

```bash
pytest
```
