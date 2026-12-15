from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import List, Tuple
from zoneinfo import ZoneInfo
from sqlalchemy import and_, distinct, func, or_, select, true.
from sqlalchemy.ext.asyncio import AsyncSession

from ..models import Lesson, Payment, PaymentStatus, Student, StudentStatus
from ..schemas.dashboard import (
    DashboardResponse,
    DebtorStudentResponse,
    LessonsSummary,
    NearestLessonItem,
    PaymentSummary,
    StudentsSummary,
)

RED_ZONE_AFTER_DAYS = 14


def month_bounds(year: int, month: int) -> Tuple[datetime, datetime]:
    start = datetime(year, month, 1, tzinfo=timezone.utc)
    end = (
        datetime(year + 1, 1, 1, tzinfo=timezone.utc)
        if month == 12
        else datetime(year, month + 1, 1, tzinfo=timezone.utc)
    )
    return start, end


def prev_month(year: int, month: int) -> Tuple[int, int]:
    return (year - 1, 12) if month == 1 else (year, month - 1)


def week_bounds(now: datetime) -> Tuple[datetime, datetime]:
    start = now - timedelta(days=now.weekday())
    start = start.replace(hour=0, minute=0, second=0, microsecond=0)
    end = start + timedelta(days=7)
    return start, end


async def get_debtors_summary(
    db: AsyncSession,
    tutor_id: int,
    overdue_days_threshold: int,
    debt_threshold: Decimal,
    now: datetime,
    tz_name: str = "UTC",
) -> List[DebtorStudentResponse]:
    today = now.astimezone(ZoneInfo(tz_name)).date()
    cutoff_date = today - timedelta(days=overdue_days_threshold)

    neg_threshold = -abs(debt_threshold)
    high_urgency = neg_threshold * Decimal("1.5")

    stmt = (
        select(Student)
        .where(
            Student.tutor_id == tutor_id,
            Student.status == StudentStatus.ACTIVE,
            or_(
                (Student.balance < Decimal("0.00"))
                & (Student.date_of_last_study <= cutoff_date),
                Student.balance <= neg_threshold,
            ),
        )
        .order_by(Student.balance.asc())
    )
    students = (await db.execute(stmt)).scalars().all()

    debtors = []
    for s in students:
        days_passed = (
            (today - s.date_of_last_study).days if s.date_of_last_study else None
        )
        urgency = (
            "HIGH"
            if (
                (days_passed is not None and days_passed > overdue_days_threshold * 2)
                or s.balance <= high_urgency
            )
            else "MEDIUM"
        )
        debtors.append(
            DebtorStudentResponse(
                student_id=s.id,
                student_name=s.name,
                balance=s.balance,
                days_since_last_lesson=days_passed,
                date_of_last_study=s.date_of_last_study,
                urgency_level=urgency,
            )
        )
    return debtors


