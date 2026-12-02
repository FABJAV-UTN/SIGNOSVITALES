"""Transferencia explícita, transaccional y verificable desde SQLite a PostgreSQL."""

import argparse
import asyncio
import hashlib
import json
import os
from datetime import date, datetime, time

from sqlalchemy import MetaData, func, select
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncConnection, create_async_engine

from .conteos_mensuales import calcular_conteo_mensual


def _crear_engine(url: str):
    kwargs = {"echo": False}
    test_schema = os.getenv("SISVAP_TEST_POSTGRES_SCHEMA")
    if make_url(url).get_backend_name() == "postgresql" and test_schema:
        if not test_schema.replace("_", "").isalnum():
            raise ValueError("Nombre de esquema aislado inválido.")
        kwargs["connect_args"] = {"server_settings": {"search_path": test_schema}}
    return create_async_engine(url, **kwargs)

TABLAS = (
    "personas",
    "operativos",
    "registro_signos_vitales",
    "kits",
    "comidas",
    "atenciones_ppaa",
    "personas_distintas",
    "lotes_planilla",
    "filas_planilla",
    "historial_filas_planilla",
    "diferencias_conciliacion",
    "historial_diferencias",
    "cierres_mensuales",
    "app_data_migrations",
)

TABLAS_BASE = {
    "personas",
    "operativos",
    "registro_signos_vitales",
    "kits",
    "comidas",
    "atenciones_ppaa",
    "personas_distintas",
    "app_data_migrations",
}

RELACIONES = (
    ("registro_signos_vitales", "persona_id", "personas", "id"),
    ("registro_signos_vitales", "operativo_id", "operativos", "id"),
    ("kits", "persona_id", "personas", "id"),
    ("comidas", "persona_id", "personas", "id"),
    ("atenciones_ppaa", "persona_id", "personas", "id"),
    ("personas_distintas", "persona_a_id", "personas", "id"),
    ("personas_distintas", "persona_b_id", "personas", "id"),
    ("filas_planilla", "lote_id", "lotes_planilla", "id"),
    ("filas_planilla", "persona_id", "personas", "id"),
    ("historial_filas_planilla", "fila_id", "filas_planilla", "id"),
    ("historial_filas_planilla", "persona_id", "personas", "id"),
    ("diferencias_conciliacion", "lote_id", "lotes_planilla", "id"),
    ("diferencias_conciliacion", "fila_fuente_id", "filas_planilla", "id"),
    ("diferencias_conciliacion", "persona_id", "personas", "id"),
    ("historial_diferencias", "diferencia_id", "diferencias_conciliacion", "id"),
)
CONTROLES_SIN_ANOMALIAS = {
    *(f"fk_huerfana:{hija}.{columna}" for hija, columna, _, _ in RELACIONES),
    "dni_duplicados",
    "comidas_duplicadas",
    "ppaa_duplicadas",
    "generos_fuera_catalogo",
    "tipos_kit_fuera_catalogo",
}


def _json_value(value):
    if isinstance(value, (date, datetime, time)):
        return value.isoformat()
    if isinstance(value, bytes):
        return value.hex()
    return value


async def _reflejar(engine, requeridas: set[str]) -> MetaData:
    metadata = MetaData()
    async with engine.connect() as connection:
        await connection.run_sync(metadata.reflect)
    faltantes = requeridas - set(metadata.tables)
    if faltantes:
        raise RuntimeError("Faltan tablas requeridas; no se modificó ninguna base.")
    return metadata


async def _resumen_tabla(connection: AsyncConnection, table) -> tuple[int, int | None, int | None]:
    if table is None:
        return 0, None, None
    count = await connection.scalar(select(func.count()).select_from(table))
    if "id" not in table.c:
        return count or 0, None, None
    minimo, maximo = (
        await connection.execute(select(func.min(table.c.id), func.max(table.c.id)))
    ).one()
    return count or 0, minimo, maximo


