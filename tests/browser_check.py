"""Run against the isolated gateway from test_services, with the Vite production assets."""

from pathlib import Path

from playwright.sync_api import expect, sync_playwright

from family_agent.identity import load_family


def verify(home, base):
    member = load_family(home.family_yaml).members[0]
    root = Path("web/dist").resolve()
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", headless=True)
        for width in (1366, 390):
            page = browser.new_page(viewport={"width": width, "height": 850})
            page.set_default_timeout(6000)
            page.route(base + "/", lambda r: r.fulfill(path=root / "index.html"))
            page.route(
                base + "/assets/*",
                lambda r: r.fulfill(
                    path=root / "assets" / r.request.url.split("/")[-1]
                ),
            )
            page.goto(base + "/")
            page.locator(".people button").filter(has_text=member.name).first.click()
            page.locator("input[type=password]").fill(member.pin)
            page.get_by_text("Войти", exact=True).click()
            nav = page.locator("nav")
            if width > 800:
                page.get_by_title("Свернуть или развернуть панель").click()
                page.get_by_title("Свернуть или развернуть панель").click()
            page.get_by_placeholder("Спросить семейного агента…").fill("Черновик")
            page.get_by_label("Перейти в чат").click()
            expect(page.get_by_placeholder("Напишите агенту…")).to_have_value(
                "Черновик"
            )
            page.get_by_label("Агент", exact=True).click()
            page.locator(".agent-pick").filter(has_text="planner").click()
            expect(page.get_by_label("Агент", exact=True)).to_contain_text("planner")
            previous = page.get_by_title("Поиск в интернете").get_attribute(
                "aria-pressed"
            )
            with page.expect_response(
                lambda r: r.request.method == "PATCH" and "/api/chats/" in r.url
            ):
                page.get_by_title("Поиск в интернете").click()
            expect(page.get_by_title("Поиск в интернете")).to_have_attribute(
                "aria-pressed", "false" if previous == "true" else "true"
            )
            page.get_by_label("Агент", exact=True).click()
            page.locator(".agent-pick").filter(has_text="general").click()
            expect(page.get_by_label("Агент", exact=True)).to_contain_text("general")
            with page.expect_response(
                lambda r: r.request.method == "POST" and r.url.endswith("/api/chats")
            ):
                page.locator(
                    'button[title="Новый чат"]:visible,header .mobile:visible'
                ).filter(has_text="Новый чат").first.click()
            if width < 800:
                page.get_by_title("История и тема").click()
            page.locator(".recent:visible .chat-link").nth(1).click()
            expect(page.get_by_placeholder("Напишите агенту…")).to_be_visible()
            page.get_by_title("Уведомления").click()
            expect(page.get_by_text("Новых уведомлений нет")).to_be_visible()
            page.keyboard.press("Escape")
            nav.get_by_title("Списки").click()
            expect(page.locator("article h2")).to_be_visible()
            page.route(
                base + "/api/lists",
                lambda route: route.fulfill(
                    status=503, json={"detail": "Тест ошибки списка"}
                ),
                times=1,
            )
            page.get_by_title("Обновить списки").click()
            expect(page.get_by_text("Тест ошибки списка")).to_be_visible()
            page.get_by_title("Обновить списки").click()
            expect(page.get_by_text("Тест ошибки списка")).to_have_count(0)
            for theme in ("light", "dark"):
                if theme == "dark":
                    if width < 800:
                        page.get_by_title("История и тема").click()
                    page.locator('[title="Тёмная тема"]:visible').click()
                    if width < 800:
                        page.keyboard.press("Escape")
                nav.get_by_title("Чат", exact=True).click()
                check_models(page, width, theme)
                check_chat_folders(page, width, theme)
                check_extensions(page, home, member.id)
                check_users(page, member)
                nav.get_by_title("Файлы").click()
                check_files(page, width, theme, home, member.id)
                nav.get_by_title("Списки").click()
                title = f"Книги {width} {theme}"
                page.get_by_text("Мои", exact=True).click()
                page.get_by_text("Создать список").click()
                page.get_by_label("Текст", exact=True).fill(title)
                page.get_by_text("Сохранить", exact=True).click()
                expect(page.locator("article h2")).to_have_text(title)
                for text in ["Заметка" * 20, "Второй"]:
                    page.get_by_label("Новый пункт").fill(text)
                    page.get_by_title("Добавить пункт").click()
                    expect(page.get_by_role("checkbox", name=text)).to_be_visible()
                page.get_by_title("Выше", exact=True).last.click()
                expect(page.get_by_role("checkbox").first).to_have_text("Второй")
                page.get_by_role("checkbox").first.click()
                expect(page.get_by_role("checkbox").first).to_be_checked()
                assert page.evaluate(
                    "document.documentElement.scrollWidth <= window.innerWidth"
                )
                page.get_by_title("Удалить список").click()
                page.keyboard.press("Escape")
                page.get_by_text("Семейные", exact=True).click()
                expect(page.locator("article h2")).to_have_text("Покупки")
                nav.get_by_title("Задачи").click()
                for column in ("Сделать", "В работе", "Готово"):
                    page.get_by_title("Добавить в " + column).click()
                    page.get_by_label("Название", exact=True).fill(title + column)
                    page.get_by_text("Создать", exact=True).click()
                    expect(page.get_by_text(title + column, exact=True)).to_be_visible()
                page.get_by_text(title + "Сделать", exact=True).click()
                page.get_by_label("Статус").select_option("done")
                page.get_by_text("Сохранить", exact=True).click()
                page.get_by_text("Список", exact=True).click()
                page.get_by_text("Только мои", exact=True).click()
                nav.get_by_title("Календарь").click()
                page.locator(".calendar-filter > button").click()
                page.locator(".calendar-menu label").filter(has_text="Мама").locator(
                    "input"
                ).check()
                page.keyboard.press("Escape")
                page.locator(".calendar-day.today").click()
                foreign = page.locator("article.event").filter(
                    has_text="Просмотр события"
                )
                expect(foreign).to_contain_text("Только просмотр")
                expect(foreign.locator("button")).to_have_count(0)
                page.get_by_placeholder("Новое событие").fill(title)
                page.get_by_text("Добавить", exact=True).click()
                page.keyboard.press("Escape")
                nav.get_by_title("Списки").click()
            page.reload()
            nav.get_by_title("Списки").click()
            expect(page.get_by_text(title, exact=True).first).to_be_visible()
            if width < 800:
                page.get_by_title("История и тема").click()
            page.locator('[title="Выйти"]:visible').click()
            expect(page.get_by_text("Войти", exact=True)).to_be_visible()
            page.close()
        browser.close()


