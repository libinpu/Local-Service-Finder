import unittest

from app import create_app
from app.models import Category, User
from config import Config
from extensions import db
from scripts.add_kerala_demo import seed_kerala_demo
from werkzeug.security import generate_password_hash


class KeralaSeedTest(unittest.TestCase):
    def test_seed_is_repeatable_and_preserves_existing_rows(self):
        test_config = type("TestConfig", (Config,), {
            "TESTING": True, "SQLALCHEMY_DATABASE_URI": "sqlite://", "SECRET_KEY": "kerala-seed-test",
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
            self.assertEqual(User.query.filter_by(email="provider01@kerala-demo.local").count(), 1)
            self.assertFalse(User.query.filter_by(email="provider4@demo.local").one().is_active)
            self.assertEqual(User.query.filter_by(email="customer01@kerala-demo.local").count(), 1)
            self.assertEqual(Category.query.filter_by(slug="air-conditioner").one().name_ml, "എയർ കണ്ടീഷണർ സർവീസ്")
            self.assertEqual(User.query.filter_by(email="provider01@kerala-demo.local").one().district, "Thiruvananthapuram")
            db.session.remove(); db.drop_all()


if __name__ == "__main__":
    unittest.main()
