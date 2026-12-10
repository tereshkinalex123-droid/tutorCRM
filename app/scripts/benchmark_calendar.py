import asyncio
import os
from datetime import datetime, timezone
from statistics import median
from time import perf_counter

from dotenv import load_dotenv
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.orm import selectinload

from app.models import Lesson, LessonStatus, Task
from app.schemas.calendar import CalendarLessonEvent, CalendarTaskEvent
from sqlalchemy.orm import joinedload

load_dotenv()

DATABASE_URL = os.environ["BENCH_DATABASE_URL"]
TUTOR_ID = int(os.getenv("BENCH_TUTOR_ID", "1"))

REPEATS = 10

PERIODS = {
    "DAY": (
        datetime(2026, 10, 27, tzinfo=timezone.utc),
        datetime(2026, 10, 28, tzinfo=timezone.utc),
    ),
    "WEEK": (
        datetime(2026, 10, 27, tzinfo=timezone.utc),
        datetime(2026, 11, 3, tzinfo=timezone.utc),
    ),
    "MONTH": (
        datetime(2026, 10, 1, tzinfo=timezone.utc),
        datetime(2026, 11, 1, tzinfo=timezone.utc),
    ),
    "YEAR": (
        datetime(2026, 7, 1, tzinfo=timezone.utc),
        datetime(2027, 7, 1, tzinfo=timezone.utc),
    ),
}

engine = create_async_engine(DATABASE_URL, echo=False)
SessionLocal = async_sessionmaker(engine, expire_on_commit=False)


def measure_mapping(func):
    start = perf_counter()
    result = func()
    elapsed = (perf_counter() - start) * 1000
    return result, elapsed

from sqlalchemy import func

async def benchmark_period(name, start_date, end_date):
    timings = {
        "lessons_query": [],
        "lessons_mapping": [],
        "tasks_query": [],
        "tasks_mapping": [],
        "total": [],
    }

    lessons_count = 0
    tasks_count = 0

    for iteration in range(REPEATS + 1):
        # Новая сессия для каждого прогона.
        async with SessionLocal() as db:
            total_start = perf_counter()

            # 1. Получение уроков вместе со студентами.
            query_start = perf_counter()

            stmt_lessons = (
                select(Lesson)
                .options(joinedload(Lesson.student))
                .where(
                    Lesson.tutor_id == TUTOR_ID,
                    Lesson.status != LessonStatus.CANCELED,
                    Lesson.during.op("&&")(
                       func.tstzrange(start_date, end_date, "[)")
                    )
                )
                .order_by(Lesson.starts_at.asc())
            )

            result_lessons = await db.execute(stmt_lessons)
            raw_lessons = result_lessons.scalars().all()

            lessons_query_time = (
                perf_counter() - query_start
            ) * 1000

            # 2. Преобразование уроков в Pydantic-схемы.
            def map_lessons():
                return [
                    CalendarLessonEvent(
                        id=l.id,
                        title=f"{l.topic} ({l.student.name})",
                        student_id=l.student_id,
                        student_name=l.student.name,
                        start=l.starts_at,
                        end=l.ends_at,
                        duration_minutes=int(
                            (l.ends_at - l.starts_at).total_seconds() // 60
                        ),
                        price=l.price,
                        type=l.type.value,
                        status=l.status,
                    )
                    for l in raw_lessons
                ]

            lesson_events, lessons_mapping_time = measure_mapping(
                map_lessons
            )

            # 3. Получение задач.
            query_start = perf_counter()

            stmt_tasks = (
                select(Task)
                .where(
                    Task.tutor_id == TUTOR_ID,
                    or_(
                        (Task.date >= start_date)
                        & (Task.date <= end_date),
                        (Task.due_date >= start_date)
                        & (Task.due_date <= end_date),
                    ),
                )
                .order_by(Task.date.asc().nulls_last())
            )

            result_tasks = await db.execute(stmt_tasks)
            raw_tasks = result_tasks.scalars().all()

            tasks_query_time = (
                perf_counter() - query_start
            ) * 1000

            # 4. Преобразование задач в Pydantic-схемы.
            def map_tasks():
                return [
                    CalendarTaskEvent(
                        id=t.id,
                        title=t.title,
                        description=t.description,
                        date=t.date,
                        due_date=t.due_date,
                        priority=t.priority.value,
                        is_completed=t.is_completed,
                    )
                    for t in raw_tasks
                ]

            task_events, tasks_mapping_time = measure_mapping(map_tasks)

            total_time = (perf_counter() - total_start) * 1000

            if iteration == 0:
                # Первый прогон — прогрев, не учитываем.
                lessons_count = len(lesson_events)
                tasks_count = len(task_events)
                continue

            timings["lessons_query"].append(lessons_query_time)
            timings["lessons_mapping"].append(lessons_mapping_time)
            timings["tasks_query"].append(tasks_query_time)
            timings["tasks_mapping"].append(tasks_mapping_time)
            timings["total"].append(total_time)

    print(f"\n{'=' * 45}")
    print(f"{name}: {lessons_count} lessons, {tasks_count} tasks")
    print(f"{'=' * 45}")

    for stage, values in timings.items():
        print(
            f"{stage:20} "
            f"median={median(values):.3f} ms | "
            f"min={min(values):.3f} ms | "
            f"max={max(values):.3f} ms"
        )


async def main():
    async with engine.connect() as conn:
        result = await conn.exec_driver_sql(
            "SELECT current_database(), current_schema()"
        )
        database, schema = result.one()

    print(f"Database: {database}, schema: {schema}")
    print(f"Tutor ID: {TUTOR_ID}")
    print(f"Repeats: {REPEATS}")

    if database != "tutorcrm_bench":
        raise RuntimeError(
            f"Wrong database: {database}. Expected tutorcrm_bench."
        )

    for name, (start_date, end_date) in PERIODS.items():
        await benchmark_period(name, start_date, end_date)

    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())