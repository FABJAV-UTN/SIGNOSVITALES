from datetime import date
import re
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import ValidationError
from sqlalchemy import delete, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from ..auth import get_current_user
from ..database import get_session
from ..models import Comida, Kit, Persona, RegistroSignosVitales
from ..revision import revisar_filas
from ..routers.signos import persona_de_fila, persona_de_pedido
from ..schemas import (
    BulkPreviewResponse,
    ComidaBulkRequest,
    ComidaBulkResponse,
    ComidaBulkRow,
    ComidaCreate,
    ComidaDiaUpdate,
    ComidaRead,
    FilaInvalida,
    format_validation_errors,
)

router = APIRouter(prefix="/comidas", tags=["comidas"])


@router.post("", response_model=ComidaRead, status_code=201)
async def registrar_comida(
    comida_in: ComidaCreate,
    user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
):
    persona = await persona_de_pedido(comida_in.persona_id, comida_in.dni, db)
    fecha = comida_in.fecha or date.today()
    existente = (
        await db.execute(select(Comida.id).where(Comida.persona_id == persona.id, Comida.fecha == fecha))
    ).first()
    if existente:
        raise HTTPException(
            status_code=400,
            detail=f"{persona.nombre} {persona.apellido} ya tiene registrada la comida el {fecha}.",
        )
    comida = Comida(persona_id=persona.id, fecha=fecha)
    db.add(comida)
    await db.commit()
    resultado = await db.execute(
        select(Comida).options(selectinload(Comida.persona)).where(Comida.id == comida.id)
    )
    return resultado.scalar_one()


@router.get("", response_model=list[ComidaRead], dependencies=[Depends(get_current_user)])
async def listar_comidas(
    q: Optional[str] = Query(None, description="Buscar por DNI, nombre o apellido"),
    persona_id: Optional[int] = Query(None),
    fecha: Optional[date] = Query(None),
    desde: Optional[date] = Query(None),
    hasta: Optional[date] = Query(None),
    db: AsyncSession = Depends(get_session),
):
    consulta = select(Comida).options(selectinload(Comida.persona))
    if q:
        filtro = f"%{q}%"
        dni_clean = re.sub(r"[\s.-]", "", q.strip())
        consulta = consulta.join(Persona).where(
            or_(Persona.dni == q, Persona.dni == dni_clean, Persona.nombre.ilike(filtro), Persona.apellido.ilike(filtro))
        )
    if persona_id is not None:
        consulta = consulta.where(Comida.persona_id == persona_id)
    if fecha:
        consulta = consulta.where(Comida.fecha == fecha)
    if desde:
        consulta = consulta.where(Comida.fecha >= desde)
    if hasta:
        consulta = consulta.where(Comida.fecha <= hasta)
    consulta = consulta.order_by(Comida.fecha.desc(), Comida.id.desc())
    return (await db.execute(consulta)).scalars().all()


@router.get("/persona/{persona_id}", response_model=list[ComidaRead], dependencies=[Depends(get_current_user)])
async def historial_comidas_persona(persona_id: int, db: AsyncSession = Depends(get_session)):
    if await db.get(Persona, persona_id) is None:
        raise HTTPException(status_code=404, detail="Persona no encontrada")
    consulta = (
        select(Comida)
        .options(selectinload(Comida.persona))
        .where(Comida.persona_id == persona_id)
        .order_by(Comida.fecha.desc(), Comida.id.desc())
    )
    return (await db.execute(consulta)).scalars().all()


@router.delete("/{comida_id}", status_code=200, dependencies=[Depends(get_current_user)])
async def eliminar_comida(comida_id: int, db: AsyncSession = Depends(get_session)):
    comida = await db.get(Comida, comida_id)
    if comida is None:
        raise HTTPException(status_code=404, detail="Registro de comida no encontrado")
    await db.delete(comida)
    await db.commit()
    return {"ok": True, "id": comida_id}


