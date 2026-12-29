# Как устроен семейный агент

Начните с [api.py](api.py). Функция `create_app` собирает FastAPI из разделов. В каждом разделе файл `routes.py` описывает входные данные и регистрирует обработчики через `install(app, runtime, current_member)`. Приложение передаёт им доступ к данным и функцию определения пользователя.

## Где искать код

| Что нужно изменить | Куда смотреть |
| --- | --- |
| Запуск | [__main__.py](__main__.py) запускает один сервер. [services/__main__.py](services/__main__.py) выбирает процесс по переменной `SERVICE` |
| Логика ответа | [core/runtime.py](core/runtime.py) управляет запросом и делегированием. [context.py](core/context.py) собирает сообщения модели, [react.py](core/react.py) выполняет шаги, [tools.py](core/tools.py) вызывает инструменты |
| Подтверждения и ход работы | [core/hitl.py](core/hitl.py) хранит решения пользователя, [runs.py](core/runs.py) записывает шаги и обрабатывает остановку |
| Агенты и навыки | [agents/definitions.py](agents/definitions.py) задаёт профили. [capabilities.py](agents/capabilities.py) определяет доступ. [presets/skills](presets/skills) содержит встроенные навыки |
| Чаты | [chat/routes.py](chat/routes.py) принимает сообщения и передаёт ответ по частям. [session.py](chat/session.py) управляет историей и папками, [identity.py](chat/identity.py) загружает локальные профили |
| Календарь | [calendar/routes.py](calendar/routes.py) содержит события и запросы доступа, [store.py](calendar/store.py) работает с Markdown, [acl.py](calendar/acl.py) проверяет права |
| Задачи | [tasks/routes.py](tasks/routes.py) содержит задачи и эпики, [store.py](tasks/store.py) сохраняет их, [subtasks.py](tasks/subtasks.py) предлагает подзадачи |
| Интернет | [search/research.py](search/research.py) ведёт исследование, [web.py](search/web.py) ищет и читает страницы, [places.py](search/places.py) ограничивает поиск картами и афишей |
| Файлы и память | [files/workspace.py](files/workspace.py) обслуживает файловый интерфейс. [storage](storage) содержит SQLite, память, индекс и разбор Markdown |
| Модель, MCP и Telegram | [integrations](integrations) содержит клиентов модели, провайдеров, MCP и бота. Для Telegram в Docker есть [отдельный адаптер](services/telegram.py) |
| Расписание и покупки | [planning](planning) содержит планировщик, утреннюю сводку и локальный список покупок |
| Настройки | [config/settings.py](config/settings.py) читает окружение и run.yaml. [config/io.py](config/io.py) отвечает за запись конфигураций |
| Интерфейс | [Карта React-клиента](../../web/src/README.md) |

## Как проследить запрос

**Сообщение в чате.** Начните с `POST /api/chat/stream` в [chat/routes.py](chat/routes.py). Затем откройте `AgentRuntime.reply` → `_reply` в [core/runtime.py](core/runtime.py). Обычное сообщение идёт в `_execute` и `ReactLoop.run`. Команды `@research`, `@maps` и `@afisha` идут через `_delegate` в `investigate`. Историю действий клиент получает через `GET /api/chats/{chat_id}/runs`.

**Событие из формы календаря.** [CalendarView.jsx](../../web/src/calendar/CalendarView.jsx) вызывает `api.addEvent`. Обработчик `POST /api/calendar` в [calendar/routes.py](calendar/routes.py) получает пользователя из сеанса и вызывает `runtime.calendar.add_event`. Дальше путь зависит от запуска.

- В режиме одного сервера [CalendarStore](calendar/store.py) пишет в Markdown через [MemoryStore](storage/memory.py).
- В Docker [gateway](services/gateway.py) регистрирует те же маршруты. [RemotePlanner](services/client.py) передаёт запрос в [planner](services/planner.py), где события и задачи хранятся в PostgreSQL.

**Событие по просьбе в чате.** В режиме одного сервера смотрите `tool_add_event` в [core/tools.py](core/tools.py). В Docker агент использует `mcp.system.calendar.add_event`. Перед вызовом [preview.py](services/preview.py) формирует текст подтверждения, а `_wait_hitl` ждёт решения. [services/server.py](services/server.py) передаёт разрешённый вызов планировщику.

## Как вносить изменения

- При добавлении маршрута используйте `current_member(request)`. Не принимайте идентификатор действующего пользователя из тела запроса.
- Для изменений в календаре и задачах проверьте оба хранилища. [test_routes.py](../../tests/test_routes.py) проверяет совпадение маршрутов шлюза и одного сервера. Предложения подзадач шлюз передаёт агенту, поскольку ему доступна модель.
- В тестах используйте фикстуру `home` из [conftest.py](../../tests/conftest.py). Она создаёт отдельные данные. Для модели используйте `ScriptedChat` из [integrations/llm.py](integrations/llm.py).
- Команды запуска и тестов находятся в [корневом README](../../README.md). Границы сервисов и хранение данных описаны в [архитектуре](../../docs/architecture.md).
