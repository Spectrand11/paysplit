"""enforce beneficiary bank codes and active uniqueness

Revision ID: 4fb61d95e656
Revises: 9d7205cfd173
Create Date: 2026-12-09 14:23:12.416494

"""
from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa


revision: str = '4fb61d95e656'
down_revision: str | Sequence[str] | None = '9d7205cfd173'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_constraint(
        op.f('ck_beneficiaries_bank_code_not_empty'),
        'beneficiaries',
        type_='check',
    )
    op.create_check_constraint(
        op.f('ck_beneficiaries_bank_code_valid'),
        'beneficiaries',
        "bank_code ~ '^[A-Z0-9][A-Z0-9_-]{0,31}$'",
    )
    op.create_index(
        'uq_beneficiaries_active_user_bank_account',
        'beneficiaries',
        ['user_id', 'bank_code', 'account_number'],
        unique=True,
        postgresql_where=sa.text('is_active'),
    )


def downgrade() -> None:
    op.drop_index(
        'uq_beneficiaries_active_user_bank_account',
        table_name='beneficiaries',
        postgresql_where=sa.text('is_active'),
    )
    op.drop_constraint(
        op.f('ck_beneficiaries_bank_code_valid'),
        'beneficiaries',
        type_='check',
    )
    op.create_check_constraint(
        op.f('ck_beneficiaries_bank_code_not_empty'),
        'beneficiaries',
        "btrim(bank_code) <> ''",
    )
