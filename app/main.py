"""Public home, provider search and provider profile routes."""
from types import SimpleNamespace
import json
import time as clock
from threading import Lock
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from flask import Blueprint, current_app, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from sqlalchemy import func, select

from app.models import Availability, BlockedDate, Booking, Category, FavoriteProvider, ProviderGalleryPhoto, ProviderProfile, Review, Service, User
from app import role_required
from app.map_data import provider_map_data
from app.ranking import _distance_km, approved_review_data, rank_candidates
from extensions import db

main_bp = Blueprint("main", __name__)
_geocode_last_request = 0.0
_geocode_cache = {}
_geocode_lock = Lock()


def _nominatim_lookup(query):
    params = urlencode({"q": query, "format": "jsonv2", "limit": 5})
    contact = current_app.config.get("NOMINATIM_CONTACT")
    agent = f"LocalMate/1.0 ({contact})" if contact else "LocalMate/1.0"
    req = Request("https://nominatim.openstreetmap.org/search?" + params,
        headers={"User-Agent": agent, "Accept": "application/json"})
    with urlopen(req, timeout=8) as response:
        data = json.loads(response.read().decode("utf-8"))
    return [{"display_name": row["display_name"], "lat": float(row["lat"]),
        "lon": float(row["lon"])} for row in data]


def _is_in_kerala(lat, lon):
    return 8.1 <= float(lat) <= 12.9 and 74.8 <= float(lon) <= 77.5


def _nearest_kerala_locality(lat, lon):
    points = current_app.config.get("LOCALITY_COORDINATES", {})
    if not points:
        return "Kerala"
    locality = min(points, key=lambda name: _distance_km(float(lat), float(lon), *points[name]))
    return locality


def _nominatim_reverse(lat, lon):
    params = urlencode({"lat": f"{float(lat):.6f}", "lon": f"{float(lon):.6f}", "format": "jsonv2", "zoom": 14})
    contact = current_app.config.get("NOMINATIM_CONTACT")
    agent = f"LocalMate/1.0 ({contact})" if contact else "LocalMate/1.0"
    req = Request("https://nominatim.openstreetmap.org/reverse?" + params,
        headers={"User-Agent": agent, "Accept": "application/json"})
    with urlopen(req, timeout=8) as response:
        data = json.loads(response.read().decode("utf-8"))
    addr = data.get("address") or {}
    parts = [addr.get(k) for k in ("suburb", "neighbourhood", "town", "village", "city", "county", "state_district") if addr.get(k)]
    # Deduplicate while preserving order
    unique = []
    for part in parts:
        if part not in unique:
            unique.append(part)
    short_name = ", ".join(unique[:2]) if unique else (data.get("display_name") or "Near you").split(",")[0]
    return {
        "display_name": data.get("display_name") or short_name,
        "short_name": short_name[:60],
        "in_kerala": _is_in_kerala(lat, lon),
        "lat": float(lat),
        "lon": float(lon),
        "attribution": "© OpenStreetMap contributors",
    }


@main_bp.get("/api/location/reverse")
def location_reverse():
    global _geocode_last_request
    try:
        lat = float(request.args.get("lat", ""))
        lon = float(request.args.get("lon", ""))
        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
            raise ValueError
    except (TypeError, ValueError):
        return {"message": "Valid lat and lon are required."}, 400
    cache_key = f"rev:{lat:.3f},{lon:.3f}"
    try:
        now = clock.monotonic()
        with _geocode_lock:
            cached = _geocode_cache.get(cache_key)
            if cached and now - cached[0] < 86400:
                return cached[1]
            if now - _geocode_last_request < 1:
                return {
                    "short_name": _nearest_kerala_locality(lat, lon),
                    "in_kerala": _is_in_kerala(lat, lon),
                    "lat": lat,
                    "lon": lon,
                    "attribution": "© OpenStreetMap contributors",
                }, 429
            _geocode_last_request = now
        result = _nominatim_reverse(lat, lon)
        with _geocode_lock:
            if len(_geocode_cache) >= 128:
                _geocode_cache.pop(next(iter(_geocode_cache)))
            _geocode_cache[cache_key] = (clock.monotonic(), result)
        return result
    except Exception:
        current_app.logger.exception("Nominatim reverse lookup failed")
        return {
            "short_name": _nearest_kerala_locality(lat, lon),
            "in_kerala": _is_in_kerala(lat, lon),
            "lat": lat,
            "lon": lon,
            "attribution": "© OpenStreetMap contributors",
        }, 503


