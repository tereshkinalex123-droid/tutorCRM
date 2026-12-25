from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.cruds.students import get_student
from app.cruds.users import get_user
from app.exceptions import (
    LessonNotEditableError,
    LessonOverlapError,
    LessonTimeError,
    StudentNotFoundError,
    TutorNotFoundError,
)
from app.models import Lesson, LessonStatus, Student, User
from app.schemas.lesson import LessonCreate, LessonUpdate
from app.services.students import change_student_data
from app.transactions import get_money_service


async def get_all_lessons(db: AsyncSession, tutor_id: int) -> list[Lesson]:
    result = await db.execute(
        select(Lesson)
        .join(Student, Student.id == Lesson.student_id)
        .where(Student.tutor_id == tutor_id)
    )
    return list(result.scalars().all())


async def get_student_lessons(db: AsyncSession, tutor_id: int, student_id: int):
    result = await db.execute(
        select(Lesson)
        .join(Student, Student.id == Lesson.student_id)
        .where(Student.tutor_id == tutor_id, Student.id == student_id)
    )

    return list(result.scalars().all())


async def get_lesson(db: AsyncSession, lesson_id: int, tutor_id: int) -> Lesson | None:
    result = await db.execute(
        select(Lesson)
        .join(Student, Student.id == Lesson.student_id)
        .where(Lesson.id == lesson_id, Student.tutor_id == tutor_id)
    )
    return result.scalar_one_or_none()


async def _flush_or_raise(db: AsyncSession) -> None:
    try:
        await db.flush()
    except IntegrityError as exc:
        msg = str(exc.orig)
        if "no_overlapping_lessons" in msg:
            raise LessonOverlapError() from exc
        if "lesson_end_after_start" in msg:
            raise LessonTimeError() from exc
        raise


async def _apply_student_activity(
    db: AsyncSession, student: Student, tutor: User, lesson: Lesson
) -> None:
    lesson_day = lesson.starts_at.astimezone(ZoneInfo(tutor.timezone)).date()
    changes = change_student_data(
        lesson_day, student.date_of_last_study, student.status
    )
    for key, val in changes.items():
        setattr(student, key, val)
    await _flush_or_raise(db)


async def create_lesson(
    db: AsyncSession, lesson_in: LessonCreate, tutor: User
) -> Lesson:
    student = await get_student(db, student_id=lesson_in.student_id, tutor_id=tutor.id)
    if student is None:
        raise StudentNotFoundError(lesson_in.student_id)

    lesson = Lesson(**lesson_in.model_dump(), tutor_id=tutor.id)
    db.add(lesson)

    if lesson_in.status == LessonStatus.COMPLETED:
        lesson.status = LessonStatus.SCHEDULED
        await _flush_or_raise(db)

        money_service = await get_money_service(db)
        await money_service.lesson_passed(lesson.id, lesson.tutor_id)

        lesson.status = LessonStatus.COMPLETED
        await _apply_student_activity(db, student, tutor, lesson)

    await _flush_or_raise(db)
    return lesson


async def update_lesson(
    db: AsyncSession, lesson: Lesson, lesson_in: LessonUpdate
) -> Lesson:
    if lesson.status in (LessonStatus.COMPLETED, LessonStatus.CANCELED):
        raise LessonNotEditableError(lesson.id, lesson.status)

    fl = lesson_in.status == LessonStatus.COMPLETED
    if fl:
        money_service = await get_money_service(db)
        await money_service.lesson_passed(lesson.id, lesson.tutor_id)

    for key, val in lesson_in.model_dump(exclude_unset=True).items():
        setattr(lesson, key, val)

    await _flush_or_raise(db)

    if fl:
        student = await get_student(
            db, student_id=lesson.student_id, tutor_id=lesson.tutor_id
        )
        if student is None:
            raise StudentNotFoundError(lesson.student_id)
        tutor = await get_user(db, lesson.tutor_id)
        if tutor is None:
            raise TutorNotFoundError(lesson.tutor_id)

        await _apply_student_activity(db, student, tutor, lesson)

    return lesson


async def delete_lesson(db: AsyncSession, lesson: Lesson) -> None:
    await db.delete(lesson)
    await db.commit()
