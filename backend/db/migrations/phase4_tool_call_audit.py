from sqlalchemy import Engine, inspect
from sqlalchemy.engine import Connection
from sqlalchemy.engine.reflection import Inspector


TOOL_CALL_AUDIT_COLUMNS = {
    "agent_name": "VARCHAR(50) NOT NULL DEFAULT 'orders'",
    "arguments_json": "TEXT NOT NULL DEFAULT '{}'",
    "result_json": "TEXT",
    "reason": "TEXT",
    "input_tokens": "INTEGER",
    "output_tokens": "INTEGER",
    "latency_ms": "INTEGER",
}
AGENT_TRACE_COLUMNS = {
    "citations_json": "TEXT",
}


def upgrade(engine: Engine) -> None:
    with engine.begin() as connection:
        inspector = inspect(connection)
        _add_columns(connection, inspector, "tool_calls", TOOL_CALL_AUDIT_COLUMNS)
        _add_columns(connection, inspector, "agent_traces", AGENT_TRACE_COLUMNS)


def _add_columns(
    connection: Connection,
    inspector: Inspector,
    table_name: str,
    column_definitions: dict[str, str],
) -> None:
    if not inspector.has_table(table_name):
        return
    existing_columns = {
        column["name"] for column in inspector.get_columns(table_name)
    }
    for column_name, definition in column_definitions.items():
        if column_name not in existing_columns:
            connection.exec_driver_sql(
                f"ALTER TABLE {table_name} ADD COLUMN {column_name} {definition}"
            )
