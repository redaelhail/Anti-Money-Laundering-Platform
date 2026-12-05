"""Add continuous screening tables

Revision ID: add_continuous_screening_tables
Revises: 
Create Date: 2024-01-01 00:00:00.000000

"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision = 'add_continuous_screening_tables'
down_revision = None
branch_labels = None
depends_on = None

def upgrade():
    # Create watchlists table
    op.create_table(
        'watchlists',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('name', sa.String(), nullable=False),
        sa.Column('description', sa.Text(), nullable=True),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('status', sa.Enum('active', 'paused', 'disabled', name='watchliststatus'), nullable=True),
        sa.Column('watchlist_type', sa.Enum('sanctions', 'pep', 'adverse_media', 'custom', name='watchlisttype'), nullable=True),
        sa.Column('check_frequency_hours', sa.Integer(), nullable=True),
        sa.Column('last_checked', sa.DateTime(), nullable=True),
        sa.Column('next_check', sa.DateTime(), nullable=True),
        sa.Column('email_notifications', sa.Boolean(), nullable=True),
        sa.Column('alert_threshold', sa.Integer(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=True),
        sa.Column('updated_at', sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_watchlists_id'), 'watchlists', ['id'], unique=False)

    # Create monitored_entities table
    op.create_table(
        'monitored_entities',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('watchlist_id', sa.Integer(), nullable=False),
        sa.Column('name', sa.String(), nullable=False),
        sa.Column('entity_type', sa.Enum('person', 'organization', 'vessel', 'other', name='entitytype'), nullable=True),
        sa.Column('aliases', sa.JSON(), nullable=True),
        sa.Column('birth_date', sa.String(), nullable=True),
        sa.Column('nationality', sa.String(), nullable=True),
        sa.Column('country', sa.String(), nullable=True),
        sa.Column('passport_number', sa.String(), nullable=True),
        sa.Column('national_id', sa.String(), nullable=True),
        sa.Column('registration_number', sa.String(), nullable=True),
        sa.Column('status', sa.Enum('active', 'paused', 'removed', name='monitoringstatus'), nullable=True),
        sa.Column('exact_match_only', sa.Boolean(), nullable=True),
        sa.Column('minimum_score', sa.Integer(), nullable=True),
        sa.Column('added_at', sa.DateTime(), nullable=True),
        sa.Column('last_checked', sa.DateTime(), nullable=True),
        sa.Column('last_match_score', sa.Integer(), nullable=True),
        sa.Column('total_alerts', sa.Integer(), nullable=True),
        sa.Column('notes', sa.Text(), nullable=True),
        sa.Column('tags', sa.JSON(), nullable=True),
        sa.ForeignKeyConstraint(['watchlist_id'], ['watchlists.id'], ),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_monitored_entities_id'), 'monitored_entities', ['id'], unique=False)

    # Create alerts table
    op.create_table(
        'alerts',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('watchlist_id', sa.Integer(), nullable=False),
        sa.Column('monitored_entity_id', sa.Integer(), nullable=False),
        sa.Column('alert_type', sa.Enum('new_match', 'score_increase', 'status_change', 'data_update', name='alerttype'), nullable=False),
        sa.Column('severity', sa.Enum('low', 'medium', 'high', 'critical', name='alertseverity'), nullable=True),
        sa.Column('status', sa.Enum('new', 'reviewed', 'acknowledged', 'dismissed', 'escalated', name='alertstatus'), nullable=True),
        sa.Column('matched_entity_name', sa.String(), nullable=False),
        sa.Column('match_score', sa.Float(), nullable=False),
        sa.Column('previous_score', sa.Float(), nullable=True),
        sa.Column('sanctions_data', sa.JSON(), nullable=True),
        sa.Column('data_source', sa.String(), nullable=True),
        sa.Column('list_type', sa.String(), nullable=True),
        sa.Column('title', sa.String(), nullable=False),
        sa.Column('description', sa.Text(), nullable=True),
        sa.Column('risk_assessment', sa.Text(), nullable=True),
        sa.Column('triggered_at', sa.DateTime(), nullable=True),
        sa.Column('reviewed_at', sa.DateTime(), nullable=True),
        sa.Column('acknowledged_at', sa.DateTime(), nullable=True),
        sa.Column('reviewed_by', sa.Integer(), nullable=True),
        sa.Column('review_notes', sa.Text(), nullable=True),
        sa.Column('action_taken', sa.String(), nullable=True),
        sa.Column('email_sent', sa.Boolean(), nullable=True),
        sa.Column('email_sent_at', sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(['monitored_entity_id'], ['monitored_entities.id'], ),
        sa.ForeignKeyConstraint(['reviewed_by'], ['users.id'], ),
        sa.ForeignKeyConstraint(['watchlist_id'], ['watchlists.id'], ),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_alerts_id'), 'alerts', ['id'], unique=False)

def downgrade():
    # Drop tables in reverse order
    op.drop_index(op.f('ix_alerts_id'), table_name='alerts')
    op.drop_table('alerts')
    
    op.drop_index(op.f('ix_monitored_entities_id'), table_name='monitored_entities')
    op.drop_table('monitored_entities')
    
    op.drop_index(op.f('ix_watchlists_id'), table_name='watchlists')
    op.drop_table('watchlists')
    
    # Drop enums
    op.execute("DROP TYPE IF EXISTS alertstatus")
    op.execute("DROP TYPE IF EXISTS alertseverity") 
    op.execute("DROP TYPE IF EXISTS alerttype")
    op.execute("DROP TYPE IF EXISTS monitoringstatus")
    op.execute("DROP TYPE IF EXISTS entitytype")
    op.execute("DROP TYPE IF EXISTS watchlisttype")
    op.execute("DROP TYPE IF EXISTS watchliststatus")