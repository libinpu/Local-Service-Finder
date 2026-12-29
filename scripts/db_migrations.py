"""Idempotent additive schema updates; existing user and booking rows are retained."""
from sqlalchemy import inspect, text


def apply_additive_migrations(engine):
    inspector = inspect(engine)
    tables = set(inspector.get_table_names())
    if "users" in tables:
        known = {column["name"] for column in inspector.get_columns("users")}
        additions = {
            "email_verified": "BOOLEAN NOT NULL DEFAULT TRUE",
            "otp_hash": "VARCHAR(255) NULL",
            "otp_expires_at": "DATETIME NULL",
            "otp_attempts": "SMALLINT NOT NULL DEFAULT 0",
            "otp_last_sent_at": "DATETIME NULL",
            "location_accuracy": "FLOAT NULL",
            "photo_path": "VARCHAR(255) NULL",
            "district": "VARCHAR(120) NULL",
        }
        for name, definition in additions.items():
            if name not in known:
                with engine.begin() as connection:
                    connection.execute(text(f"ALTER TABLE users ADD COLUMN {name} {definition}"))

    inspector = inspect(engine)
    if "categories" in set(inspector.get_table_names()):
        known = {column["name"] for column in inspector.get_columns("categories")}
        if "name_ml" not in known:
            with engine.begin() as connection:
                connection.execute(text("ALTER TABLE categories ADD COLUMN name_ml VARCHAR(120) NULL"))

    inspector = inspect(engine)
    if "provider_profiles" in set(inspector.get_table_names()):
        known = {column["name"] for column in inspector.get_columns("provider_profiles")}
        additions = {
            "online_opt_in": "BOOLEAN NOT NULL DEFAULT FALSE",
            "live_latitude": "DECIMAL(10,7) NULL",
            "live_longitude": "DECIMAL(10,7) NULL",
            "last_seen_at": "DATETIME NULL",
        }
        for name, definition in additions.items():
            if name not in known:
                with engine.begin() as connection:
                    connection.execute(text(f"ALTER TABLE provider_profiles ADD COLUMN {name} {definition}"))

    inspector = inspect(engine)
    if "bookings" in set(inspector.get_table_names()):
        known = {column["name"] for column in inspector.get_columns("bookings")}
        if "service_address" not in known:
            with engine.begin() as connection:
                connection.execute(text("ALTER TABLE bookings ADD COLUMN service_address VARCHAR(500) NULL"))

    inspector = inspect(engine)
    if "bookings" in set(inspector.get_table_names()):
        known = {column["name"] for column in inspector.get_columns("bookings")}
        additions = {
            "job_otp_hash": "VARCHAR(255) NULL",
            "job_otp_expires_at": "DATETIME NULL",
            "job_otp_attempts": "SMALLINT NOT NULL DEFAULT 0",
            "job_started_at": "DATETIME NULL",
            "job_verified_by": "INTEGER NULL",
            "provider_sharing": "BOOLEAN NOT NULL DEFAULT FALSE",
            "provider_live_latitude": "DECIMAL(10,7) NULL",
            "provider_live_longitude": "DECIMAL(10,7) NULL",
            "provider_live_updated_at": "DATETIME NULL",
        }
        for name, definition in additions.items():
            if name not in known:
                with engine.begin() as connection:
                    connection.execute(text(f"ALTER TABLE bookings ADD COLUMN {name} {definition}"))
        inspector = inspect(engine)
        known = {column["name"] for column in inspector.get_columns("users")}
        indexes = {index["name"] for index in inspector.get_indexes("users")}
        if "email_verified" in known and "ix_users_email_verified" not in indexes:
            with engine.begin() as connection:
                connection.execute(text("CREATE INDEX ix_users_email_verified ON users (email_verified)"))

    inspector = inspect(engine)
    if "blocked_dates" in set(inspector.get_table_names()):
        known = {column["name"] for column in inspector.get_columns("blocked_dates")}
        if "is_active" not in known:
            with engine.begin() as connection:
                connection.execute(text("ALTER TABLE blocked_dates ADD COLUMN is_active BOOLEAN NOT NULL DEFAULT TRUE"))

    # Explicitly add indexes when columns are added to pre-existing tables;
    # create_all() does not retrofit indexes onto tables it skipped.
    for table, column, index_name in (
        ("users", "district", "ix_users_district"),
        ("provider_profiles", "online_opt_in", "ix_provider_profiles_online_opt_in"),
        ("provider_profiles", "last_seen_at", "ix_provider_profiles_last_seen_at"),
    ):
        inspector = inspect(engine)
        if table not in set(inspector.get_table_names()):
            continue
        columns = {entry["name"] for entry in inspector.get_columns(table)}
        indexes = {entry["name"] for entry in inspector.get_indexes(table)}
        if column in columns and index_name not in indexes:
            with engine.begin() as connection:
                connection.execute(text(f"CREATE INDEX {index_name} ON {table} ({column})"))

    # Auto-assign expires an offer after its response window. Extend the native
    # enum in place so old rows and every existing enum member remain intact.
    inspector = inspect(engine)
    tables = set(inspector.get_table_names())
    if "request_offers" in tables:
        columns = {entry["name"]: entry for entry in inspector.get_columns("request_offers")}
        status = columns.get("status")
        if status and engine.dialect.name == "mysql":
            enum_values = list(getattr(status["type"], "enums", ()) or ())
            if enum_values and "expired" not in enum_values:
                preparer = engine.dialect.identifier_preparer
                literals = ",".join("'" + value.replace("'", "''") + "'" for value in [*enum_values, "expired"])
                definition = f"ENUM({literals})"
                if not status["nullable"]:
                    definition += " NOT NULL"
                default = status.get("default")
                if default is not None:
                    default_value = str(default).strip("'")
                    definition += " DEFAULT '" + default_value.replace("'", "''") + "'"
                table_name = preparer.quote("request_offers")
                column_name = preparer.quote("status")
                with engine.begin() as connection:
                    connection.execute(text(f"ALTER TABLE {table_name} MODIFY COLUMN {column_name} {definition}"))
        elif status and engine.dialect.name == "postgresql":
            type_name = engine.dialect.identifier_preparer.quote("request_offer_status")
            with engine.begin() as connection:
                connection.execute(text(f"ALTER TYPE {type_name} ADD VALUE IF NOT EXISTS 'expired'"))
