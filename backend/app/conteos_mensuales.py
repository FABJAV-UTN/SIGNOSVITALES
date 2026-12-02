from datetime import date

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .models import AtencionPPAA, Comida, Kit, Persona, RegistroSignosVitales


async def calcular_conteo_mensual(
    desde: date | None = None,
    hasta: date | None = None,
    incluir_signos: bool = True,
    incluir_kits: bool = True,
    incluir_comida: bool = True,
    incluir_ppaa: bool = True,
    db: AsyncSession | None = None,
) -> list[dict]:
    if desde and hasta and desde > hasta:
        raise ValueError("La fecha 'desde' es posterior a 'hasta'.")
    if db is None:
        raise ValueError("Se requiere una sesión de base de datos.")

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
    return {"M": "mujeres", "V": "varones", "No binario": "no_binario"}.get(genero, "sin_dato")
