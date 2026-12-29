"""Write the active SQLAlchemy metadata as MySQL DDL to schema.sql."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from dotenv import load_dotenv
load_dotenv()
from sqlalchemy.schema import CreateTable, CreateIndex
from sqlalchemy.dialects import mysql
from app import create_app
from app.models import *  # noqa: F401,F403
from extensions import db

app = create_app()
with app.app_context():
    dialect = mysql.dialect()
    statements = ["-- Generated from app/models/models.py. Safe to re-generate with python scripts/export_schema.py.\nCREATE DATABASE IF NOT EXISTS local_service_finder CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;\nUSE local_service_finder;\n"]
    for table in db.metadata.sorted_tables:
        statements.append(str(CreateTable(table).compile(dialect=dialect)) + ";\n")
        for index in table.indexes:
            statements.append(str(CreateIndex(index).compile(dialect=dialect)) + ";\n")
    with open("schema.sql", "w", encoding="utf-8") as f:
        f.write("\n".join(statements))
    print("Wrote schema.sql")
