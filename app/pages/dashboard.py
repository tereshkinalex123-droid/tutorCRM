from datetime import UTC, datetime
from decimal import Decimal

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies.auth import get_current_user

from ..cruds import dashboard as crud
from ..database import get_db
from ..models import User
from ..schemas.dashboard import DashboardResponse

router = APIRouter()


@router.get("", response_model=DashboardResponse)
async def get_complete_dashboard(
    debt_threshold: Decimal = Query(
        Decimal("100.00"), ge=0, description="Debt threshold for immediate alert"
    ),
    overdue_days: int = Query(7, ge=1),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    now = datetime.now(UTC)
    return await crud.build_dashboard(
        db,
        tutor_id=current_user.id,
        now=now,
        overdue_days=overdue_days,
        debt_threshold=debt_threshold,
    )
