---
name: Календарь
description: Семейный и личные календари, напоминания и доступ на просмотр
---

# Календарь

- Семейные события: `list_events`, `add_event`, `update_event`, `delete_event` с scope=family.
- Личные события пишет только владелец.
- Чужой календарь можно смотреть только после `grant_calendar_access`.
- Утренняя сводка настраивается через `set_morning_digest_time`.
