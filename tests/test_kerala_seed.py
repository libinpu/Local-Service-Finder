import unittest

from app import create_app
from app.models import Category, Service, User
from config import Config
from extensions import db
from scripts.add_kerala_demo import seed_kerala_demo
from werkzeug.security import generate_password_hash


class KeralaSeedTest(unittest.TestCase):
    def test_seed_is_repeatable_and_preserves_existing_rows(self):
        test_config = type("TestConfig", (Config,), {
            "TESTING": True, "WTF_CSRF_ENABLED": False,
            "SQLALCHEMY_DATABASE_URI": "sqlite://", "SECRET_KEY": "kerala-seed-test",
        })
        app = create_app(test_config)
        with app.app_context():
            db.create_all()
            existing = User(full_name="Keep Existing", email="existing@example.com", role="customer",
                password_hash=generate_password_hash("ExistingPass123!"), locality="Edappally")
            old_demo = User(full_name="Old Bengaluru Demo", email="provider4@demo.local", role="provider",
                password_hash=generate_password_hash("ExistingPass123!"), locality="Jayanagar", city="Bengaluru")
            db.session.add_all([existing, old_demo]); db.session.commit()
        seed_kerala_demo(app)
        seed_kerala_demo(app)
        with app.app_context():
            self.assertEqual(User.query.filter_by(email="existing@example.com").one().full_name, "Keep Existing")
            self.assertEqual(User.query.filter_by(email="provider01@example.com").count(), 1)
            self.assertFalse(User.query.filter_by(email="provider4@demo.local").one().is_active)
            self.assertEqual(User.query.filter_by(email="customer01@example.com").count(), 1)
            self.assertEqual(Category.query.filter_by(slug="air-conditioner").one().name_ml, "എയർ കണ്ടീഷണർ സർവീസ്")
            self.assertEqual(User.query.filter_by(email="provider01@example.com").one().district, "Thiruvananthapuram")
            db.session.remove(); db.drop_all()

    def test_existing_demo_accounts_migrate_in_place_without_duplicate_rows(self):
        test_config = type("TestConfig", (Config,), {
            "TESTING": True, "WTF_CSRF_ENABLED": False,
            "SQLALCHEMY_DATABASE_URI": "sqlite://", "SECRET_KEY": "kerala-migration-test",
        })
        app = create_app(test_config)
        with app.app_context():
            db.create_all()
        seed_kerala_demo(app)
        with app.app_context():
            provider = User.query.filter_by(email="provider01@example.com").one()
            customer = User.query.filter_by(email="customer01@example.com").one()
            provider_id, customer_id = provider.id, customer.id
            profile_id = provider.provider_profile.id
            service_id = Service.query.filter_by(provider_id=profile_id).one().id
            provider.email = "provider01@kerala-demo.local"
            customer.email = "customer01@kerala-demo.local"
            db.session.commit()

        seed_kerala_demo(app)

        with app.app_context():
            provider = db.session.get(User, provider_id)
            customer = db.session.get(User, customer_id)
            self.assertEqual(provider.email, "provider01@example.com")
            self.assertEqual(customer.email, "customer01@example.com")
            self.assertEqual(provider.provider_profile.id, profile_id)
            self.assertEqual(Service.query.filter_by(provider_id=profile_id).one().id, service_id)
            self.assertEqual(User.query.filter_by(email="provider01@example.com").count(), 1)
            self.assertEqual(User.query.filter_by(email="customer01@example.com").count(), 1)
            self.assertEqual(User.query.filter(User.email.like("%@kerala-demo.local")).count(), 0)
            db.session.remove(); db.drop_all()

    def test_seeded_customer_and_provider_log_in_through_login_form(self):
        test_config = type("TestConfig", (Config,), {
            "TESTING": True, "WTF_CSRF_ENABLED": False,
            "SQLALCHEMY_DATABASE_URI": "sqlite://", "SECRET_KEY": "kerala-login-test",
        })
        app = create_app(test_config)
        with app.app_context():
            db.create_all()
        seed_kerala_demo(app)

        for email, expected_text in (("customer01@example.com", "Customer dashboard"),
                                     ("provider01@example.com", "Provider dashboard")):
            client = app.test_client()
            login_form = client.get("/login")
            self.assertEqual(login_form.status_code, 200)
            response = client.post("/login", data={
                "email": email, "password": "KeralaDemo123!",
            }, follow_redirects=True)
            self.assertEqual(response.status_code, 200)
            self.assertIn(expected_text.encode(), response.data)
            self.assertNotIn(b"Invalid email address", response.data)

        with app.app_context():
            db.session.remove(); db.drop_all()

    def test_legacy_address_collision_is_migrated_without_overwriting_or_deleting_rows(self):
        test_config = type("TestConfig", (Config,), {
            "TESTING": True, "WTF_CSRF_ENABLED": False,
            "SQLALCHEMY_DATABASE_URI": "sqlite://", "SECRET_KEY": "kerala-collision-test",
        })
        app = create_app(test_config)
        with app.app_context():
            db.create_all()
        seed_kerala_demo(app)
        with app.app_context():
            canonical = User.query.filter_by(email="provider01@example.com").one()
            canonical_id = canonical.id
            legacy = User(full_name="Preserved legacy provider", email="provider01@kerala-demo.local",
                role="provider", password_hash=generate_password_hash("KeralaDemo123!"))
            db.session.add(legacy)
            db.session.commit()
            legacy_id = legacy.id

        seed_kerala_demo(app)

        with app.app_context():
            self.assertEqual(db.session.get(User, canonical_id).email, "provider01@example.com")
            migrated = db.session.get(User, legacy_id)
            self.assertEqual(migrated.email, f"provider01-migrated-{legacy_id}@example.com")
            self.assertEqual(User.query.count(), 24)
            self.assertEqual(User.query.filter(User.email.like("%@kerala-demo.local")).count(), 0)
            db.session.remove(); db.drop_all()


if __name__ == "__main__":
    unittest.main()
