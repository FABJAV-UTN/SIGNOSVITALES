from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import func, literal, select, union_all
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from ..auth import require_admin
from ..database import get_session
from ..models import AtencionPPAA, Comida, Kit, Operativo, Persona, RegistroSignosVitales
from ..reporte_pdf import KitPDF, PersonaPDF, RegistroPDF, generar_pdf

router = APIRouter(prefix="/reportes", tags=["reportes"])

# Nombre fijo a propósito: al subirlo a Drive siempre se reemplaza el mismo archivo.
NOMBRE_PDF = "SISVAP_signos_vitales.pdf"


class PedidoPdf(BaseModel):
    persona_ids: list[int] = Field(min_length=1)
    desde: date
    hasta: date


@router.post("/signos-vitales.pdf", dependencies=[Depends(require_admin)])
async def exportar_pdf_signos(pedido: PedidoPdf, db: AsyncSession = Depends(get_session)):
    """PDF con una hoja apaisada por persona elegida, con los signos y kits del período."""
    if pedido.desde > pedido.hasta:
        raise HTTPException(status_code=400, detail="La fecha 'desde' es posterior a 'hasta'.")
    resultado = await db.execute(
        select(Persona)
        .where(Persona.id.in_(pedido.persona_ids))
        .options(selectinload(Persona.registros), selectinload(Persona.kits))
    )
    personas = [
        PersonaPDF(
            nombre=p.nombre,
            apellido=p.apellido,
            fecha_nacimiento=p.fecha_nacimiento,
            registros=[
                RegistroPDF(r.fecha, r.presion_arterial, r.frecuencia_cardiaca, r.oxigenacion_sangre)
                for r in p.registros
            ],
            kits=[KitPDF(k.tipo, k.fecha_entrega) for k in p.kits],
        )
        for p in resultado.scalars().all()
    ]
    pdf = await run_in_threadpool(generar_pdf, personas, pedido.desde, pedido.hasta)
    return Response(
        content=pdf,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{NOMBRE_PDF}"',
            "Cache-Control": "no-store",
        },
    )


