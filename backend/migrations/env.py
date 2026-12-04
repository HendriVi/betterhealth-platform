from alembic import context
from app.brain_health import models as brain_models  # noqa: F401
from app.core.config import get_settings
from app.database.session import Base, make_engine
from app.models import entities  # noqa: F401
from app.operations import models as operations_models  # noqa: F401
from app.precision import models as precision_models  # noqa: F401
from app.product import models as product_models  # noqa: F401
from app.research import models  # noqa: F401

config = context.config
target_metadata = Base.metadata
if context.is_offline_mode():
    context.configure(
        url=get_settings().database_url,
        target_metadata=target_metadata,
        literal_binds=True,
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()
else:
    with make_engine(get_settings().database_url).connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata, compare_type=True)
        with context.begin_transaction():
            context.run_migrations()
