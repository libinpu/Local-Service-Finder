"""Create all application tables using the DATABASE_URL from .env."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from dotenv import load_dotenv
load_dotenv()

from app import create_app
from app.models import *  # noqa: F401,F403
from extensions import db
from scripts.db_migrations import apply_additive_migrations

app = create_app()
with app.app_context():
    db.create_all()
    apply_additive_migrations(db.engine)
    print("Database tables created successfully.")
