"""
Замеры дашборда на bench-базе.
    uv run python -m app.scripts.benchmark_dashboard [--variant old|new]
    uv run python -m app.scripts.benchmark_dashboard --explain [--variant old|new]
прежняя версия: 9 запросов, new: 2 запроса.
"""

import argparse
import asyncio
import os
import re
from datetime import UTC, datetime
from decimal import Decimal
from statistics import median
from time import perf_counter

from dotenv import load_dotenv
from sqlalchemy import event, func, select, text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.orm import Session
from sqlalchemy.sql import Select

from app.cruds import dashboard as crud
from app.cruds import dashboard_legacy as legacy
from app.models import Lesson, Payment, Student

load_dotenv(override=True)

DATABASE_URL = os.environ["BENCH_DATABASE_URL"]
TUTOR_IDS = [1, 31]
REPEATS = 20
OVERDUE_DAYS = 7
DEBT_THRESHOLD = Decimal("50.00")

state = {
    "queries": 0,
    "capture": None,
    "db_ms": 0.0,
}

engine = create_async_engine(DATABASE_URL, echo=False)
SessionLocal = async_sessionmaker(engine, expire_on_commit=False)


# трекаем количество запросов и время полного воркфлоу
@event.listens_for(engine.sync_engine, "before_cursor_execute")
def before_execute(conn, cursor, statement, parameters, context, executemany):
    state["queries"] += 1
    context._benchmark_started_at = perf_counter()


@event.listens_for(engine.sync_engine, "after_cursor_execute")
def after_execute(conn, cursor, statement, parameters, context, executemany):
    started = getattr(context, "_benchmark_started_at", None)
    if started is not None:
        state["db_ms"] += (perf_counter() - started) * 1000


# определяем, какие из запросов SELECT
@event.listens_for(Session, "do_orm_execute")
def capture_statements(execute_state):
    captured = state["capture"]

    if captured is not None and execute_state.is_select:
        stmt = execute_state.statement
        if isinstance(stmt, Select):
            captured.append(stmt)


# запросы для измерения с выбором старой и новой версий
def make_calls(variant: str, tutor_id: int, now: datetime) -> dict:
    if variant == "new":
        return {
            "TOTAL": lambda db: crud.build_dashboard(
                db,
                tutor_id=tutor_id,
                now=now,
                overdue_days=OVERDUE_DAYS,
                debt_threshold=DEBT_THRESHOLD,
            ),
        }

    blocks = {
        "students": lambda db: legacy.get_students_summary(
            db, tutor_id=tutor_id, now=now
        ),
        "lessons": lambda db: legacy.get_lessons_summary(
            db, tutor_id=tutor_id, now=now
        ),
        "income": lambda db: legacy.get_income_summary(db, tutor_id=tutor_id, now=now),
        "debtors": lambda db: legacy.get_debtors_summary(
            db,
            tutor_id=tutor_id,
            overdue_days_threshold=OVERDUE_DAYS,
            debt_threshold=DEBT_THRESHOLD,
            now=now,
        ),
    }

    async def total(db):
        for fn in blocks.values():
            await fn(db)

    return {**blocks, "TOTAL": total}


async def timed(fn):
    async with SessionLocal() as db:
        state["queries"] = 0
        state["db_ms"] = 0.0

        start = perf_counter()
        await fn(db)
        total_ms = (perf_counter() - start) * 1000

        return total_ms, state["db_ms"], state["queries"]


async def print_sizes(tutor_id: int) -> None:
    async with SessionLocal() as db:
        out = {}

        for name, model in (
            ("lessons", Lesson),
            ("payments", Payment),
            ("students", Student),
        ):
            out[name] = (
                await db.execute(
                    select(func.count())
                    .select_from(model)
                    .where(model.tutor_id == tutor_id)
                )
            ).scalar_one()

    print(f"tutor {tutor_id}: {out}")


# вывод без explain
async def benchmark_tutor(tutor_id: int, variant: str) -> None:
    now = datetime.now(UTC)
    scenarios = make_calls(variant, tutor_id, now)

    print(f"\n{'=' * 60}")
    print(f"variant: {variant}")
    await print_sizes(tutor_id)
    print("=" * 60)
    print(f"{'block':10} {'q':>5} | {'median':>9} | {'db':>9} | {'orm+py':>9}")

    for name, fn in scenarios.items():
        await timed(fn)  # прогрев

        totals, dbs, query_counts = [], [], []

        for _ in range(REPEATS):
            total_ms, db_ms, queries = await timed(fn)

            totals.append(total_ms)
            dbs.append(db_ms)
            query_counts.append(queries)

        med_total = median(totals)
        med_db = median(dbs)

        q_label = (
            str(query_counts[0])
            if len(set(query_counts)) == 1
            else f"{min(query_counts)}-{max(query_counts)}"
        )

        print(
            f"{name:10} {q_label:>5} | "
            f"{med_total:8.3f}  | "
            f"{med_db:8.3f}  | "
            f"{med_total - med_db:8.3f}"
        )


async def explain_stmt(db, label: str, stmt, repeats: int = 5) -> None:
    sql = str(
        stmt.compile(
            dialect=engine.dialect,
            compile_kwargs={"literal_binds": True},
        )
    )

    async def run() -> str:
        result = await db.execute(text(f"EXPLAIN (ANALYZE, BUFFERS) {sql}"))
        return "\n".join(row[0] for row in result.all())

    await run()  # прогрев

    plans = [await run() for _ in range(repeats)]

    times = []
    for plan in plans:
        match = re.search(r"Execution Time: ([\d.]+) ms", plan)
        if match is None:
            raise RuntimeError(f"Cannot parse EXPLAIN time:\n{plan}")
        times.append(float(match.group(1)))

    med = median(times)

    plan = min(
        zip(times, plans),
        key=lambda item: abs(item[0] - med),
    )[1]

    print(f"\n--- {label} | median={med:.3f} ms ---")
    print(plan)


# вывод с explain
async def explain_tutor(tutor_id: int, variant: str) -> None:
    now = datetime.now(UTC)
    scenarios = make_calls(variant, tutor_id, now)
    if len(scenarios) > 1:
        scenarios.pop("TOTAL")

    print(f"\n{'#' * 60}")
    print(f"EXPLAIN, tutor {tutor_id}, variant {variant}")
    print(f"{'#' * 60}")

    async with SessionLocal() as db:
        for name, fn in scenarios.items():
            state["capture"] = []

            try:
                await fn(db)
                captured = list(state["capture"])
            finally:
                state["capture"] = None

            if not captured:
                print(f"\n--- {name}: SQL statements not captured ---")
                continue

            for i, stmt in enumerate(captured, 1):
                await explain_stmt(db, f"{name} #{i}", stmt)


async def main(explain: bool, variant: str) -> None:
    try:
        async with engine.connect() as conn:
            database = (
                await conn.exec_driver_sql("SELECT current_database()")
            ).scalar_one()

        if database != "tutorcrm_bench":
            raise RuntimeError(f"Wrong database: {database}. Expected tutorcrm_bench.")

        for tutor_id in TUTOR_IDS:
            if explain:
                await explain_tutor(tutor_id, variant)
            else:
                await benchmark_tutor(tutor_id, variant)

    finally:
        await engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--explain", action="store_true")
    parser.add_argument("--variant", choices=["old", "new"], default="new")
    args = parser.parse_args()

    asyncio.run(main(args.explain, args.variant))
