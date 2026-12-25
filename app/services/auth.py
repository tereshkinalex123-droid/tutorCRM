from sqlalchemy.ext.asyncio import AsyncSession

from app.cruds.users import get_user_by_login
from app.security import verify_password
from app.models import User

async def authenticate_user(db: AsyncSession, login: str, password: str) -> User | None:
    user = await get_user_by_login(db, login)
    if not user or not verify_password(password, user.hashed_password):
        return None
    return user