import calendar
import hashlib
import json
from datetime import date, datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..auth import require_admin
from ..conteos_mensuales import calcular_conteo_mensual
from ..database import get_session
from ..models import (
    AtencionPPAA,
    CierreMensual,
    Comida,
    DiferenciaConciliacion,
    FilaPlanilla,
    HistorialDiferencia,
    HistorialFilaPlanilla,
    Kit,
    LotePlanilla,
    Persona,
    RegistroSignosVitales,
)
from ..schemas_conciliacion import (
    CierreMensualCreate,
    DiferenciaReview,
    FilasPlanillaCreate,
    FilaPlanillaReview,
    LotePlanillaCreate,
)

router = APIRouter(prefix="/conciliacion", tags=["conciliación"])

_EVENTOS = ("SIGNOS", "ABRIGO", "HIGIENE", "COMIDA", "PPAA")
_MESES_SIN_FUENTE_PPAA = {
    date(2026, mes, 1) for mes in range(4, 11)
}


def _rango_mes(periodo: date) -> tuple[date, date]:
    inicio = date(periodo.year, periodo.month, 1)
    fin = date(periodo.year, periodo.month, calendar.monthrange(periodo.year, periodo.month)[1])
    return inicio, fin


def _huella(*partes) -> str:
    payload = json.dumps(partes, ensure_ascii=False, default=str, separators=(",", ":"))
    return hashlib.sha256(payload.encode()).hexdigest()


def _ahora_utc():
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _ultimas_versiones(lotes: list[LotePlanilla]) -> list[LotePlanilla]:
    vigentes = {}
    for lote in lotes:
        clave = (lote.periodo, lote.fuente)
        actual = vigentes.get(clave)
        if actual is None or (lote.creado_en, lote.id) > (actual.creado_en, actual.id):
            vigentes[clave] = lote
    return sorted(vigentes.values(), key=lambda lote: lote.id)


async def _lote_o_404(lote_id: int, db: AsyncSession) -> LotePlanilla:
    lote = await db.get(LotePlanilla, lote_id)
    if lote is None:
        raise HTTPException(status_code=404, detail="No se encontró el lote de fuente.")
    return lote


async def _guardar_diferencia(
    db: AsyncSession,
    *,
    lote_id: int,
    categoria: str,
    fila: FilaPlanilla | None = None,
    persona_id: int | None = None,
    fecha: date | None = None,
    tipo_evento: str | None = None,
    estado: str = "pendiente",
    responsable: str | None = None,
    motivo: str | None = None,
) -> None:
    huella = _huella(
        lote_id,
        categoria,
        fila.id if fila else None,
        persona_id,
        fecha.isoformat() if fecha else None,
        tipo_evento,
    )
    existente = await db.scalar(
        select(DiferenciaConciliacion.id).where(
            DiferenciaConciliacion.lote_id == lote_id,
            DiferenciaConciliacion.huella == huella,
        )
    )
    if existente is not None:
        return
    ahora = _ahora_utc()
    diferencia = DiferenciaConciliacion(
        lote_id=lote_id,
        fila_fuente_id=fila.id if fila else None,
        huella=huella,
        categoria=categoria,
        persona_id=persona_id,
        fecha=fecha,
        tipo_evento=tipo_evento,
        estado=estado,
        responsable=responsable,
        resuelto_en=ahora if estado != "pendiente" else None,
        motivo=motivo,
    )
    db.add(diferencia)
    await db.flush()
    db.add(
        HistorialDiferencia(
            diferencia_id=diferencia.id,
            categoria=categoria,
            estado=estado,
            responsable=responsable or "sistema",
            registrado_en=ahora,
            motivo=motivo,
        )
    )


