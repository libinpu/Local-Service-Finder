"""Vectorized best-match scoring for providers using public, approved reviews."""
from datetime import datetime, timedelta
from functools import lru_cache
from math import asin, cos, radians, sin, sqrt
from pathlib import Path
import logging
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
from flask import current_app
from app.models import Availability, BlockedDate, Booking, Review
from extensions import db

logger = logging.getLogger(__name__)
LEXICON_PATH = Path(__file__).resolve().parents[1] / "data" / "nltk" / "vader_lexicon.txt"


@lru_cache(maxsize=1)
def _vader():
    try:
        import nltk
        from nltk.sentiment import SentimentIntensityAnalyzer
        if not LEXICON_PATH.is_file():
            raise LookupError(f"Local VADER lexicon missing: {LEXICON_PATH}")
        nltk.data.path.insert(0, str(LEXICON_PATH.parent))
        return SentimentIntensityAnalyzer(lexicon_file=LEXICON_PATH.name)
    except (ImportError, LookupError, OSError, ValueError) as exc:
        logger.warning("VADER sentiment unavailable; using neutral sentiment scores: %s", exc)
        return None


def _sentiment_component(texts):
    if not texts:
        return 50.0
    # VADER is English-focused. Treat Malayalam text as neutral rather than
    # misreading transliteration or Malayalam script as negative evidence.
    if any("\u0d00" <= char <= "\u0d7f" for text in texts for char in text):
        return 50.0
    analyzer = _vader()
    if analyzer is None:
        return 50.0
    values = [analyzer.polarity_scores(str(text)).get("compound", 0.0) for text in texts]
    return float((np.mean(values) + 1.0) * 50.0)


def _distance_km(lat1, lon1, lat2, lon2):
    earth_radius_km = 6371.0088
    d_lat, d_lon = radians(lat2 - lat1), radians(lon2 - lon1)
    value = sin(d_lat / 2) ** 2 + cos(radians(lat1)) * cos(radians(lat2)) * sin(d_lon / 2) ** 2
    return 2 * earth_radius_km * asin(sqrt(value))


def approved_review_data(provider_ids):
    """Return only approved, public reviews as aggregate stats and text lists."""
    ids = list(provider_ids)
    if not ids:
        return {}, {}
    aggregates = db.session.query(Review.provider_id, db.func.avg(Review.rating),
        db.func.count(Review.id)).filter(Review.provider_id.in_(ids),
        Review.moderation_status == "approved").group_by(Review.provider_id).all()
    stats = {provider_id: (float(average), count) for provider_id, average, count in aggregates}
    texts = {}
    for provider_id, body in db.session.query(Review.provider_id, Review.body).filter(
        Review.provider_id.in_(ids), Review.moderation_status == "approved").all():
        texts.setdefault(provider_id, []).append(body)
    return stats, texts


def _is_online(profile, now=None):
    now = now or datetime.now(ZoneInfo("Asia/Kolkata")).replace(tzinfo=None)
    return bool(profile.online_opt_in and profile.last_seen_at and
                profile.last_seen_at >= now - timedelta(minutes=2))


def _availability_component(profile_id, now=None, online=False):
    now = now or datetime.now(ZoneInfo("Asia/Kolkata")).replace(tzinfo=None)
    today = now.date()
    schedules = Availability.query.filter_by(provider_id=profile_id, is_active=True).all()
    by_weekday = {}
    for schedule in schedules:
        by_weekday.setdefault(schedule.weekday, []).append(schedule)
    blocked_days = {row[0] for row in BlockedDate.query.filter(
        BlockedDate.provider_id == profile_id, BlockedDate.is_active.is_(True),
        BlockedDate.blocked_date >= today, BlockedDate.blocked_date <= today + timedelta(days=6),
    ).with_entities(BlockedDate.blocked_date).all()}
    start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    end = start + timedelta(days=7)
    bookings = Booking.query.filter(
        Booking.provider_id == profile_id, Booking.status.in_(["pending", "accepted"]),
        Booking.scheduled_start < end, Booking.scheduled_end > start,
    ).all()
    free_slots = 0
    for offset in range(7):
        day = today + timedelta(days=offset)
        if day in blocked_days:
            continue
        for schedule in by_weekday.get(day.weekday(), []):
            slot_minutes = max(1, schedule.slot_minutes or 60)
            cursor = datetime.combine(day, schedule.start_time)
            end_time = datetime.combine(day, schedule.end_time)
            while cursor + timedelta(minutes=slot_minutes) <= end_time:
                slot_end = cursor + timedelta(minutes=slot_minutes)
                if cursor > now and not any(b.scheduled_start < slot_end and b.scheduled_end > cursor for b in bookings):
                    free_slots += 1
                cursor = slot_end
    max_slots = max(1, int(current_app.config.get("RANKING_AVAILABILITY_TARGET_SLOTS", 5)))
    score = min(free_slots, max_slots) / max_slots * 100.0
    if online:
        score = min(100.0, score + float(current_app.config.get("RANKING_ONLINE_BONUS", 5)))
    return score


