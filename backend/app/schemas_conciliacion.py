from datetime import date
from typing import Literal

from pydantic import BaseModel, Field, model_validator

TipoEvento = Literal["SIGNOS", "ABRIGO", "HIGIENE", "COMIDA", "PPAA"]
EstadoRevision = Literal["pendiente", "confirmado", "descartado"]
EstadoDiferencia = Literal["pendiente", "explicado", "corregido", "descartado"]
CategoriaDiferencia = Literal[
    "faltante",
    "sobrante",
    "duplicado",
    "nombre_variante",
    "dni_distinto",
    "genero_distinto",
    "fecha_distinta",
    "tipo_distinto",
    "voluntario_excluido",
    "ilegible_baja_confianza",
    "sin_resolver",
    "fuera_de_periodo",
    "fuente_faltante",
]


class LotePlanillaCreate(BaseModel):
    periodo: date
    fuente: str = Field(min_length=1, max_length=255)
    version_fuente: str = Field(min_length=1, max_length=80)

    @model_validator(mode="after")
    def mes_inicial(self):
        if self.periodo.day != 1:
            raise ValueError("El período debe ser el primer día del mes.")
        return self


class FilaPlanillaCreate(BaseModel):
    pagina: int | None = Field(default=None, ge=1)
    fila: int | None = Field(default=None, ge=1)
    fecha: date | None = None
    tipo_evento: TipoEvento
    texto_original: str | None = None
    dni_fuente: str | None = Field(default=None, max_length=12)
    genero_fuente: str | None = Field(default=None, max_length=40)
    persona_id: int | None = Field(default=None, gt=0)
    confianza_ocr: float | None = Field(default=None, ge=0, le=1)


class FilasPlanillaCreate(BaseModel):
    filas: list[FilaPlanillaCreate] = Field(min_length=1, max_length=2000)


class FilaPlanillaReview(BaseModel):
    estado_revision: EstadoRevision
    persona_id: int | None = Field(default=None, gt=0)
    fecha: date | None = None
    motivo_revision: str | None = Field(default=None, max_length=2000)

    @model_validator(mode="after")
    def motivo_obligatorio_al_descartar(self):
        if self.estado_revision == "descartado" and not (self.motivo_revision or "").strip():
            raise ValueError("Descartar una fila requiere un motivo explícito.")
        return self


class DiferenciaReview(BaseModel):
    estado: EstadoDiferencia
    categoria: CategoriaDiferencia | None = None
    motivo: str | None = Field(default=None, max_length=2000)

    @model_validator(mode="after")
    def motivo_obligatorio_para_cierre(self):
        if self.estado != "pendiente" and not (self.motivo or "").strip():
            raise ValueError("La resolución requiere un motivo.")
        return self


class CierreMensualCreate(BaseModel):
    periodo: date
    incluir_signos: bool = True
    incluir_kits: bool = True
    incluir_comida: bool = True
    incluir_ppaa: bool = True
    fuentes_faltantes: dict[TipoEvento, str] = Field(default_factory=dict)

    @model_validator(mode="after")
    def mes_inicial_y_motivos(self):
        if self.periodo.day != 1:
            raise ValueError("El período debe ser el primer día del mes.")
        if any(not motivo.strip() for motivo in self.fuentes_faltantes.values()):
            raise ValueError("Cada fuente faltante requiere un motivo.")
        return self
