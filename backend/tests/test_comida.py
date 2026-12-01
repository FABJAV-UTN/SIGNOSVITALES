import asyncio
from datetime import date, time

from sqlalchemy import delete, select

from app.comida import es_dia_comida_automatica
from app.database import AsyncSessionLocal, init_db
from app.models import Comida, Kit, Operativo, Persona, RegistroSignosVitales
from app.routers.comidas import actualizar_comida_dia, cargar_comidas_bulk, revisar_comidas_bulk
from app.routers.kits import entregar_kit
from app.routers.reportes import conteo_beneficiarios
from app.routers.signos import crear_signos
from app.schemas import ComidaBulkRequest, ComidaDiaUpdate, KitCreate, SignosCreate

USER = {"username": "voluntario", "role": "voluntario"}

# 2026-06-02 es martes (comida automática); 2026-06-04 es jueves (sin comida automática).
MARTES = date(2026, 6, 2)
JUEVES = date(2026, 6, 4)


async def _limpiar(session):
    await init_db()
    for modelo in (Comida, Kit, RegistroSignosVitales, Persona, Operativo):
        await session.execute(delete(modelo))
    await session.commit()


async def _persona(session, nombre, apellido, dni=None, genero=None):
    persona = Persona(nombre=nombre, apellido=apellido, dni=dni, genero=genero)
    session.add(persona)
    await session.flush()
    return persona


def test_regla_no_jueves():
    assert es_dia_comida_automatica(MARTES) is True
    assert es_dia_comida_automatica(JUEVES) is False


def test_signos_y_kits_generan_comida_solo_fuera_de_jueves():
    async def _run():
        async with AsyncSessionLocal() as session:
            await _limpiar(session)
            session.add(Operativo(lugar="Museo", dia_semana="Jueves", hora=time(20, 30), activo=True))
            ana = await _persona(session, "Ana", "A", dni="30111111")
            beto = await _persona(session, "Beto", "B", dni="30222222")
            await session.commit()

            # Martes: signos + kit de la misma persona -> una sola comida.
            await crear_signos(SignosCreate(persona_id=ana.id, fecha=MARTES), user=USER, db=session)
            await entregar_kit(KitCreate(persona_id=ana.id, tipo="PPAAS", fecha=MARTES), user=USER, db=session)
            comidas_ana = (
                await session.execute(select(Comida).where(Comida.persona_id == ana.id))
            ).scalars().all()
            assert len(comidas_ana) == 1
            assert comidas_ana[0].fecha == MARTES

            # Jueves: signos -> no se genera comida.
            await crear_signos(SignosCreate(persona_id=beto.id, fecha=JUEVES), user=USER, db=session)
            comidas_beto = (
                await session.execute(select(Comida).where(Comida.persona_id == beto.id))
            ).scalars().all()
            assert comidas_beto == []

    asyncio.run(_run())


def test_carga_masiva_de_comida_y_duplicados():
    async def _run():
        async with AsyncSessionLocal() as session:
            await _limpiar(session)
            ana = await _persona(session, "Ana", "A", dni="30111111")
            beto = await _persona(session, "Beto", "B", dni="30222222")
            await session.commit()

            pedido = ComidaBulkRequest(
                rows=[
                    {"fila": 2, "nombre": "Ana", "apellido": "A", "fecha": "2026-06-02"},
                    {"fila": 3, "nombre": "Ana", "apellido": "A", "fecha": "2026-06-02"},
                    {"fila": 4, "dni": "30222222", "fecha": "04/06/2026"},
                ]
            )
            revision = await revisar_comidas_bulk(pedido, user=USER, db=session)
            assert revision.total_filas == 3
            assert revision.invalidas == []

            res = await cargar_comidas_bulk(pedido, user=USER, db=session)
            assert res["ok"] == 2
            assert len(res["errores"]) == 1 and res["errores"][0].startswith("Fila 3: comida duplicada")

            comidas = (await session.execute(select(Comida).order_by(Comida.fecha))).scalars().all()
            assert {(c.persona_id, c.fecha) for c in comidas} == {(ana.id, MARTES), (beto.id, JUEVES)}

    asyncio.run(_run())


