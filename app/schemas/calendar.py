from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict


class CalendarLessonEvent(BaseModel):
    id: int
    title: str
    student_id: int
    student_name: str
    start: datetime
    end: datetime
    duration_minutes: int
    price: Decimal
    type: str  # student or lead
    status: str  # SCHEDULED, COMPLETED, or CANCELED

    model_config = ConfigDict(from_attributes=True)


class CalendarTaskEvent(BaseModel):
    id: int
    title: str
    description: str | None = None
    date: datetime | None = None
    due_date: datetime | None = None
    priority: str
    is_completed: bool

    model_config = ConfigDict(from_attributes=True)


class CalendarFeedResponse(BaseModel):
    lessons: list[CalendarLessonEvent] = []
    tasks: list[CalendarTaskEvent] = []

    model_config = ConfigDict(from_attributes=True)
