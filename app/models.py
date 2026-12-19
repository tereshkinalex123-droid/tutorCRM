import enum
from datetime import date, datetime
from decimal import Decimal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import (
    DeclarativeBase,
    Mapped,
    mapped_column,
    relationship,
    validates,
)


class BaseModel(DeclarativeBase):
    pass


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )


class StudentStatus(str, enum.Enum):
    LEAD_BEFORE = "LEAD_BEFORE"  # New inquiry, no trial yet
    LEAD_APPOINTED = "LEAD_APPOINTED"  # Trial lesson scheduled
    LEAD_AFTER = "LEAD_AFTER"  # Trial completed, pending decision
    ACTIVE = "ACTIVE"  # Regular active student
    ARCHIVED = "ARCHIVED"


class LessonType(str, enum.Enum):
    STUDENT = "student"
    LEAD = "lead"


class LessonStatus(str, enum.Enum):
    SCHEDULED = "SCHEDULED"
    COMPLETED = "COMPLETED"
    CANCELED = "CANCELED"


class StudentTag(str, enum.Enum):
    INDIVIDUAL = "individual"
    GROUP = "group"
    COURSE = "course"
    SUBSCRIPTION = "subscription"
    CONSULTATION = "consultation"


class HomeworkStatus(str, enum.Enum):
    PENDING = "pending"
    SUBMITTED = "submitted"
    CHECKED = "checked"


class TaskPriority(str, enum.Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class User(BaseModel, TimestampMixin):
    __tablename__ = "user_account"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    login: Mapped[str] = mapped_column(
        String(50), unique=True, index=True, nullable=False
    )
    hashed_password: Mapped[str] = mapped_column(String(255), nullable=False)

    balance: Mapped[Decimal] = mapped_column(
        Numeric(10, 2), default=Decimal("0.00"), nullable=False
    )

    timezone: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        default="UTC",
        server_default="UTC",
    )

    @validates("timezone")
    def validate_timezone(self, key: str, value: str) -> str:
        try:
            ZoneInfo(value)
        except ZoneInfoNotFoundError as exc:
            raise ValueError(f"Некорректный часовой пояс: {value}") from exc
        return value

    students: Mapped[list[Student]] = relationship(
        back_populates="tutor",
        cascade="all, delete-orphan",
    )
    tasks: Mapped[list[Task]] = relationship(
        back_populates="tutor",
        cascade="all, delete-orphan",
    )
    lessons: Mapped[list[Lesson]] = relationship(
        back_populates="tutor",
        cascade="all, delete-orphan",
    )
    payments: Mapped[list[Payment]] = relationship(
        back_populates="tutor",
        cascade="all, delete-orphan",
    )
    transactions: Mapped[list[BalanceTransaction]] = relationship(
        back_populates="tutor",
        cascade="all, delete-orphan",
    )


