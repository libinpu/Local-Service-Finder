"""Seed a fresh, empty database with the Kerala demo marketplace.

Existing databases are never replaced. For an initialized database that already
contains users, use ``python -m scripts.add_kerala_demo`` instead.
"""
from app import create_app
from app.models import User  # noqa: F401
from extensions import db
from scripts.add_kerala_demo import seed_kerala_demo

app = create_app()
with app.app_context():
    if User.query.first():
        raise SystemExit("Database already has users; existing data was left untouched. Use python -m scripts.add_kerala_demo to add Kerala demo records.")
    db.create_all()
seed_kerala_demo(app)
