import unittest
from datetime import datetime, timedelta, timezone

from app import create_app
from app.map_data import provider_map_data
from app.models import Category, ProviderProfile, User
from config import Config
from extensions import db
from werkzeug.security import generate_password_hash


class ProviderPresenceTest(unittest.TestCase):
    def setUp(self):
        test_config = type("TestConfig", (Config,), {
            "TESTING": True, "WTF_CSRF_ENABLED": False,
            "SQLALCHEMY_DATABASE_URI": "sqlite://", "SECRET_KEY": "presence-test-secret",
        })
        self.app = create_app(test_config); self.client = self.app.test_client()
        self.context = self.app.app_context(); self.context.push(); db.create_all()
        user = User(full_name="Demo Pro", email="pro@example.com", role="provider", is_active=True,
            email_verified=True, password_hash=generate_password_hash("PresencePass123!"),
            locality="Edappally", district="Ernakulam", city="Kochi")
        category = Category(name="Plumber", slug="plumber", is_active=True)
        db.session.add_all([user, category]); db.session.flush()
        self.profile = ProviderProfile(user_id=user.id, category_id=category.id, headline="Demo Pro",
            description="A local professional available to help with service requests.", service_area="Edappally",
            address="Private provider address", latitude=10.0261, longitude=76.3089,
            approval_status="approved", is_available=True)
        db.session.add(self.profile); db.session.commit()

    def tearDown(self):
        db.session.remove(); db.drop_all(); self.context.pop()

    def test_explicit_online_consent_heartbeat_approximation_and_offline_clear(self):
        self.client.post("/login", data={"email": "pro@example.com", "password": "PresencePass123!"}, follow_redirects=True)
        refused = self.client.post("/provider/presence", data={"action": "online", "latitude": "10.02", "longitude": "76.3"})
        self.assertEqual(refused.status_code, 400)
        online = self.client.post("/provider/presence", data={"action": "online", "consent": "yes",
            "latitude": "10.0261234", "longitude": "76.3089123"})
        self.assertEqual(online.status_code, 200)
        db.session.refresh(self.profile)
        public = provider_map_data(self.profile)
        self.assertTrue(public["online"])
        self.assertEqual(public["latitude"], 10.026)
        heartbeat = self.client.post("/provider/presence/heartbeat", data={"latitude": "10.03", "longitude": "76.31"})
        self.assertEqual(heartbeat.status_code, 200)
        db.session.refresh(self.profile)
        self.profile.last_seen_at = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(minutes=3)
        db.session.commit()
        self.assertFalse(provider_map_data(self.profile)["online"])
        self.assertFalse(self.client.get("/api/provider/requests").json["online"])
        refreshed = self.client.post("/provider/presence/heartbeat", data={"latitude": "10.0159", "longitude": "76.3419"})
        self.assertEqual(refreshed.status_code, 200)
        self.assertTrue(self.client.get("/api/provider/requests").json["online"])
        self.client.post("/provider/presence/offline")
        db.session.refresh(self.profile)
        self.assertFalse(self.profile.online_opt_in)
        self.assertIsNone(self.profile.live_latitude)
        self.assertIsNone(self.profile.last_seen_at)


if __name__ == "__main__":
    unittest.main()
