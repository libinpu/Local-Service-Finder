"""Instant service requests; providers offer, customers choose, never auto-assign."""
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation

from flask import Blueprint, abort, current_app, flash, has_request_context, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from sqlalchemy import func
from sqlalchemy.orm import joinedload

from app import role_required
from app.models import Booking, Category, Notification, ProviderProfile, RequestOffer, Review, Service, ServiceRequest, User
from app.map_data import provider_map_data
from app.ranking import _distance_km
from app.uploads import save_image
from extensions import db

dispatch_bp = Blueprint("dispatch", __name__)


def _now():
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _notify(user_id, kind, title, message, target):
    db.session.add(Notification(user_id=user_id, kind=kind, title=title, message=message[:500], target_url=target))


def _dispatch_url(endpoint, **values):
    if has_request_context():
        return url_for(endpoint, **values)
    return current_app.url_map.bind("localhost").build(endpoint, values)


def _online_candidates(service_request, radius_km):
    cutoff = _now() - timedelta(minutes=2)
    profiles = ProviderProfile.query.join(User).filter(
        ProviderProfile.category_id == service_request.category_id,
        ProviderProfile.approval_status == "approved", ProviderProfile.is_available.is_(True),
        ProviderProfile.online_opt_in.is_(True), ProviderProfile.last_seen_at >= cutoff,
        User.is_active.is_(True), User.id != service_request.customer_id,
    ).all()
    existing = {offer.provider_id for offer in RequestOffer.query.filter_by(request_id=service_request.id).all()}
    points = []
    for profile in profiles:
        if profile.id in existing or profile.live_latitude is None or profile.live_longitude is None:
            continue
        distance = _distance_km(float(service_request.latitude), float(service_request.longitude),
                                float(profile.live_latitude), float(profile.live_longitude))
        if distance <= radius_km:
            points.append((distance, profile))
    return sorted(points, key=lambda point: point[0])[:10]


def _dispatch_new(service_request, radius_km):
    added = []
    for distance, profile in _online_candidates(service_request, radius_km):
        offer = RequestOffer(request_id=service_request.id, provider_id=profile.id,
                             distance_km=Decimal(str(round(distance, 3))), status="pending")
        db.session.add(offer)
        added.append(offer)
        _notify(profile.user_id, "nearby_request", "New nearby service request",
            f"{service_request.category.name} request near {service_request.locality}.",
            _dispatch_url("dispatch.provider_requests"))
    return added


AUTO_ASSIGN_TAG = "[Auto-assign] "
AUTO_ASSIGN_MAX_ATTEMPTS = 5
AUTO_ASSIGN_TIMEOUT = timedelta(minutes=2)


def _is_auto_assign(service_request):
    return (service_request.description or "").startswith(AUTO_ASSIGN_TAG)


def _next_best_candidate(service_request, radius_km=25):
    candidates = _online_candidates(service_request, radius_km)
    if not candidates:
        return None
    from app.ranking import approved_review_data, rank_candidates
    origin = (float(service_request.latitude), float(service_request.longitude))
    profiles = [profile for _, profile in candidates]
    ids = [profile.id for profile in profiles]
    rating_stats, texts = approved_review_data(ids)
    prior_rating = db.session.query(func.avg(Review.rating)).filter(Review.moderation_status == "approved").scalar()
    ranks = rank_candidates(profiles, rating_stats, texts, origin, radius_km,
                            prior_rating=float(prior_rating or current_app.config.get("RANKING_PRIOR_RATING", 4.0)))
    scored = [(ranks[profile.id]["score"], distance, profile) for distance, profile in candidates]
    _, best_dist, best_profile = max(scored, key=lambda item: (item[0], -item[1]))
    return best_dist, best_profile


