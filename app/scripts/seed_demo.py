
"""
Наполнение рабочей БД демонстрационными данными для TutorCRM.

Запуск из корня проекта:
    uv run python -m scripts.seed_demo --confirm

Создаёт:
    8 студентов
    40 занятий
    20 задач

Все записи принадлежат tutor_id=1.

Безопасность:
    - Не удаляет существующие данные.
    - Не пересоздаёт таблицы.
    - Проверяет существование репетитора.
    - Не позволяет повторно запустить заполнение с теми же DEMO-данными.
    - Требует явного подтверждения через --confirm.
"""

import argparse
import asyncio
import random
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.ext.asyncio import (
    async_sessionmaker,
    create_async_engine,
)

from app.config import settings

from app.models import (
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


TUTOR_ID = 1
SEED = 42

STUDENTS_COUNT = 8
LESSONS_COUNT = 40
TASKS_COUNT = 20

SUBJECTS = ["Math", "English", "Physics", "Chemistry", "Python"]


def build_lessons(
    rng: random.Random,
    tutor_id: int,
    student_ids: list[int],
    tz: ZoneInfo,
    today: date,
) -> list[Lesson]:
    """Создаёт занятия в прошлом и будущем."""

    rows = []

    # 28 прошедших и 12 будущих занятий.
    past_days = [
        today - timedelta(days=i)
        for i in range(1, 46)
    ]

    future_days = [
        today + timedelta(days=i)
        for i in range(1, 46)
    ]

    selected_days = (
        rng.sample(past_days, 28)
        + rng.sample(future_days, 12)
    )

    for i, day in enumerate(selected_days):
        hour = rng.randint(8, 18)
        duration = rng.choice([45, 60])

        starts_at = datetime(
            day.year, day.month, day.day,
            hour, 0,
            tzinfo=tz,
        )

        ends_at = starts_at + timedelta(minutes=duration)

        if day < today:
            status = rng.choices(
                [LessonStatus.COMPLETED, LessonStatus.CANCELED],
                weights=[85, 15],
            )[0]
        else:
            status = rng.choices(
                [LessonStatus.SCHEDULED, LessonStatus.CANCELED],
                weights=[93, 7],
            )[0]

        rows.append(
            Lesson(
                tutor_id=tutor_id,
                student_id=rng.choice(student_ids),
                price=rng.choice([20, 25, 30, 35]),
                starts_at=starts_at,
                ends_at=ends_at,
                topic=f"DEMO: Lesson {i + 1}",
                type=LessonType.STUDENT,
                status=status,
            )
        )

    return rows


def build_tasks(
    rng: random.Random,
    tutor_id: int,
    tz: ZoneInfo,
    today: date,
) -> list[Task]:
    """Создаёт задачи с разными вариантами дат и сроков."""

    rows = []

    for i in range(TASKS_COUNT):
        offset = rng.randint(-30, 60)
        day = today + timedelta(days=offset)

        base = datetime(
            day.year, day.month, day.day,
            rng.randint(8, 20), 0,
            tzinfo=tz,
        )

        # Разные комбинации date и due_date.
        kind = rng.choices(
            ["date", "due", "both", "none"],
            weights=[40, 25, 25, 10],
        )[0]

        date_value = (
            base if kind in ("date", "both") else None
        )

        due_value = (
            base + timedelta(days=rng.randint(1, 7))
            if kind in ("due", "both")
            else None
        )

        rows.append(
            Task(
                tutor_id=tutor_id,
                title=f"DEMO Task {i + 1}",
                description=(
                    "Demonstration task generated for testing"
                    if rng.random() < 0.5
                    else None
                ),
                priority=rng.choice(list(TaskPriority)),
                date=date_value,
                due_date=due_value,
                is_completed=(
                    offset < 0 and rng.random() < 0.8
                ),
            )
        )

    return rows


async def main() -> None:
    rng = random.Random(SEED)

    engine = create_async_engine(
        settings.database_url,
        echo=False,
    )

    session_maker = async_sessionmaker(
        engine,
        expire_on_commit=False,
    )

    try:
        async with session_maker() as session:
            async with session.begin():

                # 1. Проверяем существование репетитора.
                tutor = await session.scalar(
                    select(User).where(User.id == TUTOR_ID)
                )

                if tutor is None:
                    raise RuntimeError(
                        f"Пользователь с id={TUTOR_ID} не найден."
                    )

                # 2. Защита от повторного заполнения.
                existing_student = await session.scalar(
                    select(Student.id)
                    .where(
                        Student.tutor_id == TUTOR_ID,
                        Student.name.like("DEMO Student %"),
                    )
                    .limit(1)
                )

                existing_lesson = await session.scalar(
                    select(Lesson.id)
                    .where(
                        Lesson.tutor_id == TUTOR_ID,
                        Lesson.topic.like("DEMO:%"),
                    )
                    .limit(1)
                )

                existing_task = await session.scalar(
                    select(Task.id)
                    .where(
                        Task.tutor_id == TUTOR_ID,
                        Task.title.like("DEMO Task %"),
                    )
                    .limit(1)
                )

                if any((
                    existing_student,
                    existing_lesson,
                    existing_task,
                )):
                    raise RuntimeError(
                        "DEMO-данные уже существуют. "
                        "Повторное заполнение отменено."
                    )

                # 3. Используем timezone репетитора.
                tz = ZoneInfo(tutor.timezone or "UTC")
                today = datetime.now(tz).date()

                # 4. Создаём студентов.
                students = [
                    Student(
                        tutor_id=TUTOR_ID,
                        name=f"DEMO Student {i + 1}",
                        subject=rng.choice(SUBJECTS),
                        status=rng.choices(
                            [
                                StudentStatus.ACTIVE,
                                StudentStatus.ARCHIVED,
                            ],
                            weights=[85, 15],
                        )[0],
                        tag=rng.choice(list(StudentTag)),
                    )
                    for i in range(STUDENTS_COUNT)
                ]

                session.add_all(students)
                await session.flush()

                student_ids = [student.id for student in students]

                # 5. Создаём занятия.
                lessons = build_lessons(
                    rng,
                    TUTOR_ID,
                    student_ids,
                    tz,
                    today,
                )

                session.add_all(lessons)

                # 6. Создаём задачи.
                tasks = build_tasks(
                    rng,
                    TUTOR_ID,
                    tz,
                    today,
                )

                session.add_all(tasks)

                print(
                    f"Создано:\n"
                    f"  Студентов: {len(students)}\n"
                    f"  Занятий: {len(lessons)}\n"
                    f"  Задач: {len(tasks)}"
                )

        print("DEMO-данные успешно добавлены.")

    finally:
        await engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--confirm",
        action="store_true",
        help="Подтвердить добавление DEMO-данных в рабочую БД",
    )

    args = parser.parse_args()

    if not args.confirm:
        parser.error(
            "Для запуска добавь флаг --confirm"
        )

    asyncio.run(main())
