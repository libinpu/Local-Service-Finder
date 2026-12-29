import unittest

from app import create_app
from app.models import Notification, User
from config import Config
from extensions import db
from werkzeug.security import generate_password_hash


class NotificationPollTest(unittest.TestCase):
    def setUp(self):
        test_config = type("TestConfig", (Config,), {"TESTING": True, "WTF_CSRF_ENABLED": False,
            "SQLALCHEMY_DATABASE_URI": "sqlite://", "SECRET_KEY": "notification-poll-test"})
        self.app = create_app(test_config); self.client = self.app.test_client()
        self.context = self.app.app_context(); self.context.push(); db.create_all()
        self.user = User(full_name="Customer", email="customer@example.com", role="customer", is_active=True,
            email_verified=True, password_hash=generate_password_hash("NotifyPass123!"))
        other = User(full_name="Other", email="other@example.com", role="customer", is_active=True,
            email_verified=True, password_hash=generate_password_hash("NotifyPass123!"))
        db.session.add_all([self.user, other]); db.session.flush()
        db.session.add_all([Notification(user_id=self.user.id, kind="offer_received", title="Offer received",
            message="A professional sent an offer.", target_url="/account/bookings"),
            Notification(user_id=other.id, kind="private", title="Private", message="Other user only.")])
        db.session.commit()

    def tearDown(self):
        db.session.remove(); db.drop_all(); self.context.pop()

    def test_poll_returns_only_current_users_notifications_and_unread_count(self):
        self.client.post("/login", data={"email": "customer@example.com", "password": "NotifyPass123!"}, follow_redirects=True)
        result = self.client.get("/api/notifications/poll?after=0").json
        self.assertEqual(result["unread"], 1)
        self.assertEqual([item["title"] for item in result["notifications"]], ["Offer received"])
        next_result = self.client.get(f"/api/notifications/poll?after={result['notifications'][0]['id']}").json
        self.assertEqual(next_result["notifications"], [])


if __name__ == "__main__":
    unittest.main()
