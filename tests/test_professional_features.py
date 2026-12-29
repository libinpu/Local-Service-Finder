import unittest
from unittest.mock import patch
from flask import g

from app import create_app
from app.models import AuditLog, Availability, Booking, Category, CustomerAddress, FavoriteProvider, Notification, ProviderProfile, Report, RescheduleRequest, Service, User
from config import Config
from extensions import db


class ProfessionalFeaturesTest(unittest.TestCase):
    def setUp(self):
        test_config = type("ProfessionalTestConfig", (Config,), {
            "TESTING": True, "WTF_CSRF_ENABLED": False,
            "SQLALCHEMY_DATABASE_URI": "sqlite://", "SECRET_KEY": "professional-test",
        })
        self.app = create_app(test_config)
        self.client = self.app.test_client()
        self.ctx = self.app.app_context(); self.ctx.push()
        db.create_all()
        self.category = Category(name="Electrical", slug="electrical", is_active=True)
        self.customer = User(full_name="Chris Customer", email="person@example.com", role="customer",
            email_verified=True, is_active=True, locality="Koramangala", password_hash="unused")
        self.provider_user = User(full_name="Morgan Provider", email="pro@example.com", role="provider",
            email_verified=True, is_active=True, locality="Koramangala", password_hash="unused")
        db.session.add_all([self.category, self.customer, self.provider_user]); db.session.flush()
        self.profile = ProviderProfile(user_id=self.provider_user.id, category_id=self.category.id,
            headline="Morgan Electrical", description="Reliable electrical repair, inspection and installation services for local homes.",
            service_area="Koramangala", address="10 Example Street", latitude=12.9352, longitude=77.6245,
            approval_status="approved", is_available=True)
        db.session.add(self.profile); db.session.flush()
        db.session.add(Service(provider_id=self.profile.id, name="Safety inspection", price=800, is_active=True))
        db.session.commit()

    def tearDown(self):
        db.session.remove(); db.drop_all(); self.ctx.pop()

    def login_customer(self):
        with self.client.session_transaction() as session:
            session["_user_id"] = str(self.customer.id)
            session["_fresh"] = True
        g.pop("_login_user", None)

    def test_profile_favorite_saved_address_and_shell(self):
        self.login_customer()
        response = self.client.get(f"/providers/{self.profile.id}")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Save provider", response.data)
        self.client.post(f"/providers/{self.profile.id}/favorite")
        self.assertEqual(FavoriteProvider.query.count(), 1)
        self.assertEqual(self.client.get("/account/profile").status_code, 200)
        bad = self.client.post("/account/addresses", data={"label": "Home", "address": "10 Main Road",
            "locality": "Koramangala", "latitude": "120", "longitude": "77", "accuracy": "20"})
        self.assertEqual(bad.status_code, 302)
        self.assertEqual(CustomerAddress.query.count(), 0)
        self.client.post("/account/addresses", data={"label": "Home", "address": "10 Main Road",
            "locality": "Koramangala", "latitude": "12.93", "longitude": "77.62", "accuracy": "80"})
        self.assertEqual(CustomerAddress.query.count(), 1)
        notice = Notification(user_id=self.customer.id, kind="test", title="Booking update", message="Status changed.")
        db.session.add(notice); db.session.commit()
        notifications = self.client.get("/account/notifications")
        self.assertEqual(notifications.status_code, 200)
        self.client.post(f"/account/notifications/{notice.id}/read")
        db.session.refresh(notice)
        self.assertTrue(notice.is_read)
        self.assertEqual(self.client.get("/sitemap.xml").status_code, 200)
        self.assertEqual(self.client.get("/offline").status_code, 200)
        self.assertEqual(self.client.get("/health").headers.get("X-Content-Type-Options"), "nosniff")

    def test_theme_header_and_role_dashboard_navigation(self):
        from pathlib import Path
        self.login_customer()
        customer_page = self.client.get("/dashboard/customer")
        self.assertEqual(customer_page.status_code, 200)
        self.assertIn(b'My bookings', customer_page.data)
        self.assertIn(b'My enquiries', customer_page.data)
        self.assertIn(b'class="profile-menu"', customer_page.data)
        self.assertIn(b'class="theme-icon theme-icon-sun"', customer_page.data)
        self.assertNotIn(b'<span>Theme</span>', customer_page.data)

        provider_client = self.app.test_client()
        with provider_client.session_transaction() as session:
            session["_user_id"] = str(self.provider_user.id)
            session["_fresh"] = True
        g.pop("_login_user", None)
        self.assertEqual(provider_client.get("/dashboard/provider").status_code, 200)

        admin = User(full_name="UI Admin", email="ui-admin@example.com", role="admin",
            email_verified=True, is_active=True, password_hash="unused")
        db.session.add(admin); db.session.commit()
        admin_client = self.app.test_client()
        with admin_client.session_transaction() as session:
            session["_user_id"] = str(admin.id)
            session["_fresh"] = True
        g.pop("_login_user", None)
        admin_page = admin_client.get("/dashboard/admin")
        self.assertEqual(admin_page.status_code, 200)
        self.assertIn(b'Provider approvals', admin_page.data)

        css_path = Path(__file__).resolve().parents[1] / "app" / "static" / "css" / "app.css"
        css = css_path.read_text(encoding="utf-8")
        self.assertIn(".button-outline{width:auto;background:var(--card)", css)
        self.assertIn("--nav-text:#e2e8f0", css)
        self.assertIn("@media(max-width:900px)", css)

    def test_nominatim_lookup_is_cached_and_user_agent_identifies_app(self):
        from app import main
        main._geocode_cache.clear()
        main._geocode_last_request = 0
        fake = [{"display_name": "Koramangala, Bengaluru", "lat": 12.9352, "lon": 77.6245}]
        with patch("app.main._nominatim_lookup", return_value=fake) as lookup:
            first = self.client.get("/api/location/search?q=Koramangala").get_json()
            second = self.client.get("/api/location/search?q=Koramangala").get_json()
        self.assertEqual(first["results"], fake)
        self.assertEqual(second["results"], fake)
        self.assertEqual(lookup.call_count, 1)
        from io import BytesIO
        with patch("app.main.urlopen", return_value=BytesIO(b'[{"display_name":"Point","lat":"1","lon":"2"}]')) as opener:
            main._nominatim_lookup("test contact")
        headers = opener.call_args.args[0].headers
        self.assertIn("LocalMate/1.0", headers["User-agent"])

    def test_report_admin_resolution_audit_and_csv_export(self):
        self.login_customer()
        self.client.post("/reports", data={"provider_id": str(self.profile.id),
            "reason": "The listed address appears to be inaccurate."})
        self.assertEqual(Report.query.count(), 1)
        admin = User(full_name="Site Admin", email="admin@example.com", role="admin",
            email_verified=True, is_active=True, password_hash="unused")
        db.session.add(admin); db.session.commit()
        admin_client = self.app.test_client()
        with admin_client.session_transaction() as session:
            session["_user_id"] = str(admin.id); session["_fresh"] = True
        g.pop("_login_user", None)
        self.assertEqual(admin_client.get("/admin/reports").status_code, 200)
        self.assertEqual(admin_client.get("/admin/audit").status_code, 200)
        csv_response = admin_client.get("/admin/analytics.csv")
        self.assertEqual(csv_response.mimetype, "text/csv")
        admin_client.post("/admin/reports/1/decision", data={"action": "reviewed"})
        self.assertEqual(Report.query.one().status, "reviewed")
        self.assertEqual(AuditLog.query.filter_by(target_type="report").count(), 1)

    def test_auth_rate_limit_and_pwa_routes(self):
        last = None
        for _ in range(16):
            last = self.client.get("/login")
        self.assertEqual(last.status_code, 429)
        worker = self.client.get("/service-worker.js")
        self.assertEqual(worker.status_code, 200)
        self.assertEqual(worker.headers.get("Service-Worker-Allowed"), "/")
        worker.close()
        manifest = self.client.get("/static/manifest.webmanifest")
        self.assertEqual(manifest.status_code, 200)
        manifest.close()

    def test_reschedule_request_requires_other_party_acceptance(self):
        from datetime import datetime, time, timedelta
        original = datetime.now().replace(microsecond=0) + timedelta(days=14)
        proposed = original + timedelta(days=7)
        schedule = Availability(provider_id=self.profile.id, weekday=proposed.weekday(),
            start_time=time(17), end_time=time(21), slot_minutes=60, is_active=True)
        booking = Booking(customer_id=self.customer.id, provider_id=self.profile.id,
            service_id=Service.query.first().id, scheduled_start=original,
            scheduled_end=original + timedelta(hours=1), status="accepted")
        db.session.add_all([schedule, booking]); db.session.commit()
        customer_client, provider_client = self.app.test_client(), self.app.test_client()
        with customer_client.session_transaction() as session:
            session["_user_id"] = str(self.customer.id); session["_fresh"] = True
        g.pop("_login_user", None)
        response = customer_client.post(f"/account/bookings/{booking.id}/reschedule", data={
            "scheduled_start": proposed.replace(hour=18, minute=0).isoformat(timespec="minutes")})
        self.assertEqual(response.status_code, 302)
        change = RescheduleRequest.query.one()
        self.assertEqual(booking.scheduled_start, original)
        with provider_client.session_transaction() as session:
            session["_user_id"] = str(self.provider_user.id); session["_fresh"] = True
        g.pop("_login_user", None)
        decision = provider_client.post(f"/reschedules/{change.id}/decision", data={"action": "accept"})
        self.assertEqual(decision.status_code, 302)
        db.session.refresh(booking); db.session.refresh(change)
        self.assertEqual(change.status, "accepted")
        self.assertEqual(booking.scheduled_start, proposed.replace(hour=18, minute=0, second=0))


if __name__ == "__main__":
    unittest.main()
