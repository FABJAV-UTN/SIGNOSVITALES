"""Staging, revisión y auditoría del flujo OCR local.

Revision ID: 0003_ocr_ingestion
Revises: 0002_conciliacion
"""

from alembic import op
import sqlalchemy as sa

revision = "0003_ocr_ingestion"
down_revision = "0002_conciliacion"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "ocr_lotes",
        sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
        sa.Column("estado", sa.String(length=20), nullable=False),
        sa.Column("creado_por", sa.String(length=120), nullable=False),
        sa.Column("creado_en", sa.DateTime(), nullable=False),
        sa.Column("confirmado_por", sa.String(length=120), nullable=True),
        sa.Column("confirmado_en", sa.DateTime(), nullable=True),
        sa.Column("resultado_confirmacion", sa.JSON(), nullable=True),
    )
    op.create_table(
        "ocr_documentos",
        sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
        sa.Column(
            "lote_id",
            sa.Integer(),
            sa.ForeignKey("ocr_lotes.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("nombre_original", sa.String(length=255), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("nombre_almacenado", sa.String(length=80), nullable=False),
        sa.Column("paginas", sa.Integer(), nullable=False),
        sa.Column("paginas_duplicadas", sa.JSON(), nullable=False),
        sa.Column("advertencias", sa.JSON(), nullable=False),
        sa.UniqueConstraint("nombre_almacenado", name="uq_ocr_documentos_nombre_almacenado"),
    )
    op.create_table(
        "ocr_filas",
        sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
        sa.Column("lote_id", sa.Integer(), sa.ForeignKey("ocr_lotes.id", ondelete="CASCADE"), nullable=False),
        sa.Column(
            "documento_id",
            sa.Integer(),
            sa.ForeignKey("ocr_documentos.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("pagina", sa.Integer(), nullable=False),
        sa.Column("fila", sa.Integer(), nullable=False),
        sa.Column("tipo_evento", sa.String(length=20), nullable=False),
        sa.Column("campos_fuente", sa.JSON(), nullable=False),
        sa.Column("campos_propuestos", sa.JSON(), nullable=False),
        sa.Column("campos_corregidos", sa.JSON(), nullable=False),
        sa.Column("confianza_por_campo", sa.JSON(), nullable=False),
        sa.Column("cajas_por_campo", sa.JSON(), nullable=False),
        sa.Column("caja_fila", sa.JSON(), nullable=False),
        sa.Column("confianza", sa.Float(), nullable=True),
        sa.Column("estado", sa.String(length=20), nullable=False),
        sa.Column("persona_id", sa.Integer(), sa.ForeignKey("personas.id", ondelete="SET NULL"), nullable=True),
        sa.Column("tipo_registro", sa.String(length=20), nullable=True),
        sa.Column("registro_id", sa.Integer(), nullable=True),
        sa.Column("revisado_por", sa.String(length=120), nullable=True),
        sa.Column("revisado_en", sa.DateTime(), nullable=True),
        sa.CheckConstraint("tipo_evento IN ('SIGNOS', 'KIT')", name="ck_ocr_tipo_evento"),
        sa.CheckConstraint(
            "estado IN ('revision', 'confirmado', 'omitido', 'duplicado')",
            name="ck_ocr_fila_estado",
        ),
        sa.CheckConstraint(
            "confianza IS NULL OR (confianza >= 0 AND confianza <= 1)",
            name="ck_ocr_confianza",
        ),
        sa.UniqueConstraint(
            "documento_id",
            "pagina",
            "fila",
            "tipo_evento",
            name="uq_ocr_origen_evento",
        ),
    )
    op.create_table(
        "ocr_auditorias",
        sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
        sa.Column(
            "fila_id",
            sa.Integer(),
            sa.ForeignKey("ocr_filas.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("accion", sa.String(length=40), nullable=False),
        sa.Column("valores_antes", sa.JSON(), nullable=True),
        sa.Column("valores_despues", sa.JSON(), nullable=True),
        sa.Column("realizado_por", sa.String(length=120), nullable=False),
        sa.Column("realizado_en", sa.DateTime(), nullable=False),
    )
    for table in ("ocr_lotes", "ocr_documentos", "ocr_filas", "ocr_auditorias"):
        op.create_index(f"ix_{table}_id", table, ["id"])
    op.create_index("ix_ocr_documentos_lote_id", "ocr_documentos", ["lote_id"])
    op.create_index("ix_ocr_filas_lote_id", "ocr_filas", ["lote_id"])
    op.create_index("ix_ocr_filas_documento_id", "ocr_filas", ["documento_id"])
    op.create_index("ix_ocr_auditorias_fila_id", "ocr_auditorias", ["fila_id"])


def downgrade() -> None:
    op.drop_index("ix_ocr_auditorias_fila_id", table_name="ocr_auditorias")
    op.drop_index("ix_ocr_filas_documento_id", table_name="ocr_filas")
    op.drop_index("ix_ocr_filas_lote_id", table_name="ocr_filas")
    op.drop_index("ix_ocr_documentos_lote_id", table_name="ocr_documentos")
    for table in ("ocr_auditorias", "ocr_filas", "ocr_documentos", "ocr_lotes"):
        op.drop_index(f"ix_{table}_id", table_name=table)
    op.drop_table("ocr_auditorias")
    op.drop_table("ocr_filas")
    op.drop_table("ocr_documentos")
    op.drop_table("ocr_lotes")