def _advance_auto_assign(service_request):
    """Advance an auto-assign request to the next best provider on decline or 2-min timeout.
    Must be called while holding a row lock (with_for_update) on service_request.
    """
    if service_request.status != "open":
        return False
    now = _now()
    offers = RequestOffer.query.filter_by(request_id=service_request.id).order_by(RequestOffer.id.desc()).all()
    if any(offer.status in {"accepted", "chosen"} for offer in offers):
        return False
    if offers:
        latest = offers[0]
        if latest.status == "pending":
            if now - latest.created_at < AUTO_ASSIGN_TIMEOUT:
                return False
            latest.status = "expired"
            latest.responded_at = now
        elif latest.status not in {"declined", "expired"}:
            return False
    if len(offers) >= AUTO_ASSIGN_MAX_ATTEMPTS:
        service_request.status = "expired"
        _notify(
            service_request.customer_id,
            "auto_assign_exhausted",
            "No provider accepted automatically",
            f"We tried {len(offers)} nearby providers. Choose a provider directly to continue.",
            _dispatch_url("main.search", category=service_request.category_id),
        )
        return True
    nxt = _next_best_candidate(service_request, max(service_request.radius_km or 25, 25))
    if nxt is None:
        service_request.status = "expired"
        _notify(
            service_request.customer_id,
            "auto_assign_exhausted",
            "No more nearby providers available",
            "No other online providers matched nearby. Choose a provider directly to continue.",
            url_for("main.search", category=service_request.category_id),
        )
        return True
    distance, profile = nxt
    offer = RequestOffer(
        request_id=service_request.id,
        provider_id=profile.id,
        distance_km=Decimal(str(round(distance, 3))),
        status="pending",
    )
    db.session.add(offer)
    _notify(
        profile.user_id,
        "nearby_request",
        "Auto-assign request near you",
        f"{service_request.category.name} request near {service_request.locality}. Respond within 2 minutes.",
        _dispatch_url("dispatch.provider_requests"),
    )
    return True


def _advance_request(service_request):
    if service_request.status != "open":
        return
    if _is_auto_assign(service_request):
        _advance_auto_assign(service_request)
        return
    now = _now()
    if now >= service_request.expires_at:
        service_request.status = "expired"
        _notify(service_request.customer_id, "request_expired", "Request expired",
                "This service request expired after 10 minutes. You can send another request.",
                url_for("dispatch.new_request"))
        return
    age = now - service_request.created_at
    accepted_offer = RequestOffer.query.filter_by(request_id=service_request.id, status="accepted").first()
    if accepted_offer:
        return
    target_radius = 25 if age >= timedelta(seconds=120) else (10 if age >= timedelta(seconds=60) else 5)
    if target_radius > service_request.radius_km:
        service_request.radius_km = target_radius
        _dispatch_new(service_request, target_radius)


@dispatch_bp.get("/requests/new")
@login_required
@role_required("customer")
def new_request():
    categories = Category.query.filter_by(is_active=True).order_by(Category.name).all()
    localities = sorted(current_app.config.get("LOCALITY_DISTRICTS", {}).keys())
    selected_category_id = request.args.get("category_id", type=int)
    selected_district = request.args.get("district", "")
    selected_locality = request.args.get("locality", "")
    return render_template("dispatch/new_request.html", categories=categories, localities=localities,
                           locality_districts=current_app.config.get("LOCALITY_DISTRICTS", {}),
                           locality_coordinates=current_app.config.get("LOCALITY_COORDINATES", {}),
                           districts=current_app.config.get("KERALA_DISTRICTS", []),
                           selected_category_id=selected_category_id, selected_district=selected_district,
                           selected_locality=selected_locality)


