from datetime import date
import re
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import ValidationError
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from ..auth import get_current_user
from ..database import get_session
from ..models import AtencionPPAA, Persona
from ..revision import revisar_filas
from ..routers.signos import persona_de_fila, persona_de_pedido
from ..schemas import (
    BulkPreviewResponse,
    FilaInvalida,
    PPAABulkRequest,
    PPAABulkResponse,
    PPAABulkRow,
    PPAACreate,
    PPAARead,
    format_validation_errors,
)

router = APIRouter(prefix="/ppaas", tags=["ppaas"])


@router.post("", response_model=PPAARead, status_code=201)
async def registrar_ppaa(
    ppaa_in: PPAACreate,
    user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
):
    persona = await persona_de_pedido(ppaa_in.persona_id, ppaa_in.dni, db)
    fecha = ppaa_in.fecha or date.today()
    existente = (
        await db.execute(select(AtencionPPAA.id).where(AtencionPPAA.persona_id == persona.id, AtencionPPAA.fecha == fecha))
    ).first()
    if existente:
        raise HTTPException(
            status_code=400,
            detail=f"{persona.nombre} {persona.apellido} ya tiene una atención PPAA el {fecha}.",
        )
    atencion = AtencionPPAA(
        persona_id=persona.id,
        fecha=fecha,
        detalle=ppaa_in.detalle,
        lugar=ppaa_in.lugar,
    )
    db.add(atencion)
    await db.commit()
    resultado = await db.execute(
        select(AtencionPPAA).options(selectinload(AtencionPPAA.persona)).where(AtencionPPAA.id == atencion.id)
    )
    return resultado.scalar_one()


@router.get("", response_model=list[PPAARead], dependencies=[Depends(get_current_user)])
async def listar_ppaas(
    q: Optional[str] = Query(None, description="Buscar por DNI, nombre o apellido"),
    persona_id: Optional[int] = Query(None),
    fecha: Optional[date] = Query(None),
    desde: Optional[date] = Query(None),
    hasta: Optional[date] = Query(None),
    db: AsyncSession = Depends(get_session),
):
    consulta = select(AtencionPPAA).options(selectinload(AtencionPPAA.persona))
    if q:
        filtro = f"%{q}%"
        dni_clean = re.sub(r"[\s.-]", "", q.strip())
        consulta = consulta.join(Persona).where(
            or_(Persona.dni == q, Persona.dni == dni_clean, Persona.nombre.ilike(filtro), Persona.apellido.ilike(filtro))
        )
    if persona_id is not None:
        consulta = consulta.where(AtencionPPAA.persona_id == persona_id)
    if fecha:
        consulta = consulta.where(AtencionPPAA.fecha == fecha)
    if desde:
        consulta = consulta.where(AtencionPPAA.fecha >= desde)
    if hasta:
        consulta = consulta.where(AtencionPPAA.fecha <= hasta)
    consulta = consulta.order_by(AtencionPPAA.fecha.desc(), AtencionPPAA.id.desc())
    return (await db.execute(consulta)).scalars().all()


@router.get("/persona/{persona_id}", response_model=list[PPAARead], dependencies=[Depends(get_current_user)])
async def historial_ppaas_persona(persona_id: int, db: AsyncSession = Depends(get_session)):
    if await db.get(Persona, persona_id) is None:
        raise HTTPException(status_code=404, detail="Persona no encontrada")
    consulta = (
        select(AtencionPPAA)
        .options(selectinload(AtencionPPAA.persona))
        .where(AtencionPPAA.persona_id == persona_id)
        .order_by(AtencionPPAA.fecha.desc(), AtencionPPAA.id.desc())
    )
    return (await db.execute(consulta)).scalars().all()


@router.delete("/{ppaa_id}", status_code=200, dependencies=[Depends(get_current_user)])
async def eliminar_ppaa(ppaa_id: int, db: AsyncSession = Depends(get_session)):
    atencion = await db.get(AtencionPPAA, ppaa_id)
    if atencion is None:
        raise HTTPException(status_code=404, detail="Atención PPAA no encontrada")
    await db.delete(atencion)
    await db.commit()
    return {"ok": True, "id": ppaa_id}


# ---------- Carga masiva de atenciones PPAA ----------

def _parsear_fila_ppaa(raw_row, index: int) -> tuple[PPAABulkRow | None, int, str | None]:
    fila = index
    if isinstance(raw_row, dict) and str(raw_row.get("fila") or "").isdigit():
        fila = int(raw_row["fila"])
    if raw_row is None or (
        isinstance(raw_row, dict)
        and not any(value is not None and str(value).strip() != "" for key, value in raw_row.items() if key != "fila")
    ):
        return None, fila, "fila vacía o sin datos suficientes"
    try:
        row = PPAABulkRow.model_validate(raw_row)
    except ValidationError as exc:
        return None, fila, f"datos inválidos ({format_validation_errors(exc)})"
    return row, fila, None


@router.post("/bulk/preview", response_model=BulkPreviewResponse)
async def revisar_ppaas_bulk(
    bulk_request: PPAABulkRequest,
    user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
):
    """Revisión previa (no guarda nada), igual que la de signos, kits y comida."""
    personas = (await db.execute(select(Persona))).scalars().all()
    validas: list[tuple[int, PPAABulkRow]] = []
    invalidas: list[FilaInvalida] = []
    for index, raw_row in enumerate(bulk_request.rows, start=1):
        row, fila, error = _parsear_fila_ppaa(raw_row, index)
        if error:
            invalidas.append(FilaInvalida(fila=fila, error=error))
        else:
            validas.append((fila, row))
    return BulkPreviewResponse(
        total_filas=len(bulk_request.rows),
        identificadores=revisar_filas(validas, personas),
        invalidas=invalidas,
    )


@router.post("/bulk", response_model=PPAABulkResponse, status_code=201)
async def cargar_ppaas_bulk(
    bulk_request: PPAABulkRequest,
    user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
):
    ok_count = 0
    errores: list[str] = []
    for index, raw_row in enumerate(bulk_request.rows, start=1):
        row, fila, error = _parsear_fila_ppaa(raw_row, index)
        if error:
            errores.append(f"Fila {fila}: {error}")
            continue

        persona, error_persona = await persona_de_fila(row, db)
        if error_persona:
            errores.append(f"Fila {fila}: {error_persona}")
            continue

        duplicado = await db.execute(
            select(AtencionPPAA.id).where(AtencionPPAA.persona_id == persona.id, AtencionPPAA.fecha == row.fecha)
        )
        if duplicado.first():
            errores.append(
                f"Fila {fila}: atención PPAA duplicada ({persona.nombre} {persona.apellido} el {row.fecha})"
            )
            continue

        db.add(
            AtencionPPAA(
                persona_id=persona.id,
                fecha=row.fecha,
                detalle=row.detalle,
                lugar=row.lugar,
            )
        )
        await db.flush()
        ok_count += 1

    await db.commit()
    return {"ok": ok_count, "errores": errores}