class Student(BaseModel, TimestampMixin):
    __tablename__ = "student_account"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    tutor_id: Mapped[int] = mapped_column(
        ForeignKey("user_account.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    name: Mapped[str] = mapped_column(String(150), nullable=False, index=True)
    contacts: Mapped[str | None] = mapped_column(String(255), nullable=True)
    date_of_join: Mapped[date] = mapped_column(Date, default=date.today, nullable=False)
    date_of_last_study: Mapped[date | None] = mapped_column(Date, nullable=True)
    problems: Mapped[str | None] = mapped_column(Text, nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    subject: Mapped[str | None] = mapped_column(String(100), nullable=True, index=True)
    balance: Mapped[Decimal] = mapped_column(
        Numeric(10, 2), default=Decimal("0.00"), nullable=False
    )

    status: Mapped[StudentStatus] = mapped_column(
        Enum(StudentStatus, name="student_status_name"),
        default=StudentStatus.ACTIVE,
        nullable=False,
    )
    tag: Mapped[StudentTag] = mapped_column(
        Enum(StudentTag, name="student_tag_name"),
        default=StudentTag.INDIVIDUAL,
        nullable=False,
    )
    lessons: Mapped[list[Lesson]] = relationship(
        back_populates="student",
        cascade="all, delete-orphan",
    )
    homeworks: Mapped[list[Homework]] = relationship(
        back_populates="student",
        cascade="all, delete-orphan",
    )
    payments: Mapped[list[Payment]] = relationship(
        back_populates="student",
        cascade="all, delete-orphan",
    )
    transactions: Mapped[list[BalanceTransaction]] = relationship(
        back_populates="student",
        cascade="all, delete-orphan",
    )

    tutor: Mapped[User] = relationship(back_populates="students")


from sqlalchemy import CheckConstraint, Computed, func
from sqlalchemy.dialects.postgresql import TSTZRANGE, ExcludeConstraint, Range


class Lesson(BaseModel, TimestampMixin):
    __tablename__ = "lesson"

    student_id: Mapped[int] = mapped_column(
        ForeignKey("student_account.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    tutor_id: Mapped[int] = mapped_column(
        ForeignKey("user_account.id", ondelete="CASCADE"),
        nullable=False,
    )

    price: Mapped[Decimal] = mapped_column(
        Numeric(10, 2), default=Decimal("0.00"), nullable=False
    )

    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    during: Mapped[Range[datetime]] = mapped_column(
        TSTZRANGE(),
        Computed("tstzrange(starts_at, ends_at, '[)')", persisted=True),
        nullable=False,
    )

    __table_args__ = (
        CheckConstraint("ends_at > starts_at", name="lesson_end_after_start"),
        ExcludeConstraint(
            ("tutor_id", "="),
            ("during", "&&"),
            name="no_overlapping_lessons",
            using="gist",
            where=text("status <> 'CANCELED'"),
        ),
        Index(
            "ix_lesson_tutor_starts_at",
            "tutor_id",
            "starts_at",
        ),
    )

    topic: Mapped[str] = mapped_column(String(255), nullable=False)

    type: Mapped[LessonType] = mapped_column(
        Enum(LessonType, name="lesson_type_name"),
        default=LessonType.STUDENT,
        nullable=False,
    )

    status: Mapped[LessonStatus] = mapped_column(
        Enum(LessonStatus, name="lesson_status_name"),
        default=LessonStatus.SCHEDULED,
        nullable=False,
    )

    student: Mapped[Student] = relationship(back_populates="lessons")
    tutor: Mapped[User] = relationship(back_populates="lessons")

    homework: Mapped[Homework | None] = relationship(
        back_populates="lesson",
        uselist=False,
    )


class Homework(BaseModel, TimestampMixin):
    __tablename__ = "homework"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    student_id: Mapped[int] = mapped_column(
        ForeignKey("student_account.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    lesson_id: Mapped[int | None] = mapped_column(
        ForeignKey("lesson.id", ondelete="SET NULL"),
        nullable=True,
    )

    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    due_date: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    status: Mapped[HomeworkStatus] = mapped_column(
        Enum(HomeworkStatus, name="homework_status_name"),
        default=HomeworkStatus.PENDING,
        nullable=False,
    )
    feedback: Mapped[str | None] = mapped_column(Text, nullable=True)

    student: Mapped[Student] = relationship(back_populates="homeworks")
    lesson: Mapped[Lesson | None] = relationship(back_populates="homework")


class Task(BaseModel, TimestampMixin):
    __tablename__ = "tasks"

    __table_args__ = (
        Index("ix_tasks_tutor_date", "tutor_id", "date"),
        Index("ix_tasks_tutor_due_date", "tutor_id", "due_date"),
        Index(
            "ix_tasks_incomplete_tutor",
            "tutor_id",
            postgresql_where=text("is_completed = FALSE"),
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    tutor_id: Mapped[int] = mapped_column(
        ForeignKey("user_account.id", ondelete="CASCADE"),
        nullable=False,
    )

    title: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    priority: Mapped[TaskPriority] = mapped_column(
        Enum(TaskPriority, name="task_priority_name"),
        default=TaskPriority.MEDIUM,
        nullable=False,
    )
    date: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    due_date: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    is_completed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    tutor: Mapped[User] = relationship(back_populates="tasks")


class PaymentStatus(str, enum.Enum):
    PENDING = "PENDING"
    PAID = "PAID"
    # FAILED = "FAILED"
    CANCELED = "CANCELED"
    REFUNDED = "REFUNDED"  # return money


class PaymentMethod(str, enum.Enum):
    STRIPE = "STRIPE"
    CASH = "CASH"
    BANK_TRANSFER = "BANK_TRANSFER"


class TransactionType(str, enum.Enum):
    DEPOSIT = "DEPOSIT"
    LESSON_CHARGE = "LESSON_CHARGE"
    REFUND = "REFUND"
    ADJUSTMENT = "ADJUSTMENT"  # for manual override


class Payment(BaseModel, TimestampMixin):
    # now much money tutor has earned
    __tablename__ = "payments"
    __table_args__ = (
        Index(
            "uq_payment_active_per_lesson",
            "lesson_id",
            unique=True,
            postgresql_where=text("status in ('PENDING', 'PAID')"),
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True, index=True)

    amount: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)

    status: Mapped[PaymentStatus] = mapped_column(
        Enum(PaymentStatus, name="payment_status_enum"),
        default=PaymentStatus.PENDING,
        nullable=False,
        index=True,
    )
    method: Mapped[PaymentMethod] = mapped_column(
        Enum(PaymentMethod, name="payment_method_enum"),
        default=PaymentMethod.CASH,
        nullable=False,
    )

    stripe_session_id: Mapped[str | None] = mapped_column(
        String(255), unique=True, nullable=True, index=True
    )
    lesson_id: Mapped[int | None] = mapped_column(
        ForeignKey("lesson.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    paid_date: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    student_id: Mapped[int] = mapped_column(
        ForeignKey("student_account.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    tutor_id: Mapped[int] = mapped_column(
        ForeignKey("user_account.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    student: Mapped[Student] = relationship(back_populates="payments")
    tutor: Mapped[User] = relationship(back_populates="payments")


class BalanceTransaction(BaseModel, TimestampMixin):
    __tablename__ = "balance_transactions"
    __table_args__ = (
        UniqueConstraint("payment_id", "type", name="uq_balance_tx_payment_type"),
        Index(
            "ix_balance_transactions_lesson_charge_unique",
            "lesson_id",  # Колонка
            unique=True,  # Делает индекс уникальным
            postgresql_where=text("type = 'LESSON_CHARGE'"),  # Условие WHERE
        ),
    )
    id: Mapped[int] = mapped_column(primary_key=True, index=True)

    amount: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)

    type: Mapped[TransactionType] = mapped_column(
        Enum(TransactionType, name="transaction_type_enum"),
        nullable=False,
        index=True,
    )

    student_id: Mapped[int] = mapped_column(
        ForeignKey("student_account.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    tutor_id: Mapped[int] = mapped_column(
        ForeignKey("user_account.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    description: Mapped[str] = mapped_column(String(255), nullable=False)
    payment_id: Mapped[int | None] = mapped_column(
        ForeignKey("payments.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    lesson_id: Mapped[int | None] = mapped_column(
        ForeignKey("lesson.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    tutor: Mapped[User] = relationship(back_populates="transactions")
    student: Mapped[Student] = relationship(back_populates="transactions")