@dispatch_bp.post("/requests")
@login_required
@role_required("customer")
def create_request():
    category_id = request.form.get("category_id", type=int)
    category = db.session.get(Category, category_id) if category_id else None
    locality = (request.form.get("locality") or "").strip()[:120]
    district = (request.form.get("district") or "").strip()[:120]
    address = (request.form.get("service_address") or "").strip()[:500]
    description = (request.form.get("description") or "").strip()[:2000]
    if not category or not category.is_active or not locality or not address or len(description) < 10:
        flash("Choose a service and locality, add the service address, and describe the work in at least 10 characters.", "error")
        return redirect(url_for("dispatch.new_request"))
    if current_app.config.get("LOCALITY_DISTRICTS", {}).get(locality) != district:
        flash("Choose a locality that belongs to the selected district.", "error")
        return redirect(url_for("dispatch.new_request"))
    try:
        latitude = float(request.form.get("latitude", ""))
        longitude = float(request.form.get("longitude", ""))
        if not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
            raise ValueError
    except (TypeError, ValueError):
        coordinates = current_app.config.get("LOCALITY_COORDINATES", {}).get(locality)
        if not coordinates:
            flash("Allow location or choose a supported locality.", "error")
            return redirect(url_for("dispatch.new_request"))
        latitude, longitude = coordinates
    budget = None
    raw_budget = (request.form.get("budget") or "").strip()
    if raw_budget:
        try:
            budget = Decimal(raw_budget)
            if budget < 0 or budget > Decimal("10000000"):
                raise InvalidOperation
        except (InvalidOperation, ValueError):
            flash("Enter a valid budget in rupees.", "error")
            return redirect(url_for("dispatch.new_request"))
    try:
        photo_path = save_image(request.files.get("photo"), "request")
    except ValueError as error:
        flash(str(error), "error")
        return redirect(url_for("dispatch.new_request"))
    auto_mode = request.form.get("mode") == "auto"
    if auto_mode and not description.startswith(AUTO_ASSIGN_TAG):
        description = (AUTO_ASSIGN_TAG + description)[:2000]
    service_request = ServiceRequest(customer_id=current_user.id, category_id=category.id,
        description=description, photo_path=photo_path, budget=budget, locality=locality,
        district=district, latitude=latitude, longitude=longitude, service_address=address,
        radius_km=25 if auto_mode else 5, status="open", expires_at=_now() + timedelta(minutes=12 if auto_mode else 10))
    db.session.add(service_request)
    db.session.flush()
    if auto_mode:
        _advance_auto_assign(service_request)
        flash("Auto-assign started! We offered your request to the best nearby provider (2-minute response window, up to 5 providers).", "success")
    else:
        _dispatch_new(service_request, 5)
        flash("Request sent to nearby online providers. No provider is assigned automatically.", "success")
    db.session.commit()
    return redirect(url_for("dispatch.customer_request", request_id=service_request.id))


@dispatch_bp.get("/requests/<int:request_id>")
@login_required
@role_required("customer")
def customer_request(request_id):
    service_request = ServiceRequest.query.filter_by(id=request_id, customer_id=current_user.id).with_for_update().first_or_404()
    _advance_request(service_request)
    db.session.commit()
    return render_template("dispatch/customer_request.html", service_request=service_request)


@dispatch_bp.get("/api/requests/<int:request_id>")
@login_required
@role_required("customer")
def customer_request_status(request_id):
    service_request = ServiceRequest.query.filter_by(id=request_id, customer_id=current_user.id).with_for_update().first_or_404()
    _advance_request(service_request)
    offers = RequestOffer.query.options(joinedload(RequestOffer.provider).joinedload(ProviderProfile.user)).filter_by(
        request_id=service_request.id).order_by(RequestOffer.distance_km.asc()).all()
    db.session.commit()
    offer_rows = []
    for offer in offers:
        profile = offer.provider
        rating = db.session.query(func.avg(Review.rating)).filter_by(
            provider_id=profile.id, moderation_status="approved").scalar()
        reviews = db.session.query(func.count(Review.id)).filter_by(
            provider_id=profile.id, moderation_status="approved").scalar()
        completed = Booking.query.filter_by(provider_id=profile.id, status="completed").count()
        offer_rows.append({"id": offer.id, "status": offer.status, "name": profile.user.full_name,
            "photo": url_for("static", filename=profile.photo_path) if profile.photo_path else None,
            "verified": profile.approval_status == "approved", "rating": round(float(rating), 1) if rating is not None else None,
            "review_count": reviews, "jobs_completed": completed, "quote": float(offer.quote) if offer.quote is not None else None,
            "arrival_minutes": offer.arrival_minutes, "distance_km": float(offer.distance_km),
            "profile_url": url_for("main.provider_profile", provider_id=profile.id),
            "latitude": provider_map_data(profile, exact=False)["latitude"],
            "longitude": provider_map_data(profile, exact=False)["longitude"],
            "choose_url": url_for("dispatch.choose_offer", offer_id=offer.id)})
    return {"status": service_request.status, "radius_km": service_request.radius_km,
            "expires_at": service_request.expires_at.isoformat(), "offers": offer_rows}


