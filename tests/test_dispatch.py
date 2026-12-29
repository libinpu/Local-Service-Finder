import unittest
from datetime import datetime, timedelta, timezone

from app import create_app
from app.models import Booking, Category, ProviderProfile, RequestOffer, Service, ServiceRequest, User
from config import Config
from extensions import db
from werkzeug.security import generate_password_hash


class DispatchTest(unittest.TestCase):
    def setUp(self):
        test_config = type("TestConfig", (Config,), {
            "TESTING": True, "WTF_CSRF_ENABLED": False,
            "SQLALCHEMY_DATABASE_URI": "sqlite://", "SECRET_KEY": "dispatch-test-secret",
        })
        self.app = create_app(test_config)
        self.client = self.app.test_client()
        self.context = self.app.app_context(); self.context.push()
        db.create_all()
        self.category = Category(name="Electrician", slug="electrician", is_active=True)
        self.customer = User(full_name="Demo Customer", email="customer@example.com",
            password_hash=generate_password_hash("DispatchPass123!"), role="customer", is_active=True,
            email_verified=True, locality="Edappally", city="Kochi", district="Ernakulam")
        db.session.add_all([self.category, self.customer]); db.session.flush()
        self.providers = []
        for number, name in enumerate(["Provider One", "Provider Two"], start=1):
            user = User(full_name=name, email=f"provider{number}@example.com",
                password_hash=generate_password_hash("DispatchPass123!"), role="provider", is_active=True,
                email_verified=True, locality="Edappally", city="Kochi", district="Ernakulam")
            db.session.add(user); db.session.flush()
            profile = ProviderProfile(user_id=user.id, category_id=self.category.id, headline=name,
                description="A sample professional available for electrical home service calls.",
                service_area="Edappally, Kochi", address="Private provider address", latitude=10.0261,
                longitude=76.3089, approval_status="approved", is_available=True, online_opt_in=True,
                live_latitude=10.0261, live_longitude=76.3089, last_seen_at=datetime.now(timezone.utc).replace(tzinfo=None))
            db.session.add(profile); db.session.flush()
            service = Service(provider_id=profile.id, name="Electrical home visit", price=500, is_active=True)
            db.session.add(service)
            self.providers.append((user, profile))
        db.session.commit()

    def tearDown(self):
        db.session.remove(); db.drop_all(); self.context.pop()

    def login(self, email):
        return self.client.post("/login", data={"email": email, "password": "DispatchPass123!"}, follow_redirects=True)

    def test_request_form_renders_named_csrf_input(self):
        self.login("customer@example.com")
        response = self.client.get("/requests/new")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b'name="csrf_token"', response.data)
        self.assertIn(b'type="hidden"', response.data)

    def test_customer_chooses_one_offer_and_other_provider_is_not_assigned(self):
        self.login("customer@example.com")
        response = self.client.post("/requests", data={"category_id": self.category.id,
            "district": "Ernakulam", "locality": "Edappally", "service_address": "Sample customer address, Edappally",
            "description": "The ceiling fan stopped working and needs a safe inspection."}, follow_redirects=False)
        self.assertEqual(response.status_code, 302)
        service_request = ServiceRequest.query.one()
        offers = RequestOffer.query.filter_by(request_id=service_request.id).all()
        self.assertEqual(len(offers), 2)
        self.client.post("/logout")
        for index, offer in enumerate(offers, start=1):
            login_response = self.login(f"provider{index}@example.com")
            self.assertEqual(login_response.status_code, 200, login_response.get_data(as_text=True))
            accepted = self.client.post(f"/provider/offers/{offer.id}/accept",
                data={"quote": str(700 + index * 50), "arrival_minutes": str(30 + index * 5)})
            self.assertEqual(accepted.status_code, 200, accepted.get_data(as_text=True))
            self.client.post("/logout")
        self.login("customer@example.com")
        choose = self.client.post(f"/customer/offers/{offers[0].id}/choose")
        self.assertEqual(choose.status_code, 200)
        self.assertEqual(choose.json["status"], "confirmed")
        self.assertEqual(self.client.post(f"/customer/offers/{offers[1].id}/choose").status_code, 409)
        self.assertEqual(Booking.query.filter_by(customer_id=self.customer.id).count(), 1)
        booking = Booking.query.filter_by(customer_id=self.customer.id).one()
        self.assertEqual(booking.provider_id, offers[0].provider_id)
        self.assertEqual(booking.service_address, "Sample customer address, Edappally")
        self.assertEqual(ServiceRequest.query.one().status, "confirmed")
        self.assertEqual(RequestOffer.query.filter_by(request_id=service_request.id, status="not_chosen").count(), 1)

    def test_provider_request_poll_marks_online_when_pending_offer_exists(self):
        self.login("customer@example.com")
        created = self.client.post("/requests", data={"category_id": self.category.id,
            "district": "Ernakulam", "locality": "Edappally", "latitude": "10.0261", "longitude": "76.3089",
            "service_address": "Sample customer address, Edappally",
            "description": "The ceiling fan stopped working and needs a safe inspection."})
        self.assertEqual(created.status_code, 302)
        offer = RequestOffer.query.order_by(RequestOffer.id).first()

        self.client.post("/logout")
        self.login("provider1@example.com")
        response = self.client.get("/api/provider/requests")

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json["online"])
        self.assertEqual([item["id"] for item in response.json["requests"]], [offer.id])

    def test_radius_expands_after_one_minute_and_expired_requests_stop(self):
        provider = self.providers[0][1]
        provider.live_latitude = 10.08  # about 6 km from Edappally
        provider.last_seen_at = datetime.now(timezone.utc).replace(tzinfo=None)
        self.providers[1][1].online_opt_in = False
        RequestOffer.query.delete()
        request = ServiceRequest(customer_id=self.customer.id, category_id=self.category.id,
            description="Need a nearby electrician for a home repair.", locality="Edappally", district="Ernakulam",
            latitude=10.0261, longitude=76.3089, service_address="Private customer address",
            radius_km=5, status="open", expires_at=datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(minutes=9))
        db.session.add(request); db.session.commit()
        request.created_at = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(seconds=65)
        db.session.commit()
        self.login("customer@example.com")
        result = self.client.get(f"/api/requests/{request.id}").json
        self.assertEqual(result["radius_km"], 10)
        self.assertEqual(len(result["offers"]), 1)
        request.expires_at = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(seconds=1)
        db.session.commit()
        result = self.client.get(f"/api/requests/{request.id}").json
        self.assertEqual(result["status"], "expired")


if __name__ == "__main__":
    unittest.main()
