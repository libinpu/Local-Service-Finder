import unittest
from datetime import datetime, timedelta, timezone, time
from unittest.mock import patch

from app import create_app
from app import fake_reviews
from app.models import Availability, Booking, Category, ProviderProfile, Review, User
from app.ranking import _availability_component, _sentiment_component, approved_review_data, score_candidate_components
from config import Config
from extensions import db
from werkzeug.security import generate_password_hash


class ReviewRankingTest(unittest.TestCase):
    def setUp(self):
        test_config = type("ReviewRankingConfig", (Config,), {
            "TESTING": True, "WTF_CSRF_ENABLED": False,
            "SQLALCHEMY_DATABASE_URI": "sqlite://", "SECRET_KEY": "review-ranking-test",
            "RANKING_WEIGHTS": {"rating": .40, "sentiment": .20, "distance": .25, "availability": .15},
        })
        self.app = create_app(test_config)
        self.client = self.app.test_client()
        self.context = self.app.app_context(); self.context.push()
        db.create_all()
        self.category = Category(name="Plumbing", slug="plumbing", icon="droplet", is_active=True)
        db.session.add(self.category)
        self.customer = self.user("Customer", "customer@review.test", "customer")
        self.admin = self.user("Admin", "admin@review.test", "admin")
        self.provider_user = self.user("Provider", "provider@review.test", "provider")
        self.profile = ProviderProfile(user_id=self.provider_user.id, category_id=1,
            headline="Local plumber", description="Reliable home repair and maintenance provider.",
            service_area="Edappally", latitude=10.0, longitude=76.0, approval_status="approved")
        db.session.add(self.profile); db.session.flush()
        self.booking = Booking(customer_id=self.customer.id, provider_id=self.profile.id,
            scheduled_start=datetime.now() - timedelta(days=1), scheduled_end=datetime.now() - timedelta(days=1)+timedelta(hours=1),
            status="completed", service_address="Edappally")
        db.session.add(self.booking); db.session.commit()
        fake_reviews._model.cache_clear()

    def tearDown(self):
        fake_reviews._model.cache_clear()
        db.session.remove(); db.drop_all(); self.context.pop()

    @staticmethod
    def user(name, email, role):
        user = User(full_name=name, email=email, role=role,
            password_hash=generate_password_hash("ReviewPass123!"), is_active=True, email_verified=True)
        db.session.add(user); db.session.flush()
        return user

    def test_fake_and_genuine_model_examples_and_review_rule_reasons(self):
        genuine = "The plumber arrived on time, explained the estimate, and fixed the leaking tap carefully."
        fake = "Best best best service ever five stars everyone give five stars now call 9876543210 visit example.com"
        genuine_score = fake_reviews.model_fake_probability(genuine)
        fake_score = fake_reviews.model_fake_probability(fake)
        self.assertLess(genuine_score, .65)
        self.assertGreater(fake_score, .65)
        result = fake_reviews.assess_review(fake, self.customer.id, self.profile.id, self.booking.id, 5)
        self.assertTrue(result["flagged"])
        self.assertTrue(any(reason.startswith("Model score ") for reason in result["reasons"]))
        self.assertIn("Promotional link", result["reasons"])
        self.assertIn("Phone number", result["reasons"])

    def test_missing_model_uses_rules_only(self):
        with patch.object(fake_reviews, "MODEL_PATH", fake_reviews.MODEL_PATH.with_name("missing-model.joblib")):
            fake_reviews._model.cache_clear()
            result = fake_reviews.assess_review("This was a careful and useful repair with a clear quote.",
                self.customer.id, self.profile.id, self.booking.id, 4)
            self.assertIsNone(result["model_score"])
            self.assertFalse(result["flagged"])

    def test_flagged_review_stays_hidden_until_admin_approves_or_removes(self):
        review = Review(booking_id=self.booking.id, customer_id=self.customer.id, provider_id=self.profile.id,
            rating=5, body="Best best best service ever five stars everyone give five stars now",
            moderation_status="flagged", classifier_score=.91, flag_reason="Model score 0.91; repeated praise")
        db.session.add(review); db.session.commit()
        self.assertEqual(Review.query.filter_by(provider_id=self.profile.id, moderation_status="approved").count(), 0)
        stats, texts = approved_review_data([self.profile.id])
        self.assertEqual(stats, {})
        self.assertEqual(texts, {})
        with self.client.session_transaction() as session:
            session["_user_id"] = str(self.admin.id); session["_fresh"] = True
        self.assertIn(b"Model score 0.91", self.client.get("/admin/reviews").data)
        self.client.post(f"/admin/reviews/{review.id}/decision", data={"action": "approve"})
        db.session.refresh(review)
        self.assertEqual(review.moderation_status, "approved")
        stats, texts = approved_review_data([self.profile.id])
        self.assertEqual(stats[self.profile.id][1], 1)
        self.assertEqual(texts[self.profile.id], [review.body])
        second_booking = Booking(customer_id=self.customer.id, provider_id=self.profile.id,
            scheduled_start=datetime.now() - timedelta(days=2), scheduled_end=datetime.now() - timedelta(days=2)+timedelta(hours=1),
            status="completed", service_address="Edappally")
        db.session.add(second_booking); db.session.flush()
        removed = Review(booking_id=second_booking.id, customer_id=self.customer.id, provider_id=self.profile.id,
            rating=1, body="Repeated unrelated abuse should be reviewed by staff.", moderation_status="flagged",
            classifier_score=.8, flag_reason="Model score 0.80")
        db.session.add(removed); db.session.commit()
        self.client.post(f"/admin/reviews/{removed.id}/decision", data={"action": "remove"})
        db.session.refresh(removed)
        self.assertEqual(removed.moderation_status, "removed")

    def test_bayesian_distance_availability_and_fixed_order(self):
        with self.app.test_request_context():
            weights = self.app.config["RANKING_WEIGHTS"]
            self.assertAlmostEqual(sum(weights.values()), 1.0)
            sample = [
                {"average_rating": 5, "review_count": 1, "review_texts": ["great careful service"], "distance_km": 5, "availability_score": 20},
                {"average_rating": 4.8, "review_count": 20, "review_texts": ["reliable excellent service"], "distance_km": 5, "availability_score": 20},
                {"average_rating": 4.8, "review_count": 20, "review_texts": ["reliable excellent service"], "distance_km": 1, "availability_score": 100},
            ]
            scores = score_candidate_components(sample, radius_km=25)
            self.assertLess(scores[0]["rating_score"], scores[1]["rating_score"])
            self.assertLess(scores[0]["distance_score"], score_candidate_components([dict(sample[0], distance_km=1)], 25)[0]["distance_score"])
            self.assertGreater(scores[2]["availability_contribution"], scores[1]["availability_contribution"])
            self.assertEqual(max(range(3), key=lambda i: scores[i]["score"]), 2)
            self.assertEqual(score_candidate_components([dict(sample[0], distance_km=25)], 25)[0]["distance_score"], 0)
            new_provider = score_candidate_components([{"average_rating": 0, "review_count": 0,
                "review_texts": [], "distance_km": None, "availability_score": 0}], 25)[0]
            self.assertTrue(new_provider["is_new"])
            self.assertEqual(new_provider["rating_score"], 50.0)

    def test_next_week_slots_and_online_bonus(self):
        now = datetime.now(timezone.utc).astimezone().replace(tzinfo=None)
        # Today's slots can be in the past if the first offset crosses midnight;
        # the next-week recurrence still gives free slots.
        weekday = (now + timedelta(days=1)).weekday()
        db.session.add(Availability(provider_id=self.profile.id, weekday=weekday,
            start_time=time(10, 0), end_time=time(12, 0), slot_minutes=60, is_active=True))
        db.session.commit()
        self.assertGreater(_availability_component(self.profile.id, now), 0)
        self.assertGreater(_availability_component(self.profile.id, now, online=True),
                           _availability_component(self.profile.id, now, online=False))

    def test_vader_uses_bundled_lexicon_and_malayalam_is_neutral(self):
        self.assertGreater(_sentiment_component(["Excellent, reliable and friendly service."]), 50)
        self.assertEqual(_sentiment_component(["നല്ല സേവനം വളരെ നല്ലത്"]), 50)


if __name__ == "__main__":
    unittest.main()
