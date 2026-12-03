from sqlalchemy import Engine, inspect


def upgrade(engine: Engine) -> None:
    with engine.begin() as connection:
        inspector = inspect(connection)
        if not inspector.has_table("agent_traces"):
            return
        columns = {
            column["name"]
            for column in inspector.get_columns("agent_traces")
        }
        if "estimated_cost_available" not in columns:
            connection.exec_driver_sql(
                "ALTER TABLE agent_traces ADD COLUMN "
                "estimated_cost_available BOOLEAN NOT NULL DEFAULT FALSE"
            )