async def build_dashboard(
    db: AsyncSession,
    tutor_id: int,
    now: datetime,
    overdue_days: int,
    debt_threshold: Decimal,
) -> DashboardResponse:
    #2 запроса: все числа одним SELECT из скалярных подзапросов, плюс отдельный запрос со списком должников
    cur_start, cur_end = month_bounds(now.year, now.month)
    p_year, p_month = prev_month(now.year, now.month)
    prev_start, prev_end = month_bounds(p_year, p_month)
    week_start, week_end = week_bounds(now)
    red_cutoff = now.date() - timedelta(days=RED_ZONE_AFTER_DAYS)

    lesson_base = Lesson.tutor_id == tutor_id
    pay_base = and_(
        Payment.tutor_id == tutor_id,
        Payment.status == PaymentStatus.PAID,
    )

    active_cur = (
        select(func.count(distinct(Lesson.student_id)))
        .where(lesson_base, Lesson.starts_at >= cur_start, Lesson.starts_at < cur_end)
        .scalar_subquery()
    )
    active_prev = (
        select(func.count(distinct(Lesson.student_id)))
        .where(lesson_base, Lesson.starts_at >= prev_start, Lesson.starts_at < prev_end)
        .scalar_subquery()
    )
    week_cnt = (
        select(func.count())
        .where(lesson_base, Lesson.starts_at >= week_start, Lesson.starts_at < week_end)
        .scalar_subquery()
    )
    forecast = (
        select(func.coalesce(func.sum(Lesson.price), Decimal("0.00")))
        .where(lesson_base, Lesson.starts_at >= now, Lesson.starts_at < cur_end)
        .scalar_subquery()
    )
    income_cur = (
        select(func.coalesce(func.sum(Payment.amount), Decimal("0.00")))
        .where(pay_base, Payment.paid_date >= cur_start, Payment.paid_date < cur_end)
        .scalar_subquery()
    )
    income_prev = (
        select(func.coalesce(func.sum(Payment.amount), Decimal("0.00")))
        .where(pay_base, Payment.paid_date >= prev_start, Payment.paid_date < prev_end)
        .scalar_subquery()
    )
    red_zone = (
        select(func.count(Student.id))
        .where(
            Student.tutor_id == tutor_id,
            Student.status == StudentStatus.ACTIVE,
            Student.date_of_last_study.is_not(None),
            Student.date_of_last_study < red_cutoff,
        )
        .scalar_subquery()
    )

    dashboard = (
        select(
            active_cur.label("active_cur"),
            active_prev.label("active_prev"),
            week_cnt.label("week_cnt"),
            forecast.label("forecast"),
            income_cur.label("income_cur"),
            income_prev.label("income_prev"),
            red_zone.label("red_zone"),
        )
        .subquery("dashboard")
    )

    nearest = (
        select(
            Lesson.id.label("id"),
            Lesson.student_id.label("student_id"),
            Lesson.topic.label("topic"),
            Lesson.starts_at.label("starts_at"),
            Lesson.ends_at.label("ends_at"),
            Lesson.price.label("price"),
        )
        .where(lesson_base, Lesson.ends_at > now)
        .order_by(Lesson.starts_at.asc())
        .limit(1)
        .subquery("nearest")
    )

    stmt = (
        select(
            dashboard.c.active_cur,
            dashboard.c.active_prev,
            dashboard.c.week_cnt,
            dashboard.c.forecast,
            dashboard.c.income_cur,
            dashboard.c.income_prev,
            dashboard.c.red_zone,
            nearest.c.id.label("nearest_id"),
            nearest.c.student_id.label("nearest_student_id"),
            nearest.c.topic.label("nearest_topic"),
            nearest.c.starts_at.label("nearest_starts_at"),
            nearest.c.ends_at.label("nearest_ends_at"),
            nearest.c.price.label("nearest_price"),
        )
        .select_from(
            dashboard.outerjoin(nearest, true())
        )
    )

    r = (await db.execute(stmt)).one()

    debtors = await get_debtors_summary(
        db,
        tutor_id=tutor_id,
        overdue_days_threshold=overdue_days,
        debt_threshold=debt_threshold,
        now=now,
    )

    nearest_lesson = None
    if r.nearest_id is not None:
        starts = r.nearest_starts_at
        ends = r.nearest_ends_at

        nearest_lesson = NearestLessonItem(
            id=r.nearest_id,
            student_id=r.nearest_student_id,
            topic=r.nearest_topic,
            date=starts,
            duration_minutes=int((ends - starts).total_seconds() // 60),
            price=r.nearest_price,
        )

    prev, cur = r.active_prev, r.active_cur
    return DashboardResponse(
        students=StudentsSummary(
            active_students_this_month=cur,
            active_students_last_month=prev,
            delta=cur - prev,
            delta_pct=round((cur - prev) / prev * 100, 1) if prev else None,
            red_zone_students=r.red_zone,
        ),
        lessons=LessonsSummary(
            the_nearest_lesson=nearest_lesson,
            this_week_lessons_count=r.week_cnt,
        ),
        income=PaymentSummary(
            month_sum=r.income_cur,
            income_dynamic=r.income_cur - r.income_prev,
            revenue_forecast=r.forecast,
        ),
        debtors=debtors,
    )