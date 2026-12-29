import re
import unittest

from app import create_app
from app.models import Category, ProviderProfile, User
from config import Config
from extensions import db
from werkzeug.security import generate_password_hash


class MarketplaceUiTest(unittest.TestCase):
    def setUp(self):
        test_config = type("TestConfig", (Config,), {
            "TESTING": True, "WTF_CSRF_ENABLED": False,
            "SQLALCHEMY_DATABASE_URI": "sqlite://", "SECRET_KEY": "marketplace-ui-secret",
        })
        self.app = create_app(test_config)
        self.client = self.app.test_client()
        self.context = self.app.app_context()
        self.context.push()
        db.create_all()
        self.category = Category(name="Plumbing", slug="plumbing", icon="droplet", is_active=True)
        db.session.add(self.category)
        for number in range(10):
            user = User(full_name=f"Provider {number:02d}", email=f"provider{number}@example.com",
                password_hash=generate_password_hash("MarketPass123!"), role="provider", is_active=True,
                locality="Edappally", district="Ernakulam")
            profile = ProviderProfile(user=user, category=self.category,
                headline=f"Plumbing {number}", description="Skilled plumbing services for nearby homes and businesses.",
                service_area="Edappally area", address="Private address", latitude=10.0261,
                longitude=76.3089, price_min=100 + number * 50, price_max=500 + number * 50,
                approval_status="approved", is_available=True)
            db.session.add(profile)
        db.session.commit()

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.context.pop()

    def test_marketplace_cards_filters_and_pagination(self):
        params = "category=1&locality=Edappally&district=Ernakulam&sort=price&radius=25&latitude=10.0261&longitude=76.3089&price_from=100&price_to=600"
        first_page = self.client.get(f"/search?{params}")
        self.assertEqual(first_page.status_code, 200)
        names = re.findall(rb'<h2><a[^>]*>([^<]+)</a></h2>', first_page.data)
        self.assertEqual(len(names), 9)
        self.assertIn(b"Book now", first_page.data)
        self.assertIn(b"Accepting bookings", first_page.data)
        self.assertIn(b"Nearest first", first_page.data)
        self.assertIn(b"data-filter-toggle", first_page.data)
        self.assertIn(b"data-search-map-toggle", first_page.data)
        self.assertIn(b"data-map-lat=", first_page.data)
        self.assertIn(b"km away", first_page.data)
        self.assertIn(b"pagination", first_page.data)
        self.assertIn(b"sort=price", first_page.data)

        page_two = self.client.get(f"/search?{params}&page=2")
        self.assertEqual(page_two.status_code, 200)
        self.assertEqual(len(re.findall(rb'<h2><a[^>]*>([^<]+)</a></h2>', page_two.data)), 1)
        empty = self.client.get("/search?category=nonexistent&radius=25")
        self.assertIn(b"No providers found", empty.data)

    def test_shared_marketplace_shell_has_accessible_menu_without_theme_toggle(self):
        home = self.client.get("/")
        self.assertEqual(home.status_code, 200)
        self.assertNotIn(b"data-theme-toggle", home.data)
        self.assertNotIn(b"theme-icon-sun", home.data)
        self.assertNotIn(b"theme-icon-moon", home.data)
        self.assertIn(b"Allow location to find professionals near you", home.data)
        self.assertIn(b"data-first-location-allow", home.data)
        script = self.app.static_folder + "/js/app.js"
        with open(script, encoding="utf-8") as source:
            app_js = source.read()
        self.assertIn("event.key === 'Escape'", app_js)
        self.assertIn("profileMenus.forEach", app_js)
        css = self.app.static_folder + "/css/marketplace-ui.css"
        with open(css, encoding="utf-8") as source:
            ui_css = source.read()
        self.assertIn("position:absolute", ui_css)
        self.assertNotIn(".theme-icon-moon", ui_css)
        verify = self.client.get("/verify-email?email=customer@example.com")
        self.assertEqual(verify.status_code, 200)
        self.assertEqual(verify.data.count(b'class="input otp-digit"'), 6)
        self.assertIn(b'id="otp-value"', verify.data)
        for image in ("electrician.webp", "plumber.webp", "carpenter.webp", "mechanic.webp",
                      "painter.webp", "tutor.webp", "cleaner.webp", "appliance-repair.webp",
                      "hero-professionals.webp", "provider-banner.webp", "provider-cover.webp",
                      "indian-home.webp", "repair-work.webp"):
            self.assertTrue(__import__("os").path.isfile(self.app.static_folder + "/images/" + image), image)

    def test_booking_and_search_have_desktop_and_mobile_layout_rules(self):
        with open(self.app.static_folder + "/css/marketplace-ui.css", encoding="utf-8") as source:
            ui_css = source.read()
        with open(self.app.static_folder + "/css/marketplace.css", encoding="utf-8") as source:
            search_css = source.read()
        self.assertIn("grid-template-columns:minmax(0,2fr) minmax(300px,.94fr)", ui_css)
        self.assertIn("@media(max-width:760px)", ui_css)
        self.assertIn(".order-summary{position:fixed", ui_css)
        self.assertIn("<details class=\"order-summary\" data-order-summary>", self.client.get("/book/service/1").get_data(as_text=True))
        self.assertIn("body:has(.booking-page) .assistant{display:none!important}", ui_css)
        self.assertIn(".header-location-chip [data-location-chip-label]{min-width:0", ui_css)
        self.assertIn(".menu-toggle{display:grid", ui_css)
        self.assertIn("@media(max-width:420px)", ui_css)
        self.assertIn(".marketplace-card{grid-template-columns:112px", search_css)
        self.assertIn("@media(max-width:760px)", search_css)
        self.assertIn("@media(max-width:420px)", search_css)


if __name__ == "__main__":
    unittest.main()
