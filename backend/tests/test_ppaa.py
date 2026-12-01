import asyncio
from datetime import date, time

import pytest
from fastapi import HTTPException
from sqlalchemy import delete, select

from app.database import AsyncSessionLocal, init_db
from app.models import AtencionPPAA, Comida, Kit, Operativo, Persona, RegistroSignosVitales
from app.routers.personas import obtener_persona
from app.routers.ppaas import (
    cargar_ppaas_bulk,
    eliminar_ppaa,
    registrar_ppaa,
    revisar_ppaas_bulk,
)
from app.routers.reportes import conteo_beneficiarios, conteo_mensual
from app.schemas import PPAABulkRequest, PPAACreate

USER = {"username": "voluntario", "role": "voluntario"}
JUNIO = date(2026, 6, 2)


async def _limpiar(session):
    await init_db()
    for modelo in (AtencionPPAA, Comida, Kit, RegistroSignosVitales, Persona, Operativo):
        await session.execute(delete(modelo))
    await session.commit()


async def _persona(session, nombre, apellido, dni=None, genero=None):
    persona = Persona(nombre=nombre, apellido=apellido, dni=dni, genero=genero)
    session.add(persona)
    await session.flush()
    return persona


def test_registrar_ppaa_individual_y_duplicado():
    async def _run():
        async with AsyncSessionLocal() as session:
            await _limpiar(session)
            ana = await _persona(session, "Ana", "A", dni="30111111")
            await session.commit()

            atencion = await registrar_ppaa(
                PPAACreate(
                    persona_id=ana.id,
                    fecha=JUNIO,
                    detalle="Curación en la mano",
                    lugar="Puesto sanitario",
                ),
                user=USER,
                db=session,
            )
            assert atencion.persona_id == ana.id
            assert atencion.detalle == "Curación en la mano"
            assert atencion.lugar == "Puesto sanitario"

            # Misma persona y fecha: no se puede cargar dos veces.
            with pytest.raises(HTTPException) as exc:
                await registrar_ppaa(
                    PPAACreate(persona_id=ana.id, fecha=JUNIO, detalle="Otra atención"),
                    user=USER,
                    db=session,
                )
            assert exc.value.status_code == 400

            # Otro día sí.
            otra = await registrar_ppaa(
                PPAACreate(persona_id=ana.id, fecha=date(2026, 6, 9), detalle="Control"),
                user=USER,
                db=session,
            )
            assert otra.fecha == date(2026, 6, 9)

            # Total en la ficha de la persona.
            ficha = await obtener_persona(ana.id, db=session)
            assert ficha.total_ppaas == 2

            await eliminar_ppaa(atencion.id, db=session)
            assert (await session.execute(select(AtencionPPAA))).scalars().all() == [
                await session.get(AtencionPPAA, otra.id)
            ]

    asyncio.run(_run())


def test_carga_masiva_ppaa_y_duplicados():
    async def _run():
        async with AsyncSessionLocal() as session:
            await _limpiar(session)
            ana = await _persona(session, "Ana", "A", dni="30111111")
            beto = await _persona(session, "Beto", "B", dni="30222222")
            await session.commit()

            pedido = PPAABulkRequest(
                rows=[
                    {"fila": 2, "nombre": "Ana", "apellido": "A", "fecha": "2026-06-02", "detalle": "Curación"},
                    {"fila": 3, "nombre": "Ana", "apellido": "A", "fecha": "2026-06-02", "detalle": "Repetida"},
                    {"fila": 4, "dni": "30222222", "fecha": "02/06/2026", "lugar": "Puesto"},
                ]
            )
            revision = await revisar_ppaas_bulk(pedido, user=USER, db=session)
            assert revision.total_filas == 3
            assert revision.invalidas == []

            res = await cargar_ppaas_bulk(pedido, user=USER, db=session)
            assert res["ok"] == 2
            assert len(res["errores"]) == 1 and res["errores"][0].startswith("Fila 3: atención PPAA duplicada")

            atenciones = (await session.execute(select(AtencionPPAA).order_by(AtencionPPAA.persona_id))).scalars().all()
            assert {(a.persona_id, a.fecha) for a in atenciones} == {(ana.id, JUNIO), (beto.id, JUNIO)}

    asyncio.run(_run())