def check_users(page, member):
    menu = page.locator('[title="Меню пользователя"]:visible')
    menu.click()
    page.get_by_text("Мой профиль", exact=True).click()
    expect(page.get_by_label("Имя", exact=True)).to_have_value(member.name)
    page.keyboard.press("Escape")
    menu.click()
    page.get_by_text("Пользователи", exact=True).click()
    page.get_by_text("Добавить", exact=True).click()
    name = "Гость" * 14
    page.get_by_label("Имя", exact=True).fill(name)
    page.get_by_label("PIN", exact=True).fill(member.pin)
    page.get_by_text("Создать", exact=True).click()
    edit = page.get_by_title("Изменить профиль " + name)
    expect(edit).to_be_enabled(timeout=10000)
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    edit.click()
    page.get_by_label("Имя", exact=True).fill("Гость")
    page.get_by_text("Сохранить", exact=True).click()
    expect(page.get_by_title("Изменить профиль Гость", exact=True)).to_be_visible()
    search = page.get_by_label("Поиск по имени")
    search.fill("нет такого")
    expect(page.get_by_text("Пользователи не найдены")).to_be_visible()
    search.fill("Гость")
    for verb in ("Отключить", "Активировать", "Удалить"):
        page.get_by_title(verb + " Гость", exact=True).click()
        page.get_by_text(verb, exact=True).click()
    expect(page.get_by_text("Пользователи не найдены")).to_be_visible()


