"""Apply safe, additive schema changes without deleting or rewriting application data."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from dotenv import load_dotenv
load_dotenv()

from app import create_app
from extensions import db
from scripts.db_migrations import apply_additive_migrations

app = create_app()
with app.app_context():
    db.create_all()
    apply_additive_migrations(db.engine)
    print("Additive database migrations completed; existing rows were retained.")
