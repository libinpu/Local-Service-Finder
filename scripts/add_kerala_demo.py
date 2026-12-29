"""Idempotently add fictional Kerala categories, providers, customers and schedules.

Run after ``python -m scripts.init_db``. Existing demo accounts are migrated
in place to valid ``@example.com`` addresses; no rows are deleted.
"""
from datetime import time
from decimal import Decimal
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from dotenv import load_dotenv
load_dotenv()

from app import create_app
from app.models import Availability, Category, ProviderProfile, Service, User
from config import Config
from extensions import db
from werkzeug.security import generate_password_hash


DISTRICT_CITY = {
    "Thiruvananthapuram": "Thiruvananthapuram", "Ernakulam": "Kochi", "Thrissur": "Thrissur",
    "Kozhikode": "Kozhikode", "Kannur": "Kannur", "Kollam": "Kollam", "Kottayam": "Kottayam",
    "Alappuzha": "Alappuzha", "Palakkad": "Palakkad", "Malappuram": "Malappuram",
}
CATEGORIES = [
    ("Electrician", "electrician", "ഇലക്ട്രീഷ്യൻ", "Electrical repairs and installations"),
    ("Plumber", "plumber", "പ്ലംബർ", "Leaks, taps, pumps and water systems"),
    ("Appliance Repair", "appliance-repair", "ഉപകരണ അറ്റകുറ്റപ്പണി", "Repairs for household appliances"),
    ("Air Conditioner Service", "air-conditioner", "എയർ കണ്ടീഷണർ സർവീസ്", "AC cleaning, repair and installation"),
    ("Water Purifier Service", "water-purifier", "വാട്ടർ പ്യൂരിഫയർ സർവീസ്", "Filter and purifier maintenance"),
    ("Home Cleaning", "home-cleaning", "വീട് വൃത്തിയാക്കൽ", "Home and deep cleaning services"),
    ("Pest Control", "pest-control", "കീടനിയന്ത്രണം", "Household pest inspection and treatment"),
    ("Carpenter", "carpenter", "മരപ്പണിക്കാരൻ", "Furniture repair and woodwork"),
    ("Painter", "painter", "പെയിന്റർ", "Interior and exterior painting"),
    ("Tutor", "tutor", "ട്യൂട്ടർ", "Home tutoring and study support"),
    ("Two-wheeler Mechanic", "two-wheeler-mechanic", "ഇരുചക്ര വാഹന മെക്കാനിക്", "Two-wheeler repair and servicing"),
]
LOCALITIES = [
    ("Kowdiar", "Thiruvananthapuram", "Anand Nair", "Electrician"),
    ("Pattom", "Thiruvananthapuram", "Meera Suresh", "Plumber"),
    ("Kazhakkoottam", "Thiruvananthapuram", "Rajan Kumar", "Air Conditioner Service"),
    ("Edappally", "Ernakulam", "Nisha Thomas", "Home Cleaning"),
    ("Kakkanad", "Ernakulam", "Akhil Mathew", "Electrician"),
    ("Vyttila", "Ernakulam", "Shyam Das", "Appliance Repair"),
    ("Fort Kochi", "Ernakulam", "Joseph Antony", "Carpenter"),
    ("Aluva", "Ernakulam", "Rekha Mohan", "Water Purifier Service"),
    ("Thrissur", "Thrissur", "Vishnu P", "Plumber"),
    ("Nadakkavu", "Kozhikode", "Fathima K", "Tutor"),
    ("Feroke", "Kozhikode", "Basheer Ali", "Two-wheeler Mechanic"),
    ("Mavoor Road", "Kozhikode", "Anjali Raj", "Painter"),
    ("Kannur", "Kannur", "Dinesh M", "Electrician"),
    ("Kollam", "Kollam", "Sreelakshmi R", "Home Cleaning"),
    ("Kottayam", "Kottayam", "Martin George", "Pest Control"),
    ("Alappuzha", "Alappuzha", "Deepa S", "Plumber"),
    ("Palakkad", "Palakkad", "Manu Krishnan", "Appliance Repair"),
    ("Malappuram", "Malappuram", "Shahana P", "Air Conditioner Service"),
]

