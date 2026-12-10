# выводит время выполнения и плана запроса к БД для получения 
# уроков и задач за день / неделю / месяц / год    

import asyncio
import os
from datetime import datetime, timedelta, timezone

from dotenv import load_dotenv
from sqlalchemy import select, text, or_
from sqlalchemy.ext.asyncio import (
    create_async_engine,
    AsyncSession,
    async_sessionmaker,
)

from app.models import Lesson, Task, LessonStatus


BENCH_TUTOR_ID = 1

BASE_DATE = datetime(2026, 10, 27, tzinfo=timezone.utc)

PERIODS = {
    "DAY": (
        BASE_DATE,
        BASE_DATE + timedelta(days=1),
    ),
    "WEEK": (
        BASE_DATE,
        BASE_DATE + timedelta(days=7),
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

load_dotenv(override=True)

database_url = os.environ["BENCH_DATABASE_URL"]

engine = create_async_engine(database_url, echo=False)

async_session = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
)

from sqlalchemy import func
from sqlalchemy import case
from app.models import TaskPriority

priority_order = case(
    (Task.priority == TaskPriority.HIGH, 1),
    (Task.priority == TaskPriority.MEDIUM, 2),
    (Task.priority == TaskPriority.LOW, 3),
)


def build_queries(start_date, end_date):
    stmt_lessons = (
        select(Lesson)
        .where(
            Lesson.tutor_id == BENCH_TUTOR_ID,
            Lesson.status != LessonStatus.CANCELED,
            Lesson.during.op("&&")(
                func.tstzrange(start_date, end_date, "[)")
            ),
        )
        .order_by(Lesson.starts_at.asc())
    )

    stmt_tasks = (
        select(Task)
        .where(
            Task.tutor_id == BENCH_TUTOR_ID,
            Task.is_completed == False
        )
        .order_by(
            Task.date.asc().nulls_last(),
            Task.due_date.asc().nulls_last(),
            priority_order,
        )
    )
    
    return stmt_lessons, stmt_tasks


import re
from statistics import median


async def explain_query(db, name, stmt, repeats=5):
    compiled = stmt.compile(
        dialect=db.get_bind().dialect,
        compile_kwargs={"literal_binds": True},
    )

    explain_stmt = text(f"EXPLAIN (ANALYZE, BUFFERS) {compiled}")

    async def run_explain():
        result = await db.execute(explain_stmt)
        return "\n".join(row[0] for row in result)

    # Прогревочный запуск — не учитываем
    await run_explain()

    timings = []
    plans = []

    for _ in range(repeats):
        plan = await run_explain()
        match = re.search(r"Execution Time: ([\d.]+) ms", plan)

        if not match:
            raise RuntimeError("Не удалось найти Execution Time в плане")

        timings.append(float(match.group(1)))
        plans.append(plan)

    median_time = median(timings)

    # Выбираем план, время которого ближе всего к медиане
    representative_plan = min(
        zip(timings, plans),
        key=lambda item: abs(item[0] - median_time),
    )[1]

    print(f"\n{'=' * 60}")
    print(f"{name}")
    print(f"Runs: {timings}")
    print(f"Median: {median_time:.3f} ms")
    print(f"{'=' * 60}")
    print(representative_plan)


async def main():
    try:
        async with async_session() as db:
            await db.execute(text("ANALYZE lesson"))
            await db.execute(text("ANALYZE tasks"))

            for period_name, (start_date, end_date) in PERIODS.items():
                stmt_lessons, stmt_tasks = build_queries(
                    start_date,
                    end_date,
                )

                print(f"\n\n{'#' * 70}")
                print(f"CALENDAR: {period_name}")
                print(f"FROM: {start_date}")
                print(f"TO:   {end_date}")
                print(f"{'#' * 70}")

                await explain_query(
                    db,
                    f"LESSONS / {period_name}",
                    stmt_lessons,
                )

                await explain_query(
                    db,
                    f"TASKS / {period_name}",
                    stmt_tasks,
                )

    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())