def check_extensions(page, home, user):
    page.locator('[title="Меню пользователя"]:visible').click()
    page.get_by_role("button", name="Агенты и инструменты").click()
    expect(page.locator(".extensions .extension-row")).to_have_count(5)
    page.get_by_label("Настроить explore").click()
    expect(page.get_by_label("Режим", exact=True)).to_be_disabled()
    expect(page.locator("dialog fieldset")).to_have_count(0)
    page.keyboard.press("Escape")
    page.get_by_role("button", name="Модели", exact=True).click()
    page.get_by_label("Настроить lists").click()
    page.get_by_label("Лимит шагов").fill("9")
    page.get_by_text("Сохранить агента", exact=True).click()
    expect(page.get_by_text("Агент обновлён",exact=True)).to_be_visible()
    page.get_by_label("Настроить lists").click()
    expect(page.get_by_label("Лимит шагов")).to_have_value("9")
    page.keyboard.press("Escape")
    page.get_by_role("button", name="Конфигурации",exact=True).click()
    page.locator(".source-list button").filter(has_text="agents/lists.md").first.click()
    source=page.get_by_label("Содержимое файла")
    expect(source).to_be_visible()
    before = source.input_value()
    if page.viewport_size["width"]>800 and page.locator("html").get_attribute("data-theme")!="dark":
        path = home.users_dir / user / "agents" / "lists.md"
        source.fill(before + "Черновик")
        path.write_text(before + "Обновление")
        expect(page.locator("dialog [role=alert]")).to_contain_text("изменился",timeout=9000)
        expect(source).to_have_value(before + "Черновик")
        page.once("dialog",lambda dialog:dialog.dismiss())
        page.keyboard.press("Escape")
        expect(source).to_be_visible()
        page.once("dialog",lambda dialog:dialog.accept())
        page.get_by_text("Перечитать",exact=True).click()
        expect(source).to_have_value(before+"Обновление")
    source.fill("---\nsteps: bad\n---\nТест")
    page.get_by_text("Сохранить файл",exact=True).click()
    expect(page.locator("dialog [role=alert]")).to_be_visible()
    source.fill(before.replace("steps: 9","steps: 10"))
    page.get_by_text("Сохранить файл",exact=True).click()
    expect(page.get_by_text("Файл сохранён",exact=True)).to_be_visible()
    page.get_by_role("button",name="Агенты",exact=True).click()
    path = home.users_dir / user / "agents" / "lists.md"
    assert "steps: 10" in path.read_text()
    path.write_text(path.read_text().replace("description: Списки и покупки", "description: Списки после обновления"))
    expect(page.get_by_text("Списки после обновления",exact=True)).to_be_visible(timeout=9000)
    path.write_text(before.replace("description: Списки после обновления", "description: Списки и покупки"))
    page.get_by_role("button", name="MCP-серверы", exact=True).click()
    for remote in (True, False):
        if not remote:
            page.get_by_role("button", name="Навыки", exact=True).click()
        page.get_by_text(
            "Добавить сервер" if remote else "Добавить навык", exact=True
        ).click()
        if remote:
            page.get_by_label("Идентификатор").fill("demo")
            page.get_by_label("Адрес сервера").fill("https://127.0.0.1/mcp")
            page.get_by_text("Сохранить", exact=True).click()
            expect(page.get_by_role("alert")).to_contain_text("публичный")
            page.get_by_label("Адрес сервера").fill("https://1.1.1.1/mcp")
        else:
            page.locator("dialog input[type=file]").set_input_files(
                {
                    "name": "SKILL.md",
                    "mimeType": "text/markdown",
                    "buffer": "---\nname: demo\ndescription: Пример\n---\nИнструкция".encode(),
                }
            )
            expect(page.get_by_label("Идентификатор")).to_have_value("demo")
        page.get_by_text("Сохранить", exact=True).click()
        expect(page.get_by_title("Удалить demo")).to_be_visible()
        page.get_by_label("Изменить файл demo").click()
        expect(source).to_be_visible()
        if remote:
            source.fill(source.input_value().replace("1.1.1.1/mcp","1.1.1.1/updated"))
        else:
            source.fill(source.input_value().replace("Пример","Новый навык"))
        page.get_by_text("Сохранить файл", exact=True).click()
        expect(page.get_by_text("https://1.1.1.1/updated" if remote else "Новый навык",exact=True)).to_be_visible()
        assert page.evaluate(
            "document.documentElement.scrollWidth <= window.innerWidth"
        )
        page.get_by_title("Удалить demo").click()
        page.get_by_text("Удалить", exact=True).click()
        expect(page.get_by_title("Удалить demo")).to_have_count(0)


