import unittest
import re

from app import create_app
from app.models import Category, ProviderProfile, User
from app.ranking import _distance_km
from config import Config
from extensions import db
from werkzeug.security import generate_password_hash


class NearestSearchTest(unittest.TestCase):
    def setUp(self):
        test_config = type("TestConfig", (Config,), {
            "TESTING": True, "WTF_CSRF_ENABLED": False,
            "SQLALCHEMY_DATABASE_URI": "sqlite://", "SECRET_KEY": "location-test-secret",
        })
        self.app = create_app(test_config)
        self.client = self.app.test_client()
        self.context = self.app.app_context()
        self.context.push()
        db.create_all()
        self.category = Category(name="Electrician", slug="electrician", icon="bolt", is_active=True)
        db.session.add(self.category)
        self.near = self.provider("Nearby Electric", 10.0261, 76.3089)
        self.far = self.provider("Distant Electric", 9.9780, 76.3300)
        db.session.commit()

    def provider(self, name, lat, lon):
        user = User(full_name=name, email=f"{name.split()[0].lower()}@example.com",
            password_hash=generate_password_hash("LocationPass123!"), role="provider", is_active=True,
            locality="Edappally", district="Ernakulam", latitude=lat, longitude=lon)
        profile = ProviderProfile(user=user, category=self.category, headline=name,
            description="Local electrical work and home repairs by a skilled professional.",
            service_area="Ernakulam", address="Private address", latitude=lat, longitude=lon,
            approval_status="approved", is_available=True, price_min=500)
        db.session.add(profile)
        return profile

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.context.pop()

    def test_haversine_nearest_sort_radius_and_locality_fallback(self):
        distance = _distance_km(10.0261, 76.3089, 9.9780, 76.3300)
        self.assertGreater(distance, 4.5)
        self.assertLess(distance, 6.0)

        response = self.client.get("/search?locality=Edappally&district=Ernakulam&sort=nearest&radius=10")
        self.assertEqual(response.status_code, 200)
        card_names = re.findall(rb'<h2><a[^>]*>([^<]+)</a></h2>', response.data)
        self.assertEqual(card_names, [b"Nearby Electric", b"Distant Electric"])
        self.assertIn(b"km away", response.data)
        self.assertIn(b"Nearest first", response.data)

        within_five = self.client.get("/search?locality=Edappally&district=Ernakulam&sort=nearest&radius=5")
        self.assertIn(b"Nearby Electric", within_five.data)
        self.assertNotIn(b"Distant Electric", within_five.data)

    def test_explicit_coordinates_and_missing_location_hint(self):
        response = self.client.get("/search?sort=nearest&radius=5&latitude=10.0261&longitude=76.3089")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Nearby Electric", response.data)
        self.assertNotIn(b"Distant Electric", response.data)
        no_location = self.client.get("/search?radius=5")
        self.assertIn(b"Choose a locality or allow location access", no_location.data)


if __name__ == "__main__":
    unittest.main()
