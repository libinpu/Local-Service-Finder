import unittest
from datetime import date, datetime, time, timedelta
from io import BytesIO
import tempfile
from werkzeug.datastructures import MultiDict

from app import create_app
from app.models import Availability, Booking, Category, ProviderProfile, Service, User
from config import Config
from extensions import db
from werkzeug.security import generate_password_hash


class ProviderMapPrivacyTest(unittest.TestCase):
    def setUp(self):
        self.upload_temp = tempfile.TemporaryDirectory()
        test_config = type("TestConfig", (Config,), {
            "TESTING": True, "WTF_CSRF_ENABLED": False,
            "SQLALCHEMY_DATABASE_URI": "sqlite://", "SECRET_KEY": "map-test-secret",
            "UPLOAD_FOLDER": self.upload_temp.name,
        })
        self.app = create_app(test_config)
        self.client = self.app.test_client()
        self.context = self.app.app_context()
        self.context.push()
        db.create_all()
        category = Category(name="Plumbing", slug="plumbing", icon="droplet", is_active=True)
        self.provider = User(full_name="Morgan Plumber", email="morgan@example.com",
            phone="9876543210", locality="Indiranagar", password_hash=generate_password_hash("MapPass123!"),
            role="provider", is_active=True)
        self.profile = ProviderProfile(user=self.provider, category=category, headline="Morgan Plumbing",
            description="Skilled plumbing repairs and installations for local homes and businesses.",
            address="42 Private Street, Indiranagar", service_area="Indiranagar and nearby areas",
            latitude=12.9812345, longitude=77.6412345, approval_status="approved", is_available=True)
        db.session.add_all([category, self.profile])
        db.session.flush()
        self.service = Service(provider_id=self.profile.id, name="Tap repair", price=500, is_active=True)
        db.session.add(self.service)
        self.customer = User(full_name="Alex Customer", email="alex@example.com",
            password_hash=generate_password_hash("MapPass123!"), role="customer", is_active=True,
            locality="Indiranagar")
        db.session.add(self.customer)
        db.session.flush()
        self.booking = Booking(customer_id=self.customer.id, provider_id=self.profile.id,
            service_id=self.service.id, scheduled_start=datetime.combine(date.today()+timedelta(days=3), time(10)),
            scheduled_end=datetime.combine(date.today()+timedelta(days=3), time(11)), status="accepted")
        db.session.add(self.booking)
        db.session.add(Availability(provider_id=self.profile.id, weekday=self.booking.scheduled_start.weekday(),
            start_time=time(9), end_time=time(12), slot_minutes=60, is_active=True))
        db.session.commit()

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.context.pop()
        self.upload_temp.cleanup()

    def login_customer(self):
        return self.client.post("/login", data={"email": "alex@example.com", "password": "MapPass123!"}, follow_redirects=True)

    def test_exact_location_is_only_returned_for_accepted_customer(self):
        public = self.client.get(f"/providers/{self.profile.id}")
        self.assertEqual(public.status_code, 200)
        self.assertNotIn(b"42 Private Street", public.data)
        self.assertNotIn(b"12.9812345", public.data)
        self.assertIn(b"Approximate service area", public.data)

        self.login_customer()
        accepted_profile = self.client.get(f"/providers/{self.profile.id}")
        self.assertIn(b"42 Private Street, Indiranagar", accepted_profile.data)
        self.assertIn(b"12.9812345", accepted_profile.data)
        self.assertIn(b"Get directions", accepted_profile.data)

        accepted_booking = self.client.get("/account/bookings")
        self.assertEqual(accepted_booking.status_code, 200)
        self.assertIn(b"42 Private Street, Indiranagar", accepted_booking.data)
        self.assertIn(b"leaflet@1.9.4/dist/leaflet.css", accepted_booking.data)
        with open("app/static/js/maps.js", encoding="utf-8") as map_script:
            self.assertIn("OpenStreetMap", map_script.read())

        booking_form = self.client.get(f"/providers/{self.profile.id}/book")
        self.assertEqual(booking_form.status_code, 200)
        self.assertNotIn(b"42 Private Street", booking_form.data)

    def test_provider_editor_exposes_draggable_pin_and_saves_coordinates(self):
        self.client.post("/login", data={"email": "morgan@example.com", "password": "MapPass123!"}, follow_redirects=True)
        editor = self.client.get("/provider/profile")
        self.assertEqual(editor.status_code, 200)
        self.assertIn(b"data-editable=\"true\"", editor.data)
        response = self.client.post("/provider/profile", data={
            "headline": "Morgan Plumbing", "category_id": str(self.profile.category_id),
            "description": self.profile.description, "experience_years": "5",
            "price_min": "500", "price_max": "3000", "phone": "9876543210",
            "address": "42 Private Street, Indiranagar", "locality": "Indiranagar",
            "service_area": "Indiranagar and nearby areas", "latitude": "12.9900000",
            "longitude": "77.6500000",
        }, follow_redirects=True)
        self.assertEqual(response.status_code, 200)
        db.session.refresh(self.profile)
        self.assertAlmostEqual(float(self.profile.latitude), 12.99)
        self.assertAlmostEqual(float(self.profile.longitude), 77.65)

    def test_provider_can_upload_work_gallery_photos(self):
        self.client.post("/login", data={"email": "morgan@example.com", "password": "MapPass123!"}, follow_redirects=True)
        fields = [
            ("headline", "Morgan Plumbing"), ("category_id", str(self.profile.category_id)),
            ("description", self.profile.description), ("experience_years", "5"),
            ("price_min", "500"), ("price_max", "3000"), ("phone", "9876543210"),
            ("address", "42 Private Street, Indiranagar"), ("locality", "Indiranagar"),
            ("service_area", "Indiranagar and nearby areas"), ("latitude", "12.9812345"),
            ("longitude", "77.6412345"),
            ("gallery_photos", (BytesIO(b"\x89PNG\r\n\x1a\nsmall-image-content"), "repair.png")),
        ]
        response = self.client.post("/provider/profile", data=MultiDict(fields),
            content_type="multipart/form-data", follow_redirects=True)
        self.assertEqual(response.status_code, 200)
        db.session.refresh(self.profile)
        self.profile.approval_status = "approved"
        db.session.commit()
        public = self.client.get(f"/providers/{self.profile.id}")
        self.assertIn(b"Provider photo gallery", public.data)
        self.assertIn(b"uploads/provider-", public.data)


if __name__ == "__main__":
    unittest.main()