async def _eventos_programa(db: AsyncSession, inicio: date, fin: date) -> set[tuple[int, date, str]]:
    eventos = set()
    queries = (
        (
            select(RegistroSignosVitales.persona_id, RegistroSignosVitales.fecha).where(
                RegistroSignosVitales.fecha >= inicio, RegistroSignosVitales.fecha <= fin
            ),
            "SIGNOS",
        ),
        (
            select(Kit.persona_id, Kit.fecha_entrega, Kit.tipo).where(
                Kit.fecha_entrega >= inicio, Kit.fecha_entrega <= fin
            ),
            None,
        ),
        (
            select(Comida.persona_id, Comida.fecha).where(Comida.fecha >= inicio, Comida.fecha <= fin),
            "COMIDA",
        ),
        (
            select(AtencionPPAA.persona_id, AtencionPPAA.fecha).where(
                AtencionPPAA.fecha >= inicio, AtencionPPAA.fecha <= fin
            ),
            "PPAA",
        ),
    )
    for query, tipo in queries:
        for row in (await db.execute(query)).all():
            if tipo is None:
                persona_id, fecha, tipo_kit = row
                tipo_evento = "HIGIENE" if tipo_kit == "PPAAS" else tipo_kit
            else:
                persona_id, fecha = row
                tipo_evento = tipo
            if tipo_evento in _EVENTOS:
                eventos.add((persona_id, fecha, tipo_evento))
    return eventos


async def _conciliar_lotes(lotes: list[LotePlanilla], db: AsyncSession) -> None:
    if not lotes:
        return
    inicio, fin = _rango_mes(lotes[0].periodo)
    lote_ids = [lote.id for lote in lotes]
    filas = (
        await db.execute(
            select(FilaPlanilla)
            .where(FilaPlanilla.lote_id.in_(lote_ids))
            .order_by(FilaPlanilla.id)
        )
    ).scalars().all()
    programa = await _eventos_programa(db, inicio, fin)
    personas = {
        persona.id: persona
        for persona in (
            await db.execute(select(Persona).where(Persona.id.in_([f.persona_id for f in filas if f.persona_id])))
        ).scalars().all()
    } if any(f.persona_id for f in filas) else {}
    claves_fuente: set[tuple[int, date, str]] = set()
    cantidades: dict[tuple[int, date, str], int] = {}

    for fila in filas:
        if fila.estado_revision == "descartado":
            continue
        if fila.estado_revision != "confirmado" or fila.persona_id is None or fila.fecha is None:
            categoria = (
                "ilegible_baja_confianza"
                if fila.confianza_ocr is not None and fila.confianza_ocr < 0.7
                else "sin_resolver"
            )
            await _guardar_diferencia(
                db,
                lote_id=fila.lote_id,
                categoria=categoria,
                fila=fila,
                fecha=fila.fecha,
                tipo_evento=fila.tipo_evento,
            )
            continue
        if not inicio <= fila.fecha <= fin:
            await _guardar_diferencia(
                db,
                lote_id=fila.lote_id,
                categoria="fuera_de_periodo",
                fila=fila,
                persona_id=fila.persona_id,
                fecha=fila.fecha,
                tipo_evento=fila.tipo_evento,
            )
            continue

        clave = (fila.persona_id, fila.fecha, fila.tipo_evento)
        cantidades[clave] = cantidades.get(clave, 0) + 1
        claves_fuente.add(clave)
        if cantidades[clave] > 1:
            await _guardar_diferencia(
                db,
                lote_id=fila.lote_id,
                categoria="duplicado",
                fila=fila,
                persona_id=fila.persona_id,
                fecha=fila.fecha,
                tipo_evento=fila.tipo_evento,
            )
        if clave not in programa:
            await _guardar_diferencia(
                db,
                lote_id=fila.lote_id,
                categoria="faltante",
                fila=fila,
                persona_id=fila.persona_id,
                fecha=fila.fecha,
                tipo_evento=fila.tipo_evento,
            )
        persona = personas.get(fila.persona_id)
        if persona is not None and fila.dni_fuente and fila.dni_fuente != persona.dni:
            await _guardar_diferencia(
                db,
                lote_id=fila.lote_id,
                categoria="dni_distinto",
                fila=fila,
                persona_id=fila.persona_id,
                fecha=fila.fecha,
                tipo_evento=fila.tipo_evento,
            )
        if persona is not None and fila.genero_fuente and fila.genero_fuente != persona.genero:
            await _guardar_diferencia(
                db,
                lote_id=fila.lote_id,
                categoria="genero_distinto",
                fila=fila,
                persona_id=fila.persona_id,
                fecha=fila.fecha,
                tipo_evento=fila.tipo_evento,
            )

    for persona_id, fecha, tipo_evento in programa - claves_fuente:
        await _guardar_diferencia(
            db,
            lote_id=lotes[0].id,
            categoria="sobrante",
            persona_id=persona_id,
            fecha=fecha,
            tipo_evento=tipo_evento,
        )