def test_editar_comida_de_un_dia():
    async def _run():
        async with AsyncSessionLocal() as session:
            await _limpiar(session)
            op = Operativo(lugar="Museo", dia_semana="Jueves", hora=time(20, 30), activo=True)
            session.add(op)
            ana = await _persona(session, "Ana", "A", dni="30111111")
            beto = await _persona(session, "Beto", "B", dni="30222222")
            caro = await _persona(session, "Caro", "C", dni="30333333")
            await session.flush()
            session.add_all(
                [
                    RegistroSignosVitales(persona_id=ana.id, operativo_id=op.id, fecha=MARTES, frecuencia_cardiaca=80),
                    Kit(persona_id=beto.id, tipo="PPAAS", fecha_entrega=MARTES),
                    Comida(persona_id=caro.id, fecha=MARTES),  # vino solo a comer
                ]
            )
            await session.commit()

            # Agregar: suma a quienes tuvieron signos o kit y respeta a quien ya estaba.
            res = await actualizar_comida_dia(MARTES, ComidaDiaUpdate(con_comida=True), db=session)
            assert res["agregados"] == 2
            assert res["total"] == 3

            # Quitar: borra todas las comidas del día.
            res = await actualizar_comida_dia(MARTES, ComidaDiaUpdate(con_comida=False), db=session)
            assert res["eliminados"] == 3
            assert (await session.execute(select(Comida))).scalars().all() == []

    asyncio.run(_run())


def test_conteo_incluye_comida_y_muestra_cada_conteo():
    async def _run():
        async with AsyncSessionLocal() as session:
            await _limpiar(session)
            op = Operativo(lugar="Museo", dia_semana="Jueves", hora=time(20, 30), activo=True)
            session.add(op)
            ana = await _persona(session, "Ana", "A", genero="M")
            beto = await _persona(session, "Beto", "B", genero="V")
            caro = await _persona(session, "Caro", "C", genero="M")
            dani = await _persona(session, "Dani", "D")  # solo comida
            await session.flush()
            session.add_all(
                [
                    RegistroSignosVitales(persona_id=ana.id, operativo_id=op.id, fecha=MARTES, frecuencia_cardiaca=80),
                    RegistroSignosVitales(persona_id=beto.id, operativo_id=op.id, fecha=JUEVES, frecuencia_cardiaca=70),
                    Kit(persona_id=caro.id, tipo="ABRIGO", fecha_entrega=MARTES),
                    Comida(persona_id=ana.id, fecha=MARTES),
                    Comida(persona_id=beto.id, fecha=MARTES),
                    Comida(persona_id=dani.id, fecha=MARTES),
                ]
            )
            await session.commit()

            r = await conteo_beneficiarios(
                desde=MARTES, hasta=JUEVES, incluir_comida=True, db=session
            )
            assert r["personas"]["total"] == 4
            assert r["personas_con_signos"] == 2
            assert r["personas_con_kit"] == 1
            assert r["personas_con_comida"] == 3
            assert r["comidas"] == {"total": 3}

            dias = {d["fecha"]: d for d in r["por_dia"]}
            assert dias[MARTES]["total"] == 4
            assert dias[MARTES]["con_signos"] == 1
            assert dias[MARTES]["con_kit"] == 1
            assert dias[MARTES]["con_comida"] == 3
            assert dias[JUEVES]["total"] == 1

            # Sin comida, la persona que vino solo a comer no se cuenta.
            r = await conteo_beneficiarios(
                desde=MARTES, hasta=JUEVES, incluir_comida=False, db=session
            )
            assert r["personas"]["total"] == 3
            assert r["personas_con_comida"] == 3  # el total por tipo se informa igual

    asyncio.run(_run())
