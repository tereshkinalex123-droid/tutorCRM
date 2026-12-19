from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from ..models import HomeworkStatus


class HomeworkBase(BaseModel):
    student_id: int
    lesson_id: int | None = None
    title: str = Field(..., min_length=2, max_length=200)
    description: str | None = None
    due_date: datetime | None = None
    status: HomeworkStatus = HomeworkStatus.PENDING


class HomeworkCreate(HomeworkBase):
    pass


class HomeworkUpdate(BaseModel):
    title: str | None = Field(None, min_length=2, max_length=200)
    description: str | None = None
    due_date: datetime | None = None
    status: HomeworkStatus | None = None
    grade: int | None = Field(None, ge=1, le=10)
    feedback: str | None = None


class HomeworkResponse(HomeworkBase):
    id: int
    grade: int | None = None
    feedback: str | None = None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)
