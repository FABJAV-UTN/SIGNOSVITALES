import asyncio
import os
import subprocess
import sys
import uuid
from datetime import date, datetime, time

import pytest
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.database import Base
from app.models import (
    AtencionPPAA,
    CierreMensual,
    Comida,
    DiferenciaConciliacion,
    FilaPlanilla,
    HistorialDiferencia,
    HistorialFilaPlanilla,
    Kit,
    LotePlanilla,
    Operativo,
    Persona,
    PersonasDistintas,
    RegistroSignosVitales,
)
from app.transferencia_postgresql import transferir


def test_transferencia_sqlite_a_postgresql_aislada(tmp_path, monkeypatch):
    postgres_url = os.getenv("SISVAP_TEST_POSTGRES_URL")
    if not postgres_url:
        pytest.skip("Definí SISVAP_TEST_POSTGRES_URL con una base PostgreSQL exclusiva de pruebas.")

    url = make_url(postgres_url)
    if not url.database or not url.database.endswith("_test"):
        pytest.fail("La base PostgreSQL de integración debe tener un nombre terminado en '_test'.")
    if url.drivername == "postgresql":
        url = url.set(drivername="postgresql+asyncpg")
    postgres_url = url.render_as_string(hide_password=False)
    schema = f"sisvap_test_{uuid.uuid4().hex}"
    source_url = f"sqlite+aiosqlite:///{tmp_path / 'source.db'}"

    async def create_source():
        engine = create_async_engine(source_url)
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
            await connection.execute(
                text(
                    "CREATE TABLE app_data_migrations ("
                    "name VARCHAR(120) PRIMARY KEY, applied_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)"
                )
            )
            await connection.execute(
                text(
                    "INSERT INTO app_data_migrations (name) VALUES "
                    "('0001_genero_v_m_nb'), ('0002_dni_opcional'), "
                    "('0003_quitar_dni_provisorios'), ('0004_comida_no_jueves')"
                )
            )

        async with AsyncSession(engine, expire_on_commit=False) as session:
            persona = Persona(nombre="Persona", apellido="Sintética", dni=None, genero="M")
            otra = Persona(nombre="Otra", apellido="Sintética", dni=None, genero="V")
            operativo = Operativo(lugar="Puesto de prueba", dia_semana="Martes", hora=time(10, 0))
            session.add_all((persona, otra, operativo))
            await session.flush()
            session.add(PersonasDistintas(persona_a_id=persona.id, persona_b_id=otra.id))

            historicas = [
                Persona(nombre=f"Histórica {indice}", apellido="Sintética", dni=None)
                for indice in range(22)
            ]
            session.add_all(historicas)
            await session.flush()
            session.add_all(
                [
                    Comida(
                        persona_id=historicas[indice].id,
                        fecha=date(2026, 4, 7) if indice < 19 else date(2026, 10, 10),
                    )
                    for indice in range(22)
                ]
            )

            fecha = date(2025, 3, 11)
            session.add_all(
                (
                    RegistroSignosVitales(
                        persona_id=persona.id,
                        operativo_id=operativo.id,
                        fecha=fecha,
                        frecuencia_cardiaca=72,
                    ),
                    Kit(persona_id=persona.id, tipo="PPAAS", fecha_entrega=fecha),
                    Comida(persona_id=persona.id, fecha=fecha),
                    AtencionPPAA(persona_id=persona.id, fecha=fecha, detalle="Atención sintética"),
                )
            )
            lote = LotePlanilla(
                periodo=date(2025, 3, 1),
                fuente="fuente-sintetica",
                version_fuente="v1",
            )
            session.add(lote)
            await session.flush()
            fila = FilaPlanilla(
                lote_id=lote.id,
                pagina=1,
                fila=2,
                fecha=fecha,
                tipo_evento="SIGNOS",
                persona_id=persona.id,
                estado_revision="confirmado",
                revisado_por="admin-sintetico",
            )
            session.add(fila)
            await session.flush()
            session.add(
                HistorialFilaPlanilla(
                    fila_id=fila.id,
                    estado_revision="confirmado",
                    persona_id=persona.id,
                    fecha=fecha,
                    revisado_por="admin-sintetico",
                    revisado_en=datetime(2025, 3, 11, 12, 0),
                    motivo_revision="Identidad confirmada en prueba",
                )
            )
            diferencia = DiferenciaConciliacion(
                lote_id=lote.id,
                fila_fuente_id=fila.id,
                huella="a" * 64,
                categoria="nombre_variante",
                persona_id=persona.id,
                fecha=fecha,
                tipo_evento="SIGNOS",
                estado="explicado",
                responsable="admin-sintetico",
                motivo="Caso de prueba",
            )
            session.add(diferencia)
            await session.flush()
            session.add(
                HistorialDiferencia(
                    diferencia_id=diferencia.id,
                    categoria="nombre_variante",
                    estado="explicado",
                    responsable="admin-sintetico",
                    motivo="Caso de prueba",
                )
            )
            session.add(
                CierreMensual(
                    periodo=date(2025, 3, 1),
                    version=1,
                    parametros={"modo": "sintético"},
                    resultados=[],
                    diferencias_pendientes=0,
                    huella_datos="b" * 64,
                    cerrado_por="admin-sintetico",
                )
            )
            await session.commit()
        await engine.dispose()

    async def create_schema():
        admin_engine = create_async_engine(postgres_url)
        async with admin_engine.begin() as connection:
            await connection.execute(text(f'CREATE SCHEMA "{schema}"'))
        await admin_engine.dispose()

    async def drop_schema():
        admin_engine = create_async_engine(postgres_url)
        async with admin_engine.begin() as connection:
            await connection.execute(text(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE'))
        await admin_engine.dispose()

    async def verify_target():
        from app.transferencia_postgresql import _crear_engine

        engine = _crear_engine(postgres_url)
        try:
            async with engine.connect() as connection:
                values = {
                    name: await connection.scalar(text(f"SELECT COUNT(*) FROM {name}"))
                    for name in (
                        "personas",
                        "registro_signos_vitales",
                        "kits",
                        "comidas",
                        "atenciones_ppaa",
                        "filas_planilla",
                        "historial_filas_planilla",
                        "diferencias_conciliacion",
                        "historial_diferencias",
                        "cierres_mensuales",
                        "app_data_migrations",
                        "personas_distintas",
                    )
                }
                assert values == {
                    "personas": 24,
                    "registro_signos_vitales": 1,
                    "kits": 1,
                    "comidas": 23,
                    "atenciones_ppaa": 1,
                    "filas_planilla": 1,
                    "historial_filas_planilla": 1,
                    "diferencias_conciliacion": 1,
                    "historial_diferencias": 1,
                    "cierres_mensuales": 1,
                    "app_data_migrations": 4,
                    "personas_distintas": 1,
                }
                updated_id = await connection.scalar(
                    text("UPDATE personas SET dni = '30000001' WHERE id = 1 RETURNING id")
                )
                assert updated_id == 1
                assert await connection.scalar(
                    text("SELECT COUNT(*) FROM registro_signos_vitales WHERE persona_id = :id"),
                    {"id": updated_id},
                ) == 1
                inserted_id = await connection.scalar(
                    text(
                        "INSERT INTO personas (nombre, apellido, situacion_de_calle, created_at) "
                        "VALUES ('Siguiente', 'Sintética', false, CURRENT_TIMESTAMP) RETURNING id"
                    )
                )
                assert inserted_id > 24
        finally:
            await engine.dispose()

    asyncio.run(create_source())
    asyncio.run(create_schema())
    monkeypatch.setenv("SISVAP_TEST_POSTGRES_SCHEMA", schema)
    monkeypatch.setenv("SIGNOS_VITALES_DB_URL", postgres_url)
    try:
        result = subprocess.run(
            [sys.executable, "-m", "alembic", "upgrade", "head"],
            cwd=os.path.dirname(os.path.dirname(__file__)),
            env=os.environ.copy(),
            capture_output=True,
            text=True,
            check=False,
        )
        if result.returncode:
            pytest.fail(f"Alembic no pudo crear el esquema de prueba: {result.stderr}")
        asyncio.run(transferir(source_url, postgres_url, copiar=True))
        asyncio.run(verify_target())
    finally:
        asyncio.run(drop_schema())