@dispatch_bp.get("/provider/requests")
@login_required
@role_required("provider")
def provider_requests():
    profile = ProviderProfile.query.filter_by(user_id=current_user.id).first_or_404()
    return render_template("dispatch/provider_requests.html", profile=profile)


@dispatch_bp.get("/api/provider/requests")
@login_required
@role_required("provider")
def provider_request_poll():
    profile = ProviderProfile.query.filter_by(user_id=current_user.id).first_or_404()
    now = _now()
    if not (profile.online_opt_in and profile.last_seen_at and profile.last_seen_at >= now - timedelta(minutes=2)):
        return {"requests": [], "online": False}
    offers = RequestOffer.query.join(ServiceRequest).filter(
        RequestOffer.provider_id == profile.id, RequestOffer.status == "pending",
        ServiceRequest.status == "open", ServiceRequest.expires_at > now).all()
    return {"online": True, "requests": [{"id": offer.id, "category": offer.service_request.category.name,
        "locality": offer.service_request.locality, "description": offer.service_request.description,
        "photo": url_for("static", filename=offer.service_request.photo_path) if offer.service_request.photo_path else None,
        "distance_km": round(float(offer.distance_km), 1), "budget": float(offer.service_request.budget) if offer.service_request.budget is not None else None,
        "created_at": offer.service_request.created_at.isoformat(),
        "response_deadline": (offer.created_at + timedelta(minutes=1)).isoformat(),
        "expires_at": offer.service_request.expires_at.isoformat(),
        "accept_url": url_for("dispatch.respond_offer", offer_id=offer.id, action="accept"),
        "decline_url": url_for("dispatch.respond_offer", offer_id=offer.id, action="decline")} for offer in offers]}


@dispatch_bp.post("/provider/offers/<int:offer_id>/<action>")
@login_required
@role_required("provider")
def respond_offer(offer_id, action):
    if action not in {"accept", "decline"}:
        abort(404)
    offer = RequestOffer.query.join(ProviderProfile).filter(
        RequestOffer.id == offer_id, ProviderProfile.user_id == current_user.id).first_or_404()
    parent = ServiceRequest.query.filter_by(id=offer.request_id).with_for_update().one()
    # All fallback paths lock request first, then its offer rows. Keep the same
    # order here so a provider response cannot deadlock a customer poll.
    offer = RequestOffer.query.join(ProviderProfile).filter(
        RequestOffer.id == offer_id, ProviderProfile.user_id == current_user.id).with_for_update().first_or_404()
    profile = offer.provider
    now = _now()
    if not (profile.online_opt_in and profile.last_seen_at and profile.last_seen_at >= now - timedelta(minutes=2)):
        return {"message": "Go online again before responding to this request."}, 403
    if parent.status != "open" or parent.expires_at <= now or offer.status != "pending":
        return {"message": "This request is no longer available."}, 409
    if now >= offer.created_at + AUTO_ASSIGN_TIMEOUT:
        return {"message": "The response window has ended."}, 409
    if action == "decline":
        offer.status = "declined"
        offer.responded_at = _now()
        if _is_auto_assign(parent):
            _advance_auto_assign(parent)
    else:
        try:
            quote = Decimal(request.form["quote"]) if request.form.get("quote") else None
            arrival_minutes = request.form.get("arrival_minutes", type=int)
            if quote is not None and (quote < 0 or quote > Decimal("10000000")):
                raise InvalidOperation
            if arrival_minutes is not None and not 1 <= arrival_minutes <= 1440:
                raise ValueError
        except (InvalidOperation, ValueError):
            return {"message": "Enter a valid non-negative quote and arrival estimate."}, 400
        offer.status = "accepted"
        offer.quote = quote
        offer.arrival_minutes = arrival_minutes
        offer.responded_at = _now()
        _notify(parent.customer_id, "offer_received", "Provider sent an offer",
                f"A provider near {parent.locality} responded to your request.",
                url_for("dispatch.customer_request", request_id=parent.id))
    db.session.commit()
    return {"status": offer.status}