def _diferencia_publica(item: DiferenciaConciliacion) -> dict:
    return {
        "id": item.id,
        "fila_fuente_id": item.fila_fuente_id,
        "categoria": item.categoria,
        "persona_id": item.persona_id,
        "fecha": item.fecha,
        "tipo_evento": item.tipo_evento,
        "estado": item.estado,
        "responsable": item.responsable,
        "resuelto_en": item.resuelto_en,
        "motivo": item.motivo,
    }


@router.post("/lotes", status_code=201, dependencies=[Depends(require_admin)])
async def crear_lote(
    pedido: LotePlanillaCreate,
    db: AsyncSession = Depends(get_session),
):
    existente = await db.scalar(
        select(LotePlanilla.id).where(
            LotePlanilla.periodo == pedido.periodo,
            LotePlanilla.fuente == pedido.fuente,
            LotePlanilla.version_fuente == pedido.version_fuente,
        )
    )
    if existente:
        raise HTTPException(status_code=409, detail="Ese lote y versión de fuente ya existen.")
    lote = LotePlanilla(**pedido.model_dump())
    db.add(lote)
    await db.commit()
    await db.refresh(lote)
    return {
        "id": lote.id,
        "periodo": lote.periodo,
        "fuente": lote.fuente,
        "version_fuente": lote.version_fuente,
        "creado_en": lote.creado_en,
    }


@router.get("/lotes", dependencies=[Depends(require_admin)])
async def listar_lotes(db: AsyncSession = Depends(get_session)):
    lotes = (
        await db.execute(select(LotePlanilla).order_by(LotePlanilla.periodo.desc(), LotePlanilla.id))
    ).scalars().all()
    vigentes = {lote.id for lote in _ultimas_versiones(lotes)}
    return [
        {
            "id": lote.id,
            "periodo": lote.periodo,
            "fuente": lote.fuente,
            "version_fuente": lote.version_fuente,
            "version_activa": lote.id in vigentes,
            "creado_en": lote.creado_en,
        }
        for lote in lotes
    ]


@router.post("/lotes/{lote_id}/filas", status_code=201, dependencies=[Depends(require_admin)])
async def crear_filas(
    lote_id: int,
    pedido: FilasPlanillaCreate,
    db: AsyncSession = Depends(get_session),
):
    await _lote_o_404(lote_id, db)
    ubicaciones = [(fila.pagina, fila.fila) for fila in pedido.filas if fila.pagina and fila.fila]
    if len(ubicaciones) != len(set(ubicaciones)):
        raise HTTPException(status_code=400, detail="La carga repite una misma página y fila.")
    filas = [
        FilaPlanilla(lote_id=lote_id, **fila.model_dump(), estado_revision="pendiente")
        for fila in pedido.filas
    ]
    db.add_all(filas)
    await db.commit()
    return {"ok": len(filas), "filas": [fila.id for fila in filas]}


@router.get("/lotes/{lote_id}/filas", dependencies=[Depends(require_admin)])
async def listar_filas(lote_id: int, db: AsyncSession = Depends(get_session)):
    await _lote_o_404(lote_id, db)
    filas = (
        await db.execute(select(FilaPlanilla).where(FilaPlanilla.lote_id == lote_id).order_by(FilaPlanilla.id))
    ).scalars().all()
    return [
        {
            "id": fila.id,
            "pagina": fila.pagina,
            "fila": fila.fila,
            "fecha": fila.fecha,
            "tipo_evento": fila.tipo_evento,
            "texto_original": fila.texto_original,
            "dni_fuente": fila.dni_fuente,
            "genero_fuente": fila.genero_fuente,
            "persona_id": fila.persona_id,
            "confianza_ocr": fila.confianza_ocr,
            "estado_revision": fila.estado_revision,
            "revisado_por": fila.revisado_por,
            "revisado_en": fila.revisado_en,
            "motivo_revision": fila.motivo_revision,
        }
        for fila in filas
    ]


