"""
Сохраняет полный ответ дашборда в JSON для сравнения версий.
    uv run python -m app.scripts.dump_dashboard <tutor_id> <out.json> <old / new>
"""

import asyncio
import json
import os
import sys
from datetime import UTC, datetime
from decimal import Decimal

from dotenv import load_dotenv
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.cruds import dashboard as crud
from app.cruds import dashboard_legacy as legacy
from app.schemas.dashboard import DashboardResponse

load_dotenv(override=True)

NOW = datetime(2026, 12, 13, 12, 0, tzinfo=UTC)
OVERDUE_DAYS = 7
DEBT_THRESHOLD = Decimal("50.00")


# старая версия
async def build_old(db, tutor_id: int) -> DashboardResponse:
    return DashboardResponse(
        students=await legacy.get_students_summary(db, tutor_id=tutor_id, now=NOW),
        lessons=await legacy.get_lessons_summary(db, tutor_id=tutor_id, now=NOW),
        income=await legacy.get_income_summary(db, tutor_id=tutor_id, now=NOW),
        debtors=await legacy.get_debtors_summary(
            db,
            tutor_id=tutor_id,
            overdue_days_threshold=OVERDUE_DAYS,
            debt_threshold=DEBT_THRESHOLD,
            now=NOW,
        ),
    )


# новая версия
async def build_new(db, tutor_id: int) -> DashboardResponse:
    return await crud.build_dashboard(
        db,
        tutor_id=tutor_id,
        now=NOW,
        overdue_days=OVERDUE_DAYS,
        debt_threshold=DEBT_THRESHOLD,
    )


BUILDERS = {"old": build_old, "new": build_new}


async def main(tutor_id: int, path: str, mode: str) -> None:
    engine = create_async_engine(os.environ["BENCH_DATABASE_URL"])
    Session = async_sessionmaker(engine, expire_on_commit=False)
    async with Session() as db:
        response = await BUILDERS[mode](db, tutor_id)
    await engine.dispose()

    payload = response.model_dump(mode="json")
    # Local benchmark script: small synchronous file write is acceptable here.
    with open(path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2, default=str)
    print(f"Записано: {path} ({mode}), должников: {len(response.debtors)}")


if __name__ == "__main__":
    if len(sys.argv) != 4 or sys.argv[3] not in BUILDERS:
        raise SystemExit("usage: dump_dashboard <tutor_id> <out.json> <old|new>")
    asyncio.run(main(int(sys.argv[1]), sys.argv[2], sys.argv[3]))
