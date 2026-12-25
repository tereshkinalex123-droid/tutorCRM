from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import User
from app.schemas.user import UserUpdate
from app.security import get_password_hash


async def get_users(db: AsyncSession) -> list[User]:
    result = await db.execute(select(User))
    return list(result.scalars().all())


async def get_user(db: AsyncSession, user_id: int) -> User | None:
    result = await db.execute(select(User).where(User.id == user_id))
    return result.scalar_one_or_none()


async def get_user_by_login(db: AsyncSession, login: str) -> User | None:
    result = await db.execute(select(User).where(User.login == login))
    return result.scalar_one_or_none()


async def create_user(
    db: AsyncSession,
    *,
    login: str,
    name: str,
    hashed_password: str,
) -> User:
    new_user = User(
        login=login,
        name=name,
        hashed_password=hashed_password,
    )
    db.add(new_user)
    await db.commit()
    await db.refresh(new_user)
    return new_user



async def update_user(
    db: AsyncSession,
    user: User,
    user_in: UserUpdate,
) -> User:
    update_data = user_in.model_dump(
        exclude_unset=True,
        exclude={"password"},
    )

    for key, value in update_data.items():
        setattr(user, key, value)

    if user_in.password is not None:
        user.hashed_password = get_password_hash(user_in.password)

    await db.commit()
    await db.refresh(user)

    return user


async def delete_user(db: AsyncSession, user: User) -> None:
    await db.delete(user)
    await db.commit()