@router.patch("/filas/{fila_id}/revision", dependencies=[Depends(require_admin)])
async def revisar_fila(
    fila_id: int,
    pedido: FilaPlanillaReview,
    usuario: dict = Depends(require_admin),
    db: AsyncSession = Depends(get_session),
):
    fila = await db.get(FilaPlanilla, fila_id)
    if fila is None:
        raise HTTPException(status_code=404, detail="No se encontró la fila fuente.")
    if pedido.estado_revision == "confirmado":
        if pedido.persona_id is None or pedido.fecha is None:
            raise HTTPException(status_code=400, detail="Confirmar requiere persona y fecha verificadas.")
        if await db.get(Persona, pedido.persona_id) is None:
            raise HTTPException(status_code=404, detail="No se encontró la persona indicada.")
    fila.estado_revision = pedido.estado_revision
    fila.persona_id = pedido.persona_id
    fila.fecha = pedido.fecha
    fila.revisado_por = usuario["username"]
    fila.revisado_en = _ahora_utc()
    fila.motivo_revision = pedido.motivo_revision
    db.add(
        HistorialFilaPlanilla(
            fila_id=fila.id,
            estado_revision=fila.estado_revision,
            persona_id=fila.persona_id,
            fecha=fila.fecha,
            revisado_por=fila.revisado_por,
            revisado_en=fila.revisado_en,
            registrado_en=fila.revisado_en,
            motivo_revision=fila.motivo_revision,
        )
    )
    await db.commit()
    return {"id": fila.id, "estado_revision": fila.estado_revision}


@router.get("/filas/{fila_id}/historial", dependencies=[Depends(require_admin)])
async def historial_fila(fila_id: int, db: AsyncSession = Depends(get_session)):
    if await db.get(FilaPlanilla, fila_id) is None:
        raise HTTPException(status_code=404, detail="No se encontró la fila fuente.")
    historial = (
        await db.execute(
            select(HistorialFilaPlanilla)
            .where(HistorialFilaPlanilla.fila_id == fila_id)
            .order_by(HistorialFilaPlanilla.id)
        )
    ).scalars().all()
    return [
        {
            "estado_revision": item.estado_revision,
            "persona_id": item.persona_id,
            "fecha": item.fecha,
            "revisado_por": item.revisado_por,
            "revisado_en": item.revisado_en,
            "motivo_revision": item.motivo_revision,
        }
        for item in historial
    ]


@router.post("/lotes/{lote_id}/comparar", dependencies=[Depends(require_admin)])
async def comparar_lote(lote_id: int, db: AsyncSession = Depends(get_session)):
    lote = await _lote_o_404(lote_id, db)
    lotes_mes = (
        await db.execute(
            select(LotePlanilla)
            .where(LotePlanilla.periodo == lote.periodo)
            .order_by(LotePlanilla.id)
        )
    ).scalars().all()
    lotes_activos = _ultimas_versiones(lotes_mes)
    if lote_id not in {item.id for item in lotes_activos}:
        raise HTTPException(status_code=409, detail="Esta versión fue reemplazada por otra más reciente.")
    await _conciliar_lotes(lotes_activos, db)
    await db.commit()
    diferencias = (
        await db.execute(
            select(DiferenciaConciliacion)
            .where(DiferenciaConciliacion.lote_id.in_([item.id for item in lotes_activos]))
            .order_by(DiferenciaConciliacion.id)
        )
    ).scalars().all()
    return {"lote_id": lote_id, "diferencias": [_diferencia_publica(d) for d in diferencias]}


@router.patch("/diferencias/{diferencia_id}", dependencies=[Depends(require_admin)])
async def revisar_diferencia(
    diferencia_id: int,
    pedido: DiferenciaReview,
    usuario: dict = Depends(require_admin),
    db: AsyncSession = Depends(get_session),
):
    diferencia = await db.get(DiferenciaConciliacion, diferencia_id)
    if diferencia is None:
        raise HTTPException(status_code=404, detail="No se encontró la diferencia.")
    ahora = _ahora_utc()
    diferencia.estado = pedido.estado
    if pedido.categoria is not None:
        diferencia.categoria = pedido.categoria
    diferencia.responsable = usuario["username"]
    diferencia.resuelto_en = ahora if pedido.estado != "pendiente" else None
    diferencia.motivo = pedido.motivo
    db.add(
        HistorialDiferencia(
            diferencia_id=diferencia.id,
            categoria=diferencia.categoria,
            estado=pedido.estado,
            responsable=usuario["username"],
            registrado_en=ahora,
            motivo=pedido.motivo,
        )
    )
    await db.commit()
    return _diferencia_publica(diferencia)


