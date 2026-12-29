"""Explainable review risk scoring; flagged reviews always remain for admin review."""
from datetime import datetime, timedelta, timezone
from difflib import SequenceMatcher
from functools import lru_cache
import logging
import re
from pathlib import Path

import joblib
from flask import current_app

from app.models import Booking, ProviderProfile, Review

logger = logging.getLogger(__name__)
MODEL_PATH = Path(__file__).resolve().parents[1] / "models" / "fake_review_model.joblib"
PROMO_LINK = re.compile(r"(?:https?://|www\.)\S+|\b[a-z0-9-]+\.(?:com|net|org|in)\b", re.IGNORECASE)
PHONE_NUMBER = re.compile(r"(?<!\d)(?:\+?\d[\s().-]?){9,13}\d(?!\d)")
REPEATED_TERMS = {
    "best", "great", "excellent", "perfect", "amazing", "super", "superb", "nice", "good",
    "worst", "fraud", "fake", "bad", "useless", "horrible", "waste", "nalla", "super",
    "mosham", "bestu", "polichu",
}


@lru_cache(maxsize=1)
def _model():
    if not MODEL_PATH.is_file():
        logger.warning("Fake-review model file is missing; using rule checks only: %s", MODEL_PATH)
        return None
    try:
        artifact = joblib.load(MODEL_PATH)
        return artifact["pipeline"] if isinstance(artifact, dict) else artifact
    except (OSError, ValueError, KeyError, TypeError) as exc:
        logger.warning("Fake-review model could not be loaded; using rule checks only: %s", exc)
        return None


def model_fake_probability(text):
    model = _model()
    if model is None:
        return None
    return float(model.predict_proba([text])[0][1])


def _normalized(text):
    return re.sub(r"[^\w]+", " ", (text or "").casefold(), flags=re.UNICODE).strip()


def review_rule_reasons(text, customer_id, provider_id, booking_id, rating, now=None):
    """Return fraud indicators without taking moderation action."""
    now = now or datetime.now(timezone.utc).replace(tzinfo=None)
    body = (text or "").strip()
    normalized = _normalized(body)
    reasons = []
    if Review.query.filter(Review.body == body).first():
        reasons.append(("Duplicate text", 0.80))
    else:
        recent_bodies = Review.query.order_by(Review.created_at.desc()).limit(500).with_entities(Review.body).all()
        if any(SequenceMatcher(None, normalized, _normalized(other)).ratio() >= 0.90
               for (other,) in recent_bodies if other):
            reasons.append(("Near-duplicate text", 0.68))
    if customer_id is not None:
        recent_count = Review.query.filter(
            Review.customer_id == customer_id,
            Review.created_at >= now - timedelta(hours=2),
        ).count()
        if recent_count >= 3:
            reasons.append(("Many reviews from one account in a short time", 0.55))
    words = re.findall(r"[\w']+", body.casefold(), flags=re.UNICODE)
    repeated = [word for word in words if word in REPEATED_TERMS]
    if len(body) <= 60 and (len(repeated) >= 2 or (len(words) >= 3 and len(set(words)) <= 3)):
        reasons.append(("Very short repeated praise or abuse", 0.45))
    if PROMO_LINK.search(body):
        reasons.append(("Promotional link", 0.40))
    if PHONE_NUMBER.search(body):
        reasons.append(("Phone number", 0.35))
    if booking_id is not None:
        completed = Booking.query.filter_by(id=booking_id, customer_id=customer_id, status="completed").first()
        if completed is None:
            reasons.append(("Review without a completed booking", 0.99))
    if rating == 5 and provider_id is not None:
        profile = ProviderProfile.query.filter_by(id=provider_id).first()
        if profile and profile.created_at and profile.created_at >= now - timedelta(days=30):
            burst = Review.query.filter(
                Review.provider_id == provider_id, Review.rating == 5,
                Review.created_at >= now - timedelta(days=1),
            ).count()
            if burst >= 4:
                reasons.append(("Burst of 5-star reviews for a new provider", 0.55))
    return reasons


def assess_review(text, customer_id, provider_id, booking_id, rating, now=None):
    """Combine model probability and transparent rules into a 0..1 risk score."""
    model_score = model_fake_probability(text)
    reasons = review_rule_reasons(text, customer_id, provider_id, booking_id, rating, now)
    score = model_score if model_score is not None else 0.0
    for _, weight in reasons:
        score = 1.0 - ((1.0 - score) * (1.0 - weight))
    score = max(0.0, min(1.0, score))
    if model_score is not None and model_score >= 0.50:
        reasons.append((f"Model score {model_score:.2f}", 0.0))
    return {
        "score": round(score, 4), "model_score": round(model_score, 4) if model_score is not None else None,
        "reasons": [reason for reason, _ in reasons],
        "flagged": score >= float(current_app.config.get("FAKE_REVIEW_THRESHOLD", 0.65)),
    }
