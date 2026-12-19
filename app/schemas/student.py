from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field

from ..models import StudentStatus, StudentTag
from .homework import HomeworkResponse
from .lesson import LessonResponse


class StudentBase(BaseModel):
    name: str = Field(..., min_length=2, max_length=150)
    contacts: str | None = Field(None, max_length=255)
    subject: str | None = Field(None, max_length=100)
    problems: str | None = None
    notes: str | None = None
    status: StudentStatus = StudentStatus.ACTIVE
    tag: StudentTag = StudentTag.INDIVIDUAL
    date_of_join: date = Field(default_factory=date.today)
    date_of_last_study: date | None = None


class StudentCreate(StudentBase):
    pass


class StudentUpdate(BaseModel):
    name: str | None = Field(None, min_length=2, max_length=150)
    contacts: str | None = Field(None, max_length=255)
    subject: str | None = Field(None, max_length=100)
    problems: str | None = None
    notes: str | None = None
    status: StudentStatus | None = None
    tag: StudentTag | None = None
    date_of_join: date | None = None
    date_of_last_study: date | None = None


class StudentResponse(StudentBase):
    id: int
    tutor_id: int
    created_at: datetime
    updated_at: datetime
    balance: Decimal

    model_config = ConfigDict(from_attributes=True)


class StudentDetailResponse(StudentResponse):
    lessons: list[LessonResponse] = []
    homeworks: list[HomeworkResponse] = []
