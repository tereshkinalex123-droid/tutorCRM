from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies.auth import get_current_user

from app.cruds import calendar as crud
from app.database import get_db
from app.models import User
from app.schemas.calendar import CalendarFeedResponse

router = APIRouter()


from enum import Enum


class CalendarPeriod(str, Enum):
    MONTH = "month"
    WEEK = "week"
    DAY = "day"


@router.get("", response_model=CalendarFeedResponse)
async def get_calendar_feed(
    period: CalendarPeriod = Query(
        CalendarPeriod.MONTH,
        description="Период отображения: month (месяц), week (неделя), day (день)",
    ),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    now = datetime.now(UTC)

    if period == CalendarPeriod.DAY:
        start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        end = start + timedelta(days=1)

    elif period == CalendarPeriod.WEEK:
        start_of_day = now.replace(hour=0, minute=0, second=0, microsecond=0)
        start = start_of_day - timedelta(days=start_of_day.weekday())
        end = start + timedelta(days=7)

    else:  # CalendarPeriod.MONTH
        start = datetime(now.year, now.month, 1, tzinfo=UTC)
        if now.month == 12:
            end = datetime(now.year + 1, 1, 1, tzinfo=UTC)
        else:
            end = datetime(now.year, now.month + 1, 1, tzinfo=UTC)

    lessons, tasks = await crud.get_calendar_events(
        db, tutor_id=current_user.id, start_date=start, end_date=end
    )

    return CalendarFeedResponse(
        lessons=lessons,
        tasks=tasks,
    )