@main_bp.get("/api/location/search")
def location_search():
    global _geocode_last_request
    query = (request.args.get("q") or "").strip()[:120]
    if len(query) < 3:
        return {"results": []}
    # Cached results can be served immediately. The public Nominatim endpoint is
    # called at most once per second for uncached terms.
    try:
        now = clock.monotonic()
        with _geocode_lock:
            cached = _geocode_cache.get(query)
            if cached and now - cached[0] < 86400:
                return {"results": cached[1]}
            if now - _geocode_last_request < 1:
                return {"results": [], "message": "Please wait a moment before searching again."}, 429
            _geocode_last_request = now
        results = _nominatim_lookup(query)
        with _geocode_lock:
            if len(_geocode_cache) >= 128:
                _geocode_cache.pop(next(iter(_geocode_cache)))
            _geocode_cache[query] = (clock.monotonic(), results)
        return {"results": results}
    except Exception:
        current_app.logger.exception("Nominatim lookup failed")
        return {"results": [], "message": "Address search is temporarily unavailable."}, 503


def _localities(district=None):
    kerala_localities = list(current_app.config.get("LOCALITY_DISTRICTS", {}).keys())
    locality_query = db.session.query(User.locality).join(
        ProviderProfile, ProviderProfile.user_id == User.id
    ).filter(
        User.is_active.is_(True), ProviderProfile.approval_status == "approved",
        ProviderProfile.is_available.is_(True), User.locality.isnot(None), User.locality != "",
        User.locality.in_(kerala_localities) if kerala_localities else True,
    )
    if district:
        locality_query = locality_query.filter(User.district == district)
    rows = locality_query.distinct().order_by(User.locality).all()
    return [row[0] for row in rows]


def _rating_subquery():
    return db.session.query(
        Review.provider_id.label("provider_id"),
        func.avg(Review.rating).label("avg_rating"),
        func.count(Review.id).label("review_count"),
    ).filter(Review.moderation_status == "approved").group_by(Review.provider_id).subquery()


def _provider_query(ratings):
    query = db.session.query(
        ProviderProfile, User, Category,
        ratings.c.avg_rating.label("avg_rating"),
        ratings.c.review_count.label("review_count"),
    ).join(User, ProviderProfile.user_id == User.id).join(
        Category, ProviderProfile.category_id == Category.id,
    ).outerjoin(ratings, ratings.c.provider_id == ProviderProfile.id).filter(
        ProviderProfile.approval_status == "approved", ProviderProfile.is_available.is_(True),
        User.is_active.is_(True), Category.is_active.is_(True),
        User.district.in_(current_app.config.get("KERALA_DISTRICTS", [])),
    )
    return query


def _card(row):
    profile, user, category, rating, review_count = row
    public_map = provider_map_data(profile, exact=False)
    return SimpleNamespace(
        id=profile.id,
        name=user.full_name,
        photo_path=profile.photo_path,
        category=category,
        locality=user.locality or profile.service_area,
        rating=float(rating) if rating is not None else None,
        review_count=review_count or 0,
        starting_price=profile.price_min,
        price_max=profile.price_max,
        is_new=not bool(review_count),
        is_demo="fictional demo" in (profile.description or "").casefold(),
        map_latitude=public_map["latitude"],
        map_longitude=public_map["longitude"],
        is_online=public_map["online"],
    )


def _top_provider_cards():
    ratings = _rating_subquery()
    rows = _provider_query(ratings).order_by(
        ratings.c.avg_rating.desc(), ratings.c.review_count.desc(), ProviderProfile.id,
    ).limit(4).all()
    return [_card(row) for row in rows]


