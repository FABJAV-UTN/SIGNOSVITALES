from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import func, literal, select, union_all
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from ..auth import require_admin
from ..conteos_mensuales import calcular_conteo_mensual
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


def _aplicar_rango(query, columna, desde: date | None, hasta: date | None):
    if desde:
        query = query.where(columna >= desde)
    if hasta:
        query = query.where(columna <= hasta)
    return query


def _partes_atenciones(
    desde: date | None,
    hasta: date | None,
    incluir_signos: bool,
    incluir_kits: bool,
    incluir_comida: bool,
    incluir_ppaa: bool,
):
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
        partes.append(_aplicar_rango(q, RegistroSignosVitales.fecha, desde, hasta))
    if incluir_kits:
        q = select(
            Kit.persona_id.label("persona_id"),
            Kit.fecha_entrega.label("fecha"),
            literal("Entrega de kits").label("lugar"),
        )
        partes.append(_aplicar_rango(q, Kit.fecha_entrega, desde, hasta))
    if incluir_comida:
        q = select(
            Comida.persona_id.label("persona_id"),
            Comida.fecha.label("fecha"),
            literal("Comida").label("lugar"),
        )
        partes.append(_aplicar_rango(q, Comida.fecha, desde, hasta))
    if incluir_ppaa:
        q = select(
            AtencionPPAA.persona_id.label("persona_id"),
            AtencionPPAA.fecha.label("fecha"),
            literal("PPAA").label("lugar"),
        )
        partes.append(_aplicar_rango(q, AtencionPPAA.fecha, desde, hasta))
    return partes


def _validar_filtros_conteo(desde: date | None, hasta: date | None, modo: str) -> None:
    if desde and hasta and desde > hasta:
        raise HTTPException(status_code=400, detail="La fecha 'desde' es posterior a 'hasta'.")
    if modo not in ("personas", "atenciones"):
        raise HTTPException(status_code=400, detail="modo tiene que ser 'personas' o 'atenciones'.")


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
    _validar_filtros_conteo(desde, hasta, modo)

    # (persona, fecha, lugar) de cada atención según lo elegido.
    partes = _partes_atenciones(desde, hasta, incluir_signos, incluir_kits, incluir_comida, incluir_ppaa)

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


_TITULOS_GRUPO = {
    "total": "Personas atendidas",
    "mujeres": "Mujeres",
    "varones": "Varones",
    "no_binario": "No binario",
    "sin_dato": "Sin género cargado",
    "con_signos": "Personas con signos vitales",
    "con_kit": "Personas que recibieron kit",
    "con_comida": "Personas asistidas con comida",
    "con_ppaa": "Personas con atención PPAA",
    "comidas_total": "Comidas registradas",
    "ppaas_total": "Atenciones PPAA",
    "kits_total": "Kits entregados",
    "kits_higiene": "Kits de higiene",
    "kits_abrigo": "Kits de abrigo",
}


def _etiqueta_kit(tipo: str) -> str:
    if tipo == "PPAAS":
        return "Higiene"
    if tipo == "ABRIGO":
        return "Abrigo"
    return tipo


def _persona_dict(p: Persona) -> dict:
    return {
        "persona_id": p.id,
        "nombre": p.nombre,
        "apellido": p.apellido,
        "dni": p.dni,
        "genero": p.genero,
    }


def _orden_persona(item: dict) -> tuple:
    return (item["apellido"].casefold(), item["nombre"].casefold(), item["persona_id"])


