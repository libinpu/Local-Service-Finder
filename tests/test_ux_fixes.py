import unittest
from unittest.mock import patch

from werkzeug.security import generate_password_hash

from app import create_app
from app.models import Category, ProviderProfile, User
from extensions import db


class UxFixesConfig:
    TESTING = True
    WTF_CSRF_ENABLED = False
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SECRET_KEY = "ux-fixes-test"
    SMTP_HOST = ""
    NOMINATIM_CONTACT = "test@example.com"
    LOCALITY_COORDINATES = {"Edappally": (10.0261, 76.3089), "Indiranagar": (12.9784, 77.6408)}
    LOCALITY_DISTRICTS = {"Edappally": "Ernakulam"}
    KERALA_DISTRICTS = ["Ernakulam"]
    RANKING_WEIGHTS = {"rating": 0.4, "sentiment": 0.2, "distance": 0.25, "availability": 0.15}
    RANKING_PRIOR_RATING = 4.0
    RANKING_MAX_DISTANCE_KM = 25


class UxFixesTest(unittest.TestCase):
    def setUp(self):
        self.app = create_app(UxFixesConfig)
        self.client = self.app.test_client()
        self.ctx = self.app.app_context()
        self.ctx.push()
        db.create_all()
        self.cat = Category(name="Plumber", slug="plumber", icon="plumber", is_active=True)
        self.inactive_cat = Category(name="Cleaner", slug="cleaner", icon="cleaner", is_active=False)
        user = User(
            full_name="Meera Plumber",
            email="meera@example.com",
            password_hash=generate_password_hash("StrongPass123!"),
            role="provider",
            is_active=True,
            email_verified=True,
            district="Ernakulam",
            locality="Edappally",
        )
        db.session.add_all([self.cat, self.inactive_cat, user])
        db.session.flush()
        self.profile = ProviderProfile(
            user_id=user.id,
            category_id=self.cat.id,
            headline="Meera Plumbing",
            description="Reliable plumbing repairs across Edappally.",
            experience_years=4,
            price_min=400,
            price_max=900,
            address="Demo Lane",
            service_area="Edappally, Ernakulam",
            latitude=10.0261,
            longitude=76.3089,
            approval_status="approved",
            is_available=True,
        )
        db.session.add(self.profile)
        db.session.commit()

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.ctx.pop()

    def test_home_nav_location_chip_and_kerala_map(self):
        html = self.client.get("/").get_data(as_text=True)
        self.assertIn("data-location-chip", html)
        self.assertIn('title="Location: Not set"', html)
        self.assertIn('data-center-lat="10.5"', html)
        self.assertIn('data-center-lon="76.3"', html)
        self.assertIn("leaflet.css", html)
        self.assertIn("Choose manually", html)
        self.assertNotIn("??????", html)

    def test_location_js_error_handling_and_retry(self):
        js = self.client.get("/static/js/app.js").get_data(as_text=True)
        self.assertIn("enableHighAccuracy: true, timeout: 15000", js)
        self.assertIn("enableHighAccuracy: false, timeout: 15000", js)
        self.assertIn("Location permission is blocked", js)
        self.assertIn("Windows location service", js)
        self.assertIn("Location request timed out", js)
        self.assertIn("console.warn('LocalMate geolocation error:'", js)
        self.assertIn("chipEl.title = `Location: ${label}`", js)
        self.assertIn("openLocationModal(msg)", js)

    def test_favicon_route_returns_the_local_brand_icon(self):
        response = self.client.get("/favicon.ico")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.mimetype, "image/svg+xml")
        self.assertIn(b"<svg", response.data)

    def test_service_booking_wizard_and_simplified_home(self):
        home_html = self.client.get("/").get_data(as_text=True)
        self.assertNotIn("trust-strip", home_html)
        self.assertNotIn("most-booked-section", home_html)
        self.assertIn(f"/book/service/{self.cat.id}", home_html)
        self.assertIn('aria-current="page"', home_html)

        wizard_html = self.client.get(f"/book/service/{self.cat.id}?latitude=10.0261&longitude=76.3089&radius=5").get_data(as_text=True)
        self.assertIn("data-wizard-screen=\"1\"", wizard_html)
        self.assertIn("data-wizard-screen=\"7\"", wizard_html)
        self.assertIn("Step 1 of 7", wizard_html)
        self.assertIn("Meet your nearby professionals", wizard_html)
        self.assertIn("Order summary", wizard_html)
        self.assertIn("data-step-jump=\"7\"", wizard_html)
        self.assertIn("estimated service cost", wizard_html.lower())
        self.assertIn("booking-location-map", wizard_html)
        self.assertIn("BEST MATCH", wizard_html)
        self.assertIn('name="radius" value="10"', wizard_html)
        self.assertIn("Choose a provider", wizard_html)
        self.assertIn("Meera Plumber", wizard_html)
        self.assertIn("booking-wizard.js", wizard_html)

        empty_html = self.client.get(f"/book/service/{self.cat.id}?latitude=8.5231&longitude=76.9635&radius=5").get_data(as_text=True)
        self.assertIn("No providers within 5 km", empty_html)

    def test_booking_service_checkbox_is_native_and_updates_order_summary(self):
        from app.models import Service
        db.session.add(Service(provider_id=self.profile.id, name="Tap repair", price=450,
            price_unit="per visit", is_active=True))
        db.session.commit()
        path = f"/book/service/{self.cat.id}?latitude=10.0261&longitude=76.3089&radius=5"
        response = self.client.get(path)
        html = response.get_data(as_text=True)
        js = self.client.get("/static/js/booking-wizard.js").get_data(as_text=True)
        css = self.client.get("/static/css/marketplace-ui.css").get_data(as_text=True)

        self.assertRegex(html, r'<label class="subservice-option"><input type="checkbox" name="service_option"')
        self.assertIn('data-service-price="', html)
        self.assertIn("const selectedOptions", js)
        self.assertIn("amounts.reduce", js)
        self.assertIn("data-summary-mobile-count", html)
        self.assertIn("data-summary-mobile-total", html)
        self.assertIn("data-summary-mobile-service", html)
        self.assertIn("selectedServices.length === 0 ? 'Choose a service'", js)
        self.assertIn("`${selectedServices[0]} + ${selectedServices.length - 1} more`", js)
        self.assertIn("mobileService.textContent = summaryServiceName", js)
        self.assertIn("mobileCount.textContent", js)
        self.assertIn("mobileTotal.textContent", js)
        self.assertIn("subservice-option input[type=checkbox]{position:static", css)
        self.assertNotIn("service_option.*addEventListener('click'", js)

    def test_booking_assignment_cards_are_exclusive_keyboard_operable_and_sent(self):
        path = f"/book/service/{self.cat.id}?latitude=10.0261&longitude=76.3089&radius=5"
        html = self.client.get(path).get_data(as_text=True)
        js = self.client.get("/static/js/booking-wizard.js").get_data(as_text=True)
        css = self.client.get("/static/css/marketplace-ui.css").get_data(as_text=True)

        self.assertEqual(html.count('name="assign_mode"'), 2)
        self.assertIn('type="radio" name="assign_mode" value="auto" checked', html)
        self.assertIn('type="radio" name="assign_mode" value="choose"', html)
        self.assertIn("event.key === 'Enter'", js)
        self.assertIn("assign_mode: checked('assign_mode')?.value || 'auto'", js)
        self.assertIn(".assignment-card>input[type=radio]", css)
        self.assertIn("opacity:1", css[css.index(".assignment-card>input[type=radio]"):])

    def test_services_page_and_breadcrumbs(self):
        html = self.client.get("/services").get_data(as_text=True)
        self.assertIn("All services", html)
        self.assertIn("Plumber", html)
        self.assertNotIn("Cleaner", html)
        self.assertIn("1 provider", html)

        profile_html = self.client.get(f"/providers/{self.profile.id}").get_data(as_text=True)
        self.assertIn("breadcrumb", profile_html)
        self.assertIn("Share on WhatsApp", profile_html)
        self.assertIn("0 jobs completed", profile_html)

    def test_reverse_geocode_endpoint(self):
        fake = {
            "display_name": "Edappally, Kochi, Kerala, India",
            "short_name": "Edappally, Kochi",
            "in_kerala": True,
            "lat": 10.0261,
            "lon": 76.3089,
            "attribution": "© OpenStreetMap contributors",
        }
        with patch("app.main._nominatim_reverse", return_value=fake):
            resp = self.client.get("/api/location/reverse?lat=10.0261&lon=76.3089")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.get_json()["short_name"], "Edappally, Kochi")
        self.assertTrue(resp.get_json()["in_kerala"])

    def test_assistant_intents_and_fallback(self):
        self.assertEqual(self.client.post("/api/assistant/chat", json={"message": "hii"}).get_json()["intent"], "greeting")
        self.assertEqual(self.client.post("/api/assistant/chat", json={"message": "how are you"}).get_json()["intent"], "how_are_you")
        self.assertEqual(self.client.post("/api/assistant/chat", json={"message": "thanks"}).get_json()["intent"], "thanks")
        help_data = self.client.post("/api/assistant/chat", json={"message": "help"}).get_json()
        self.assertEqual(help_data["intent"], "help")
        self.assertEqual(len(help_data["suggestions"]), 4)
        fb_data = self.client.post("/api/assistant/chat", json={"message": "xyzzy foobar"}).get_json()
        self.assertEqual(fb_data["intent"], "fallback")
        self.assertEqual(len(fb_data["suggestions"]), 4)
        ml_data = self.client.post("/api/assistant/chat", json={"message": "pipe pottunnu Edappally"}).get_json()
        self.assertEqual(len(ml_data["providers"]), 1)