def test_conteo_incluye_ppaa_y_conteo_mensual():
    async def _run():
        async with AsyncSessionLocal() as session:
            await _limpiar(session)
            op = Operativo(lugar="Museo", dia_semana="Jueves", hora=time(20, 30), activo=True)
            session.add(op)
            ana = await _persona(session, "Ana", "A", genero="M")
            beto = await _persona(session, "Beto", "B", genero="V")
            caro = await _persona(session, "Caro", "C", genero="M")
            dani = await _persona(session, "Dani", "D")  # solo PPAA, sin género
            await session.flush()

            julio = date(2026, 7, 7)
            session.add_all(
                [
                    RegistroSignosVitales(persona_id=ana.id, operativo_id=op.id, fecha=JUNIO, frecuencia_cardiaca=80),
                    Kit(persona_id=beto.id, tipo="ABRIGO", fecha_entrega=JUNIO),
                    Comida(persona_id=caro.id, fecha=JUNIO),
                    # Ana tuvo signos y PPAA el mismo día: para el total cuenta una vez.
                    AtencionPPAA(persona_id=ana.id, fecha=JUNIO, detalle="Curación"),
                    AtencionPPAA(persona_id=dani.id, fecha=JUNIO, detalle="Control"),
                    RegistroSignosVitales(persona_id=beto.id, operativo_id=op.id, fecha=julio, frecuencia_cardiaca=70),
                    AtencionPPAA(persona_id=ana.id, fecha=julio, detalle="Control"),
                ]
            )
            await session.commit()

            r = await conteo_beneficiarios(
                desde=date(2026, 6, 1), hasta=date(2026, 7, 31), incluir_ppaa=True, db=session
            )
            assert r["personas"] == {"mujeres": 2, "varones": 1, "no_binario": 0, "sin_dato": 1, "total": 4}
            assert r["personas_con_ppaa"] == 2
            assert r["ppaas"] == {"total": 3}
            dias = {d["fecha"]: d for d in r["por_dia"]}
            assert dias[JUNIO]["total"] == 4
            assert dias[JUNIO]["con_ppaa"] == 2

            # Sin PPAA, Dani (solo PPAA) no cuenta.
            r = await conteo_beneficiarios(
                desde=date(2026, 6, 1), hasta=date(2026, 7, 31), incluir_ppaa=False, db=session
            )
            assert r["personas"]["total"] == 3

            mensual = await conteo_mensual(desde=date(2026, 6, 1), hasta=date(2026, 7, 31), db=session)
            por_mes = {m["mes"]: m for m in mensual}
            assert set(por_mes) == {"2026-06", "2026-07"}

            junio = por_mes["2026-06"]
            assert junio["personas"] == {"mujeres": 2, "varones": 1, "no_binario": 0, "sin_dato": 1, "total": 4}
            assert junio["personas_con_signos"] == 1
            assert junio["personas_con_kit"] == 1
            assert junio["personas_con_abrigo"] == 1
            assert junio["personas_con_higiene"] == 0
            assert junio["personas_con_comida"] == 1
            assert junio["personas_con_ppaa"] == 2
            assert junio["kits"] == {"abrigo": 1, "higiene": 0, "total": 1}
            assert junio["comidas"] == {"total": 1}
            assert junio["ppaas"] == {"total": 2}
            assert junio["atenciones"] == 4  # Ana (signos+PPAA el mismo día), Beto, Caro y Dani

            julio = por_mes["2026-07"]
            assert julio["personas"] == {"mujeres": 1, "varones": 1, "no_binario": 0, "sin_dato": 0, "total": 2}
            assert julio["personas_con_signos"] == 1
            assert julio["personas_con_ppaa"] == 1

            # Si se excluye PPAA del total mensual, Dani no suma en junio.
            mensual = await conteo_mensual(
                desde=date(2026, 6, 1), hasta=date(2026, 6, 30), incluir_ppaa=False, db=session
            )
            assert mensual[0]["personas"]["total"] == 3
            assert mensual[0]["personas_con_ppaa"] == 2  # el total por tipo se informa igual

    asyncio.run(_run())