def check_files(page, width, theme, home, user):
    name = f"doc-{width}-{theme}.md"
    space = page.locator(".file-space")
    expect(space.get_by_title("/me", exact=True)).to_be_visible()
    transfer = page.evaluate_handle("""name => {
      const dt = new DataTransfer();
      dt.items.add(new File(['# Проверка'], name));
      return dt
    }""", name)
    space.get_by_title("/me", exact=True).dispatch_event("drop", {"dataTransfer": transfer})
    node = space.get_by_title("/me/" + name, exact=True).first
    node.click()
    expect(space.locator(".file-preview h1")).to_have_text("Проверка")
    document = home.files_dir / "people" / user / name
    document.write_text("# Обновлено агентом")
    expect(space.locator(".file-preview h1")).to_have_text("Обновлено агентом")
    space.get_by_title("Редактировать").click()
    document.write_text("# Новая версия")
    expect(space.locator(".cm-content")).to_contain_text("Новая версия")
    space.locator(".cm-content").click()
    page.keyboard.press("End")
    page.keyboard.insert_text(" черновик")
    document.write_text("# На диске")
    expect(space.locator(".file-conflict")).to_contain_text("изменился")
    expect(space.locator(".cm-content")).to_contain_text("черновик")
    expect(space.get_by_title("Сохранить файл")).to_be_disabled()
    page.once("dialog", lambda dialog: dialog.accept())
    space.get_by_text("Открыть с диска", exact=True).click()
    expect(space.locator(".cm-content")).to_have_text("# На диске")
    space.locator(".cm-content").click()
    page.keyboard.press("End")
    page.keyboard.insert_text(" тест")
    page.keyboard.press("Control+s")
    expect(space.locator(".file-status")).to_contain_text("Сохранено")
    space.get_by_title("Предпросмотр").click()
    expect(space.locator(".file-preview h1")).to_contain_text("тест")
    space.get_by_title("Обсудить в чате").click()
    expect(space.locator(".file-chat textarea")).to_have_value("Файл /me/" + name + "\n")
    space.locator(".file-chat textarea").fill("")
    page.keyboard.press("Escape")
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    if width < 800:
        space.get_by_title("Показать проводник").click()
    space.get_by_title("Меню /me/" + name).click()
    page.keyboard.press("Escape")
    page.once("dialog", lambda dialog: dialog.accept())
    node.drag_to(space.get_by_title("/family", exact=True))
    expect(space.get_by_title("/family/" + name, exact=True).first).to_be_visible()
    if width == 1366 and theme == "light":
        external = home.files_dir / "family" / "external.txt"
        external.write_text("Новый документ")
        space.get_by_title("/family/external.txt", exact=True).click()
        expect(space.locator(".cm-content")).to_have_text("Новый документ")
        (external.parent / name).write_text("# Фоновая вкладка")
        external.unlink()
        expect(space.locator(".file-conflict")).to_contain_text("удалён")
        expect(space.locator(".file-list").get_by_title("/family/external.txt")).to_have_count(0)
        space.get_by_title("Закрыть external.txt").click()
        expect(space.locator(".file-preview h1")).to_have_text("Фоновая вкладка")
        space.get_by_title("Новая папка").click()
        page.get_by_label("Имя", exact=True).fill("Черновики")
        page.get_by_role("button", name="Создать", exact=True).click()
        expect(space.get_by_title("/family/Черновики", exact=True)).to_be_visible()
        space.get_by_title("Новый файл").click()
        page.get_by_label("Имя", exact=True).fill("План.csv")
        page.get_by_role("button", name="Создать", exact=True).click()
        expect(space.locator(".file-actions span")).to_have_text("/family/Черновики/План.csv")
        space.locator(".cm-content").click()
        page.keyboard.insert_text("Имя,Число\nТест,123")
        space.get_by_title("Сохранить файл").click()
        expect(space.locator(".file-status")).to_contain_text("Сохранено")
        space.get_by_title("Предпросмотр").click()
        expect(space.locator(".file-preview td").last).to_have_text("123")
        space.get_by_title("Действия с файлом").click()
        page.get_by_text("Переименовать", exact=True).click()
        page.get_by_label("Имя", exact=True).fill("Отчёт.csv")
        page.get_by_role("button", name="Переименовать", exact=True).click()
        expect(space.locator(".file-actions span")).to_have_text("/family/Черновики/Отчёт.csv")
        with page.expect_download() as downloaded:
            space.get_by_title("Скачать", exact=True).click()
        assert downloaded.value.suggested_filename == "Отчёт.csv"
        space.get_by_title("Действия с файлом").click()
        page.get_by_text("Удалить", exact=True).click()
        page.get_by_role("button", name="Удалить", exact=True).click()
        expect(space.get_by_title("/family/Черновики/Отчёт.csv", exact=True)).to_have_count(0)


