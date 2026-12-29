# Как устроен веб-клиент

[main.jsx](main.jsx) подключает React, шрифт и [общие стили](styles.css). [App.jsx](App.jsx) хранит состояние входа, текущего раздела и чата. Здесь находятся функции `go`, `refreshAll`, `send` и форма ввода сообщения. Все HTTP-запросы проходят через [api.js](api.js).

| Папка | Содержимое |
| --- | --- |
| [ui](ui) | Навигация, панели, аватары и общие функции интерфейса |
| [today](today) | Главная страница и переход в чат с черновиком |
| [chat](chat) | Thread выводит переписку, RunCards показывает ход работы, ChatHistory управляет историей и папками |
| [calendar](calendar) | Выбор даты, фильтры, события и права просмотра |
| [tasks](tasks) | Доска задач и редактор подзадач |
| [lists](lists) | Личные и общие списки |
| [files](files) | Дерево файлов, просмотр, редактор и синхронизация. Раздел загружается по требованию |
| [settings](settings) | Профиль, пользователи, модели, расширения и редактор конфигураций |

Чтобы изменить отображение поисковых запросов, откройте [chat/RunCards.jsx](chat/RunCards.jsx). Данные поступают из `api.runs` в [App.jsx](App.jsx), затем [chat/Thread.jsx](chat/Thread.jsx) связывает их с ответами. Сервер записывает шаги в [core/runs.py](../../src/family_agent/core/runs.py).

Для изменения формы события начните с [calendar/CalendarView.jsx](calendar/CalendarView.jsx), проверьте вызов в [api.js](api.js) и поля `EventBody` на [сервере](../../src/family_agent/calendar/routes.py).

Из корня проекта запустите `npm --prefix web run build` для сборки или `npm --prefix web run dev` для разработки. [Настройка сервера](../../README.md#локальная-разработка) и [карта Python-кода](../../src/family_agent/README.md).
