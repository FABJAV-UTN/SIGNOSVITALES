import os

from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.orm import declarative_base, sessionmaker

SQLALCHEMY_DATABASE_URL = os.getenv(
    "SIGNOS_VITALES_DB_URL",
    "sqlite+aiosqlite:///./data/signos_vitales.db",
)

engine = create_async_engine(SQLALCHEMY_DATABASE_URL, future=True, echo=False)
AsyncSessionLocal = sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
Base = declarative_base()

async def init_db() -> None:
    if engine.dialect.name != "sqlite":
        raise RuntimeError("PostgreSQL schema must be managed with Alembic, not create_all().")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

async def get_session() -> AsyncSession:
    async with AsyncSessionLocal() as session:
        yield session