@main_bp.get("/")
def home():
    categories = Category.query.filter_by(is_active=True).order_by(Category.name).all()
    booked_categories = [row[0] for row in db.session.query(Category, func.count(Booking.id))
        .join(ProviderProfile, ProviderProfile.category_id == Category.id)
        .join(Booking, Booking.provider_id == ProviderProfile.id)
        .filter(Category.is_active.is_(True), ProviderProfile.approval_status == "approved",
                ProviderProfile.is_available.is_(True))
        .group_by(Category.id).order_by(func.count(Booking.id).desc(), Category.name.asc()).limit(4).all()]
    minimums = dict(db.session.query(ProviderProfile.category_id, func.min(ProviderProfile.price_min))
        .join(User, ProviderProfile.user_id == User.id)
        .filter(ProviderProfile.approval_status == "approved", ProviderProfile.is_available.is_(True), User.is_active.is_(True))
        .group_by(ProviderProfile.category_id).all())
    category_prices = {category.id: minimums.get(category.id) for category in categories}
    map_providers = [_card(row) for row in _provider_query(_rating_subquery()).all()]
    return render_template("home.html", categories=categories, localities=_localities(),
                           providers=_top_provider_cards(), category_prices=category_prices,
                           booked_categories=booked_categories,
                           map_providers=map_providers,
                           districts=current_app.config.get("KERALA_DISTRICTS", []),
                           locality_districts=current_app.config.get("LOCALITY_DISTRICTS", {}),
                           today_iso=date.today().isoformat())


@main_bp.get("/services")
def services():
    categories = Category.query.filter_by(is_active=True).order_by(Category.name).all()
    stats = dict(
        db.session.query(
            ProviderProfile.category_id,
            func.count(ProviderProfile.id),
        )
        .join(User, ProviderProfile.user_id == User.id)
        .filter(
            ProviderProfile.approval_status == "approved",
            ProviderProfile.is_available.is_(True),
            User.is_active.is_(True),
        )
        .group_by(ProviderProfile.category_id)
        .all()
    )
    minimums = dict(
        db.session.query(
            ProviderProfile.category_id,
            func.min(ProviderProfile.price_min),
        )
        .join(User, ProviderProfile.user_id == User.id)
        .filter(
            ProviderProfile.approval_status == "approved",
            ProviderProfile.is_available.is_(True),
            User.is_active.is_(True),
        )
        .group_by(ProviderProfile.category_id)
        .all()
    )
    category_cards = [
        SimpleNamespace(
            id=cat.id,
            name=cat.name,
            name_ml=cat.name_ml,
            slug=cat.slug,
            description=cat.description,
            starting_price=minimums.get(cat.id),
            provider_count=stats.get(cat.id, 0),
        )
        for cat in categories
    ]
    return render_template("services.html", category_cards=category_cards)


