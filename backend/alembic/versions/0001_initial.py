"""Initial SISVAP schema.

Revision ID: 0001_initial
Revises: 
"""

from alembic import op
import sqlalchemy as sa

revision = "0001_initial"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "personas",
        sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
        sa.Column("nombre", sa.String(length=120), nullable=False),
        sa.Column("apellido", sa.String(length=120), nullable=False),
        sa.Column("dni", sa.String(length=12), nullable=True),
        sa.Column("fecha_nacimiento", sa.Date(), nullable=True),
        sa.Column("genero", sa.String(length=40), nullable=True),
        sa.Column("situacion_de_calle", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_table(
        "operativos",
        sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
        sa.Column("lugar", sa.String(length=180), nullable=False),
        sa.Column("dia_semana", sa.String(length=50), nullable=False),
        sa.Column("hora", sa.Time(), nullable=False),
        sa.Column("activo", sa.Boolean(), nullable=False),
    )
    op.create_table(
        "registro_signos_vitales",
        sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
        sa.Column("persona_id", sa.Integer(), sa.ForeignKey("personas.id"), nullable=False),
        sa.Column("operativo_id", sa.Integer(), sa.ForeignKey("operativos.id"), nullable=False),
        sa.Column("fecha", sa.Date(), nullable=False),
        sa.Column("hora", sa.Time(), nullable=False),
        sa.Column("presion_arterial", sa.String(length=16), nullable=True),
        sa.Column("frecuencia_cardiaca", sa.Integer(), nullable=True),
        sa.Column("oxigenacion_sangre", sa.Float(), nullable=True),
    )
    op.create_table(
        "kits",
        sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
        sa.Column("persona_id", sa.Integer(), sa.ForeignKey("personas.id"), nullable=False),
        sa.Column("tipo", sa.String(length=16), nullable=False),
        sa.Column("fecha_entrega", sa.Date(), nullable=False),
    )
    op.create_table(
        "comidas",
        sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
        sa.Column("persona_id", sa.Integer(), sa.ForeignKey("personas.id", ondelete="CASCADE"), nullable=False),
        sa.Column("fecha", sa.Date(), nullable=False),
        sa.UniqueConstraint("persona_id", "fecha", name="uq_comidas_persona_fecha"),
    )
    op.create_table(
        "atenciones_ppaa",
        sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
        sa.Column("persona_id", sa.Integer(), sa.ForeignKey("personas.id", ondelete="CASCADE"), nullable=False),
        sa.Column("fecha", sa.Date(), nullable=False),
        sa.Column("detalle", sa.String(length=300), nullable=True),
        sa.Column("lugar", sa.String(length=180), nullable=True),
        sa.UniqueConstraint("persona_id", "fecha", name="uq_ppaas_persona_fecha"),
    )
    op.create_table(
        "personas_distintas",
        sa.Column("persona_a_id", sa.Integer(), sa.ForeignKey("personas.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("persona_b_id", sa.Integer(), sa.ForeignKey("personas.id", ondelete="CASCADE"), primary_key=True),
    )
    op.create_table(
        "app_data_migrations",
        sa.Column("name", sa.String(length=120), primary_key=True, nullable=False),
        sa.Column("applied_at", sa.DateTime(), nullable=True, server_default=sa.func.now()),
    )
    for table in (
        "personas",
        "operativos",
        "registro_signos_vitales",
        "kits",
        "comidas",
        "atenciones_ppaa",
    ):
        op.create_index(f"ix_{table}_id", table, ["id"])
    op.create_index("ix_personas_dni", "personas", ["dni"], unique=True)


def downgrade() -> None:
    op.drop_table("app_data_migrations")
    op.drop_table("personas_distintas")
    op.drop_index("ix_personas_dni", table_name="personas")
    for table in (
        "atenciones_ppaa",
        "comidas",
        "kits",
        "registro_signos_vitales",
        "operativos",
        "personas",
    ):
        op.drop_index(f"ix_{table}_id", table_name=table)
    op.drop_table("atenciones_ppaa")
    op.drop_table("comidas")
    op.drop_table("kits")
    op.drop_table("registro_signos_vitales")
    op.drop_table("operativos")
    op.drop_table("personas")