@router.put("/dia/{fecha}", dependencies=[Depends(get_current_user)])
async def actualizar_comida_dia(fecha: date, payload: ComidaDiaUpdate, db: AsyncSession = Depends(get_session)):
    """Edita en bloque la marca de comida de una fecha:
    - con_comida=True: agrega comida a todas las personas con signos o kit en esa fecha que aún no la tengan.
    - con_comida=False: quita todos los registros de comida de esa fecha.
    """
    if not payload.con_comida:
        borrados = (await db.execute(delete(Comida).where(Comida.fecha == fecha))).rowcount or 0
        await db.commit()
        return {"fecha": fecha, "con_comida": False, "agregados": 0, "eliminados": borrados, "total": 0}

    pids_signos = (
        await db.execute(select(RegistroSignosVitales.persona_id).where(RegistroSignosVitales.fecha == fecha).distinct())
    ).scalars().all()
    pids_kits = (
        await db.execute(select(Kit.persona_id).where(Kit.fecha_entrega == fecha).distinct())
    ).scalars().all()
    ya_tienen = set(
        (await db.execute(select(Comida.persona_id).where(Comida.fecha == fecha))).scalars().all()
    )
    faltantes = sorted((set(pids_signos) | set(pids_kits)) - ya_tienen)
    for pid in faltantes:
        db.add(Comida(persona_id=pid, fecha=fecha))
    await db.commit()
    total = len(ya_tienen) + len(faltantes)
    return {"fecha": fecha, "con_comida": True, "agregados": len(faltantes), "eliminados": 0, "total": total}


# ---------- Carga masiva de asistencias con comida ----------

def _parsear_fila_comida(raw_row, index: int) -> tuple[ComidaBulkRow | None, int, str | None]:
    fila = index
    if isinstance(raw_row, dict) and str(raw_row.get("fila") or "").isdigit():
        fila = int(raw_row["fila"])
    if raw_row is None or (
        isinstance(raw_row, dict)
        and not any(value is not None and str(value).strip() != "" for key, value in raw_row.items() if key != "fila")
    ):
        return None, fila, "fila vacía o sin datos suficientes"
    try:
        row = ComidaBulkRow.model_validate(raw_row)
    except ValidationError as exc:
        return None, fila, f"datos inválidos ({format_validation_errors(exc)})"
    return row, fila, None


@router.post("/bulk/preview", response_model=BulkPreviewResponse)
async def revisar_comidas_bulk(
    bulk_request: ComidaBulkRequest,
    user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
):
    """Revisión previa (no guarda nada), igual que la de signos y kits."""
    personas = (await db.execute(select(Persona))).scalars().all()
    validas: list[tuple[int, ComidaBulkRow]] = []
    invalidas: list[FilaInvalida] = []
    for index, raw_row in enumerate(bulk_request.rows, start=1):
        row, fila, error = _parsear_fila_comida(raw_row, index)
        if error:
            invalidas.append(FilaInvalida(fila=fila, error=error))
        else:
            validas.append((fila, row))
    return BulkPreviewResponse(
        total_filas=len(bulk_request.rows),
        identificadores=revisar_filas(validas, personas),
        invalidas=invalidas,
    )


@router.post("/bulk", response_model=ComidaBulkResponse, status_code=201)
async def cargar_comidas_bulk(
    bulk_request: ComidaBulkRequest,
    user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
):
    ok_count = 0
    errores: list[str] = []
    for index, raw_row in enumerate(bulk_request.rows, start=1):
        row, fila, error = _parsear_fila_comida(raw_row, index)
        if error:
            errores.append(f"Fila {fila}: {error}")
            continue

        persona, error_persona = await persona_de_fila(row, db)
        if error_persona:
            errores.append(f"Fila {fila}: {error_persona}")
            continue

        duplicado = await db.execute(
            select(Comida.id).where(Comida.persona_id == persona.id, Comida.fecha == row.fecha)
        )
        if duplicado.first():
            errores.append(
                f"Fila {fila}: comida duplicada ({persona.nombre} {persona.apellido} el {row.fecha})"
            )
            continue

        db.add(Comida(persona_id=persona.id, fecha=row.fecha))
        await db.flush()
        ok_count += 1

    await db.commit()
    return {"ok": ok_count, "errores": errores}
