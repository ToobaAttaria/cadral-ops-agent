from sqlalchemy import Engine, inspect
from sqlalchemy.engine import Connection
from sqlalchemy.engine.reflection import Inspector


OUTBOX_COLUMNS = {
    "max_attempts": "INTEGER NOT NULL DEFAULT 4",
    "idempotency_key": "VARCHAR(255)",
    "lease_until": "TIMESTAMP",
    "last_error": "TEXT",
    "result_json": "TEXT",
}


def upgrade(engine: Engine) -> None:
    with engine.begin() as connection:
        inspector = inspect(connection)
        if not inspector.has_table("outbox"):
            return
        _add_columns(connection, inspector)
        connection.exec_driver_sql(
            "CREATE UNIQUE INDEX IF NOT EXISTS uq_outbox_idempotency_key "
            "ON outbox (idempotency_key)"
        )
        connection.exec_driver_sql(
            "UPDATE outbox SET status = 'pending' WHERE status = 'retrying'"
        )
        connection.exec_driver_sql(
            "UPDATE outbox SET status = 'pending' WHERE status = 'running'"
        )
        connection.exec_driver_sql(
            "UPDATE outbox SET status = 'sent' WHERE status = 'success'"
        )
        connection.exec_driver_sql(
            "UPDATE outbox SET status = 'failed' WHERE status = 'dead_letter'"
        )


def _add_columns(connection: Connection, inspector: Inspector) -> None:
    existing_columns = {
        column["name"] for column in inspector.get_columns("outbox")
    }
    for column_name, definition in OUTBOX_COLUMNS.items():
        if column_name not in existing_columns:
            connection.exec_driver_sql(
                f"ALTER TABLE outbox ADD COLUMN {column_name} {definition}"
            )
