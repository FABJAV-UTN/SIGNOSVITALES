import asyncio
from datetime import date, time

import pytest
from sqlalchemy import delete, select

from app.database import AsyncSessionLocal, init_db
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
from app.routers.conciliacion import comparar_lote, crear_cierre, revisar_diferencia, revisar_fila
from app.schemas_conciliacion import CierreMensualCreate, DiferenciaReview, FilaPlanillaReview

ADMIN = {"username": "admin", "role": "admin"}


async def _limpiar(db):
    await init_db()
    for model in (
        HistorialDiferencia,
        DiferenciaConciliacion,
        HistorialFilaPlanilla,
        FilaPlanilla,
        CierreMensual,
        LotePlanilla,
        PersonasDistintas,
        AtencionPPAA,
        Comida,
        Kit,
        RegistroSignosVitales,
        Persona,
        Operativo,
    ):
        await db.execute(delete(model))
    await db.commit()


def test_conciliacion_registra_diferencias_revisiones_y_versiones():
    async def run():
        async with AsyncSessionLocal() as db:
            await _limpiar(db)
            operativo = Operativo(lugar="Puesto", dia_semana="Jueves", hora=time(20, 30))
            ana = Persona(nombre="Ana", apellido="Prueba", dni="30123456", genero="M")
            beto = Persona(nombre="Beto", apellido="Prueba", dni=None, genero="V")
            db.add_all((operativo, ana, beto))
            await db.flush()
            fecha = date(2025, 6, 5)
            db.add_all(
                [
                    RegistroSignosVitales(
                        persona_id=ana.id,
                        operativo_id=operativo.id,
                        fecha=fecha,
                        frecuencia_cardiaca=70,
                    ),
                    AtencionPPAA(persona_id=beto.id, fecha=fecha, detalle="Control"),
                ]
            )
            lote = LotePlanilla(periodo=date(2025, 6, 1), fuente="planilla-sintetica", version_fuente="v1")
            db.add(lote)
            await db.flush()
            filas = [
                FilaPlanilla(
                    lote_id=lote.id,
                    pagina=1,
                    fila=2,
                    fecha=fecha,
                    tipo_evento="SIGNOS",
                    texto_original="Ana Prueba",
                    dni_fuente="30999999",
                    genero_fuente="V",
                    persona_id=ana.id,
                    estado_revision="confirmado",
                ),
                FilaPlanilla(
                    lote_id=lote.id,
                    pagina=1,
                    fila=3,
                    fecha=fecha,
                    tipo_evento="SIGNOS",
                    texto_original="Ana Prueba",
                    persona_id=ana.id,
                    estado_revision="confirmado",
                ),
                FilaPlanilla(
                    lote_id=lote.id,
                    pagina=1,
                    fila=4,
                    fecha=fecha,
                    tipo_evento="PPAA",
                    texto_original="fila ilegible",
                    confianza_ocr=0.2,
                    estado_revision="pendiente",
                ),
            ]
            db.add_all(filas)
            await db.commit()

            primera = await comparar_lote(lote.id, db=db)
            assert {d["categoria"] for d in primera["diferencias"]} >= {
                "duplicado",
                "dni_distinto",
                "genero_distinto",
                "ilegible_baja_confianza",
                "sobrante",
            }
            await comparar_lote(lote.id, db=db)
            diferencias = (
                await db.execute(select(DiferenciaConciliacion).where(DiferenciaConciliacion.lote_id == lote.id))
            ).scalars().all()
            assert len(diferencias) == len(primera["diferencias"])

            await revisar_fila(
                filas[2].id,
                FilaPlanillaReview(
                    estado_revision="confirmado",
                    persona_id=beto.id,
                    fecha=fecha,
                    motivo_revision="Verificado contra fuente sintética",
                ),
                usuario=ADMIN,
                db=db,
            )
            revisiones = (
                await db.execute(
                    select(HistorialFilaPlanilla).where(HistorialFilaPlanilla.fila_id == filas[2].id)
                )
            ).scalars().all()
            assert len(revisiones) == 1
            assert revisiones[0].estado_revision == "confirmado"
            assert revisiones[0].persona_id == beto.id
            for diferencia in diferencias:
                await revisar_diferencia(
                    diferencia.id,
                    DiferenciaReview(estado="explicado", motivo="Caso sintético revisado"),
                    usuario=ADMIN,
                    db=db,
                )

            cierre = await crear_cierre(
                CierreMensualCreate(periodo=date(2025, 6, 1)),
                usuario=ADMIN,
                db=db,
            )
            assert cierre["version"] == 1
            assert cierre["diferencias_pendientes"] == 0
            assert len(cierre["huella_datos"]) == 64
            assert cierre["resultados"][0]["personas"]["total"] == 2

            segundo = await crear_cierre(
                CierreMensualCreate(periodo=date(2025, 6, 1)),
                usuario=ADMIN,
                db=db,
            )
            assert segundo["version"] == 2
            cierres = (await db.execute(select(CierreMensual))).scalars().all()
            assert len(cierres) == 2
            historiales = (await db.execute(select(HistorialDiferencia))).scalars().all()
            assert len(historiales) == 2 * len(diferencias)

    asyncio.run(run())


