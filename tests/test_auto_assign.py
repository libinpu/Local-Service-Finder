from datetime import datetime, timedelta, timezone
import unittest
from unittest.mock import patch

from werkzeug.security import generate_password_hash

from app import create_app
from app.dispatch import _advance_auto_assign
from app.models import Category, Notification, ProviderProfile, RequestOffer, ServiceRequest, User
from extensions import db


class AutoAssignConfig:
    TESTING = True
    WTF_CSRF_ENABLED = False
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SECRET_KEY = "auto-assign-test"
    SMTP_HOST = ""
    LOCALITY_COORDINATES = {"Edappally": (10.0261, 76.3089)}
    LOCALITY_DISTRICTS = {"Edappally": "Ernakulam"}
    KERALA_DISTRICTS = ["Ernakulam"]
    RANKING_WEIGHTS = {"rating": 0.4, "sentiment": 0.2, "distance": 0.25, "availability": 0.15}
    RANKING_PRIOR_RATING = 4.0
    RANKING_MAX_DISTANCE_KM = 25


class AutoAssignFallbackTest(unittest.TestCase):
    def setUp(self):
        self.app = create_app(AutoAssignConfig)
        self.client = self.app.test_client()
        self.ctx = self.app.app_context()
        self.ctx.push()
        db.create_all()
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        self.category = Category(name="Plumber", slug="plumber", icon="plumber", is_active=True)
        self.customer = User(
            full_name="Customer One",
            email="customer@example.com",
            password_hash=generate_password_hash("StrongPass123!"),
            role="customer",
            is_active=True,
            email_verified=True,
            district="Ernakulam",
            locality="Edappally",
        )
        db.session.add_all([self.category, self.customer])
        db.session.flush()
        self.providers = []
        for i in range(6):
            u = User(
                full_name=f"Provider {i + 1}",
                email=f"p{i + 1}@example.com",
                password_hash=generate_password_hash("StrongPass123!"),
                role="provider",
                is_active=True,
                email_verified=True,
                district="Ernakulam",
                locality="Edappally",
            )
            db.session.add(u)
            db.session.flush()
            p = ProviderProfile(
                user_id=u.id,
                category_id=self.category.id,
                headline=f"Plumber {i + 1}",
                description="Reliable plumber.",
                experience_years=3,
                price_min=400,
                price_max=900,
                address="Edappally",
                service_area="Edappally",
                latitude=10.0261 + i * 0.002,
                longitude=76.3089,
                live_latitude=10.0261 + i * 0.002,
                live_longitude=76.3089,
                online_opt_in=True,
                last_seen_at=now,
                approval_status="approved",
                is_available=True,
            )
            db.session.add(p)
            db.session.flush()
            self.providers.append(p)
        db.session.commit()

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.ctx.pop()

    def _login(self, email):
        self.client.post("/logout")
        return self.client.post("/login", data={"email": email, "password": "StrongPass123!"}, follow_redirects=True)

    def _create_auto_request(self):
        self._login("customer@example.com")
        resp = self.client.post(
            "/requests",
            data={
                "mode": "auto",
                "category_id": str(self.category.id),
                "district": "Ernakulam",
                "locality": "Edappally",
                "service_address": "Flat 4A, Edappally",
                "latitude": "10.0261",
                "longitude": "76.3089",
                "description": "Kitchen sink pipe leaking badly.",
            },
            follow_redirects=True,
        )
        self.assertEqual(resp.status_code, 200)
        return ServiceRequest.query.one()

    def test_decline_moves_to_next_best_provider(self):
        sreq = self._create_auto_request()
        first = RequestOffer.query.filter_by(request_id=sreq.id).one()
        self._login(first.provider.user.email)
        r = self.client.post(f"/provider/offers/{first.id}/decline")
        self.assertEqual(r.status_code, 200)
        offers = RequestOffer.query.filter_by(request_id=sreq.id).order_by(RequestOffer.id.asc()).all()
        self.assertEqual(len(offers), 2)
        self.assertEqual(offers[0].status, "declined")
        self.assertEqual(offers[1].status, "pending")
        self.assertNotEqual(offers[0].provider_id, offers[1].provider_id)

    def test_timeout_advances_after_two_minutes_and_no_double_assign(self):
        sreq = self._create_auto_request()
        first = RequestOffer.query.filter_by(request_id=sreq.id).one()

        # Calling repeatedly before 2 minutes must NOT assign a second provider
        _advance_auto_assign(sreq)
        _advance_auto_assign(sreq)
        db.session.commit()
        self.assertEqual(RequestOffer.query.filter_by(request_id=sreq.id).count(), 1)

        # Simulate 2+ minutes passing
        first.created_at = first.created_at - timedelta(minutes=2, seconds=5)
        db.session.commit()

        # Customer poll advances once; repeating immediately does not double assign
        r = self.client.get(f"/api/requests/{sreq.id}")
        self.assertEqual(r.status_code, 200)
        self.client.get(f"/api/requests/{sreq.id}")
        offers = RequestOffer.query.filter_by(request_id=sreq.id).order_by(RequestOffer.id.asc()).all()
        self.assertEqual(len(offers), 2)
        self.assertEqual(offers[0].status, "expired")
        self.assertEqual(offers[1].status, "pending")
        self.assertEqual(RequestOffer.query.filter_by(request_id=sreq.id, status="pending").count(), 1)

    def test_provider_response_at_two_minute_deadline_is_too_late(self):
        sreq = self._create_auto_request()
        offer = RequestOffer.query.filter_by(request_id=sreq.id).one()
        deadline = offer.created_at + timedelta(minutes=2)
        offer.provider.last_seen_at = deadline
        db.session.commit()
        self._login(offer.provider.user.email)
        with patch("app.dispatch._now", return_value=deadline):
            response = self.client.post(f"/provider/offers/{offer.id}/accept", data={"quote": "500"})
        self.assertEqual(response.status_code, 409)
        db.session.refresh(offer)
        self.assertEqual(offer.status, "pending")

    def test_stops_at_five_attempts_and_notifies_customer(self):
        sreq = self._create_auto_request()
        for _ in range(5):
            latest = RequestOffer.query.filter_by(request_id=sreq.id).order_by(RequestOffer.id.desc()).first()
            latest.created_at = latest.created_at - timedelta(minutes=2, seconds=5)
            db.session.commit()
            _advance_auto_assign(sreq)
            db.session.commit()
        self.assertEqual(RequestOffer.query.filter_by(request_id=sreq.id).count(), 5)
        self.assertEqual(sreq.status, "expired")
        note = Notification.query.filter_by(user_id=self.customer.id, kind="auto_assign_exhausted").first()
        self.assertIsNotNone(note)