@main_bp.get("/book/service/<int:category_id>")
def service_booking(category_id):
    category = Category.query.filter_by(id=category_id, is_active=True).first_or_404()
    district = request.args.get("district", "", type=str).strip()
    locality = request.args.get("locality", "", type=str).strip()
    try:
        radius_km = int(request.args.get("radius", "5"))
    except (TypeError, ValueError):
        radius_km = 5
    if radius_km not in {5, 10, 25}:
        radius_km = 5
    customer_coords = None
    try:
        lat = float(request.args.get("latitude", ""))
        lon = float(request.args.get("longitude", ""))
        if -90 <= lat <= 90 and -180 <= lon <= 180:
            customer_coords = (lat, lon)
    except (TypeError, ValueError):
        pass
    if customer_coords is None and locality:
        customer_coords = current_app.config.get("LOCALITY_COORDINATES", {}).get(locality)
    if customer_coords is None and current_user.is_authenticated and current_user.latitude is not None and current_user.longitude is not None:
        customer_coords = (float(current_user.latitude), float(current_user.longitude))
    location_label = "Choose a Kerala location"
    if locality:
        location_label = f"{district or current_app.config.get('LOCALITY_DISTRICTS', {}).get(locality, 'Kerala')} · {locality}"
    elif customer_coords and _is_in_kerala(*customer_coords):
        known_points = current_app.config.get("LOCALITY_COORDINATES", {})
        if known_points:
            closest = min(known_points, key=lambda name: _distance_km(*customer_coords, *known_points[name]))
            location_label = f"{current_app.config.get('LOCALITY_DISTRICTS', {}).get(closest, 'Kerala')} · {closest}"
    elif customer_coords:
        location_label = "Outside Kerala"

    ratings = _rating_subquery()
    rows = _provider_query(ratings).filter(ProviderProfile.category_id == category.id).all()
    prior_rating = db.session.query(func.avg(Review.rating)).filter(
        Review.moderation_status == "approved"
    ).scalar() or current_app.config.get("RANKING_PRIOR_RATING", 4.0)

    candidate_ids = [row[0].id for row in rows]
    rating_stats, review_texts = approved_review_data(candidate_ids)
    rank_scores = rank_candidates([row[0] for row in rows], rating_stats, review_texts,
                                  customer_coords, radius_km, prior_rating=float(prior_rating))

    candidates = []
    for row in rows:
        profile, _, _, average, count = row
        card = _card(row)
        rank = rank_scores[profile.id]
        card.match_score = rank["score"]
        card.match_breakdown = rank
        if customer_coords and profile.latitude is not None and profile.longitude is not None:
            card.distance_km = _distance_km(float(customer_coords[0]), float(customer_coords[1]),
                                            float(profile.latitude), float(profile.longitude))
        else:
            card.distance_km = None
        first_service = Service.query.filter_by(provider_id=profile.id, is_active=True).order_by(Service.price.asc()).first()
        card.default_service_id = first_service.id if first_service else None
        candidates.append(card)

    # Filter by radius when coordinates exist
    if customer_coords:
        in_radius = [c for c in candidates if c.distance_km is not None and c.distance_km <= radius_km]
    else:
        in_radius = candidates

    in_radius.sort(key=lambda c: (-c.match_score, c.distance_km is None,
                                  c.distance_km if c.distance_km is not None else 9999))
    best_provider = in_radius[0] if in_radius else None
    jobs_by_provider = dict(db.session.query(Booking.provider_id, func.count(Booking.id)).filter(
        Booking.provider_id.in_([card.id for card in in_radius] or [-1]), Booking.status == "completed",
    ).group_by(Booking.provider_id).all())
    for card in in_radius:
        card.jobs_completed = jobs_by_provider.get(card.id, 0)
    service_rows = db.session.query(Service).join(
        ProviderProfile, Service.provider_id == ProviderProfile.id,
    ).join(User, ProviderProfile.user_id == User.id).filter(
        ProviderProfile.category_id == category.id, ProviderProfile.approval_status == "approved",
        ProviderProfile.is_available.is_(True), User.is_active.is_(True), Service.is_active.is_(True),
    ).order_by(Service.price.asc(), Service.name.asc()).all()
    service_options, seen_service_names = [], set()
    for service in service_rows:
        if service.name.casefold() in seen_service_names:
            continue
        seen_service_names.add(service.name.casefold())
        service_options.append(service)
        if len(service_options) == 8:
            break
    estimate_min = min((float(card.starting_price) for card in in_radius if card.starting_price is not None), default=None)
    estimate_max = max((float(getattr(card, "price_max", 0) or card.starting_price) for card in in_radius
                        if card.starting_price is not None or getattr(card, "price_max", None) is not None), default=None)
    next_radius = 10 if radius_km == 5 else (25 if radius_km == 10 else None)

    return render_template(
        "service_booking.html",
        category=category,
        providers=in_radius,
        best_provider=best_provider,
        service_options=service_options,
        estimate_min=estimate_min,
        estimate_max=estimate_max,
        radius_km=radius_km,
        next_radius=next_radius,
        customer_coords=customer_coords,
        location_label=location_label,
        districts=current_app.config.get("KERALA_DISTRICTS", []),
        localities=_localities(district),
        locality_districts=current_app.config.get("LOCALITY_DISTRICTS", {}),
        selected_district=district,
        selected_locality=locality,
        today_iso=date.today().isoformat(),
    )


