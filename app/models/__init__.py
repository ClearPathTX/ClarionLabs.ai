# Models package
#
# Force-import every ORM-declaring module so all SQLAlchemy tables register
# on Base.metadata up-front. Without this, Base.metadata.create_all() and
# alembic autogenerate silently miss tables defined in modules that haven't
# been imported elsewhere in the import graph yet. Pure Pydantic schema
# modules (auto_dialer_schemas, ben_schemas, *_schemas) intentionally are
# NOT imported here — they don't declare ORM tables.
from app.models import sqlalchemy_models  # noqa: F401  — 172 tables
from app.models import activity_models  # noqa: F401  — user_activities, security_events
from app.models import saas_models  # noqa: F401  — saas_refresh_tokens
from app.models import manual_action  # noqa: F401  — manual_actions
from app.models import recommendation_feedback  # noqa: F401  — recommendation_feedback