async def _huellas(connection: AsyncConnection, table) -> tuple[int, str]:
    digest = hashlib.sha256()
    if table is None:
        return 0, digest.hexdigest()
    cantidad = 0
    orden = list(table.primary_key.columns)
    result = await connection.stream(select(table).order_by(*orden))
    async for row in result:
        values = [_json_value(row._mapping[column.name]) for column in table.columns]
        digest.update(json.dumps(values, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode())
        digest.update(b"\n")
        cantidad += 1
    return cantidad, digest.hexdigest()


async def _metricas(connection: AsyncConnection, metadata: MetaData) -> dict[str, int]:
    resultados = {}
    for tabla_hija, columna_hija, tabla_padre, columna_padre in RELACIONES:
        if tabla_hija not in metadata.tables:
            resultados[f"fk_huerfana:{tabla_hija}.{columna_hija}"] = 0
            continue
        child = metadata.tables[tabla_hija]
        parent = metadata.tables[tabla_padre]
        query = (
            select(func.count())
            .select_from(child.outerjoin(parent, child.c[columna_hija] == parent.c[columna_padre]))
            .where(parent.c[columna_padre].is_(None))
        )
        resultados[f"fk_huerfana:{tabla_hija}.{columna_hija}"] = await connection.scalar(query) or 0

    personas = metadata.tables["personas"]
    duplicate_dni = (
        select(personas.c.dni)
        .where(personas.c.dni.is_not(None))
        .group_by(personas.c.dni)
        .having(func.count() > 1)
        .subquery()
    )
    resultados["dni_duplicados"] = await connection.scalar(
        select(func.count()).select_from(duplicate_dni)
    ) or 0

    for table_name, columns, label in (
        ("comidas", ("persona_id", "fecha"), "comidas_duplicadas"),
        ("atenciones_ppaa", ("persona_id", "fecha"), "ppaa_duplicadas"),
    ):
        table = metadata.tables[table_name]
        duplicate_rows = (
            select(*(table.c[name] for name in columns))
            .group_by(*(table.c[name] for name in columns))
            .having(func.count() > 1)
            .subquery()
        )
        resultados[label] = await connection.scalar(
            select(func.count()).select_from(duplicate_rows)
        ) or 0

    resultados["generos_fuera_catalogo"] = await connection.scalar(
        select(func.count())
        .select_from(personas)
        .where(personas.c.genero.is_not(None), personas.c.genero.not_in(("V", "M", "No binario")))
    ) or 0
    kits = metadata.tables["kits"]
    resultados["tipos_kit_fuera_catalogo"] = await connection.scalar(
        select(func.count()).select_from(kits).where(kits.c.tipo.not_in(("PPAAS", "ABRIGO")))
    ) or 0
    resultados["dni_nulos"] = await connection.scalar(
        select(func.count()).select_from(personas).where(personas.c.dni.is_(None))
    ) or 0
    resultados["dni_informados"] = await connection.scalar(
        select(func.count()).select_from(personas).where(personas.c.dni.is_not(None))
    ) or 0
    for genero in ("V", "M", "No binario"):
        resultados[f"genero:{genero}"] = await connection.scalar(
            select(func.count()).select_from(personas).where(personas.c.genero == genero)
        ) or 0
    for tipo in ("PPAAS", "ABRIGO"):
        resultados[f"kit:{tipo}"] = await connection.scalar(
            select(func.count()).select_from(kits).where(kits.c.tipo == tipo)
        ) or 0
    return resultados


async def _conteo_mensual(connection: AsyncConnection) -> str:
    from sqlalchemy.ext.asyncio import AsyncSession

    async with AsyncSession(bind=connection, expire_on_commit=False) as session:
        resultado = await calcular_conteo_mensual(db=session)
    return json.dumps(resultado, default=_json_value, sort_keys=True, separators=(",", ":"))


async def _validar(
    source: AsyncConnection,
    target: AsyncConnection,
    source_metadata: MetaData,
    target_metadata: MetaData,
) -> list[str]:
    fallas = []
    for name in TABLAS:
        source_table = source_metadata.tables.get(name)
        target_table = target_metadata.tables[name]
        if source_table is not None and set(source_table.c.keys()) != set(target_table.c.keys()):
            fallas.append(f"columnas:{name}")
            print(f"FAIL columnas: {name}")
            continue
        source_summary = await _resumen_tabla(source, source_table)
        target_summary = await _resumen_tabla(target, target_table)
        source_hash = await _huellas(source, source_table)
        target_hash = await _huellas(target, target_table)
        passed = source_summary == target_summary and source_hash == target_hash
        print(f"{'PASS' if passed else 'FAIL'} filas/IDs/contenido: {name}")
        if not passed:
            fallas.append(f"filas:{name}")

    source_metrics = await _metricas(source, source_metadata)
    target_metrics = await _metricas(target, target_metadata)
    for name in source_metrics:
        same = source_metrics[name] == target_metrics[name]
        clean = (
            name not in CONTROLES_SIN_ANOMALIAS
            or source_metrics[name] == 0 and target_metrics[name] == 0
        )
        passed = same and clean
        print(f"{'PASS' if passed else 'FAIL'} control: {name}")
        if not passed:
            fallas.append(f"control:{name}")

    source_months = await _conteo_mensual(source)
    target_months = await _conteo_mensual(target)
    same = source_months == target_months
    print(f"{'PASS' if same else 'FAIL'} conteo mensual/API")
    if not same:
        fallas.append("conteo_mensual")
    return fallas


async def _copiar_lote(source: AsyncConnection, target: AsyncConnection, source_table, target_table) -> None:
    if source_table is None:
        return
    if set(source_table.c.keys()) != set(target_table.c.keys()):
        raise RuntimeError(f"El esquema no coincide para {source_table.name}; no se copió ningún dato.")
    result = await source.stream(select(source_table).order_by(*source_table.primary_key.columns))
    batch = []
    async for row in result:
        batch.append(dict(row._mapping))
        if len(batch) == 500:
            await target.execute(target_table.insert(), batch)
            batch.clear()
    if batch:
        await target.execute(target_table.insert(), batch)


async def _sincronizar_secuencias(connection: AsyncConnection, metadata: MetaData) -> None:
    for name in TABLAS:
        table = metadata.tables[name]
        if "id" not in table.c or not any(column.name == "id" for column in table.primary_key.columns):
            continue
        sequence = await connection.scalar(select(func.pg_get_serial_sequence(name, "id")))
        if not sequence:
            raise RuntimeError(f"No se encontró secuencia PostgreSQL para {name}.")
        maximo = await connection.scalar(select(func.max(table.c.id)))
        await connection.execute(select(func.setval(sequence, maximo if maximo is not None else 1, maximo is not None)))


async def transferir(source_url: str, target_url: str, copiar: bool) -> None:
    if make_url(source_url).get_backend_name() != "sqlite":
        raise ValueError("La fuente debe ser SQLite.")
    if make_url(target_url).get_backend_name() != "postgresql":
        raise ValueError("El destino debe ser PostgreSQL.")

    source_engine = _crear_engine(source_url)
    target_engine = _crear_engine(target_url)
    try:
        source_metadata = await _reflejar(source_engine, TABLAS_BASE)
        target_metadata = await _reflejar(target_engine, set(TABLAS))
        async with source_engine.connect() as source:
            if copiar:
                async with target_engine.begin() as target:
                    vacias = True
                    for name in TABLAS:
                        count = await target.scalar(
                            select(func.count()).select_from(target_metadata.tables[name])
                        )
                        vacias = vacias and count == 0
                    if not vacias:
                        raise RuntimeError("El destino no está vacío; no se modificó ninguna tabla.")
                    for name in TABLAS:
                        await _copiar_lote(
                            source,
                            target,
                            source_metadata.tables.get(name),
                            target_metadata.tables[name],
                        )
                    await _sincronizar_secuencias(target, target_metadata)
                    fallas = await _validar(source, target, source_metadata, target_metadata)
                    if fallas:
                        raise RuntimeError(
                            "Validación fallida; la transacción fue revertida. Revisar los controles indicados."
                        )
            else:
                async with target_engine.connect() as target:
                    fallas = await _validar(source, target, source_metadata, target_metadata)
                if fallas:
                    raise RuntimeError("Validación fallida; no se modificó ninguna base.")
    finally:
        await source_engine.dispose()
        await target_engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(description="Migración controlada SQLite → PostgreSQL.")
    parser.add_argument("accion", choices=("migrar", "validar"))
    args = parser.parse_args()
    source_url = os.getenv("SISVAP_SQLITE_SOURCE_URL")
    target_url = os.getenv("SISVAP_POSTGRES_MIGRATION_URL")
    if not source_url or not target_url:
        parser.error("Definí SISVAP_SQLITE_SOURCE_URL y SISVAP_POSTGRES_MIGRATION_URL en el entorno.")
    asyncio.run(transferir(source_url, target_url, copiar=args.accion == "migrar"))


if __name__ == "__main__":
    main()