@router.get("/conteo", dependencies=[Depends(require_admin)])
async def conteo_beneficiarios(
    desde: date | None = None,
    hasta: date | None = None,
    incluir_signos: bool = True,
    incluir_kits: bool = True,
    incluir_comida: bool = True,
    incluir_ppaa: bool = True,
    modo: str = "personas",
    db: AsyncSession = Depends(get_session),
):
    """Conteo del período.

    modo="personas": personas distintas (cada una una sola vez en el período).
    modo="atenciones": una por persona y por día (si vino 4 jueves, cuenta 4).
    incluir_signos / incluir_kits / incluir_comida / incluir_ppaa: qué cuenta como "atendida".
    También devuelve el desglose por día y los totales de cada tipo de atención
    (signos, kits, comida y PPAA), para comparar con las planillas.
    """
    if desde and hasta and desde > hasta:
        raise HTTPException(status_code=400, detail="La fecha 'desde' es posterior a 'hasta'.")
    if modo not in ("personas", "atenciones"):
        raise HTTPException(status_code=400, detail="modo tiene que ser 'personas' o 'atenciones'.")

    # (persona, fecha, lugar) de cada atención según lo elegido.
    partes = []
    if incluir_signos:
        q = (
            select(
                RegistroSignosVitales.persona_id.label("persona_id"),
                RegistroSignosVitales.fecha.label("fecha"),
                Operativo.lugar.label("lugar"),
            )
            .join(Operativo, Operativo.id == RegistroSignosVitales.operativo_id)
        )
        if desde:
            q = q.where(RegistroSignosVitales.fecha >= desde)
        if hasta:
            q = q.where(RegistroSignosVitales.fecha <= hasta)
        partes.append(q)
    if incluir_kits:
        q = select(
            Kit.persona_id.label("persona_id"),
            Kit.fecha_entrega.label("fecha"),
            literal("Entrega de kits").label("lugar"),
        )
        if desde:
            q = q.where(Kit.fecha_entrega >= desde)
        if hasta:
            q = q.where(Kit.fecha_entrega <= hasta)
        partes.append(q)
    if incluir_comida:
        q = select(
            Comida.persona_id.label("persona_id"),
            Comida.fecha.label("fecha"),
            literal("Comida").label("lugar"),
        )
        if desde:
            q = q.where(Comida.fecha >= desde)
        if hasta:
            q = q.where(Comida.fecha <= hasta)
        partes.append(q)
    if incluir_ppaa:
        q = select(
            AtencionPPAA.persona_id.label("persona_id"),
            AtencionPPAA.fecha.label("fecha"),
            literal("PPAA").label("lugar"),
        )
        if desde:
            q = q.where(AtencionPPAA.fecha >= desde)
        if hasta:
            q = q.where(AtencionPPAA.fecha <= hasta)
        partes.append(q)

    # Cantidades por día de cada tipo de atención, independientes de lo que se
    # haya elegido contar en el total (sirven para mostrar cada conteo por separado).
    q_sig_dia = select(
        RegistroSignosVitales.fecha, func.count(func.distinct(RegistroSignosVitales.persona_id))
    ).group_by(RegistroSignosVitales.fecha)
    q_kit_dia = select(Kit.fecha_entrega, func.count(func.distinct(Kit.persona_id))).group_by(Kit.fecha_entrega)
    q_comida_dia = select(Comida.fecha, func.count(func.distinct(Comida.persona_id))).group_by(Comida.fecha)
    q_ppaa_dia = select(AtencionPPAA.fecha, func.count(func.distinct(AtencionPPAA.persona_id))).group_by(AtencionPPAA.fecha)
    if desde:
        q_sig_dia = q_sig_dia.where(RegistroSignosVitales.fecha >= desde)
        q_kit_dia = q_kit_dia.where(Kit.fecha_entrega >= desde)
        q_comida_dia = q_comida_dia.where(Comida.fecha >= desde)
        q_ppaa_dia = q_ppaa_dia.where(AtencionPPAA.fecha >= desde)
    if hasta:
        q_sig_dia = q_sig_dia.where(RegistroSignosVitales.fecha <= hasta)
        q_kit_dia = q_kit_dia.where(Kit.fecha_entrega <= hasta)
        q_comida_dia = q_comida_dia.where(Comida.fecha <= hasta)
        q_ppaa_dia = q_ppaa_dia.where(AtencionPPAA.fecha <= hasta)
    por_dia_signos = dict((await db.execute(q_sig_dia)).all())
    por_dia_kits = dict((await db.execute(q_kit_dia)).all())
    por_dia_comidas = dict((await db.execute(q_comida_dia)).all())
    por_dia_ppaas = dict((await db.execute(q_ppaa_dia)).all())

    personas = {"mujeres": 0, "varones": 0, "no_binario": 0, "sin_dato": 0, "total": 0}
    por_dia: list[dict] = []
    if partes:
        atenciones = (union_all(*partes) if len(partes) > 1 else partes[0]).subquery()
        # Una fila por persona y día (si en el mismo día tuvo signos, kit y comida, cuenta una vez).
        filas = (
            await db.execute(
                select(atenciones.c.persona_id, atenciones.c.fecha, atenciones.c.lugar, Persona.genero)
                .join(Persona, Persona.id == atenciones.c.persona_id)
            )
        ).all()
        por_persona_dia: dict[tuple, tuple[set[str], str]] = {}
        for persona_id, fecha, lugar, genero in filas:
            clave = (persona_id, fecha)
            if clave not in por_persona_dia:
                por_persona_dia[clave] = (set(), genero)
            por_persona_dia[clave][0].add(lugar)

        contados = set()
        dias: dict = {}
        for (persona_id, fecha), (lugares, genero) in por_persona_dia.items():
            g = _clave_genero(genero)
            unidad = persona_id if modo == "personas" else (persona_id, fecha)
            if unidad not in contados:
                contados.add(unidad)
                personas[g] += 1
                personas["total"] += 1
            dia = dias.setdefault(fecha, {"fecha": fecha, "lugares": set(), "mujeres": 0, "varones": 0, "no_binario": 0, "sin_dato": 0, "total": 0})
            dia["lugares"].update(lugares)
            dia[g] += 1
            dia["total"] += 1
        for fecha in sorted(dias):
            d = dias[fecha]
            d["lugares"] = ", ".join(sorted(d["lugares"]))
            d["con_signos"] = por_dia_signos.get(fecha, 0)
            d["con_kit"] = por_dia_kits.get(fecha, 0)
            d["con_comida"] = por_dia_comidas.get(fecha, 0)
            d["con_ppaa"] = por_dia_ppaas.get(fecha, 0)
            por_dia.append(d)

    con_signos = con_kit = con_comida = con_ppaa = 0
    total_comidas = 0
    total_ppaas = 0
    kits = {"higiene": 0, "abrigo": 0, "total": 0}
    q_tipos = select(Kit.tipo, func.count()).group_by(Kit.tipo)
    q_sig = select(func.count(func.distinct(RegistroSignosVitales.persona_id)))
    q_kit = select(func.count(func.distinct(Kit.persona_id)))
    q_comida = select(func.count(func.distinct(Comida.persona_id)))
    q_comida_total = select(func.count(Comida.id))
    q_ppaa = select(func.count(func.distinct(AtencionPPAA.persona_id)))
    q_ppaa_total = select(func.count(AtencionPPAA.id))
    if desde:
        q_tipos = q_tipos.where(Kit.fecha_entrega >= desde)
        q_sig = q_sig.where(RegistroSignosVitales.fecha >= desde)
        q_kit = q_kit.where(Kit.fecha_entrega >= desde)
        q_comida = q_comida.where(Comida.fecha >= desde)
        q_comida_total = q_comida_total.where(Comida.fecha >= desde)
        q_ppaa = q_ppaa.where(AtencionPPAA.fecha >= desde)
        q_ppaa_total = q_ppaa_total.where(AtencionPPAA.fecha >= desde)
    if hasta:
        q_tipos = q_tipos.where(Kit.fecha_entrega <= hasta)
        q_sig = q_sig.where(RegistroSignosVitales.fecha <= hasta)
        q_kit = q_kit.where(Kit.fecha_entrega <= hasta)
        q_comida = q_comida.where(Comida.fecha <= hasta)
        q_comida_total = q_comida_total.where(Comida.fecha <= hasta)
        q_ppaa = q_ppaa.where(AtencionPPAA.fecha <= hasta)
        q_ppaa_total = q_ppaa_total.where(AtencionPPAA.fecha <= hasta)
    con_signos = await db.scalar(q_sig) or 0
    con_kit = await db.scalar(q_kit) or 0
    con_comida = await db.scalar(q_comida) or 0
    total_comidas = await db.scalar(q_comida_total) or 0
    con_ppaa = await db.scalar(q_ppaa) or 0
    total_ppaas = await db.scalar(q_ppaa_total) or 0
    for tipo, cantidad in (await db.execute(q_tipos)).all():
        if tipo == "PPAAS":
            kits["higiene"] += cantidad
        elif tipo == "ABRIGO":
            kits["abrigo"] += cantidad
    kits["total"] = kits["higiene"] + kits["abrigo"]

    return {
        "desde": desde,
        "hasta": hasta,
        "modo": modo,
        "incluir_signos": incluir_signos,
        "incluir_kits": incluir_kits,
        "incluir_comida": incluir_comida,
        "incluir_ppaa": incluir_ppaa,
        "personas": personas,
        "personas_con_signos": con_signos,
        "personas_con_kit": con_kit,
        "personas_con_comida": con_comida,
        "personas_con_ppaa": con_ppaa,
        "comidas": {"total": total_comidas},
        "ppaas": {"total": total_ppaas},
        "kits": kits,
        "por_dia": por_dia,
    }


