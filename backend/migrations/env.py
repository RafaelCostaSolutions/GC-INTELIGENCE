from logging.config import fileConfig

from alembic import context
from sqlalchemy import engine_from_config, pool

from app.core.config import settings
from app.db.base import Base
from app.legacy.infra.sqlalchemy.models import models  # noqa: F401
from app.modules import models as gc_module_models  # noqa: F401
from app.modules import operations_models as gc_operations_models  # noqa: F401
from app.modules import clinical_models as gc_clinical_models  # noqa: F401
from app.modules import lab_models as gc_lab_models  # noqa: F401
from app.modules import lab_integration_models as gc_lab_integration_models  # noqa: F401
from app.modules import clinic_lab_extensions_models as gc_clinic_lab_extension_models  # noqa: F401\nfrom app.modules import privacy_messaging_models as gc_privacy_messaging_models  # noqa: F401

config = context.config
migration_url = settings.migration_database_url or settings.database_url
config.set_main_option("sqlalchemy.url", migration_url.replace("%", "%%"))
target_metadata = Base.metadata

if config.config_file_name is not None:
    fileConfig(config.config_file_name)


def run_migrations_offline() -> None:
    context.configure(url=migration_url, target_metadata=target_metadata, literal_binds=True,
                      dialect_opts={"paramstyle": "named"}, compare_type=True)
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connectable = engine_from_config(config.get_section(config.config_ini_section, {}),
                                     prefix="sqlalchemy.", poolclass=pool.NullPool)
    with connectable.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata, compare_type=True)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
