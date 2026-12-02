"""Tablas de trazabilidad y conciliación mensual.

Revision ID: 0002_conciliacion
Revises: 0001_initial
"""

from alembic import op
import sqlalchemy as sa

revision = "0002_conciliacion"
down_revision = "0001_initial"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "lotes_planilla",
        sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
        sa.Column("periodo", sa.Date(), nullable=False),
        sa.Column("fuente", sa.String(length=255), nullable=False),
        sa.Column("version_fuente", sa.String(length=80), nullable=False),
        sa.Column("creado_en", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("periodo", "fuente", "version_fuente", name="uq_lote_periodo_fuente_version"),
    )
    op.create_table(
        "filas_planilla",
        sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
        sa.Column("lote_id", sa.Integer(), sa.ForeignKey("lotes_planilla.id", ondelete="CASCADE"), nullable=False),
        sa.Column("pagina", sa.Integer(), nullable=True),
        sa.Column("fila", sa.Integer(), nullable=True),
        sa.Column("fecha", sa.Date(), nullable=True),
        sa.Column("tipo_evento", sa.String(length=20), nullable=False),
        sa.Column("texto_original", sa.Text(), nullable=True),
        sa.Column("dni_fuente", sa.String(length=12), nullable=True),
        sa.Column("genero_fuente", sa.String(length=40), nullable=True),
        sa.Column("persona_id", sa.Integer(), sa.ForeignKey("personas.id", ondelete="SET NULL"), nullable=True),
        sa.Column("confianza_ocr", sa.Float(), nullable=True),
        sa.Column("estado_revision", sa.String(length=20), nullable=False),
        sa.Column("revisado_por", sa.String(length=120), nullable=True),
        sa.Column("revisado_en", sa.DateTime(), nullable=True),
        sa.Column("motivo_revision", sa.Text(), nullable=True),
        sa.CheckConstraint(
            "tipo_evento IN ('SIGNOS', 'ABRIGO', 'HIGIENE', 'COMIDA', 'PPAA')",
            name="ck_fila_planilla_tipo_evento",
        ),
        sa.CheckConstraint(
            "estado_revision IN ('pendiente', 'confirmado', 'descartado')",
            name="ck_fila_planilla_estado_revision",
        ),
        sa.CheckConstraint(
            "confianza_ocr IS NULL OR (confianza_ocr >= 0 AND confianza_ocr <= 1)",
            name="ck_fila_planilla_confianza",
        ),
        sa.UniqueConstraint("lote_id", "pagina", "fila", name="uq_fila_planilla_origen"),
    )
    op.create_table(
        "historial_filas_planilla",
        sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
        sa.Column(
            "fila_id",
            sa.Integer(),
            sa.ForeignKey("filas_planilla.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("estado_revision", sa.String(length=20), nullable=False),
        sa.Column("persona_id", sa.Integer(), sa.ForeignKey("personas.id", ondelete="SET NULL"), nullable=True),
        sa.Column("fecha", sa.Date(), nullable=True),
        sa.Column("revisado_por", sa.String(length=120), nullable=False),
        sa.Column("revisado_en", sa.DateTime(), nullable=False),
        sa.Column("registrado_en", sa.DateTime(), nullable=False),
        sa.Column("motivo_revision", sa.Text(), nullable=True),
        sa.CheckConstraint(
            "estado_revision IN ('pendiente', 'confirmado', 'descartado')",
            name="ck_historial_fila_estado_revision",
        ),
    )
    op.create_table(
        "diferencias_conciliacion",
        sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
        sa.Column("lote_id", sa.Integer(), sa.ForeignKey("lotes_planilla.id", ondelete="CASCADE"), nullable=False),
        sa.Column("fila_fuente_id", sa.Integer(), sa.ForeignKey("filas_planilla.id", ondelete="SET NULL"), nullable=True),
        sa.Column("huella", sa.String(length=64), nullable=False),
        sa.Column("categoria", sa.String(length=32), nullable=False),
        sa.Column("persona_id", sa.Integer(), sa.ForeignKey("personas.id", ondelete="SET NULL"), nullable=True),
        sa.Column("fecha", sa.Date(), nullable=True),
        sa.Column("tipo_evento", sa.String(length=20), nullable=True),
        sa.Column("estado", sa.String(length=20), nullable=False),
        sa.Column("responsable", sa.String(length=120), nullable=True),
        sa.Column("resuelto_en", sa.DateTime(), nullable=True),
        sa.Column("motivo", sa.Text(), nullable=True),
        sa.CheckConstraint(
            "categoria IN ('faltante', 'sobrante', 'duplicado', 'nombre_variante', "
            "'dni_distinto', 'genero_distinto', 'fecha_distinta', 'tipo_distinto', "
            "'voluntario_excluido', 'ilegible_baja_confianza', 'sin_resolver', "
            "'fuera_de_periodo', 'fuente_faltante')",
            name="ck_diferencia_categoria",
        ),
        sa.CheckConstraint(
            "estado IN ('pendiente', 'explicado', 'corregido', 'descartado')",
            name="ck_diferencia_estado",
        ),
        sa.UniqueConstraint("lote_id", "huella", name="uq_diferencia_lote_huella"),
    )
    op.create_table(
        "cierres_mensuales",
        sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
        sa.Column("periodo", sa.Date(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("parametros", sa.JSON(), nullable=False),
        sa.Column("resultados", sa.JSON(), nullable=False),
        sa.Column("diferencias_pendientes", sa.Integer(), nullable=False),
        sa.Column("huella_datos", sa.String(length=64), nullable=False),
        sa.Column("creado_en", sa.DateTime(), nullable=False),
        sa.Column("cerrado_por", sa.String(length=120), nullable=False),
        sa.Column("cerrado_en", sa.DateTime(), nullable=False),
        sa.CheckConstraint("version > 0", name="ck_cierre_version_positiva"),
        sa.UniqueConstraint("periodo", "version", name="uq_cierre_periodo_version"),
    )
    op.create_table(
        "historial_diferencias",
        sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
        sa.Column(
            "diferencia_id",
            sa.Integer(),
            sa.ForeignKey("diferencias_conciliacion.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("categoria", sa.String(length=32), nullable=False),
        sa.Column("estado", sa.String(length=20), nullable=False),
        sa.Column("responsable", sa.String(length=120), nullable=False),
        sa.Column("registrado_en", sa.DateTime(), nullable=False),
        sa.Column("motivo", sa.Text(), nullable=True),
        sa.CheckConstraint(
            "categoria IN ('faltante', 'sobrante', 'duplicado', 'nombre_variante', "
            "'dni_distinto', 'genero_distinto', 'fecha_distinta', 'tipo_distinto', "
            "'voluntario_excluido', 'ilegible_baja_confianza', 'sin_resolver', "
            "'fuera_de_periodo', 'fuente_faltante')",
            name="ck_historial_diferencia_categoria",
        ),
        sa.CheckConstraint(
            "estado IN ('pendiente', 'explicado', 'corregido', 'descartado')",
            name="ck_historial_diferencia_estado",
        ),
    )
    for table in (
        "lotes_planilla",
        "filas_planilla",
        "historial_filas_planilla",
        "diferencias_conciliacion",
        "cierres_mensuales",
        "historial_diferencias",
    ):
        op.create_index(f"ix_{table}_id", table, ["id"])
    op.create_index("ix_filas_planilla_lote_id", "filas_planilla", ["lote_id"])
    op.create_index("ix_filas_planilla_persona_id", "filas_planilla", ["persona_id"])
    op.create_index("ix_historial_filas_planilla_fila_id", "historial_filas_planilla", ["fila_id"])
    op.create_index("ix_diferencias_conciliacion_lote_id", "diferencias_conciliacion", ["lote_id"])
    op.create_index("ix_historial_diferencias_diferencia_id", "historial_diferencias", ["diferencia_id"])


def downgrade() -> None:
    op.drop_index("ix_historial_diferencias_diferencia_id", table_name="historial_diferencias")
    op.drop_index("ix_historial_filas_planilla_fila_id", table_name="historial_filas_planilla")
    op.drop_index("ix_diferencias_conciliacion_lote_id", table_name="diferencias_conciliacion")
    op.drop_index("ix_filas_planilla_persona_id", table_name="filas_planilla")
    op.drop_index("ix_filas_planilla_lote_id", table_name="filas_planilla")
    for table in (
        "historial_diferencias",
        "cierres_mensuales",
        "diferencias_conciliacion",
        "filas_planilla",
        "lotes_planilla",
    ):
        op.drop_index(f"ix_{table}_id", table_name=table)
    op.drop_table("historial_diferencias")
    op.drop_table("historial_filas_planilla")
    op.drop_table("cierres_mensuales")
    op.drop_table("diferencias_conciliacion")
    op.drop_table("filas_planilla")
    op.drop_table("lotes_planilla")