@router.get("/conteo/detalle", dependencies=[Depends(require_admin)])
async def detalle_conteo_beneficiarios(
    grupo: str,
    desde: date | None = None,
    hasta: date | None = None,
    incluir_signos: bool = True,
    incluir_kits: bool = True,
    incluir_comida: bool = True,
    incluir_ppaa: bool = True,
    modo: str = "personas",
    db: AsyncSession = Depends(get_session),
):
    """Lista las personas o registros que componen una tarjeta del conteo."""
    _validar_filtros_conteo(desde, hasta, modo)
    if grupo not in _TITULOS_GRUPO:
        raise HTTPException(status_code=400, detail="Grupo de conteo inválido.")

    titulo = _TITULOS_GRUPO[grupo]
    if grupo == "total" and modo == "atenciones":
        titulo = "Atenciones"

    if grupo in ("total", "mujeres", "varones", "no_binario", "sin_dato"):
        partes = _partes_atenciones(desde, hasta, incluir_signos, incluir_kits, incluir_comida, incluir_ppaa)
        items: list[dict] = []
        if partes:
            atenciones = (union_all(*partes) if len(partes) > 1 else partes[0]).subquery()
            filas = (
                await db.execute(
                    select(atenciones.c.persona_id, atenciones.c.fecha, atenciones.c.lugar, Persona)
                    .join(Persona, Persona.id == atenciones.c.persona_id)
                )
            ).all()
            por_persona_dia: dict[tuple[int, date], tuple[set[str], Persona]] = {}
            for persona_id, fecha, lugar, persona in filas:
                if grupo != "total" and _clave_genero(persona.genero) != grupo:
                    continue
                clave = (persona_id, fecha)
                if clave not in por_persona_dia:
                    por_persona_dia[clave] = (set(), persona)
                por_persona_dia[clave][0].add(lugar)

            if modo == "atenciones":
                for (persona_id, fecha), (lugares, persona) in por_persona_dia.items():
                    items.append({
                        **_persona_dict(persona),
                        "fecha": fecha,
                        "detalle": ", ".join(sorted(lugares)),
                    })
                items.sort(key=lambda x: (-x["fecha"].toordinal(), *_orden_persona(x)))
            else:
                por_persona: dict[int, dict] = {}
                for (persona_id, fecha), (lugares, persona) in por_persona_dia.items():
                    entrada = por_persona.setdefault(
                        persona_id,
                        {**_persona_dict(persona), "fechas": set(), "lugares": set()},
                    )
                    entrada["fechas"].add(fecha)
                    entrada["lugares"].update(lugares)
                for entrada in por_persona.values():
                    fechas_ord = sorted(entrada["fechas"], reverse=True)
                    items.append({
                        "persona_id": entrada["persona_id"],
                        "nombre": entrada["nombre"],
                        "apellido": entrada["apellido"],
                        "dni": entrada["dni"],
                        "genero": entrada["genero"],
                        "cantidad": len(fechas_ord),
                        "fechas": fechas_ord,
                        "detalle": ", ".join(sorted(entrada["lugares"])),
                    })
                items.sort(key=_orden_persona)
        return {
            "grupo": grupo,
            "titulo": titulo,
            "tipo_vista": "atenciones" if modo == "atenciones" else "personas",
            "total": len(items),
            "items": items,
        }

    if grupo in ("con_signos", "con_kit", "con_comida", "con_ppaa"):
        agrupado: dict[int, dict] = {}
        if grupo == "con_signos":
            q = (
                select(RegistroSignosVitales.fecha, Operativo.lugar, Persona)
                .join(Persona, Persona.id == RegistroSignosVitales.persona_id)
                .join(Operativo, Operativo.id == RegistroSignosVitales.operativo_id)
            )
            filas = (await db.execute(_aplicar_rango(q, RegistroSignosVitales.fecha, desde, hasta))).all()
            for fecha, lugar, persona in filas:
                ent = agrupado.setdefault(persona.id, {**_persona_dict(persona), "fechas": [], "detalles": set()})
                ent["fechas"].append(fecha)
                if lugar:
                    ent["detalles"].add(lugar)
        elif grupo == "con_kit":
            q = select(Kit.fecha_entrega, Kit.tipo, Persona).join(Persona, Persona.id == Kit.persona_id)
            filas = (await db.execute(_aplicar_rango(q, Kit.fecha_entrega, desde, hasta))).all()
            for fecha, tipo, persona in filas:
                ent = agrupado.setdefault(persona.id, {**_persona_dict(persona), "fechas": [], "detalles": []})
                ent["fechas"].append(fecha)
                ent["detalles"].append(f"{_etiqueta_kit(tipo)} ({fecha.strftime('%d/%m/%Y')})")
        elif grupo == "con_comida":
            q = select(Comida.fecha, Persona).join(Persona, Persona.id == Comida.persona_id)
            filas = (await db.execute(_aplicar_rango(q, Comida.fecha, desde, hasta))).all()
            for fecha, persona in filas:
                ent = agrupado.setdefault(persona.id, {**_persona_dict(persona), "fechas": [], "detalles": set()})
                ent["fechas"].append(fecha)
        elif grupo == "con_ppaa":
            q = select(AtencionPPAA.fecha, AtencionPPAA.lugar, AtencionPPAA.detalle, Persona).join(
                Persona, Persona.id == AtencionPPAA.persona_id
            )
            filas = (await db.execute(_aplicar_rango(q, AtencionPPAA.fecha, desde, hasta))).all()
            for fecha, lugar, detalle, persona in filas:
                ent = agrupado.setdefault(persona.id, {**_persona_dict(persona), "fechas": [], "detalles": []})
                ent["fechas"].append(fecha)
                texto = " · ".join(x for x in (lugar, detalle) if x)
                if texto:
                    ent["detalles"].append(texto)

        items = []
        for ent in agrupado.values():
            fechas_ord = sorted(set(ent["fechas"]), reverse=True)
            det = ent["detalles"]
            detalle_txt = ", ".join(sorted(det) if isinstance(det, set) else det)
            items.append({
                "persona_id": ent["persona_id"],
                "nombre": ent["nombre"],
                "apellido": ent["apellido"],
                "dni": ent["dni"],
                "genero": ent["genero"],
                "cantidad": len(ent["fechas"]),
                "fechas": fechas_ord,
                "detalle": detalle_txt,
            })
        items.sort(key=_orden_persona)
        return {
            "grupo": grupo,
            "titulo": titulo,
            "tipo_vista": "personas",
            "total": len(items),
            "items": items,
        }

    # Registros individuales (kits entregados, comidas registradas, atenciones PPAA)
    items = []
    if grupo in ("kits_total", "kits_higiene", "kits_abrigo"):
        q = select(Kit.id, Kit.fecha_entrega, Kit.tipo, Persona).join(Persona, Persona.id == Kit.persona_id)
        if grupo == "kits_higiene":
            q = q.where(Kit.tipo == "PPAAS")
        elif grupo == "kits_abrigo":
            q = q.where(Kit.tipo == "ABRIGO")
        filas = (await db.execute(_aplicar_rango(q, Kit.fecha_entrega, desde, hasta))).all()
        for rid, fecha, tipo, persona in filas:
            items.append({
                **_persona_dict(persona),
                "_id": rid,
                "fecha": fecha,
                "detalle": _etiqueta_kit(tipo),
            })
    elif grupo == "comidas_total":
        q = select(Comida.id, Comida.fecha, Persona).join(Persona, Persona.id == Comida.persona_id)
        filas = (await db.execute(_aplicar_rango(q, Comida.fecha, desde, hasta))).all()
        for rid, fecha, persona in filas:
            items.append({
                **_persona_dict(persona),
                "_id": rid,
                "fecha": fecha,
                "detalle": "Comida",
            })
    elif grupo == "ppaas_total":
        q = select(AtencionPPAA.id, AtencionPPAA.fecha, AtencionPPAA.lugar, AtencionPPAA.detalle, Persona).join(
            Persona, Persona.id == AtencionPPAA.persona_id
        )
        filas = (await db.execute(_aplicar_rango(q, AtencionPPAA.fecha, desde, hasta))).all()
        for rid, fecha, lugar, detalle, persona in filas:
            items.append({
                **_persona_dict(persona),
                "_id": rid,
                "fecha": fecha,
                "detalle": " · ".join(x for x in (lugar, detalle) if x) or "PPAA",
            })

    items.sort(key=lambda x: (-x["fecha"].toordinal(), *_orden_persona(x), -x.pop("_id")))
    return {
        "grupo": grupo,
        "titulo": titulo,
        "tipo_vista": "registros",
        "total": len(items),
        "items": items,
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
    """Conteo mensual separado en su servicio puro para poder validar motores."""
    try:
        return await calcular_conteo_mensual(
            desde=desde,
            hasta=hasta,
            incluir_signos=incluir_signos,
            incluir_kits=incluir_kits,
            incluir_comida=incluir_comida,
            incluir_ppaa=incluir_ppaa,
            db=db,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


def _clave_genero(genero: str | None) -> str:
    # OJO: en el sistema "M" es MUJER y "V" es varón.
    return {"M": "mujeres", "V": "varones", "No binario": "no_binario"}.get(genero, "sin_dato")
