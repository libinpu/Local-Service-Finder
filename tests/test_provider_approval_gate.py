import unittest
from urllib.parse import parse_qs, urlparse
from unittest.mock import patch

from app import create_app
from app.models import Category, Notification, ProviderProfile, Service, User
from config import Config
from extensions import db
from werkzeug.security import generate_password_hash


class ProviderApprovalGateTest(unittest.TestCase):
    def setUp(self):
        test_config = type("TestConfig", (Config,), {
            "TESTING": True, "WTF_CSRF_ENABLED": False,
            "SQLALCHEMY_DATABASE_URI": "sqlite://", "SECRET_KEY": "approval-test-secret",
        })
        self.app = create_app(test_config)
        self.client = self.app.test_client()
        self.context = self.app.app_context()
        self.context.push()
        db.create_all()
        self.category = Category(name="Electrician", slug="electrician", icon="bolt", is_active=True)
        self.admin = User(full_name="Admin User", email="admin@example.com",
            password_hash=generate_password_hash("ApprovalPass123!"), role="admin", is_active=True)
        db.session.add_all([self.category, self.admin])
        db.session.commit()

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.context.pop()

    def register_provider(self, name, email):
        with patch("app.email_otp.secrets.randbelow", return_value=123456):
            response = self.client.post("/register/provider", data={
                "full_name": name, "email": email, "phone": "9876543210", "locality": "Indiranagar",
                "category_id": str(self.category.id), "password": "ApprovalPass123!",
                "confirm_password": "ApprovalPass123!", "headline": f"{name} Electrical",
                "description": "Experienced electrician offering safe electrical repairs and installations.",
                "service_area": "Indiranagar and nearby areas", "experience_years": "8",
                "price_min": "500", "price_max": "3000", "address": "12 Example Road",
                "latitude": "12.9784", "longitude": "77.6408", "service_name": "Wiring repair",
                "service_price": "500", "service_price_unit": "per visit",
            }, follow_redirects=True)
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"verification code was printed in the server terminal", response.data)
        user = User.query.filter_by(email=email).one()
        verification = self.client.post("/verify-email", data={"email": email, "otp": "123456", "action": "verify"}, follow_redirects=True)
        self.assertTrue(user.email_verified)
        self.assertIn(b"Your account is waiting for admin approval.", verification.data)
        return user.provider_profile

    def complete_profile(self, profile):
        profile.headline = "Local electrical repairs"
        profile.description = "Experienced electrician offering safe electrical repairs and installations."
        profile.address = "12 Example Road"
        profile.service_area = "Indiranagar and nearby areas"
        profile.price_min, profile.price_max = 500, 3000
        profile.latitude, profile.longitude = 12.9784, 77.6408
        profile.user.phone = "9876543210"
        profile.user.locality = "Indiranagar"
        db.session.add(Service(provider_id=profile.id, name="Wiring repair", is_active=True))
        db.session.commit()

    def admin_login(self):
        self.client.post("/login", data={"email": self.admin.email, "password": "ApprovalPass123!"}, follow_redirects=True)

    def test_valid_provider_registration_redirects_to_email_otp(self):
        with patch("app.email_otp.secrets.randbelow", return_value=123456):
            response = self.client.post("/register/provider", data={
                "full_name": "Redirect Provider", "email": "redirect-provider@example.com",
                "phone": "9876543210", "locality": "Edappally", "category_id": str(self.category.id),
                "password": "ApprovalPass123!", "confirm_password": "ApprovalPass123!",
                "headline": "Redirect Provider Services",
                "description": "Experienced electrician offering safe electrical repairs and installations.",
                "service_area": "Ernakulam", "experience_years": "8", "price_min": "500",
                "price_max": "3000", "address": "12 Example Road", "latitude": "10.0261",
                "longitude": "76.3089", "service_name": "Wiring repair", "service_price": "500",
                "service_price_unit": "per visit",
            })
        self.assertEqual(response.status_code, 302)
        location = urlparse(response.headers["Location"])
        self.assertEqual(location.path, "/verify-email")
        self.assertEqual(parse_qs(location.query).get("email"), ["redirect-provider@example.com"])
        user = User.query.filter_by(email="redirect-provider@example.com").one()
        self.assertFalse(user.email_verified)
        self.assertIsNotNone(user.otp_hash)

    def test_pending_approved_and_rejected_provider_login(self):
        pending_profile = self.register_provider("Pending Provider", "pending@example.com")
        login_attempt = self.client.post("/login", data={"email": "pending@example.com",
            "password": "ApprovalPass123!"}, follow_redirects=True)
        self.assertIn(b"Your account is waiting for admin approval.", login_attempt.data)
        self.assertEqual(self.client.get("/dashboard/provider").status_code, 302)

        self.complete_profile(pending_profile)
        self.admin_login()
        approved = self.client.post(f"/admin/providers/{pending_profile.id}/decision",
            data={"action": "approve"}, follow_redirects=True)
        self.assertEqual(approved.status_code, 200)
        self.assertEqual(Notification.query.filter_by(user_id=pending_profile.user_id, kind="provider_approved").count(), 1)
        self.client.post("/logout", follow_redirects=True)
        signed_in = self.client.post("/login", data={"email": "pending@example.com",
            "password": "ApprovalPass123!"}, follow_redirects=True)
        self.assertEqual(signed_in.status_code, 200)
        self.assertEqual(self.client.get("/dashboard/provider").status_code, 200)

        self.client.post("/logout", follow_redirects=True)
        rejected_profile = self.register_provider("Rejected Provider", "rejected@example.com")
        self.complete_profile(rejected_profile)
        self.admin_login()
        self.client.post(f"/admin/providers/{rejected_profile.id}/decision",
            data={"action": "reject", "reason": "Please add proof of your professional licence."}, follow_redirects=True)
        self.assertEqual(Notification.query.filter_by(user_id=rejected_profile.user_id, kind="provider_rejected").count(), 1)
        self.client.post("/logout", follow_redirects=True)
        rejected_login = self.client.post("/login", data={"email": "rejected@example.com",
            "password": "ApprovalPass123!"}, follow_redirects=True)
        self.assertIn(b"Please add proof of your professional licence.", rejected_login.data)
        self.assertEqual(self.client.get("/dashboard/provider").status_code, 302)

    def test_customer_and_admin_login_are_unchanged(self):
        customer = User(full_name="Customer User", email="customer@example.com",
            password_hash=generate_password_hash("ApprovalPass123!"), role="customer", is_active=True)
        db.session.add(customer)
        db.session.commit()
        response = self.client.post("/login", data={"email": customer.email,
            "password": "ApprovalPass123!"}, follow_redirects=True)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.client.get("/dashboard/customer").status_code, 200)


if __name__ == "__main__":
    unittest.main()