def test_descartar_fila_exige_motivo():
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        FilaPlanillaReview(estado_revision="descartado")


def test_totales_iguales_con_personas_distintas_producen_dos_diferencias():
    async def run():
        async with AsyncSessionLocal() as db:
            await _limpiar(db)
            operativo = Operativo(lugar="Puesto", dia_semana="Jueves", hora=time(20, 30))
            ana = Persona(nombre="Ana", apellido="Prueba")
            beto = Persona(nombre="Beto", apellido="Prueba")
            db.add_all((operativo, ana, beto))
            await db.flush()
            fecha = date(2025, 3, 6)
            db.add(
                RegistroSignosVitales(
                    persona_id=ana.id,
                    operativo_id=operativo.id,
                    fecha=fecha,
                    frecuencia_cardiaca=70,
                )
            )
            lote = LotePlanilla(periodo=date(2025, 3, 1), fuente="fuente-sintetica", version_fuente="v1")
            db.add(lote)
            await db.flush()
            db.add(
                FilaPlanilla(
                    lote_id=lote.id,
                    pagina=1,
                    fila=2,
                    fecha=fecha,
                    tipo_evento="SIGNOS",
                    persona_id=beto.id,
                    estado_revision="confirmado",
                )
            )
            await db.commit()

            resultado = await comparar_lote(lote.id, db=db)
            diferencias = resultado["diferencias"]
            assert {d["categoria"] for d in diferencias} == {"faltante", "sobrante"}
            assert len(diferencias) == 2
            assert len({d["persona_id"] for d in diferencias}) == 2

    asyncio.run(run())


def test_comparacion_agrupa_fuentes_activas_del_mes_antes_de_marcar_sobrantes():
    async def run():
        async with AsyncSessionLocal() as db:
            await _limpiar(db)
            operativo = Operativo(lugar="Puesto", dia_semana="Jueves", hora=time(20, 30))
            ana = Persona(nombre="Ana", apellido="Prueba")
            beto = Persona(nombre="Beto", apellido="Prueba")
            db.add_all((operativo, ana, beto))
            await db.flush()
            fecha = date(2025, 5, 15)
            db.add_all(
                (
                    RegistroSignosVitales(
                        persona_id=ana.id,
                        operativo_id=operativo.id,
                        fecha=fecha,
                        frecuencia_cardiaca=70,
                    ),
                    Kit(persona_id=beto.id, tipo="ABRIGO", fecha_entrega=fecha),
                )
            )
            lote_signos = LotePlanilla(
                periodo=date(2025, 5, 1),
                fuente="planilla-signos",
                version_fuente="v1",
            )
            lote_kits = LotePlanilla(
                periodo=date(2025, 5, 1),
                fuente="planilla-kits",
                version_fuente="v1",
            )
            db.add_all((lote_signos, lote_kits))
            await db.flush()
            db.add_all(
                (
                    FilaPlanilla(
                        lote_id=lote_signos.id,
                        pagina=1,
                        fila=2,
                        fecha=fecha,
                        tipo_evento="SIGNOS",
                        persona_id=ana.id,
                        estado_revision="confirmado",
                    ),
                    FilaPlanilla(
                        lote_id=lote_kits.id,
                        pagina=1,
                        fila=2,
                        fecha=fecha,
                        tipo_evento="ABRIGO",
                        persona_id=beto.id,
                        estado_revision="confirmado",
                    ),
                )
            )
            await db.commit()

            resultado = await comparar_lote(lote_signos.id, db=db)
            assert resultado["diferencias"] == []

    asyncio.run(run())


def test_cierre_incluye_solo_la_ultima_version_de_cada_fuente():
    async def run():
        async with AsyncSessionLocal() as db:
            await _limpiar(db)
            periodo = date(2025, 3, 1)
            anterior = LotePlanilla(periodo=periodo, fuente="planilla-sintetica", version_fuente="v1")
            db.add(anterior)
            await db.flush()
            db.add(
                FilaPlanilla(
                    lote_id=anterior.id,
                    pagina=1,
                    fila=2,
                    tipo_evento="SIGNOS",
                    estado_revision="pendiente",
                )
            )
            actual = LotePlanilla(periodo=periodo, fuente="planilla-sintetica", version_fuente="v2")
            db.add(actual)
            await db.commit()

            cierre = await crear_cierre(
                CierreMensualCreate(periodo=periodo),
                usuario=ADMIN,
                db=db,
            )
            assert cierre["fuentes"] == [
                {"id": actual.id, "fuente": "planilla-sintetica", "version": "v2"}
            ]
            assert cierre["diferencias_pendientes"] == 0

    asyncio.run(run())
