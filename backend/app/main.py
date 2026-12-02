from datetime import datetime
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import select, text
from alembic.config import Config
from alembic.script import ScriptDirectory

from .auth import router as auth_router
from .database import AsyncSessionLocal, engine, get_session, init_db
from .migrations import run_data_migrations
from .models import Operativo
from .routers.comidas import router as comidas_router
from .routers.conciliacion import router as conciliacion_router
from .routers.kits import router as kits_router
from .routers.operativos import router as operativos_router
from .routers.personas import router as personas_router
from .routers.ppaas import router as ppaas_router
from .routers.reportes import router as reportes_router
from .routers.signos import router as signos_router

app = FastAPI(title="Registro Signos Vitales API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth_router, prefix="/api")
app.include_router(personas_router, prefix="/api")
app.include_router(signos_router, prefix="/api")
app.include_router(kits_router, prefix="/api")
app.include_router(comidas_router, prefix="/api")
app.include_router(conciliacion_router, prefix="/api")
app.include_router(ppaas_router, prefix="/api")
app.include_router(operativos_router, prefix="/api")
app.include_router(reportes_router, prefix="/api")


async def ensure_operativo() -> None:
    async with AsyncSessionLocal() as session:
        result = await session.execute(select(Operativo).where(Operativo.activo.is_(True)))
        operativo = result.scalar_one_or_none()
        if operativo is None:
            default_operativo = Operativo(
                lugar="Museo Ferroviario",
                dia_semana="Jueves",
                hora=datetime.strptime("20:30", "%H:%M").time(),
                activo=True,
            )
            session.add(default_operativo)
            await session.commit()


@app.on_event("startup")
async def startup_event() -> None:
    if engine.dialect.name == "sqlite":
        await init_db()
        await run_data_migrations(engine)
    elif engine.dialect.name == "postgresql":
        config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
        expected_head = ScriptDirectory.from_config(config).get_current_head()
        async with engine.connect() as connection:
            current = (await connection.execute(text("SELECT version_num FROM alembic_version"))).scalar_one_or_none()
        if current != expected_head:
            raise RuntimeError(
                f"PostgreSQL schema revision is {current!r}; expected Alembic head {expected_head!r}."
            )
    else:
        raise RuntimeError(f"Unsupported database dialect: {engine.dialect.name}")
    await ensure_operativo()
