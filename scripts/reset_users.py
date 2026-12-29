"""Safely preview or remove customer/provider data from the local MySQL database.

Always run with --dry-run first. A real run asks for the exact database name.
Only rows reachable through foreign keys from customer/provider users are removed.
"""
from __future__ import annotations

import argparse
from collections import defaultdict
from pathlib import Path
import sys

from dotenv import dotenv_values
from sqlalchemy import MetaData, create_engine, delete, func, select, tuple_
from sqlalchemy.engine import make_url

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def load_database_url():
    raw_url = dotenv_values(ROOT / ".env").get("DATABASE_URL")
    if not raw_url:
        raise RuntimeError("DATABASE_URL is missing from .env")
    url = make_url(raw_url)
    if url.get_backend_name() != "mysql" or (url.host or "").lower() not in {"127.0.0.1", "localhost"}:
        raise RuntimeError("Refusing to run: .env must point to MySQL on 127.0.0.1 or localhost")
    if not url.database:
        raise RuntimeError("DATABASE_URL has no database name")
    return url


def row_keys(connection, table, columns, condition):
    rows = connection.execute(select(*columns).where(condition)).all()
    return {tuple(row) for row in rows}


def build_plan(connection, metadata):
    tables = metadata.tables
    users = tables.get("users")
    if users is None or not {"id", "role"}.issubset(users.c.keys()):
        raise RuntimeError("Expected users table with id and role columns")
    if not users.primary_key.columns:
        raise RuntimeError("users table has no primary key")

    keys_by_table = defaultdict(set)
    user_keys = row_keys(connection, users, list(users.primary_key.columns), users.c.role.in_(["customer", "provider"]))
    if user_keys:
        keys_by_table[users].update(user_keys)

    foreign_keys = []
    for child in tables.values():
        for constraint in child.foreign_key_constraints:
            elements = list(constraint.elements)
            if len(elements) != 1:
                if any(element.column.table in tables.values() for element in elements):
                    raise RuntimeError(f"Unsupported composite foreign key in {child.name}; no rows deleted")
                continue
            element = elements[0]
            foreign_keys.append((child, element.parent, element.column.table, element.column))

    changed = True
    while changed:
        changed = False
        for child, fk_column, parent, parent_column in foreign_keys:
            if not keys_by_table.get(parent):
                continue
            parent_pk = list(parent.primary_key.columns)
            child_pk = list(child.primary_key.columns)
            if not parent_pk or not child_pk:
                raise RuntimeError(f"Cannot safely plan foreign-key dependent table {child.name} without a primary key")
            if len(parent_pk) != 1 or parent_column is not parent_pk[0]:
                raise RuntimeError(f"Unsupported foreign-key target in {child.name}; no rows deleted")
            parent_values = {key[0] for key in keys_by_table[parent]}
            found = row_keys(connection, child, child_pk, fk_column.in_(parent_values))
            before = len(keys_by_table[child])
            keys_by_table[child].update(found)
            changed |= len(keys_by_table[child]) != before

    plan = {table: keys for table, keys in keys_by_table.items() if keys}
    # Child tables go first. This also gives a readable, deterministic report.
    remaining = set(plan)
    order = []
    while remaining:
        leaves = sorted(
            (table for table in remaining if not any(
                child in remaining and parent is table
                for child, _, parent, _ in foreign_keys
            )),
            key=lambda table: table.name,
        )
        if not leaves:
            raise RuntimeError("Foreign-key cycle in affected data; refusing to delete")
        order.extend(leaves)
        remaining.difference_update(leaves)
    return order, plan


def delete_table_rows(connection, table, keys):
    pk = list(table.primary_key.columns)
    if len(pk) == 1:
        condition = pk[0].in_([key[0] for key in keys])
    else:
        condition = tuple_(*pk).in_(list(keys))
    return connection.execute(delete(table).where(condition)).rowcount


def upload_files(connection, plan):
    upload_root = (ROOT / "app" / "static" / "uploads").resolve()
    files = set()
    for table, keys in plan.items():
        if "photo_path" not in table.c:
            continue
        pk = list(table.primary_key.columns)
        condition = (pk[0].in_([key[0] for key in keys]) if len(pk) == 1
                     else tuple_(*pk).in_(list(keys)))
        for (stored_path,) in connection.execute(
            select(table.c.photo_path).where(condition, table.c.photo_path.is_not(None))
        ):
            relative = str(stored_path).replace("\\", "/")
            if not relative.startswith("uploads/"):
                continue
            candidate = (ROOT / "app" / "static" / relative).resolve()
            if candidate.is_relative_to(upload_root) and candidate.is_file():
                files.add(candidate)
    return files


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true", help="show affected row counts without changing data")
    args = parser.parse_args()

    url = load_database_url()
    engine = create_engine(url, pool_pre_ping=True)
    metadata = MetaData()
    try:
        metadata.reflect(bind=engine)
        with engine.connect() as connection:
            transaction = connection.begin()
            try:
                order, plan = build_plan(connection, metadata)
                before = {table.name: len(plan[table]) for table in order}
                files = upload_files(connection, plan)
                print(f"Database: {url.database}")
                print("Rows targeted by table:")
                for table in order:
                    print(f"  {table.name}: {before[table.name]}")
                if args.dry_run:
                    print("After (dry run; unchanged):")
                    for table in order:
                        print(f"  {table.name}: {before[table.name]} -> {before[table.name]}")
                    print(f"  uploaded photo files: {len(files)} -> {len(files)}")
                    transaction.rollback()
                    return 0

                typed = input(f"Type database name '{url.database}' to confirm deletion: ").strip()
                if typed != url.database:
                    transaction.rollback()
                    print("Confirmation did not match; no rows deleted.")
                    return 2

                actual = {}
                for table in order:
                    delete_table_rows(connection, table, plan[table])
                    pk = list(table.primary_key.columns)
                    condition = (pk[0].in_([key[0] for key in plan[table]]) if len(pk) == 1
                                 else tuple_(*pk).in_(list(plan[table])))
                    actual[table.name] = connection.scalar(
                        select(func.count()).select_from(table).where(condition)
                    )
                transaction.commit()
                removed_files = 0
                for photo in files:
                    try:
                        photo.unlink()
                        removed_files += 1
                    except OSError as exc:
                        print(f"Could not remove uploaded photo {photo.name}: {exc}")
                print("After deletion:")
                for table in order:
                    print(f"  {table.name}: {before[table.name]} -> {actual[table.name]}")
                print(f"  uploaded photo files: {len(files)} -> {len(files) - removed_files}")
                return 0
            except Exception:
                transaction.rollback()
                raise
    finally:
        engine.dispose()


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"Refused or failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