@router.get("/conteo-mensual", dependencies=[Depends(require_admin)])
async def conteo_mensual(
    desde: date | None = None,
    hasta: date | None = None,
    incluir_signos: bool = True,
    incluir_kits: bool = True,
    incluir_comida: bool = True,
    incluir_ppaa: bool = True,
    db: AsyncSession = Depends(get_session),
):
    """Conteo por mes: cada persona cuenta una sola vez en el mes.

    Devuelve, para cada mes con datos:
    - personas atendidas (unión de signos, kits, comida y PPAA) y su género;
    - personas con signos, con kit de abrigo, con kit de higiene (PPAAS), con comida y con PPAA;
    - cantidades de kits entregados, comidas y atenciones PPAA.
    Los conjuntos se cuentan por separado: una misma persona puede estar en varios.
    """
    if desde and hasta and desde > hasta:
        raise HTTPException(status_code=400, detail="La fecha 'desde' es posterior a 'hasta'.")

    q_sig = select(RegistroSignosVitales.persona_id, RegistroSignosVitales.fecha)
    q_kit = select(Kit.persona_id, Kit.fecha_entrega, Kit.tipo)
    q_comida = select(Comida.persona_id, Comida.fecha)
    q_ppaa = select(AtencionPPAA.persona_id, AtencionPPAA.fecha)
    if desde:
        q_sig = q_sig.where(RegistroSignosVitales.fecha >= desde)
        q_kit = q_kit.where(Kit.fecha_entrega >= desde)
        q_comida = q_comida.where(Comida.fecha >= desde)
        q_ppaa = q_ppaa.where(AtencionPPAA.fecha >= desde)
    if hasta:
        q_sig = q_sig.where(RegistroSignosVitales.fecha <= hasta)
        q_kit = q_kit.where(Kit.fecha_entrega <= hasta)
        q_comida = q_comida.where(Comida.fecha <= hasta)
        q_ppaa = q_ppaa.where(AtencionPPAA.fecha <= hasta)

    filas_sig = (await db.execute(q_sig)).all()
    filas_kit = (await db.execute(q_kit)).all()
    filas_comida = (await db.execute(q_comida)).all()
    filas_ppaa = (await db.execute(q_ppaa)).all()
    generos = dict((await db.execute(select(Persona.id, Persona.genero))).all())

    def mes_de(fecha: date) -> str:
        return f"{fecha.year}-{fecha.month:02d}"

    datos: dict[str, dict] = {}

    def slot(mes: str) -> dict:
        return datos.setdefault(
            mes,
            {
                "union": set(),
                "atenciones": set(),
                "signos": set(),
                "abrigo": set(),
                "higiene": set(),
                "comida": set(),
                "ppaa": set(),
                "kits_abrigo": 0,
                "kits_higiene": 0,
                "comidas": 0,
                "ppaas": 0,
            },
        )

    for persona_id, fecha in filas_sig:
        d = slot(mes_de(fecha))
        d["signos"].add(persona_id)
        if incluir_signos:
            d["union"].add(persona_id)
            d["atenciones"].add((persona_id, fecha))
    for persona_id, fecha, tipo in filas_kit:
        d = slot(mes_de(fecha))
        if tipo == "ABRIGO":
            d["abrigo"].add(persona_id)
            d["kits_abrigo"] += 1
        elif tipo == "PPAAS":
            d["higiene"].add(persona_id)
            d["kits_higiene"] += 1
        else:
            continue
        if incluir_kits:
            d["union"].add(persona_id)
            d["atenciones"].add((persona_id, fecha))
    for persona_id, fecha in filas_comida:
        d = slot(mes_de(fecha))
        d["comida"].add(persona_id)
        d["comidas"] += 1
        if incluir_comida:
            d["union"].add(persona_id)
            d["atenciones"].add((persona_id, fecha))
    for persona_id, fecha in filas_ppaa:
        d = slot(mes_de(fecha))
        d["ppaa"].add(persona_id)
        d["ppaas"] += 1
        if incluir_ppaa:
            d["union"].add(persona_id)
            d["atenciones"].add((persona_id, fecha))

    resultado = []
    for mes in sorted(datos):
        d = datos[mes]
        personas = {"mujeres": 0, "varones": 0, "no_binario": 0, "sin_dato": 0, "total": 0}
        for persona_id in d["union"]:
            personas[_clave_genero(generos.get(persona_id))] += 1
            personas["total"] += 1
        kits_abrigo = d["kits_abrigo"]
        kits_higiene = d["kits_higiene"]
        resultado.append(
            {
                "mes": mes,
                "personas": personas,
                "personas_con_signos": len(d["signos"]),
                "personas_con_kit": len(d["abrigo"] | d["higiene"]),
                "personas_con_abrigo": len(d["abrigo"]),
                "personas_con_higiene": len(d["higiene"]),
                "personas_con_comida": len(d["comida"]),
                "personas_con_ppaa": len(d["ppaa"]),
                "kits": {"abrigo": kits_abrigo, "higiene": kits_higiene, "total": kits_abrigo + kits_higiene},
                "comidas": {"total": d["comidas"]},
                "ppaas": {"total": d["ppaas"]},
                "atenciones": len(d["atenciones"]),
            }
        )
    return resultado


def _clave_genero(genero: str | None) -> str:
    # OJO: en el sistema "M" es MUJER y "V" es varón.
    return {"M": "mujeres", "V": "varones", "No binario": "no_binario"}.get(genero, "sin_dato")
