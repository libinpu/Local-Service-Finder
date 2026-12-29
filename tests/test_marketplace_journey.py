import unittest
from datetime import date, datetime, time, timedelta
from unittest.mock import patch

from app import create_app
from app.models import Availability, Booking, Category, Enquiry, Review, Service, User
from app.ranking import rank_provider
from config import Config
from extensions import db
from werkzeug.security import generate_password_hash


class MarketplaceJourneyTest(unittest.TestCase):
    def setUp(self):
        test_config = type("TestConfig", (Config,), {
            "TESTING": True,
            "WTF_CSRF_ENABLED": False,
            "SQLALCHEMY_DATABASE_URI": "sqlite://",
            "SECRET_KEY": "journey-test-secret",
        })
        self.app = create_app(test_config)
        self.client = self.app.test_client()
        self.context = self.app.app_context()
        self.context.push()
        db.create_all()
        self.category = Category(name="Plumbing", slug="plumbing", icon="droplet", is_active=True)
        db.session.add(self.category)
        db.session.commit()

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.context.pop()

    def login(self, email, password="JourneyPass123!"):
        return self.client.post("/login", data={"email": email, "password": password}, follow_redirects=True)

    def next_slot(self, weekday, hour=10):
        today = date.today()
        offset = (weekday - today.weekday()) % 7
        if offset == 0:
            offset = 7
        return datetime.combine(today + timedelta(days=offset), time(hour, 0)).isoformat(timespec="minutes")

    def test_full_provider_customer_admin_review_journey(self):
        self.assertEqual(self.client.get("/").status_code, 200)
        self.assertEqual(self.client.get("/search").status_code, 200)
        self.assertEqual(self.client.get("/contact").status_code, 200)
        for path in ("/admin/providers", "/admin/users", "/admin/categories", "/admin/reviews"):
            self.assertIn(self.client.get(path).status_code, (302, 401))

        admin = User(full_name="Platform Admin", email="admin@example.com", password_hash=generate_password_hash("JourneyPass123!"), role="admin", is_active=True)
        db.session.add(admin)
        db.session.commit()

        with patch("app.email_otp.secrets.randbelow", return_value=456789):
            response = self.client.post("/register/provider", data={
                "full_name": "Taylor Plumber", "email": "provider@example.com", "phone": "9876543210",
                "locality": "Edappally", "category_id": self.category.id,
                "password": "JourneyPass123!", "confirm_password": "JourneyPass123!",
                "headline": "Taylor Plumbing Services",
                "description": "Experienced local plumbing professional providing reliable repairs and installation.",
                "experience_years": "8", "price_min": "500", "price_max": "3000",
                "service_area": "Edappally and nearby areas", "address": "12 Example Road, Edappally",
                "latitude": "10.0261000", "longitude": "76.3089000", "service_name": "Tap repair",
                "service_price": "500", "service_price_unit": "per visit",
            }, follow_redirects=True)
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"verification code was printed in the server terminal", response.data)
        profile = User.query.filter_by(email="provider@example.com").one().provider_profile
        day = (date.today().weekday() + 1) % 7
        self.client.post("/verify-email", data={"email": "provider@example.com", "otp": "456789", "action": "verify"}, follow_redirects=True)
        self.assertTrue(profile.user.email_verified)
        self.assertFalse(profile.user.is_active)
        denied = self.client.post("/login", data={"email": "provider@example.com", "password": "JourneyPass123!"}, follow_redirects=True)
        self.assertIn(b"Your account is waiting for admin approval.", denied.data)
        db.session.refresh(profile)
        self.assertEqual(profile.approval_status, "pending")
        service = Service.query.filter_by(provider_id=profile.id).one()

        self.client.post("/logout", follow_redirects=True)
        self.login("admin@example.com")
        for path in ("/dashboard/admin", "/admin/providers", "/admin/users", "/admin/categories"):
            self.assertEqual(self.client.get(path).status_code, 200)
        response = self.client.post(f"/admin/providers/{profile.id}/decision", data={"action": "approve"}, follow_redirects=True)
        self.assertEqual(response.status_code, 200)
        db.session.refresh(profile)
        self.assertEqual(profile.approval_status, "approved")
        self.assertTrue(profile.user.is_active)
        service = Service.query.filter_by(provider_id=profile.id).one()
        self.assertEqual(self.client.get(f"/providers/{profile.id}").status_code, 200)
        components = rank_provider(profile, 4.5, 1, ["Excellent and reliable service"],
            (10.0261, 76.3089), prior_rating=4.0)
        weighted = (components["rating_score"] * .40 + components["distance_score"] * .25
            + components["sentiment_score"] * .20 + components["availability_score"] * .15)
        self.assertEqual(components["score"], round(weighted, 1))

        self.client.post("/logout", follow_redirects=True)
        self.login("provider@example.com")
        self.client.post("/provider/availability", data={"form_action": "schedule", "weekday": str(day),
            "start_time": "10:00", "end_time": "12:00", "slot_minutes": "60"}, follow_redirects=True)
        self.assertEqual(Availability.query.filter_by(provider_id=profile.id, is_active=True).count(), 1)
        self.client.post("/logout", follow_redirects=True)
        with patch("app.email_otp.secrets.randbelow", return_value=654321):
            customer_registration = self.client.post("/register/customer", data={"full_name": "Casey Customer", "email": "customer@example.com",
            "phone": "9123456780", "locality": "Edappally", "password": "JourneyPass123!",
            "confirm_password": "JourneyPass123!"}, follow_redirects=True)
        self.assertEqual(customer_registration.status_code, 200)
        self.client.post("/verify-email", data={"email": "customer@example.com", "otp": "654321", "action": "verify"}, follow_redirects=True)
        search = self.client.get(f"/search?category={self.category.id}&locality=Edappally&district=Ernakulam&available_on={self.next_slot(day)[:10]}")
        self.assertEqual(search.status_code, 200)
        self.assertIn(b"Taylor Plumber", search.data)
        slot = self.next_slot(day)
        booking_form = self.client.get(f"/providers/{profile.id}/book?latitude=10.0261&longitude=76.3089&when={slot[:10]}&description=Leaking%20tap")
        self.assertEqual(booking_form.status_code, 200)
        self.assertIn(b"booking-slots.js", booking_form.data)
        self.assertIn(f'value="{slot[:10]}"'.encode(), booking_form.data)
        self.assertIn(b"Leaking tap", booking_form.data)
        available_slots = self.client.get(f"/api/providers/{profile.id}/slots?date={slot[:10]}").get_json()["slots"]
        self.assertIn(slot, available_slots)
        enquiry_response = self.client.post(f"/providers/{profile.id}/enquire", data={
            "subject": "Question about service", "message": "Can you also replace a kitchen tap?"}, follow_redirects=True)
        self.assertEqual(enquiry_response.status_code, 200)
        self.assertEqual(Enquiry.query.count(), 1)

        booking_response = self.client.post(f"/providers/{profile.id}/book", data={
            "service_id": str(service.id), "scheduled_start": slot, "customer_note": "Please repair a leaking kitchen tap."}, follow_redirects=True)
        self.assertEqual(booking_response.status_code, 200)
        booking = Booking.query.one()
        self.assertEqual(booking.status, "pending")
        overlap_response = self.client.post(f"/providers/{profile.id}/book", data={
            "service_id": str(service.id), "scheduled_start": slot, "customer_note": "Second request for the same time."}, follow_redirects=True)
        self.assertEqual(overlap_response.status_code, 200)
        self.assertEqual(Booking.query.count(), 1)
        adjacent_slot = (datetime.fromisoformat(slot) + timedelta(hours=1)).isoformat(timespec="minutes")
        self.client.post(f"/providers/{profile.id}/book", data={"service_id": str(service.id),
            "scheduled_start": adjacent_slot, "customer_note": "Please check the bathroom tap."}, follow_redirects=True)
        rejected_booking = Booking.query.filter(Booking.scheduled_start == datetime.fromisoformat(adjacent_slot)).one()

        self.client.post("/logout", follow_redirects=True)
        self.login("provider@example.com")
        self.assertEqual(self.client.get("/dashboard/provider").status_code, 200)
        for path in ("/provider/profile", "/provider/services", "/provider/availability", "/provider/enquiries", "/provider/bookings"):
            self.assertEqual(self.client.get(path).status_code, 200)
        self.client.post(f"/provider/enquiries/{Enquiry.query.one().id}/reply", data={
            "provider_reply": "Yes, I can replace that tap during the visit."}, follow_redirects=True)
        self.assertEqual(Enquiry.query.one().status, "replied")
        self.client.post(f"/provider/bookings/{booking.id}/status", data={"action": "accept"}, follow_redirects=True)
        self.client.post(f"/provider/bookings/{rejected_booking.id}/status", data={"action": "reject"}, follow_redirects=True)
        self.client.post("/logout", follow_redirects=True)
        self.login("customer@example.com")
        with patch("app.workflows._local_now", return_value=datetime.fromisoformat(slot)), \
             patch("app.workflows.secrets.randbelow", return_value=123456):
            otp_page = self.client.post(f"/account/bookings/{booking.id}/arrival-code", follow_redirects=True)
        self.assertIn(b"123456", otp_page.data)
        db.session.refresh(booking)
        self.assertNotIn("123456", booking.job_otp_hash)
        self.client.post("/logout", follow_redirects=True)
        self.login("provider@example.com")
        with patch("app.workflows._local_now", return_value=datetime.fromisoformat(slot)):
            for _ in range(5):
                self.client.post(f"/provider/bookings/{booking.id}/start", data={"job_otp": "000000"}, follow_redirects=True)
            db.session.refresh(booking)
            self.assertEqual(booking.job_otp_attempts, 5)
            self.client.post(f"/provider/bookings/{booking.id}/start", data={"job_otp": "123456"}, follow_redirects=True)
            self.assertIsNone(booking.job_started_at)
        self.client.post("/logout", follow_redirects=True)
        self.login("customer@example.com")
        with patch("app.workflows._local_now", return_value=datetime.fromisoformat(slot)), \
             patch("app.workflows.secrets.randbelow", return_value=789012):
            regenerated = self.client.post(f"/account/bookings/{booking.id}/arrival-code", follow_redirects=True)
        self.assertIn(b"789012", regenerated.data)
        self.client.post("/logout", follow_redirects=True)
        self.login("provider@example.com")
        with patch("app.workflows._local_now", return_value=datetime.fromisoformat(slot)):
            self.client.post(f"/provider/bookings/{booking.id}/start", data={"job_otp": "789012"}, follow_redirects=True)
        db.session.refresh(booking)
        self.assertIsNotNone(booking.job_started_at)
        self.assertEqual(booking.job_verified_by, profile.user_id)
        self.client.post(f"/provider/bookings/{booking.id}/sharing", data={"sharing": "on"}, follow_redirects=True)
        location_response = self.client.post(f"/provider/bookings/{booking.id}/location", data={
            "latitude": "10.0265", "longitude": "76.3092"})
        self.assertEqual(location_response.status_code, 200)
        self.client.post("/logout", follow_redirects=True)
        self.login("customer@example.com")
        live = self.client.get(f"/account/bookings/{booking.id}/live-location").get_json()
        self.assertTrue(live["sharing"])
        self.assertAlmostEqual(live["latitude"], 10.0265)
        self.client.post("/logout", follow_redirects=True)
        self.login("provider@example.com")
        self.client.post(f"/provider/bookings/{booking.id}/status", data={"action": "complete"}, follow_redirects=True)
        db.session.refresh(booking)
        db.session.refresh(rejected_booking)
        self.assertEqual(booking.status, "completed")
        self.assertFalse(booking.provider_sharing)
        self.assertEqual(rejected_booking.status, "rejected")

        self.client.post("/logout", follow_redirects=True)
        self.login("customer@example.com")
        cancel_slot = (datetime.fromisoformat(slot) + timedelta(days=7)).isoformat(timespec="minutes")
        self.client.post(f"/providers/{profile.id}/book", data={"service_id": str(service.id),
            "scheduled_start": cancel_slot, "customer_note": "I may need this next week."}, follow_redirects=True)
        cancelled_booking = Booking.query.filter(Booking.scheduled_start == datetime.fromisoformat(cancel_slot)).one()
        self.client.post(f"/account/bookings/{cancelled_booking.id}/cancel", follow_redirects=True)
        db.session.refresh(cancelled_booking)
        self.assertEqual(cancelled_booking.status, "cancelled")
        review_body = "Taylor arrived promptly and repaired the kitchen tap carefully. I recommend this service."
        review_response = self.client.post(f"/account/bookings/{booking.id}/review", data={"rating": "5", "body": review_body}, follow_redirects=True)
        self.assertEqual(review_response.status_code, 200)
        review = Review.query.one()
        self.assertEqual(review.moderation_status, "approved")
        self.assertIn(b"5.0", self.client.get(f"/providers/{profile.id}").data)

        # An exact repeat is flagged and stays out of the public rating until admin approval.
        second_booking = Booking(customer_id=booking.customer_id, provider_id=profile.id,
            service_id=service.id, scheduled_start=booking.scheduled_start + timedelta(days=7),
            scheduled_end=booking.scheduled_end + timedelta(days=7), status="completed")
        db.session.add(second_booking)
        db.session.flush()
        self.client.post(f"/account/bookings/{second_booking.id}/review", data={"rating": "1", "body": review_body}, follow_redirects=True)
        flagged = Review.query.filter_by(booking_id=second_booking.id).one()
        self.assertEqual(flagged.moderation_status, "flagged")
        self.assertEqual(Review.query.filter_by(provider_id=profile.id, moderation_status="approved").count(), 1)
        profile_before_decision = self.client.get(f"/providers/{profile.id}")
        self.assertIn(b"5.0", profile_before_decision.data)
        self.client.post("/logout", follow_redirects=True)
        self.login("admin@example.com")
        self.assertEqual(self.client.get("/admin/reviews").status_code, 200)
        self.client.post(f"/admin/reviews/{flagged.id}/decision", data={"action": "approve"}, follow_redirects=True)
        db.session.refresh(flagged)
        self.assertEqual(flagged.moderation_status, "approved")
        self.assertIn(b"3.0", self.client.get(f"/providers/{profile.id}").data)


if __name__ == "__main__":
    unittest.main()