def score_candidate_components(candidates, radius_km=None, prior_rating=None):
    """Score a list of dicts in one NumPy/Pandas pass and return score breakdowns.

    Each candidate includes average_rating, review_count, review_texts,
    distance_km, availability_score, and is_online.
    """
    weights = current_app.config["RANKING_WEIGHTS"]
    prior = float(prior_rating if prior_rating is not None else current_app.config.get("RANKING_PRIOR_RATING", 4.0))
    prior_count = float(current_app.config.get("RANKING_PRIOR_REVIEW_COUNT", 5))
    radius = float(radius_km or current_app.config.get("RANKING_DISTANCE_RADIUS_KM", 25))
    frame = pd.DataFrame(candidates)
    if frame.empty:
        return []
    count = pd.to_numeric(frame.get("review_count", 0), errors="coerce").fillna(0).to_numpy(dtype=float)
    average = pd.to_numeric(frame.get("average_rating", 0), errors="coerce").fillna(0).to_numpy(dtype=float)
    bayesian = np.where(count > 0, (average * count + prior * prior_count) / (count + prior_count), prior)
    rating = np.where(count > 0, np.clip(bayesian / 5.0 * 100.0, 0.0, 100.0), 50.0)
    sentiment = np.asarray([_sentiment_component(texts or []) for texts in frame.get("review_texts", [])], dtype=float)
    distances = pd.to_numeric(frame.get("distance_km"), errors="coerce").to_numpy(dtype=float)
    distance = np.where(np.isfinite(distances), np.clip((1.0 - distances / radius) * 100.0, 0, 100), 50.0)
    availability = np.clip(pd.to_numeric(frame.get("availability_score", 0), errors="coerce").fillna(0).to_numpy(dtype=float), 0, 100)
    rc = rating * weights["rating"]
    sc = sentiment * weights["sentiment"]
    dc = distance * weights["distance"]
    ac = availability * weights["availability"]
    total = rc + sc + dc + ac
    output = []
    for i in range(len(frame)):
        output.append({
            "score": round(float(total[i]), 1), "rating_score": round(float(rating[i]), 1),
            "sentiment_score": round(float(sentiment[i]), 1), "distance_score": round(float(distance[i]), 1),
            "availability_score": round(float(availability[i]), 1), "rating_contribution": round(float(rc[i]), 1),
            "sentiment_contribution": round(float(sc[i]), 1), "distance_contribution": round(float(dc[i]), 1),
            "availability_contribution": round(float(ac[i]), 1), "is_new": bool(count[i] == 0),
            "distance_km": round(float(distances[i]), 1) if np.isfinite(distances[i]) else None,
        })
    return output


def rank_candidates(profiles, rating_stats, review_texts, customer_coords, radius_km=None, now=None, prior_rating=None):
    """Build and score all ORM provider candidates in one vectorized pass."""
    candidates = []
    for profile in profiles:
        avg, count = rating_stats.get(profile.id, (0.0, 0))
        distance = None
        if customer_coords and profile.latitude is not None and profile.longitude is not None:
            distance = _distance_km(float(customer_coords[0]), float(customer_coords[1]),
                                    float(profile.latitude), float(profile.longitude))
        online = _is_online(profile, now)
        candidates.append({
            "profile": profile, "average_rating": avg or 0.0, "review_count": count or 0,
            "review_texts": review_texts.get(profile.id, []), "distance_km": distance,
            "availability_score": _availability_component(profile.id, now, online), "is_online": online,
        })
    scores = score_candidate_components(candidates, radius_km, prior_rating)
    return {candidate["profile"].id: score for candidate, score in zip(candidates, scores)}


def rank_provider(profile, average_rating, review_count, review_texts, customer_coords, prior_rating=None):
    """Compatibility wrapper returning a single candidate's score and parts."""
    return rank_candidates([profile], {profile.id: (average_rating, review_count)},
        {profile.id: review_texts}, customer_coords, prior_rating=prior_rating)[profile.id]
