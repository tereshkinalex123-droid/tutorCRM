## Платежи

- SELECT FOR UPDATE в mark_paid: предотвращает двойное зачисление при параллельных webhook
- Частичный уникальный индекс (PENDING, PAID) по lesson_id: гарантия на уровне БД
- UniqueConstraint (payment_id, type) в журнале: вторая линия защиты
- Commit только в вызывающем коде, не в сервисе: одна транзакция на операцию
- Абсолютные импорты (app.*): pytest и uvicorn используют один стиль
- NullPool в тестах: нет конфликтов event loop между тестами
- Доменные исключения (`DomainError`) вместо `HTTPException` в crud и сервисах: слой данных не знает про HTTP; коды ответов задаёт таблица `ERROR_STATUS` в `main.py`
- Flush в crud, commit в роутере: одна транзакция на запрос (исключения пока остались, см. KNOWN_LIMITATIONS)
- Exclusion constraint `no_overlapping_lessons` (`tutor_id =`, `during &&`, без CANCELED) + `btree_gist`: пересечение занятий невозможно на уровне БД даже при параллельных запросах
- `during` — вычисляемая колонка (`tstzrange(starts_at, ends_at, '[)')`): соседние занятия вплотную (конец = начало) не считаются пересечением
- `starts_at`/`ends_at` принимаются как `AwareDatetime`, хранятся с timezone; часовой пояс тьютора — `User.timezone` (валидация через `ZoneInfo`), перевод в локальное время только на выходе
- Частичный уникальный индекс на `BalanceTransaction(lesson_id)` где `type = 'LESSON_CHARGE'`: одно занятие не может быть списано дважды (последняя линия защиты)
- Списание за занятие: `SELECT FOR UPDATE` на занятии + проверка статуса (COMPLETED/CANCELED → исключение) + атомарный `UPDATE balance = balance - price`; реализация дорабатывается (см. KNOWN_LIMITATIONS)
- Календарь, уроки: два индекса для разных диапазонов. B-tree `(tutor_id, starts_at)` быстрее на годовом диапазоне, GiST-ограничение `no_overlapping_lessons` быстрее на коротких. Оба оставлены, GiST всё равно нужен для корректности
- Календарь, задачи: два составных индекса `(tutor_id, date)` и `(tutor_id, due_date)` вместо одного `(tutor_id)`. OR по двум колонкам PostgreSQL выполняет через `BitmapOr`. Замеры: `docs/calendar-optimization-README.md`
- Бенчмарк календаря: данные только в базе с суффиксом `_bench` или `_test`, проверка имени в скрипте наполнения. Схема создаётся через `create_all` из моделей

## Уроки

- Урок в статусе `COMPLETED` или `CANCELED` нельзя изменить через `update_lesson`
- `date_of_last_study` и статус студента (воронка лид → студент, архив → актив) пересчитываются только при переходе урока в `COMPLETED`. 

## Дашборд

- Дашборд собирается за два запроса: все скалярные метрики одним SELECT из скалярных подзапросов и отдельный запрос для списка должников. Причина: на замерах db-время доминирует над серверным временем (round trip драйвера), поэтому число обращений важнее плана. Список должников оставлен отдельным, чтобы предотвратить  его схлопывание. Ближайший урок вынесен в подзапрос с outerjoin(true()).

## mypy

- app.scripts.benchmark_dashboard: `ignore_errors = true` в `pyproject.toml`. Ошибки mypy в файле подавлены, но файл анализируется. Вспомогательный скрипт, не относится к основной логике приложения

## CI

- GitHub Actions на каждый push и pull_request: gitleaks, bandit (`app/` без `app/scripts/`), pip-audit, ruff, mypy, pytest с PostgreSQL 16 как service. Прогон 1 мин 5 сек
- Trivy временно не в CI. Причина: CVE-2023-49092, пакет `rsa 0.9.10` в бинарниках uv 0.14.0 (MEDIUM), исправление в upstream (astral-sh/uv#24229) ещё не выпущено. 
- Условие возврата Trivy: выход uv с фиксом, обновление uv в Dockerfile, пересборка образа. Шаг блокирует HIGH и CRITICAL (`exit-code: '1'`), MEDIUM выводится отдельным шагом без падения сборки.