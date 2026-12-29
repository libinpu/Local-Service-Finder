"""Safely update coordinates for the seeded provider demo accounts only.

This operation is additive and scoped to provider1@demo.local through
provider25@demo.local. It never removes or recreates database records.
Run from the project root with: python scripts/update_demo_coordinates.py
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from dotenv import load_dotenv
load_dotenv()

from app import create_app
from app.models import ProviderProfile, User
from extensions import db

LOCALITY_COORDINATES = {
    "Indiranagar": (12.9784, 77.6408), "Koramangala": (12.9352, 77.6245),
    "Whitefield": (12.9698, 77.7500), "Jayanagar": (12.9250, 77.5838),
    "HSR Layout": (12.9116, 77.6389), "Malleshwaram": (13.0031, 77.5643),
    "BTM Layout": (12.9166, 77.6101), "Marathahalli": (12.9592, 77.6974),
}

app = create_app()
with app.app_context():
    updated = 0
    for number in range(1, 26):
        user = User.query.filter_by(email=f"provider{number}@demo.local", role="provider").first()
        if not user or not user.provider_profile:
            continue
        coordinates = LOCALITY_COORDINATES.get(user.locality)
        if not coordinates:
            continue
        latitude, longitude = coordinates
        user.latitude, user.longitude = latitude, longitude
        user.provider_profile.latitude = latitude
        user.provider_profile.longitude = longitude
        updated += 1
    db.session.commit()
    print(f"Updated coordinates for {updated} existing demo provider profiles. No records were deleted.")
