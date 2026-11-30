"""Reglas compartidas para la asistencia con comida/alimento."""

from datetime import date

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .models import Comida

# En date.weekday(), lunes=0 .. jueves=3 .. domingo=6.
JUEVES = 3


def es_dia_comida_automatica(fecha: date) -> bool:
    """Si la jornada NO es un jueves, corresponde a un recorrido con comida."""
    return fecha.weekday() != JUEVES


async def registrar_comida_si_corresponde(persona_id: int, fecha: date, db: AsyncSession) -> bool:
    """Registra la comida del día si la fecha no es jueves y todavía no estaba cargada."""
    if not es_dia_comida_automatica(fecha):
        return False
    existente = (
        await db.execute(select(Comida.id).where(Comida.persona_id == persona_id, Comida.fecha == fecha))
    ).first()
    if existente:
        return False
    db.add(Comida(persona_id=persona_id, fecha=fecha))
    await db.flush()
    return True
