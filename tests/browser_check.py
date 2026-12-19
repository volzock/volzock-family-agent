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
            page.locator(".recent:visible button").nth(1).click()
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
                check_extensions(page)
                check_users(page, member)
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


def check_extensions(page):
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
        assert page.evaluate(
            "document.documentElement.scrollWidth <= window.innerWidth"
        )
        page.get_by_title("Удалить demo").click()
        page.get_by_text("Удалить", exact=True).click()
        expect(page.get_by_title("Удалить demo")).to_have_count(0)
