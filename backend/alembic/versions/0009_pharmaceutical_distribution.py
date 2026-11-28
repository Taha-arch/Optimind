"""Add pharmaceutical distribution offers, lot trace fields, and delivery history.

Revision ID: 0009_pharmaceutical_distribution
Revises: 0008_optimization_strategies
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0009_pharmaceutical_distribution"
down_revision: Union[str, Sequence[str], None] = "0008_optimization_strategies"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "supplier_product_offers",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("supplier_id", sa.Integer(), nullable=False),
        sa.Column("product_id", sa.Integer(), nullable=False),
        sa.Column("unit_purchase_price", sa.Float(), nullable=False),
        sa.Column("lead_time_days", sa.Integer(), nullable=False),
        sa.Column("minimum_order_quantity", sa.Float(), nullable=False),
        sa.Column("maximum_available_quantity", sa.Float(), nullable=False),
        sa.Column("order_multiple", sa.Float(), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False),
        sa.Column("is_simulated", sa.Boolean(), nullable=False),
        sa.Column("data_source", sa.String(length=100), nullable=False),
        sa.ForeignKeyConstraint(["supplier_id"], ["suppliers.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["product_id"], ["products.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("supplier_id", "product_id", name="uq_supplier_product_offer"),
    )
    op.create_table(
        "supplier_delivery_history",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("delivery_code", sa.String(length=32), nullable=False),
        sa.Column("supplier_id", sa.Integer(), nullable=False),
        sa.Column("product_id", sa.Integer(), nullable=True),
        sa.Column("raw_material_id", sa.Integer(), nullable=True),
        sa.Column("ordered_quantity", sa.Float(), nullable=False),
        sa.Column("confirmed_quantity", sa.Float(), nullable=False),
        sa.Column("ordered_date", sa.Date(), nullable=False),
        sa.Column("expected_delivery_date", sa.Date(), nullable=False),
        sa.Column("actual_delivery_date", sa.Date(), nullable=True),
        sa.Column("delivery_status", sa.String(length=16), nullable=False),
        sa.Column("delay_days", sa.Integer(), nullable=False),
        sa.Column("is_simulated", sa.Boolean(), nullable=False),
        sa.Column("data_source", sa.String(length=100), nullable=False),
        sa.ForeignKeyConstraint(["supplier_id"], ["suppliers.id"]),
        sa.ForeignKeyConstraint(["product_id"], ["products.id"]),
        sa.ForeignKeyConstraint(["raw_material_id"], ["raw_materials.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("delivery_code"),
    )
    op.create_index(
        op.f("ix_supplier_delivery_history_delivery_code"),
        "supplier_delivery_history",
        ["delivery_code"],
        unique=True,
    )
    op.add_column("inventory_batches", sa.Column("production_date", sa.Date(), nullable=True))
    op.add_column("inventory_batches", sa.Column("initial_quantity", sa.Float(), nullable=True))
    op.add_column(
        "inventory_batches",
        sa.Column("reserved_quantity", sa.Float(), nullable=False, server_default="0"),
    )
    op.add_column(
        "purchase_orders",
        sa.Column("confirmed_quantity", sa.Float(), nullable=False, server_default="0"),
    )
    op.execute("UPDATE inventory_batches SET initial_quantity = quantity")
    op.execute("UPDATE purchase_orders SET confirmed_quantity = quantity")
    bind = op.get_bind()
    if bind.dialect.name != "sqlite":
        op.alter_column("inventory_batches", "reserved_quantity", server_default=None)
        op.alter_column("purchase_orders", "confirmed_quantity", server_default=None)


def downgrade() -> None:
    op.drop_column("purchase_orders", "confirmed_quantity")
    op.drop_column("inventory_batches", "reserved_quantity")
    op.drop_column("inventory_batches", "initial_quantity")
    op.drop_column("inventory_batches", "production_date")
    op.drop_index(
        op.f("ix_supplier_delivery_history_delivery_code"),
        table_name="supplier_delivery_history",
    )
    op.drop_table("supplier_delivery_history")
    op.drop_table("supplier_product_offers")