def seed_kerala_demo(app):
    with app.app_context():
        # Migrate existing demo accounts in place so profile, booking, review,
        # and notification foreign keys continue to point at the same users.
        for role, prefix, count in (("provider", "provider", len(LOCALITIES)),
                                    ("customer", "customer", 5)):
            for index in range(1, count + 1):
                old_email = f"{prefix}{index:02d}@kerala-demo.local"
                new_email = f"{prefix}{index:02d}@example.com"
                old_user = User.query.filter_by(email=old_email, role=role).first()
                if old_user:
                    if User.query.filter_by(email=new_email).first():
                        # A prior seed may already have created the canonical
                        # address. Keep this legacy row and its links, but give
                        # it a valid unique address instead of leaving .local.
                        new_email = f"{prefix}{index:02d}-migrated-{old_user.id}@example.com"
                    old_user.email = new_email
        db.session.flush()

        for name, slug, name_ml, description in CATEGORIES:
            category = Category.query.filter_by(slug=slug).first()
            if category is None:
                category = Category(name=name, slug=slug, icon=slug, name_ml=name_ml,
                                    description=description, is_active=True)
                db.session.add(category)
                db.session.flush()
            elif not category.name_ml:
                category.name_ml = name_ml

        db.session.flush()
        created_providers = 0
        for index, (locality, district, full_name, category_name) in enumerate(LOCALITIES, start=1):
            email = f"provider{index:02d}@example.com"
            user = User.query.filter_by(email=email).first()
            if user is None:
                user = User(full_name=full_name, email=email, phone=f"+91-00000-{index:05d}",
                    password_hash=generate_password_hash("KeralaDemo123!"), role="provider", is_active=True,
                    email_verified=True, city=DISTRICT_CITY[district], district=district, locality=locality)
                db.session.add(user)
                db.session.flush()
                latitude, longitude = Config.LOCALITY_COORDINATES[locality]
                category = Category.query.filter_by(slug=next(row[1] for row in CATEGORIES if row[0] == category_name)).one()
                profile = ProviderProfile(user_id=user.id, category_id=category.id,
                    headline=f"{full_name} · {category_name}",
                    description=f"Fictional Kerala demo professional serving {locality}, {district}. This sample listing is not a real business.",
                    experience_years=2 + index % 12, price_min=Decimal(350 + (index % 5) * 100),
                    price_max=Decimal(1200 + (index % 6) * 250), address=f"Demo address, {locality}",
                    service_area=f"{locality}, {district}, Kerala", latitude=Decimal(str(latitude)),
                    longitude=Decimal(str(longitude)), approval_status="approved", is_available=True,
                    online_opt_in=False)
                db.session.add(profile)
                db.session.flush()
                service = Service(provider_id=profile.id, name=f"{category_name} home visit",
                    description="Fictional demo service. Confirm scope and quote with a real provider.",
                    price=profile.price_min, price_unit="per visit", is_active=True)
                db.session.add(service)
                db.session.add(Availability(provider_id=profile.id, weekday=(index - 1) % 7,
                    start_time=time(9, 0), end_time=time(17, 0), slot_minutes=60, is_active=True))
                created_providers += 1

        created_customers = 0
        for index, (locality, district, _name, _category) in enumerate(LOCALITIES[:5], start=1):
            email = f"customer{index:02d}@example.com"
            if User.query.filter_by(email=email).first() is None:
                db.session.add(User(full_name=f"Demo Customer {index:02d}", email=email,
                    phone=f"+91-00001-{index:05d}", password_hash=generate_password_hash("KeralaDemo123!"),
                    role="customer", is_active=True, email_verified=True, city=DISTRICT_CITY[district],
                    district=district, locality=locality))
                created_customers += 1

        # Retire only the legacy fictional accounts from update_demo_coordinates.py.
        # Keep their profiles and any related history intact for auditability.
        retired = User.query.filter(
            User.role == "provider",
            User.email.in_([f"provider{number}@demo.local" for number in range(1, 26)]),
        ).update({User.is_active: False}, synchronize_session=False)

        db.session.commit()
        print(f"Kerala demo seed complete. Added {created_providers} providers and {created_customers} customers; retired {retired} legacy Bengaluru demo providers; no rows were deleted.")
        print("Demo accounts use @example.com addresses. Password: KeralaDemo123!")


if __name__ == "__main__":
    seed_kerala_demo(create_app())