@router.post("/cierres", status_code=201, dependencies=[Depends(require_admin)])
async def crear_cierre(
    pedido: CierreMensualCreate,
    usuario: dict = Depends(require_admin),
    db: AsyncSession = Depends(get_session),
):
    inicio, fin = _rango_mes(pedido.periodo)
    lotes_cargados = (
        await db.execute(select(LotePlanilla).where(LotePlanilla.periodo == inicio).order_by(LotePlanilla.id))
    ).scalars().all()
    if not lotes_cargados:
        raise HTTPException(status_code=409, detail="Cargá al menos una fuente antes de cerrar el mes.")
    lotes = _ultimas_versiones(lotes_cargados)
    lote_ids = [lote.id for lote in lotes]
    fuentes_faltantes = dict(pedido.fuentes_faltantes)
    if inicio in _MESES_SIN_FUENTE_PPAA:
        hay_ppaa = await db.scalar(
            select(func.count()).select_from(FilaPlanilla).where(
                FilaPlanilla.lote_id.in_(lote_ids), FilaPlanilla.tipo_evento == "PPAA"
            )
        )
        if not hay_ppaa:
            fuentes_faltantes.setdefault(
                "PPAA",
                "La fuente histórica no contiene columna PPAA; no se imputaron atenciones.",
            )
    lote_referencia = lotes[0]
    for tipo_evento, motivo in fuentes_faltantes.items():
        await _guardar_diferencia(
            db,
            lote_id=lote_referencia.id,
            categoria="fuente_faltante",
            tipo_evento=tipo_evento,
            estado="explicado",
            responsable=usuario["username"],
            motivo=motivo.strip(),
        )
    await _conciliar_lotes(lotes, db)

    filas_pendientes = await db.scalar(
        select(func.count()).select_from(FilaPlanilla).where(
            FilaPlanilla.lote_id.in_(lote_ids), FilaPlanilla.estado_revision == "pendiente"
        )
    ) or 0
    diferencias_pendientes = await db.scalar(
        select(func.count()).select_from(DiferenciaConciliacion).where(
            DiferenciaConciliacion.lote_id.in_(lote_ids), DiferenciaConciliacion.estado == "pendiente"
        )
    ) or 0
    if filas_pendientes or diferencias_pendientes:
        await db.commit()
        raise HTTPException(
            status_code=409,
            detail={
                "message": "El mes conserva evidencia pendiente; resolvela antes de cerrar.",
                "filas_pendientes": filas_pendientes,
                "diferencias_pendientes": diferencias_pendientes,
            },
        )

    parametros_conteo = {
        "incluir_signos": pedido.incluir_signos,
        "incluir_kits": pedido.incluir_kits,
        "incluir_comida": pedido.incluir_comida,
        "incluir_ppaa": pedido.incluir_ppaa,
    }
    resultados = await calcular_conteo_mensual(
        desde=inicio,
        hasta=fin,
        db=db,
        **parametros_conteo,
    )
    fuentes_incluidas = [
        {"id": lote.id, "fuente": lote.fuente, "version": lote.version_fuente}
        for lote in lotes
    ]
    fuente = (
        await db.execute(
            select(
                LotePlanilla.id,
                LotePlanilla.fuente,
                LotePlanilla.version_fuente,
                FilaPlanilla.id,
                FilaPlanilla.pagina,
                FilaPlanilla.fila,
                FilaPlanilla.fecha,
                FilaPlanilla.tipo_evento,
                FilaPlanilla.texto_original,
                FilaPlanilla.dni_fuente,
                FilaPlanilla.genero_fuente,
                FilaPlanilla.persona_id,
                FilaPlanilla.estado_revision,
                FilaPlanilla.revisado_por,
                FilaPlanilla.revisado_en,
                FilaPlanilla.motivo_revision,
            )
            .join(FilaPlanilla, FilaPlanilla.lote_id == LotePlanilla.id)
            .where(LotePlanilla.id.in_(lote_ids))
            .order_by(LotePlanilla.id, FilaPlanilla.id)
        )
    ).all()
    lotes_hash = [
        [lote.id, lote.fuente, lote.version_fuente, lote.creado_en.isoformat()]
        for lote in lotes
    ]
    programa = sorted(
        await _eventos_programa(db, inicio, fin),
        key=lambda clave: (clave[0], clave[1], clave[2]),
    )
    diferencias = (
        await db.execute(
            select(
                DiferenciaConciliacion.id,
                DiferenciaConciliacion.huella,
                DiferenciaConciliacion.categoria,
                DiferenciaConciliacion.estado,
                DiferenciaConciliacion.responsable,
                DiferenciaConciliacion.resuelto_en,
                DiferenciaConciliacion.motivo,
            )
            .where(DiferenciaConciliacion.lote_id.in_(lote_ids))
            .order_by(DiferenciaConciliacion.id)
        )
    ).all()
    revisiones_fuente = (
        await db.execute(
            select(
                HistorialFilaPlanilla.id,
                HistorialFilaPlanilla.fila_id,
                HistorialFilaPlanilla.estado_revision,
                HistorialFilaPlanilla.persona_id,
                HistorialFilaPlanilla.fecha,
                HistorialFilaPlanilla.revisado_por,
                HistorialFilaPlanilla.revisado_en,
                HistorialFilaPlanilla.motivo_revision,
            )
            .join(FilaPlanilla, FilaPlanilla.id == HistorialFilaPlanilla.fila_id)
            .where(FilaPlanilla.lote_id.in_(lote_ids))
            .order_by(HistorialFilaPlanilla.id)
        )
    ).all()
    hash_rows = {
        "periodo": inicio.isoformat(),
        "parametros": parametros_conteo,
        "lotes": lotes_hash,
        "resultados": resultados,
        "fuente": [[str(valor) if isinstance(valor, (date, datetime)) else valor for valor in fila] for fila in fuente],
        "programa": [[persona, fecha.isoformat(), tipo] for persona, fecha, tipo in programa],
        "diferencias": [
            [str(valor) if isinstance(valor, (date, datetime)) else valor for valor in fila]
            for fila in diferencias
        ],
        "revisiones_fuente": [
            [str(valor) if isinstance(valor, (date, datetime)) else valor for valor in fila]
            for fila in revisiones_fuente
        ],
    }
    huella_datos = _huella(hash_rows)
    parametros = {**parametros_conteo, "fuentes": fuentes_incluidas}
    version = (await db.scalar(
        select(func.max(CierreMensual.version)).where(CierreMensual.periodo == inicio)
    ) or 0) + 1
    cierre = CierreMensual(
        periodo=inicio,
        version=version,
        parametros=parametros,
        resultados=resultados,
        diferencias_pendientes=0,
        huella_datos=huella_datos,
        cerrado_por=usuario["username"],
    )
    db.add(cierre)
    await db.commit()
    await db.refresh(cierre)
    return {
        "id": cierre.id,
        "periodo": cierre.periodo,
        "version": cierre.version,
        "parametros": cierre.parametros,
        "fuentes": fuentes_incluidas,
        "resultados": cierre.resultados,
        "diferencias_pendientes": cierre.diferencias_pendientes,
        "huella_datos": cierre.huella_datos,
        "cerrado_por": cierre.cerrado_por,
        "cerrado_en": cierre.cerrado_en,
    }


@router.get("/cierres", dependencies=[Depends(require_admin)])
async def listar_cierres(periodo: date | None = None, db: AsyncSession = Depends(get_session)):
    query = select(CierreMensual).order_by(CierreMensual.periodo.desc(), CierreMensual.version.desc())
    if periodo:
        if periodo.day != 1:
            raise HTTPException(status_code=400, detail="El período debe ser el primer día del mes.")
        query = query.where(CierreMensual.periodo == periodo)
    cierres = (await db.execute(query)).scalars().all()
    return [
        {
            "id": cierre.id,
            "periodo": cierre.periodo,
            "version": cierre.version,
            "fuentes": cierre.parametros.get("fuentes", []),
            "resultados": cierre.resultados,
            "diferencias_pendientes": cierre.diferencias_pendientes,
            "huella_datos": cierre.huella_datos,
            "cerrado_por": cierre.cerrado_por,
            "cerrado_en": cierre.cerrado_en,
        }
        for cierre in cierres
    ]
