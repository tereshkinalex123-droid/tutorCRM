"""
Сид для замеров дашборда. Схема создаётся миграциями:
    alembic upgrade head   (с BENCH_DATABASE_URL)
Запуск:
    uv run python -m app.scripts.seed_dashboard --reset [--with-tasks]
"""

import argparse
import asyncio
import os
import random
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from dotenv import load_dotenv
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.models import (
    BaseModel,
    Lesson,
    LessonStatus,
    Payment,
    PaymentMethod,
    PaymentStatus,
    Student,
    StudentStatus,
    StudentTag,
    Task,
    User,
)
from app.scripts.seed_bench import (
    SUBJECTS,
    TIMEZONES,
    build_lessons,
    build_tasks,
    bulk_insert,
)

load_dotenv(override=True)

BENCH_DB_NAME = "tutorcrm_bench"
SEED = 42
TUTORS = 75  # ~150k уроков суммарно
STUDENTS_PER_TUTOR = 30
DEBTOR_SHARE = 0.12  # доля студентов с отрицательным балансом
CHURN_SHARE = 0.15  # доля студентов, переставших ходить 15-90 дней назад
PAYMENT_DAYS = 730

NON_PAID = [s for s in PaymentStatus if s != PaymentStatus.PAID]


def check_db_name(url: str) -> None:
    name = make_url(url).database
    if name != BENCH_DB_NAME:
        raise SystemExit(f"Отказ: база '{name}', ожидается '{BENCH_DB_NAME}'.")


async def truncate_all(conn) -> None:
    names = ", ".join(f'"{t.name}"' for t in BaseModel.metadata.sorted_tables)
    await conn.execute(text(f"TRUNCATE TABLE {names} RESTART IDENTITY CASCADE"))


def build_students(rng: random.Random, tutor_id: int) -> list[Student]:
    students = []
    for j in range(STUDENTS_PER_TUTOR):
        if rng.random() < DEBTOR_SHARE:
            balance = -Decimal(rng.choice([15, 30, 60, 100, 150, 250, 400]))
        else:
            balance = Decimal(rng.choice([0, 0, 15, 30, 60, 120, 200]))
        students.append(
            Student(
                tutor_id=tutor_id,
                name=f"Student {tutor_id}-{j}",
                subject=rng.choice(SUBJECTS),
                status=rng.choices(
                    [StudentStatus.ACTIVE, StudentStatus.ARCHIVED], weights=[90, 10]
                )[0],
                tag=rng.choice(list(StudentTag)),
                balance=balance,
            )
        )
    return students


def apply_churn(rng, lessons: list[dict], student_ids: list[int], today: date):
    """Часть студентов «перестаёт ходить»: режем их уроки после stop-даты."""
    stop = {
        sid: today - timedelta(days=rng.randint(15, 90))
        for sid in student_ids
        if rng.random() < CHURN_SHARE
    }
    return [
        l
        for l in lessons
        if l["student_id"] not in stop or l["starts_at"].date() <= stop[l["student_id"]]
    ]


def last_study_dates(lessons: list[dict], today: date) -> dict[int, date]:
    last: dict[int, date] = {}
    for l in lessons:
        if l["status"] != LessonStatus.COMPLETED:
            continue
        d = l["starts_at"].date()
        if d <= today and d > last.get(l["student_id"], date.min):
            last[l["student_id"]] = d
    return last


def build_payments(rng, tutor_id: int, student_ids: list[int], now: datetime):
    rows: list[dict] = []
    for sid in student_ids:
        for _ in range(rng.randint(6, 24)):
            paid_at = now - timedelta(
                days=rng.randint(0, PAYMENT_DAYS), minutes=rng.randint(0, 1439)
            )
            # TODO: добавь обязательные поля Payment, если они есть
            rows.append(
                {
                    "tutor_id": tutor_id,
                    "student_id": sid,
                    "amount": Decimal(rng.choice([100, 200, 300, 400])),
                    "status": PaymentStatus.PAID,
                    "paid_date": paid_at,
                    "method": PaymentMethod.CASH,
                }
            )
        if NON_PAID and rng.random() < 0.3:
            for _ in range(rng.randint(1, 2)):
                rows.append(
                    {
                        "tutor_id": tutor_id,
                        "student_id": sid,
                        "amount": Decimal(rng.choice([100, 200, 300, 400])),
                        "status": rng.choice(NON_PAID),
                        "paid_date": None,  # если колонка NOT NULL, подставь дату
                    }
                )
    return rows


async def main(reset: bool, with_tasks: bool) -> None:
    url = os.environ.get("BENCH_DATABASE_URL")
    if not url:
        raise SystemExit("Задай BENCH_DATABASE_URL")
    check_db_name(url)

    engine = create_async_engine(url, echo=False)
    session_maker = async_sessionmaker(engine, expire_on_commit=False)
    rng = random.Random(SEED)
    today = date.today()
    now = datetime.now(UTC)

    if reset:
        async with engine.begin() as conn:
            await truncate_all(conn)

    totals = {"students": 0, "lessons": 0, "payments": 0, "tasks": 0}

    async with session_maker() as session:
        tutors = [
            User(
                name=f"Bench Tutor {i}",
                login=f"bench_tutor_{i}_{SEED}_{rng.randint(0, 10**6)}",
                hashed_password="x",
                timezone=TIMEZONES[i % len(TIMEZONES)],
            )
            for i in range(TUTORS)
        ]
        session.add_all(tutors)
        await session.flush()

        for idx, tutor in enumerate(tutors):
            tz = ZoneInfo(tutor.timezone)
            students = build_students(rng, tutor.id)
            session.add_all(students)
            await session.flush()
            student_ids = [s.id for s in students]

            lessons = build_lessons(rng, tutor.id, student_ids, tz, idx == 0, today)
            lessons = apply_churn(rng, lessons, student_ids, today)
            last = last_study_dates(lessons, today)
            for s in students:
                s.date_of_last_study = last.get(s.id)

            payments = build_payments(rng, tutor.id, student_ids, now)

            await bulk_insert(session, Lesson, lessons)
            await bulk_insert(session, Payment, payments)
            if with_tasks:
                tasks = build_tasks(rng, tutor.id, tz, today)
                await bulk_insert(session, Task, tasks)
                totals["tasks"] += len(tasks)

            await session.commit()
            totals["students"] += len(students)
            totals["lessons"] += len(lessons)
            totals["payments"] += len(payments)
            print(
                f"tutor {idx + 1}/{TUTORS}: lessons={len(lessons)}, payments={len(payments)}"
            )

    async with engine.connect() as conn:
        conn = await conn.execution_options(isolation_level="AUTOCOMMIT")
        await conn.execute(text("ANALYZE"))

    await engine.dispose()
    print("Готово:", totals)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--reset", action="store_true", help="TRUNCATE всех таблиц")
    parser.add_argument("--with-tasks", action="store_true")
    args = parser.parse_args()
    asyncio.run(main(args.reset, args.with_tasks))