def check_models(page, width, theme):
    name = f"Demo-{width}-{theme}"
    model = f"demo/chat-{width}-{theme}"
    picker = page.get_by_label("Модель чата", exact=True).first
    picker.click()
    page.get_by_text("Настроить провайдеров", exact=True).click()
    page.get_by_text("Добавить провайдера", exact=True).click()
    page.get_by_label("Название", exact=True).fill(name)
    page.get_by_label("Базовый URL").fill("https://1.1.1.1/v1")
    page.get_by_label("ID моделей").fill(model)
    page.get_by_text("Сохранить провайдера", exact=True).click()
    expect(page.get_by_label("Настроить провайдера " + name)).to_be_visible()
    page.get_by_text("К выбору модели").click()
    page.get_by_label("Поиск модели").fill(name)
    page.get_by_text(model, exact=True).click()
    expect(picker).to_contain_text(model)
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    page.reload()
    page.locator("nav").get_by_title("Чат", exact=True).click()
    expect(picker).to_contain_text(model)
    picker.click()
    page.get_by_text("По настройкам агента", exact=True).click()
    expect(picker).not_to_contain_text(model)


def check_chat_folders(page, width, theme):
    name = f"Поездка {width} {theme}"
    mobile = width < 800
    if mobile:
        page.get_by_title("История и тема").click()
    recent = page.locator(".recent:visible")
    heading = page.locator(".history-heading:visible")
    label = heading.locator("strong").bounding_box()
    button = heading.get_by_role("button").bounding_box()
    assert label["height"] < 24 and button["width"] == 32
    assert label["x"] + label["width"] < button["x"]
    assert abs(label["y"] + label["height"] / 2 - button["y"] - button["height"] / 2) < 2
    heading.get_by_role("button").click()
    page.get_by_label("Название папки", exact=True).fill(name)
    page.get_by_role("button", name="Создать", exact=True).click()
    folder = recent.get_by_title(name, exact=True)
    expect(folder).to_be_visible()
    active = recent.locator(".history-row.current")
    count = recent.locator(".chat-link").count()
    if mobile:
        active.locator(".history-more").click()
        page.get_by_text("Переместить", exact=True).click()
        page.get_by_label("Куда переместить").select_option(label=name)
        page.get_by_role("button", name="Переместить", exact=True).click()
    else:
        active.drag_to(folder)
    expect(recent.locator(".grouped.current")).to_be_visible()
    folder.click()
    expect(recent.locator(".grouped")).to_have_count(0)
    folder.click()
    expect(recent.locator(".grouped.current")).to_be_visible()
    page.reload()
    page.locator("nav").get_by_title("Чат", exact=True).click()
    if mobile:
        page.get_by_title("История и тема").click()
    expect(recent.locator(".grouped.current")).to_be_visible()
    recent.get_by_label("Меню папки " + name).click()
    page.get_by_text("Удалить папку", exact=True).click()
    page.get_by_role("button", name="Удалить", exact=True).click()
    expect(folder).to_have_count(0)
    expect(recent.locator(".chat-link")).to_have_count(count)
    active.locator(".history-more").click()
    page.get_by_text("Удалить чат", exact=True).click()
    page.get_by_text("Отмена", exact=True).click()
    expect(recent.locator(".chat-link")).to_have_count(count)
    active.locator(".history-more").click()
    page.get_by_text("Удалить чат", exact=True).click()
    page.get_by_role("button", name="Удалить", exact=True).click()
    expect(recent.locator(".chat-link")).to_have_count(max(count - 1, 1))
    expect(active).to_have_count(1)
    if mobile:
        page.keyboard.press("Escape")