@dispatch_bp.post("/customer/offers/<int:offer_id>/reject")
@login_required
@role_required("customer")
def reject_offer(offer_id):
    offer = RequestOffer.query.join(ServiceRequest).filter(
        RequestOffer.id == offer_id, ServiceRequest.customer_id == current_user.id).with_for_update().first_or_404()
    if offer.service_request.status != "open" or offer.status != "accepted":
        return {"message": "This offer is no longer available."}, 409
    offer.status = "not_chosen"
    _notify(offer.provider.user_id, "offer_rejected", "Offer not chosen",
            "The customer chose not to continue with your offer.", url_for("dispatch.provider_requests"))
    db.session.commit()
    return {"status": offer.status}


@dispatch_bp.post("/customer/offers/<int:offer_id>/choose")
@login_required
@role_required("customer")
def choose_offer(offer_id):
    offer = RequestOffer.query.join(ServiceRequest).filter(
        RequestOffer.id == offer_id, ServiceRequest.customer_id == current_user.id).with_for_update().first_or_404()
    service_request = ServiceRequest.query.filter_by(id=offer.request_id).with_for_update().one()
    if service_request.status != "open" or service_request.expires_at <= _now() or offer.status != "accepted":
        return {"message": "This request or offer is no longer available."}, 409
    profile = ProviderProfile.query.filter_by(id=offer.provider_id, approval_status="approved").with_for_update().first_or_404()
    service = Service.query.filter_by(provider_id=profile.id, is_active=True).order_by(Service.id).first()
    start = _now()
    booking = Booking(customer_id=current_user.id, provider_id=profile.id,
        service_id=service.id if service else None, scheduled_start=start,
        scheduled_end=start + timedelta(hours=1), status="accepted",
        customer_note=f"Instant request: {service_request.description}",
        quoted_price=offer.quote if offer.quote is not None else service_request.budget,
        service_address=service_request.service_address)
    service_request.status = "confirmed"
    service_request.chosen_provider_id = profile.id
    offer.status = "chosen"
    db.session.add(booking)
    for other in RequestOffer.query.filter(RequestOffer.request_id == service_request.id,
            RequestOffer.id != offer.id, RequestOffer.status.in_(["pending", "accepted"])).all():
        other.status = "not_chosen"
        _notify(other.provider.user_id, "customer_chose_another", "Customer chose another provider",
                "This request was confirmed with another provider.", url_for("dispatch.provider_requests"))
    _notify(profile.user_id, "booking_confirmed", "Your offer was chosen",
            f"The customer confirmed your offer near {service_request.locality}.",
            url_for("workflows.provider_bookings"))
    db.session.flush()
    db.session.commit()
    return {"status": "confirmed", "booking_url": url_for("workflows.customer_bookings"),
            "provider_url": url_for("main.provider_profile", provider_id=profile.id)}
