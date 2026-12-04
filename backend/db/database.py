from collections.abc import Generator

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from backend.config import settings
from backend.db.migrations.phase4_tool_call_audit import upgrade as upgrade_phase4_tool_call_audit
from backend.db.migrations.phase6_outbox_delivery import upgrade as upgrade_phase6_outbox_delivery
from backend.db.migrations.phase7c_email_review_context import upgrade as upgrade_phase7c_email_review_context
from backend.db.migrations.phase9_trace_cost_availability import upgrade as upgrade_phase9_trace_cost_availability
from backend.db.models import Base


def normalize_database_url(database_url: str) -> str:
    for scheme in ("postgresql://", "postgres://"):
        if database_url.startswith(scheme):
            return "postgresql+psycopg2://" + database_url[len(scheme) :]
    return database_url


connect_args = {"check_same_thread": False} if settings.database_url.startswith("sqlite") else {}

engine = create_engine(
    normalize_database_url(settings.database_url),
    connect_args=connect_args,
    pool_pre_ping=True,
)


@event.listens_for(Engine, "connect")
def set_sqlite_foreign_keys(dbapi_connection, _connection_record):
    if dbapi_connection.__class__.__module__.startswith("sqlite"):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()


SessionLocal = sessionmaker(
    bind=engine,
    autocommit=False,
    autoflush=False,
)


def initialize_database() -> None:
    upgrade_phase4_tool_call_audit(engine)
    upgrade_phase6_outbox_delivery(engine)
    upgrade_phase7c_email_review_context(engine)
    upgrade_phase9_trace_cost_availability(engine)
    Base.metadata.create_all(bind=engine)


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
