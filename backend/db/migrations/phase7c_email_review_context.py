from sqlalchemy import Engine, inspect
MESSAGE_COLUMNS = {
    "delivery_context_json": "TEXT",
}


def upgrade(engine: Engine) -> None:
    with engine.begin() as connection:
        inspector = inspect(connection)
        if not inspector.has_table("messages"):
            return
        existing_columns = {
            column["name"] for column in inspector.get_columns("messages")
        }
        for column_name, definition in MESSAGE_COLUMNS.items():
            if column_name not in existing_columns:
                connection.exec_driver_sql(
                    f"ALTER TABLE messages ADD COLUMN {column_name} {definition}"
                )
