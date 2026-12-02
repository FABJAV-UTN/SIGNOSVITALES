from datetime import date, datetime, timezone
from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Column,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    Time,
    UniqueConstraint,
)
from sqlalchemy.orm import relationship

from .database import Base


def _utcnow_naive():
    return datetime.now(timezone.utc).replace(tzinfo=None)


class Persona(Base):
    __tablename__ = "personas"

    id = Column(Integer, primary_key=True, index=True)
    nombre = Column(String(120), nullable=False)
    apellido = Column(String(120), nullable=False)
    # Opcional: muchas personas llegan sin DNI. SQLite permite varios NULL en una columna UNIQUE.
    dni = Column(String(12), unique=True, nullable=True, index=True)
    fecha_nacimiento = Column(Date, nullable=True)
    genero = Column(String(40), nullable=True)
    situacion_de_calle = Column(Boolean, default=False, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    registros = relationship("RegistroSignosVitales", back_populates="persona", cascade="all, delete-orphan")
    kits = relationship("Kit", back_populates="persona", cascade="all, delete-orphan")
    comidas = relationship("Comida", back_populates="persona", cascade="all, delete-orphan")
    atenciones_ppaa = relationship("AtencionPPAA", back_populates="persona", cascade="all, delete-orphan")

class Operativo(Base):
    __tablename__ = "operativos"

    id = Column(Integer, primary_key=True, index=True)
    lugar = Column(String(180), nullable=False, default="Museo Ferroviario")
    dia_semana = Column(String(50), nullable=False, default="Jueves")
    hora = Column(Time, nullable=False)
    activo = Column(Boolean, nullable=False, default=True)

    registros = relationship("RegistroSignosVitales", back_populates="operativo")

class RegistroSignosVitales(Base):
    __tablename__ = "registro_signos_vitales"

    id = Column(Integer, primary_key=True, index=True)
    persona_id = Column(Integer, ForeignKey("personas.id"), nullable=False)
    operativo_id = Column(Integer, ForeignKey("operativos.id"), nullable=False)
    fecha = Column(Date, nullable=False, default=date.today)
    hora = Column(Time, nullable=False, default=lambda: datetime.now().time().replace(microsecond=0))
    presion_arterial = Column(String(16), nullable=True)
    frecuencia_cardiaca = Column(Integer, nullable=True)
    oxigenacion_sangre = Column(Float, nullable=True)

    persona = relationship("Persona", back_populates="registros")
    operativo = relationship("Operativo", back_populates="registros")

class Kit(Base):
    __tablename__ = "kits"

    id = Column(Integer, primary_key=True, index=True)
    persona_id = Column(Integer, ForeignKey("personas.id"), nullable=False)
    tipo = Column(String(16), nullable=False)
    fecha_entrega = Column(Date, nullable=False, default=date.today)

    persona = relationship("Persona", back_populates="kits")

class Comida(Base):
    """Asistencia con comida/alimento por persona y fecha.
    Por defecto se genera automáticamente en jornadas que no son jueves, y puede editarse a mano."""
    __tablename__ = "comidas"
    __table_args__ = (UniqueConstraint("persona_id", "fecha", name="uq_comidas_persona_fecha"),)

    id = Column(Integer, primary_key=True, index=True)
    persona_id = Column(Integer, ForeignKey("personas.id", ondelete="CASCADE"), nullable=False)
    fecha = Column(Date, nullable=False, default=date.today)

    persona = relationship("Persona", back_populates="comidas")


class AtencionPPAA(Base):
    """Atención de salud (PPAA: primeros auxilios / puesto sanitario) por persona y fecha.

    Es distinta de los signos vitales y de los kits: una curación o control puede
    registrarse sin que se hayan tomado la presión, la frecuencia ni la oxigenación.
    `detalle` guarda el motivo/atención realizada y `lugar` el puesto o equipo.
    """
    __tablename__ = "atenciones_ppaa"
    __table_args__ = (UniqueConstraint("persona_id", "fecha", name="uq_ppaas_persona_fecha"),)

    id = Column(Integer, primary_key=True, index=True)
    persona_id = Column(Integer, ForeignKey("personas.id", ondelete="CASCADE"), nullable=False)
    fecha = Column(Date, nullable=False, default=date.today)
    detalle = Column(String(300), nullable=True)
    lugar = Column(String(180), nullable=True)

    persona = relationship("Persona", back_populates="atenciones_ppaa")

class PersonasDistintas(Base):
    """Pares de personas que alguien marcó como "no son la misma persona" en la pantalla de
    repetidas, para no volver a proponerlas juntas. Se guarda siempre con persona_a_id < persona_b_id."""
    __tablename__ = "personas_distintas"

    persona_a_id = Column(Integer, ForeignKey("personas.id", ondelete="CASCADE"), primary_key=True)
    persona_b_id = Column(Integer, ForeignKey("personas.id", ondelete="CASCADE"), primary_key=True)


class LotePlanilla(Base):
    __tablename__ = "lotes_planilla"
    __table_args__ = (
        UniqueConstraint("periodo", "fuente", "version_fuente", name="uq_lote_periodo_fuente_version"),
    )

    id = Column(Integer, primary_key=True, index=True)
    periodo = Column(Date, nullable=False)
    fuente = Column(String(255), nullable=False)
    version_fuente = Column(String(80), nullable=False)
    creado_en = Column(DateTime, default=_utcnow_naive, nullable=False)

    filas = relationship("FilaPlanilla", back_populates="lote", cascade="all, delete-orphan")
    diferencias = relationship("DiferenciaConciliacion", back_populates="lote", cascade="all, delete-orphan")


class FilaPlanilla(Base):
    __tablename__ = "filas_planilla"
    __table_args__ = (
        UniqueConstraint("lote_id", "pagina", "fila", name="uq_fila_planilla_origen"),
        CheckConstraint(
            "tipo_evento IN ('SIGNOS', 'ABRIGO', 'HIGIENE', 'COMIDA', 'PPAA')",
            name="ck_fila_planilla_tipo_evento",
        ),
        CheckConstraint(
            "estado_revision IN ('pendiente', 'confirmado', 'descartado')",
            name="ck_fila_planilla_estado_revision",
        ),
        CheckConstraint(
            "confianza_ocr IS NULL OR (confianza_ocr >= 0 AND confianza_ocr <= 1)",
            name="ck_fila_planilla_confianza",
        ),
    )

    id = Column(Integer, primary_key=True, index=True)
    lote_id = Column(Integer, ForeignKey("lotes_planilla.id", ondelete="CASCADE"), nullable=False, index=True)
    pagina = Column(Integer, nullable=True)
    fila = Column(Integer, nullable=True)
    fecha = Column(Date, nullable=True)
    tipo_evento = Column(String(20), nullable=False)
    texto_original = Column(Text, nullable=True)
    dni_fuente = Column(String(12), nullable=True)
    genero_fuente = Column(String(40), nullable=True)
    persona_id = Column(Integer, ForeignKey("personas.id", ondelete="SET NULL"), nullable=True, index=True)
    confianza_ocr = Column(Float, nullable=True)
    estado_revision = Column(String(20), default="pendiente", nullable=False)
    revisado_por = Column(String(120), nullable=True)
    revisado_en = Column(DateTime, nullable=True)
    motivo_revision = Column(Text, nullable=True)

    lote = relationship("LotePlanilla", back_populates="filas")
    persona = relationship("Persona")
    historial_revision = relationship(
        "HistorialFilaPlanilla", back_populates="fila", cascade="all, delete-orphan"
    )


class HistorialFilaPlanilla(Base):
    __tablename__ = "historial_filas_planilla"
    __table_args__ = (
        CheckConstraint(
            "estado_revision IN ('pendiente', 'confirmado', 'descartado')",
            name="ck_historial_fila_estado_revision",
        ),
    )

    id = Column(Integer, primary_key=True, index=True)
    fila_id = Column(Integer, ForeignKey("filas_planilla.id", ondelete="CASCADE"), nullable=False, index=True)
    estado_revision = Column(String(20), nullable=False)
    persona_id = Column(Integer, ForeignKey("personas.id", ondelete="SET NULL"), nullable=True)
    fecha = Column(Date, nullable=True)
    revisado_por = Column(String(120), nullable=False)
    revisado_en = Column(DateTime, nullable=False)
    registrado_en = Column(DateTime, default=_utcnow_naive, nullable=False)
    motivo_revision = Column(Text, nullable=True)

    fila = relationship("FilaPlanilla", back_populates="historial_revision")


class DiferenciaConciliacion(Base):
    __tablename__ = "diferencias_conciliacion"
    __table_args__ = (
        UniqueConstraint("lote_id", "huella", name="uq_diferencia_lote_huella"),
        CheckConstraint(
            "categoria IN ('faltante', 'sobrante', 'duplicado', 'nombre_variante', "
            "'dni_distinto', 'genero_distinto', 'fecha_distinta', 'tipo_distinto', "
            "'voluntario_excluido', 'ilegible_baja_confianza', 'sin_resolver', "
            "'fuera_de_periodo', 'fuente_faltante')",
            name="ck_diferencia_categoria",
        ),
        CheckConstraint(
            "estado IN ('pendiente', 'explicado', 'corregido', 'descartado')",
            name="ck_diferencia_estado",
        ),
    )

    id = Column(Integer, primary_key=True, index=True)
    lote_id = Column(Integer, ForeignKey("lotes_planilla.id", ondelete="CASCADE"), nullable=False, index=True)
    fila_fuente_id = Column(Integer, ForeignKey("filas_planilla.id", ondelete="SET NULL"), nullable=True)
    huella = Column(String(64), nullable=False)
    categoria = Column(String(32), nullable=False)
    persona_id = Column(Integer, ForeignKey("personas.id", ondelete="SET NULL"), nullable=True)
    fecha = Column(Date, nullable=True)
    tipo_evento = Column(String(20), nullable=True)
    estado = Column(String(20), default="pendiente", nullable=False)
    responsable = Column(String(120), nullable=True)
    resuelto_en = Column(DateTime, nullable=True)
    motivo = Column(Text, nullable=True)

    lote = relationship("LotePlanilla", back_populates="diferencias")
    historial = relationship("HistorialDiferencia", back_populates="diferencia", cascade="all, delete-orphan")


class HistorialDiferencia(Base):
    __tablename__ = "historial_diferencias"
    __table_args__ = (
        CheckConstraint(
            "categoria IN ('faltante', 'sobrante', 'duplicado', 'nombre_variante', "
            "'dni_distinto', 'genero_distinto', 'fecha_distinta', 'tipo_distinto', "
            "'voluntario_excluido', 'ilegible_baja_confianza', 'sin_resolver', "
            "'fuera_de_periodo', 'fuente_faltante')",
            name="ck_historial_diferencia_categoria",
        ),
        CheckConstraint(
            "estado IN ('pendiente', 'explicado', 'corregido', 'descartado')",
            name="ck_historial_diferencia_estado",
        ),
    )

    id = Column(Integer, primary_key=True, index=True)
    diferencia_id = Column(
        Integer, ForeignKey("diferencias_conciliacion.id", ondelete="CASCADE"), nullable=False, index=True
    )
    categoria = Column(String(32), nullable=False)
    estado = Column(String(20), nullable=False)
    responsable = Column(String(120), nullable=False)
    registrado_en = Column(DateTime, default=_utcnow_naive, nullable=False)
    motivo = Column(Text, nullable=True)

    diferencia = relationship("DiferenciaConciliacion", back_populates="historial")


class CierreMensual(Base):
    __tablename__ = "cierres_mensuales"
    __table_args__ = (
        UniqueConstraint("periodo", "version", name="uq_cierre_periodo_version"),
        CheckConstraint("version > 0", name="ck_cierre_version_positiva"),
    )

    id = Column(Integer, primary_key=True, index=True)
    periodo = Column(Date, nullable=False)
    version = Column(Integer, nullable=False)
    parametros = Column(JSON, nullable=False)
    resultados = Column(JSON, nullable=False)
    diferencias_pendientes = Column(Integer, nullable=False)
    huella_datos = Column(String(64), nullable=False)
    creado_en = Column(DateTime, default=_utcnow_naive, nullable=False)
    cerrado_por = Column(String(120), nullable=False)
    cerrado_en = Column(DateTime, default=_utcnow_naive, nullable=False)
