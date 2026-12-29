# TutorCRM

CRM для репетиторов: ученики и лиды, расписание занятий, платежи (в том числе через Stripe), баланс учеников, задачи, дашборд и календарь.

## Стек

Python 3.14, FastAPI, SQLAlchemy 2.0 (async), Alembic, PostgreSQL 16, asyncpg, Pydantic v2, Argon2 + JWT, Stripe SDK, Docker Compose, uv, pytest + pytest-asyncio + httpx, mypy.

## Возможности

- Регистрация и вход (JWT, пароли хешируются Argon2)
- Ученики и лиды со статусами и тегами
- Занятия с часовым поясом тьютора; пересечение занятий запрещено на уровне БД
- Платежи: наличные, перевод, оплата по ссылке Stripe Checkout с webhook
- Баланс ученика и тьютора, журнал операций (`BalanceTransaction`)
- Задачи, домашние задания, дашборд, календарь, отчёт по доходам

## Что защищено на уровне БД

| Риск | Защита |
|---|---|
| Двойное зачисление при параллельных webhook | `SELECT ... FOR UPDATE` в `mark_paid` + уникальность `(payment_id, type)` в журнале |
| Два активных платежа за одно занятие | частичный уникальный индекс по `lesson_id` (PENDING, PAID) |
| Двойное списание за занятие | частичный уникальный индекс по `lesson_id` для `LESSON_CHARGE` |
| Пересечение занятий у одного тьютора | exclusion constraint `no_overlapping_lessons` (`tstzrange` + `btree_gist`) |

Поведение при параллельных запросах проверяется тестами на реальной PostgreSQL.

## Производительность календаря

Календарь выбирает уроки и задачи по диапазону дат. Индексы подобраны по замерам `EXPLAIN (ANALYZE, BUFFERS)` на отдельной базе `tutorcrm_bench` (около 40 тысяч уроков и 30 тысяч задач): B-tree `(tutor_id, starts_at)` и GiST-ограничение для уроков, составные индексы `(tutor_id, date)` и `(tutor_id, due_date)` для задач. Результаты, методика и ограничения описаны в [docs/optimization/calendar-optimization-README.md](docs/optimization/calendar-optimization-README.md). Наполнение бенчмарк-базы и скрипты замеров лежат в `app/scripts/`.

## Запуск

### Настройки

Создайте файл `.env` в корне проекта:

```env
POSTGRES_USER=...
POSTGRES_PASSWORD=...
POSTGRES_DB=...
POSTGRES_HOST=localhost
POSTGRES_PORT=5432

SECRET_KEY=...
ALGORITHM=HS256
ACCESS_TOKEN_EXPIRE_MINUTES=30

STRIPE_SECRET_KEY=...
STRIPE_WEBHOOK_SECRET=...
FRONTEND_URL=http://localhost:3000
```

`SECRET_KEY`, `POSTGRES_USER`, `POSTGRES_PASSWORD` и `POSTGRES_DB` обязательны. Ключи Stripe нужны только для оплаты по ссылке.

### Docker Compose

```bash
docker compose up --build
```

Поднимаются `db` (PostgreSQL 16, наружу порт `5433`) и `web` (порт `8000`). Миграции при старте не применяются, выполните их отдельно:

```bash
docker compose exec web alembic upgrade head
```

Документация API (Swagger): <http://localhost:8000/docs>

### Локально

```bash
uv sync
alembic upgrade head
uvicorn app.main:app --reload
```

Если база запущена из `docker-compose.yml`, а приложение локально, укажите `POSTGRES_PORT=5433`.

## Тесты

Тесты работают с отдельной базой `crm_test`: создайте её заранее. Перед каждым тестом таблицы в ней пересоздаются, поэтому **не используйте основную базу**. Фикстура проверяет имя базы и останавливает прогон, если подключение не к `crm_test`.

```bash
pytest
mypy app
```

## Структура

```
app/
  main.py          приложение и обработчики исключений
  models.py        модели SQLAlchemy
  exceptions.py    доменные исключения
  transactions.py  MoneyService: зачисление и списание денег
  cruds/           доступ к БД
  routers/         эндпоинты
  schemas/         Pydantic-схемы
  pages/           дашборд и календарь
  reports/         отчёты
  scripts/         замеры производительности и наполнение бенчмарк-базы
alembic/versions/  миграции
tests/             pytest
docs/              заметки о решениях и известных ограничениях
```

## Эндпоинты

`/auth`, `/users`, `/students`, `/leads`, `/lessons`, `/payments`, `/tasks`, `/dashboard`, `/calender`. Полный список в Swagger.

## Известные ограничения

См. [docs/project/KNOWN_LIMITATIONS.md](docs/project/KNOWN_LIMITATIONS.md), принятые решения: [docs/project/DECISIONS.md](docs/project/DECISIONS.md).