@main_bp.get("/search")
def search():
    categories = Category.query.filter_by(is_active=True).order_by(Category.name).all()
    district = request.args.get("district", "", type=str).strip()
    localities = _localities(district)
    category_value = request.args.get("category", "", type=str)
    locality = request.args.get("locality", "", type=str).strip()
    sort = request.args.get("sort", "best_match", type=str)
    if sort not in {"best_match", "rating", "price", "name", "nearest", "distance"}:
        sort = "best_match"
    def optional_price(name):
        try:
            value = float(request.args.get(name, ""))
            return value if value >= 0 else None
        except (TypeError, ValueError):
            return None
    price_from = optional_price("price_from")
    price_to = optional_price("price_to")
    if price_from is not None and price_to is not None and price_from > price_to:
        price_from, price_to = price_to, price_from
    try:
        radius_km = int(request.args.get("radius", "25"))
    except (TypeError, ValueError):
        radius_km = 25
    if radius_km not in {5, 10, 25}:
        radius_km = 25
    try:
        min_rating = float(request.args.get("rating", "0"))
    except (TypeError, ValueError):
        min_rating = 0
    if min_rating not in {0, 3, 4, 4.5}:
        min_rating = 0
    available_on = None
    available_at = None
    try:
        raw_date = request.args.get("available_on", "").strip()
        available_on = date.fromisoformat(raw_date) if raw_date else None
    except ValueError:
        available_on = None
    try:
        raw_time = request.args.get("available_time", "").strip()
        available_at = time.fromisoformat(raw_time) if raw_time else None
    except ValueError:
        available_at = None
    if not available_on:
        available_at = None
    customer_coords = None
    has_explicit_coords = False
    try:
        latitude = float(request.args.get("latitude", ""))
        longitude = float(request.args.get("longitude", ""))
        if -90 <= latitude <= 90 and -180 <= longitude <= 180:
            customer_coords = (latitude, longitude)
            has_explicit_coords = True
    except (TypeError, ValueError):
        pass
    if customer_coords is None and locality:
        customer_coords = current_app.config.get("LOCALITY_COORDINATES", {}).get(locality)
    if customer_coords is None and current_user.is_authenticated and current_user.latitude is not None and current_user.longitude is not None:
        customer_coords = (float(current_user.latitude), float(current_user.longitude))
    if "sort" not in request.args and has_explicit_coords:
        sort = "nearest"

    ratings = _rating_subquery()
    query = _provider_query(ratings)
    if category_value.isdigit():
        query = query.filter(ProviderProfile.category_id == int(category_value))
    elif category_value:
        query = query.filter(Category.slug == category_value)
    if locality:
        query = query.filter(User.locality == locality)
    if district:
        query = query.filter(User.district == district)
    if min_rating:
        query = query.filter(ratings.c.avg_rating >= min_rating)
    if price_to is not None:
        query = query.filter(ProviderProfile.price_min.isnot(None), ProviderProfile.price_min <= price_to)
    if price_from is not None:
        query = query.filter(func.coalesce(ProviderProfile.price_max, ProviderProfile.price_min) >= price_from)
    if available_on:
        schedules = Availability.query.filter_by(weekday=available_on.weekday(), is_active=True).all()
        if available_at:
            schedules = [schedule for schedule in schedules
                if schedule.start_time <= available_at and
                datetime.combine(available_on, available_at) + timedelta(minutes=max(1, schedule.slot_minutes or 60))
                <= datetime.combine(available_on, schedule.end_time)]
        schedule_provider_ids = {schedule.provider_id for schedule in schedules}
        day_start = datetime.combine(available_on, time.min)
        day_end = day_start + timedelta(days=1)
        reservations = Booking.query.filter(
            Booking.provider_id.in_(schedule_provider_ids or {-1}),
            Booking.status.in_(["pending", "accepted"]),
            Booking.scheduled_start < day_end, Booking.scheduled_end > day_start,
        ).all()
        local_now = datetime.now(ZoneInfo("Asia/Kolkata")).replace(tzinfo=None)
        open_provider_ids = set()
        for schedule in schedules:
            duration = timedelta(minutes=max(1, schedule.slot_minutes or 60))
            if available_at:
                starts = [datetime.combine(available_on, available_at)]
            else:
                starts = []
                cursor = datetime.combine(available_on, schedule.start_time)
                window_end = datetime.combine(available_on, schedule.end_time)
                while cursor + duration <= window_end:
                    starts.append(cursor)
                    cursor += duration
            for slot_start in starts:
                slot_end = slot_start + duration
                if slot_start <= local_now or slot_end > datetime.combine(available_on, schedule.end_time):
                    continue
                if not any(row.provider_id == schedule.provider_id and
                    row.scheduled_start < slot_end and row.scheduled_end > slot_start for row in reservations):
                    open_provider_ids.add(schedule.provider_id)
                    break
        query = query.filter(ProviderProfile.id.in_(open_provider_ids))
        blocked = select(BlockedDate.provider_id).where(
            BlockedDate.blocked_date == available_on, BlockedDate.is_active.is_(True),
        )
        query = query.filter(~ProviderProfile.id.in_(blocked))
    if sort == "price":
        query = query.order_by(ProviderProfile.price_min.is_(None), ProviderProfile.price_min.asc())
    elif sort == "name":
        query = query.order_by(User.full_name.asc())
    else:
        query = query.order_by(ratings.c.avg_rating.desc(), ratings.c.review_count.desc(), ProviderProfile.id)

    rows = query.all()
    cards = [_card(row) for row in rows]
    if rows:
        ids = [row[0].id for row in rows]
        rating_stats, review_texts = approved_review_data(ids)
        prior_rating = db.session.query(func.avg(Review.rating)).filter(
            Review.moderation_status == "approved"
        ).scalar() or current_app.config.get("RANKING_PRIOR_RATING", 4.0)
        scores = rank_candidates([row[0] for row in rows], rating_stats, review_texts,
                                 customer_coords, radius_km, prior_rating=float(prior_rating))
        for row, card in zip(rows, cards):
            profile, _, _, average, count = row
            rank = scores[profile.id]
            card.match_score = rank["score"]
            card.match_breakdown = rank
            if customer_coords and profile.latitude is not None and profile.longitude is not None:
                card.distance_km = _distance_km(float(customer_coords[0]), float(customer_coords[1]),
                    float(profile.latitude), float(profile.longitude))
            else:
                card.distance_km = None
        if customer_coords and request.args.get("radius"):
            cards = [card for card in cards if card.distance_km is not None and card.distance_km <= radius_km]
        if sort == "best_match":
            cards.sort(key=lambda card: (card.match_score, card.rating or 0, card.review_count), reverse=True)
        elif sort in {"distance", "nearest"}:
            cards.sort(key=lambda card: (card.distance_km is None,
                card.distance_km if card.distance_km is not None else float("inf")))
        elif sort == "rating":
            cards.sort(key=lambda card: (card.rating is None, -(card.rating or 0), -card.review_count))
        elif sort == "price":
            cards.sort(key=lambda card: (card.starting_price is None,
                float(card.starting_price) if card.starting_price is not None else float("inf")))
        elif sort == "name":
            cards.sort(key=lambda card: card.name.casefold())
    per_page = 9
    try:
        page = max(1, int(request.args.get("page", "1")))
    except (TypeError, ValueError):
        page = 1
    total_count = len(cards)
    total_pages = max(1, (total_count + per_page - 1) // per_page)
    page = min(page, total_pages)
    cards = cards[(page - 1) * per_page:page * per_page]
    pagination_args = request.args.to_dict()
    pagination_args.pop("page", None)
    selected_category = next((
        category for category in categories
        if str(category.id) == category_value or category.slug == category_value
    ), None)
    return render_template(
        "search.html", categories=categories, localities=localities,
        districts=current_app.config.get("KERALA_DISTRICTS", []),
        locality_districts=current_app.config.get("LOCALITY_DISTRICTS", {}), selected_district=district,
        providers=cards, selected_category=selected_category,
        selected_locality=locality, selected_rating=min_rating, selected_sort=sort,
        available_on=available_on.isoformat() if available_on else "",
        available_at=available_at.strftime("%H:%M") if available_at else "",
        selected_latitude=request.args.get("latitude", ""),
        selected_longitude=request.args.get("longitude", ""),
        near_you=has_explicit_coords and not locality and not district,
        selected_radius=radius_km,
        location_required=bool(request.args.get("radius") and not customer_coords),
        price_from=price_from,
        price_to=price_to,
        current_page=page,
        total_pages=total_pages,
        total_count=total_count,
        pagination_args=pagination_args,
    )


@main_bp.get("/providers/<int:provider_id>")
def provider_profile(provider_id):
    profile = ProviderProfile.query.join(User).join(Category).filter(
        ProviderProfile.id == provider_id, ProviderProfile.approval_status == "approved",
        ProviderProfile.is_available.is_(True), User.is_active.is_(True), Category.is_active.is_(True),
    ).first_or_404()
    reviews = Review.query.join(User, Review.customer_id == User.id).filter(
        Review.provider_id == profile.id, Review.moderation_status == "approved",
    ).order_by(Review.created_at.desc()).all()
    average_rating = sum(review.rating for review in reviews) / len(reviews) if reviews else None
    rating_breakdown = {score: sum(review.rating == score for review in reviews) for score in range(5, 0, -1)}
    services = Service.query.filter_by(provider_id=profile.id, is_active=True).order_by(Service.name).all()
    gallery_photos = ProviderGalleryPhoto.query.filter_by(provider_id=profile.id, is_active=True).order_by(ProviderGalleryPhoto.id).all()
    schedule = Availability.query.filter_by(provider_id=profile.id, is_active=True).order_by(Availability.weekday, Availability.start_time).all()
    has_accepted_booking = bool(current_user.is_authenticated and current_user.role == "customer" and
        Booking.query.filter_by(customer_id=current_user.id, provider_id=profile.id, status="accepted").first())
    map_location = provider_map_data(profile, exact=has_accepted_booking)
    from app.workflows import EnquiryForm
    is_favorite = bool(current_user.is_authenticated and current_user.role == "customer" and
        FavoriteProvider.query.filter_by(customer_id=current_user.id, provider_id=profile.id).first())
    from flask import session
    recently = session.get("recent_provider_ids", [])
    session["recent_provider_ids"] = ([profile.id] + [item for item in recently if item != profile.id])[:10]
    jobs_completed = Booking.query.filter_by(provider_id=profile.id, status="completed").count()
    return render_template("provider_profile.html", profile=profile, reviews=reviews,
                           rating=average_rating, review_count=len(reviews), rating_breakdown=rating_breakdown, is_favorite=is_favorite, services=services,
                           schedule=schedule, gallery_photos=gallery_photos, jobs_completed=jobs_completed,
                           enquiry_form=EnquiryForm(), map_location=map_location)


@main_bp.post("/providers/<int:provider_id>/favorite")
@login_required
@role_required("customer")
def toggle_favorite(provider_id):
    profile = ProviderProfile.query.filter_by(id=provider_id, approval_status="approved").first_or_404()
    favorite = FavoriteProvider.query.filter_by(customer_id=current_user.id, provider_id=profile.id).first()
    if favorite:
        db.session.delete(favorite)
        message = "Provider removed from favourites."
    else:
        db.session.add(FavoriteProvider(customer_id=current_user.id, provider_id=profile.id))
        message = "Provider saved to favourites."
    db.session.commit()
    flash(message, "success")
    return redirect(request.referrer if request.referrer and request.referrer.startswith(request.host_url) else url_for("main.provider_profile", provider_id=profile.id))


@main_bp.get("/about")
def about():
    return render_template("about.html")


@main_bp.get("/contact")
def contact():
    return render_template("contact.html")
