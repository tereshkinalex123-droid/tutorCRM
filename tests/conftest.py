import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.engine import URL
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.config import settings
from app.database import get_db
from app.dependencies.auth import get_current_user
from app.main import app
from app.models import BaseModel, User
from tests.factories import create_tutor_student

TEST_DB_NAME = "crm_test"

TEST_DB_URL = URL.create(
    "postgresql+asyncpg",
    username=settings.postgres_user,
    password=settings.postgres_password,
    host=settings.postgres_host,
    port=settings.postgres_port,
    database=TEST_DB_NAME,
)

ADMIN_DB_URL = TEST_DB_URL.set(database="postgres")


@pytest.fixture(scope="session", autouse=True)
async def create_test_database():
    admin_engine = create_async_engine(
        ADMIN_DB_URL, isolation_level="AUTOCOMMIT", poolclass=NullPool
    )
    async with admin_engine.connect() as conn:
        await conn.execute(text(f'DROP DATABASE IF EXISTS "{TEST_DB_NAME}"'))
        await conn.execute(text(f'CREATE DATABASE "{TEST_DB_NAME}"'))
    await admin_engine.dispose()

    yield

    admin_engine = create_async_engine(
        ADMIN_DB_URL, isolation_level="AUTOCOMMIT", poolclass=NullPool
    )
    async with admin_engine.connect() as conn:
        await conn.execute(text(f'DROP DATABASE IF EXISTS "{TEST_DB_NAME}"'))
    await admin_engine.dispose()


@pytest.fixture()
async def session_factory(create_test_database):
    engine = create_async_engine(TEST_DB_URL, poolclass=NullPool)

    async with engine.connect() as conn:
        db_name = (await conn.execute(text("SELECT current_database()"))).scalar_one()
    assert db_name == TEST_DB_NAME, f"Опасно: подключены к {db_name}"

    async with engine.begin() as conn:
        await conn.run_sync(BaseModel.metadata.drop_all)
        await conn.execute(text("CREATE EXTENSION IF NOT EXISTS btree_gist"))
        await conn.run_sync(BaseModel.metadata.create_all)

    yield async_sessionmaker(engine, expire_on_commit=False)

    async with engine.begin() as conn:
        await conn.run_sync(BaseModel.metadata.drop_all)
    await engine.dispose()


@pytest.fixture
async def seeded(session_factory):
    async with session_factory() as db:
        tutor_id, student_id = await create_tutor_student(db)
    return tutor_id, student_id


@pytest.fixture
async def client(session_factory, seeded):
    tutor_id, _ = seeded

    async def override_get_db():
        async with session_factory() as session:
            yield session

    async def override_current_user() -> User:
        async with session_factory() as db:
            return await db.get(User, tutor_id)

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_current_user] = override_current_user

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as ac:
        yield ac

    app.dependency_overrides.clear()
