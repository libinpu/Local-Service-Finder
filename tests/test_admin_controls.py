import unittest
from datetime import datetime, timezone
from werkzeug.security import check_password_hash

from app import create_app
from app.models import Category, Notification, ProviderProfile, Service, User
from config import Config
from extensions import db
from werkzeug.security import generate_password_hash


class AdminControlTest(unittest.TestCase):
    def setUp(self):
        test_config = type("AdminTestConfig", (Config,), {
            "TESTING": True, "WTF_CSRF_ENABLED": False,
            "SQLALCHEMY_DATABASE_URI": "sqlite://", "SECRET_KEY": "admin-test-secret",
        })
        self.app = create_app(test_config)
        self.client = self.app.test_client()
        self.context = self.app.app_context(); self.context.push()
        db.create_all()
        self.category = Category(name="Plumbing", slug="plumbing", icon="droplet", is_active=True)
        db.session.add(self.category)
        self.admin = self.user("Admin", "admin@example.test", "admin")
        self.customer = self.user("Customer", "customer@example.test", "customer")
        self.provider_user = self.user("Provider", "provider@example.test", "provider")
        self.provider = self.profile(self.provider_user, "pending")
        self.approved_user = self.user("Approved Provider", "approved@example.test", "provider")
        self.approved = self.profile(self.approved_user, "approved")
        db.session.add(Service(provider_id=self.provider.id, name="Tap repair", price=500, is_active=True))
        db.session.add(Service(provider_id=self.approved.id, name="Pipe repair", price=600, is_active=True))
        db.session.commit()

    def tearDown(self):
        db.session.remove(); db.drop_all(); self.context.pop()

    @staticmethod
    def user(name, email, role):
        user = User(full_name=name, email=email, password_hash=generate_password_hash("AdminTest123!"),
                    role=role, is_active=True, email_verified=True, phone="9876543210",
                    locality="Edappally", district="Ernakulam")
        db.session.add(user); db.session.flush()
        return user

    def profile(self, user, status):
        profile = ProviderProfile(user_id=user.id, category_id=self.category.id, headline="Local plumber",
            description="Experienced home plumbing repairs and installations for local families.",
            experience_years=5, price_min=500, price_max=2000, address="Example Road",
            service_area="Edappally", latitude=10.0261, longitude=76.3089,
            approval_status=status, is_available=True)
        db.session.add(profile); db.session.flush()
        return profile

    def login(self, email):
        user = User.query.filter_by(email=email).one()
        with self.client.session_transaction() as session:
            session["_user_id"] = str(user.id)
            session["_fresh"] = True
        return None

    def test_customer_and_provider_cannot_open_admin_pages(self):
        pages = ("/admin/providers", "/admin/users", "/admin/bookings", "/admin/live", "/admin/analytics")
        for user in (self.customer, self.provider_user):
            self.client = self.app.test_client()
            self.login(user.email)
            for path in pages:
                with self.subTest(user=user.role, path=path):
                    response = self.client.get(path)
                    self.assertEqual(response.status_code, 403, response.location)

    def test_approve_reject_and_suspend_notify_provider(self):
        self.login(self.admin.email)
        for path in ("/admin/providers", "/admin/users", "/admin/bookings", "/admin/live",
                     "/admin/analytics", "/admin/categories", "/admin/reviews", "/admin/reports", "/admin/audit"):
            with self.subTest(admin_page=path):
                self.assertEqual(self.client.get(path).status_code, 200)
        self.assertEqual(self.client.get("/admin/providers?status=pending").status_code, 200)
        response = self.client.post(f"/admin/providers/{self.provider.id}/decision", data={"action": "approve"})
        self.assertEqual(response.status_code, 302)
        db.session.refresh(self.provider)
        self.assertEqual(self.provider.approval_status, "approved")
        self.assertEqual(Notification.query.filter_by(user_id=self.provider_user.id).count(), 1)

        rejected_user = self.user("Second Provider", "second@example.test", "provider")
        rejected = self.profile(rejected_user, "pending"); db.session.commit()
        response = self.client.post(f"/admin/providers/{rejected.id}/decision", data={"action": "reject", "reason": "Please add licensing details."})
        self.assertEqual(response.status_code, 302)
        db.session.refresh(rejected)
        self.assertEqual(rejected.approval_status, "rejected")
        self.assertTrue(rejected.approval_reason)
        self.assertEqual(Notification.query.filter_by(user_id=rejected_user.id).count(), 1)

        response = self.client.post(f"/admin/providers/{self.approved.id}/decision", data={"action": "suspend"})
        self.assertEqual(response.status_code, 302)
        db.session.refresh(self.approved_user)
        self.assertFalse(self.approved_user.is_active)
        response = self.client.post(f"/admin/providers/{self.approved.id}/decision", data={"action": "reactivate"})
        self.assertEqual(response.status_code, 302)
        db.session.refresh(self.approved_user)
        self.assertTrue(self.approved_user.is_active)
        self.assertEqual(Notification.query.filter_by(user_id=self.approved_user.id).count(), 2)

    def test_reset_admin_password_updates_hash_and_clears_lockouts(self):
        self.admin.otp_attempts = 5
        self.admin.otp_last_sent_at = datetime.now(timezone.utc).replace(tzinfo=None)
        db.session.commit()
        runner = self.app.test_cli_runner()
        result = runner.invoke(args=["reset-admin-password"], input="admin@example.test\nNewSecurePass123!\nNewSecurePass123!\n")
        self.assertEqual(result.exit_code, 0, result.output)
        db.session.refresh(self.admin)
        self.assertTrue(check_password_hash(self.admin.password_hash, "NewSecurePass123!"))
        self.assertEqual(self.admin.otp_attempts, 0)
        self.assertIsNone(self.admin.otp_last_sent_at)

        result = runner.invoke(args=["reset-admin-password"], input="customer@example.test\nNewSecurePass123!\nNewSecurePass123!\n")
        self.assertNotEqual(result.exit_code, 0)
        self.assertIn("No admin account exists", result.output)


if __name__ == "__main__":
    unittest.main()
