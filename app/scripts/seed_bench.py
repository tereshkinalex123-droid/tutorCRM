"""
Наполнение БАЗЫ ДЛЯ БЕНЧМАРКА данными для замеров календаря.

Запуск (из корня проекта):
    uv run python -m scripts.seed_bench --reset

--reset  пересоздаёт все таблицы (drop_all + create_all). Без него данные
         просто добавляются к существующим.
"""

import argparse
import asyncio
import os
import random
from datetime import date, datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from sqlalchemy import insert, text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.models import (
    BaseModel,
    Lesson,
    LessonStatus,
    LessonType,
    Student,
    StudentStatus,
    StudentTag,
    Task,
    TaskPriority,
    User,
)

SEED = 42
TUTORS = 20
STUDENTS_PER_TUTOR = 30
HEAVY_TUTOR_FACTOR = 3  # первый тьютор загружен в 3 раза сильнее
DAYS_BACK = 365
DAYS_FORWARD = 365
TASKS_PER_TUTOR = 1500
CHUNK = 5000

TIMEZONES = ["UTC", "Europe/Moscow", "Europe/Berlin", "America/New_York", "Asia/Almaty"]
SUBJECTS = ["Math", "English", "Physics", "Chemistry", "Python"]


def check_db_name(url: str) -> None:
    name = make_url(url).database or ""
    if not (name.endswith(("_bench", "_test"))):
        raise SystemExit(
            f"Отказ: база '{name}' не заканчивается на _bench или _test. "
            "Скрипт нельзя запускать на рабочей базе."
        )


def build_lessons(
    rng: random.Random,
    tutor_id: int,
    student_ids: list[int],
    tz: ZoneInfo,
    heavy: bool,
    today: date,
) -> list[dict]:
    rows: list[dict] = []
    for offset in range(-DAYS_BACK, DAYS_FORWARD + 1):
        day = today + timedelta(days=offset)
        weekend = day.weekday() >= 5
        max_per_day = 3 if weekend else 6
        if heavy:
            max_per_day *= HEAVY_TUTOR_FACTOR
        n = min(
            rng.randint(0, max_per_day), 12
        )  # слотов в сутки всего 12 (08:00-19:00)
        for hour in rng.sample(range(8, 20), n):
            minutes = rng.choice([45, 60, 60])  # < 60 мин: пересечений не будет
            start = datetime(day.year, day.month, day.day, hour, 0, tzinfo=tz)
            end = start + timedelta(minutes=minutes)

            if offset < 0:
                status = rng.choices(
                    [LessonStatus.COMPLETED, LessonStatus.CANCELED], weights=[85, 15]
                )[0]
            else:
                status = rng.choices(
                    [LessonStatus.SCHEDULED, LessonStatus.CANCELED], weights=[93, 7]
                )[0]

            rows.append(
                {
                    "tutor_id": tutor_id,
                    "student_id": rng.choice(student_ids),
                    "price": Decimal(rng.choice([15, 20, 25, 30])),
                    "starts_at": start,
                    "ends_at": end,
                    "topic": f"Topic {rng.randint(1, 200)}",
                    "type": LessonType.STUDENT,
                    "status": status,
                }
            )
    return rows


def build_tasks(
    rng: random.Random, tutor_id: int, tz: ZoneInfo, today: date
) -> list[dict]:
    rows: list[dict] = []
    for i in range(TASKS_PER_TUTOR):
        offset = rng.randint(-DAYS_BACK, DAYS_FORWARD)
        day = today + timedelta(days=offset)
        base = datetime(day.year, day.month, day.day, rng.randint(8, 20), 0, tzinfo=tz)

        # смесь: только date / только due_date / оба / ни одного (как в реальности)
        kind = rng.choices(["date", "due", "both", "none"], weights=[40, 25, 25, 10])[0]
        date_value = base if kind in ("date", "both") else None
        due_value = (
            base + timedelta(days=rng.randint(0, 7))
            if kind in ("due", "both")
            else None
        )
        rows.append(
            {
                "tutor_id": tutor_id,
                "title": f"Task {i}",
                "description": None if rng.random() < 0.5 else "Some description",
                "priority": rng.choice(list(TaskPriority)),
                "date": date_value,
                "due_date": due_value,
                "is_completed": offset < 0 and rng.random() < 0.8,
            }
        )
    return rows


async def bulk_insert(session, model, rows: list[dict]) -> None:
    for i in range(0, len(rows), CHUNK):
        await session.execute(insert(model), rows[i : i + CHUNK])


from dotenv import load_dotenv

load_dotenv(override=True)


async def main(reset: bool) -> None:
    url = os.environ.get("BENCH_DATABASE_URL")
    if not url:
        raise SystemExit("Задай переменную окружения BENCH_DATABASE_URL")
    check_db_name(url)

    engine = create_async_engine(url, echo=False)
    session_maker = async_sessionmaker(engine, expire_on_commit=False)
    rng = random.Random(SEED)
    today = date.today()

    async with engine.begin() as conn:
        await conn.execute(text("CREATE EXTENSION IF NOT EXISTS btree_gist"))
        if reset:
            await conn.run_sync(BaseModel.metadata.drop_all)
        await conn.run_sync(BaseModel.metadata.create_all)

    total_lessons = total_tasks = total_students = 0

    async with session_maker() as session:
        tutors: list[User] = []
        for i in range(TUTORS):
            tutors.append(
                User(
                    name=f"Bench Tutor {i}",
                    login=f"bench_tutor_{i}_{SEED}_{rng.randint(0, 10**6)}",
                    hashed_password="x",
                    timezone=TIMEZONES[i % len(TIMEZONES)],
                )
            )
        session.add_all(tutors)
        await session.flush()

        for idx, tutor in enumerate(tutors):
            tz = ZoneInfo(tutor.timezone)

            students = [
                Student(
                    tutor_id=tutor.id,
                    name=f"Student {tutor.id}-{j}",
                    subject=rng.choice(SUBJECTS),
                    status=rng.choices(
                        [StudentStatus.ACTIVE, StudentStatus.ARCHIVED], weights=[85, 15]
                    )[0],
                    tag=rng.choice(list(StudentTag)),
                )
                for j in range(STUDENTS_PER_TUTOR)
            ]
            session.add_all(students)
            await session.flush()
            student_ids = [s.id for s in students]

            lessons = build_lessons(rng, tutor.id, student_ids, tz, idx == 0, today)
            tasks = build_tasks(rng, tutor.id, tz, today)
            await bulk_insert(session, Lesson, lessons)
            await bulk_insert(session, Task, tasks)

            total_students += len(students)
            total_lessons += len(lessons)
            total_tasks += len(tasks)
            print(
                f"tutor {idx + 1}/{TUTORS}: lessons={len(lessons)}, tasks={len(tasks)}"
            )

        await session.commit()

    # свежая статистика, иначе планировщик может выбрать план по пустым таблицам
    async with engine.connect() as conn:
        conn = await conn.execution_options(isolation_level="AUTOCOMMIT")
        await conn.execute(text("ANALYZE"))

    await engine.dispose()
    print(
        f"Готово: tutors={TUTORS}, students={total_students}, "
        f"lessons={total_lessons}, tasks={total_tasks}"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--reset", action="store_true", help="drop_all + create_all")
    args = parser.parse_args()
    asyncio.run(main(args.reset))
