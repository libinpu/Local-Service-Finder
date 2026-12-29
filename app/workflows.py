"""Customer enquiries and provider booking workflows with ownership checks."""
from datetime import datetime, timedelta
import secrets
from zoneinfo import ZoneInfo

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from flask_wtf import FlaskForm
from wtforms import IntegerField, SelectField, StringField, SubmitField, TextAreaField
from wtforms.validators import DataRequired, Length, NumberRange, Optional
from werkzeug.security import check_password_hash, generate_password_hash

from app import role_required
from app.map_data import provider_map_data
from app.email_otp import EmailDeliveryUnavailable, send_job_otp
from app.fake_reviews import assess_review
from app.models import Availability, BlockedDate, Booking, Enquiry, Notification, ProviderProfile, Report, RescheduleRequest, Review, Service, User
from extensions import db

workflows_bp = Blueprint("workflows", __name__)


@workflows_bp.post("/reports")
@login_required
@role_required("customer")
def submit_report():
    reason = (request.form.get("reason") or "").strip()
    if not 10 <= len(reason) <= 500:
        flash("Explain the issue in 10 to 500 characters.", "error")
        return redirect(request.referrer or url_for("main.home"))
    provider_id = request.form.get("provider_id", type=int)
    review_id = request.form.get("review_id", type=int)
    if bool(provider_id) == bool(review_id):
        abort(400)
    if provider_id and not ProviderProfile.query.filter_by(id=provider_id).first():
        abort(404)
    if review_id:
        review = Review.query.filter_by(id=review_id).first_or_404()
        provider_id = review.provider_id
    db.session.add(Report(reporter_id=current_user.id, provider_id=provider_id,
        review_id=review_id, reason=reason))
    for admin in User.query.filter_by(role="admin", is_active=True).all():
        _notification(admin.id, "new_report", "New customer report", reason[:450], url_for("admin.reports"))
    db.session.commit()
    flash("Your report was sent to the admin team.", "success")
    return redirect(request.referrer or url_for("main.home"))


class EnquiryForm(FlaskForm):
    subject = StringField("What do you need help with?", validators=[DataRequired(), Length(min=5, max=160)])
    message = TextAreaField("Message", validators=[DataRequired(), Length(min=10, max=5000)])
    submit = SubmitField("Send enquiry")


class BookingForm(FlaskForm):
    service_id = SelectField("Service", coerce=int, validators=[DataRequired()])
    scheduled_start = StringField("Date and start time", validators=[DataRequired()])
    customer_note = TextAreaField("Notes for the provider", validators=[Optional(), Length(max=2000)])
    submit = SubmitField("Request booking")


class ReplyForm(FlaskForm):
    provider_reply = TextAreaField("Reply", validators=[DataRequired(), Length(min=2, max=5000)])
    submit = SubmitField("Send reply")


class ReviewForm(FlaskForm):
    rating = IntegerField("Rating (1 to 5)", validators=[DataRequired(), NumberRange(min=1, max=5)])
    body = TextAreaField("Your review", validators=[DataRequired(), Length(min=20, max=3000)])
    submit = SubmitField("Submit review")


def _review_flag(body):
    """Conservative duplicate and low-quality review checks; admin decides flagged cases."""
    import re
    normalized = re.sub(r"[^a-z0-9]+", " ", body.lower()).strip()
    if len(normalized.split()) < 4:
        return "Review is too short to assess."
    if len(set(normalized.replace(" ", ""))) < 5:
        return "Review contains repeated or low-information text."
    duplicate = Review.query.all()
    if any(re.sub(r"[^a-z0-9]+", " ", row.body.lower()).strip() == normalized for row in duplicate):
        return "This text duplicates another review."
    if re.search(r"https?://|www\.", body, re.IGNORECASE):
        return "Review contains promotional links."
    return None


def _approved_profile(profile_id):
    return ProviderProfile.query.join(User).filter(
        ProviderProfile.id == profile_id, ProviderProfile.approval_status == "approved",
        ProviderProfile.is_available.is_(True), User.is_active.is_(True),
    ).first_or_404()


def _notification(user_id, kind, title, message, target_url=None):
    db.session.add(Notification(user_id=user_id, kind=kind, title=title,
                                message=message, target_url=target_url))


def _local_now():
    return datetime.now(ZoneInfo("Asia/Kolkata")).replace(tzinfo=None)


def _availability_for(profile_id, start, end):
    slot = Availability.query.filter(
        Availability.provider_id == profile_id,
        Availability.weekday == start.weekday(), Availability.is_active.is_(True),
        Availability.start_time <= start.time(), Availability.end_time >= end.time(),
    ).first()
    if not slot:
        return False, "The selected time is outside the provider's weekly hours."
    blocked = BlockedDate.query.filter_by(provider_id=profile_id, blocked_date=start.date(), is_active=True).first()
    if blocked:
        return False, "The provider is unavailable on that date."
    return True, None


def _has_accepted_overlap(profile_id, start, end, exclude_id=None):
    query = Booking.query.filter(
        Booking.provider_id == profile_id, Booking.status.in_(["pending", "accepted"]),
        Booking.scheduled_start < end, Booking.scheduled_end > start,
    )
    if exclude_id is not None:
        query = query.filter(Booking.id != exclude_id)
    # A locking read is a current read under MySQL REPEATABLE READ, so it sees
    # a just-committed acceptance after waiting on the provider-row lock.
    return query.with_for_update().first() is not None


@workflows_bp.get("/api/providers/<int:profile_id>/slots")
def available_slots(profile_id):
    profile = _approved_profile(profile_id)
    try:
        day = datetime.strptime(request.args.get("date", ""), "%Y-%m-%d").date()
    except ValueError:
        return {"slots": []}
    if day < _local_now().date():
        return {"slots": []}
    if BlockedDate.query.filter_by(provider_id=profile.id, blocked_date=day, is_active=True).first():
        return {"slots": []}
    schedules = Availability.query.filter_by(provider_id=profile.id, weekday=day.weekday(), is_active=True).all()
    day_start = datetime.combine(day, datetime.min.time())
    day_end = day_start + timedelta(days=1)
    bookings = Booking.query.filter(Booking.provider_id == profile.id,
        Booking.status.in_(["pending", "accepted"]), Booking.scheduled_start < day_end,
        Booking.scheduled_end > day_start).all()
    now = _local_now()
    slots = set()
    for schedule in schedules:
        duration = timedelta(minutes=max(1, schedule.slot_minutes or 60))
        cursor = datetime.combine(day, schedule.start_time)
        close = datetime.combine(day, schedule.end_time)
        while cursor + duration <= close:
            end = cursor + duration
            if cursor > now and not any(row.scheduled_start < end and row.scheduled_end > cursor for row in bookings):
                slots.add(cursor.isoformat(timespec="minutes"))
            cursor += duration
    return {"slots": sorted(slots)}


@workflows_bp.route("/providers/<int:profile_id>/book", methods=["GET", "POST"])
@login_required
@role_required("customer")
def request_booking(profile_id):
    profile = _approved_profile(profile_id)
    services = Service.query.filter_by(provider_id=profile.id, is_active=True).order_by(Service.name).all()
    form = BookingForm()
    form.service_id.choices = [(service.id, service.name) for service in services]
    if request.method == "GET":
        form.customer_note.data = (request.args.get("description", "") or "")[:2000]
    if form.validate_on_submit():
        start = None
        try:
            start = datetime.fromisoformat(form.scheduled_start.data)
        except (TypeError, ValueError):
            form.scheduled_start.errors.append("Choose a valid date and time.")
        else:
            if start.tzinfo is not None:
                form.scheduled_start.errors.append("Choose a local date and time.")
                start = None
        if start is not None:
            service = Service.query.filter_by(id=form.service_id.data, provider_id=profile.id, is_active=True).first()
            if not service:
                form.service_id.errors.append("Choose one of this provider's active services.")
            elif start <= _local_now():
                form.scheduled_start.errors.append("Choose a future time.")
            else:
                # Lock the parent profile so concurrent accepts for this provider serialize in MySQL.
                ProviderProfile.query.filter_by(id=profile.id).with_for_update().one()
                minutes = Availability.query.filter(
                    Availability.provider_id == profile.id, Availability.weekday == start.weekday(),
                    Availability.is_active.is_(True), Availability.start_time <= start.time(),
                    Availability.end_time > start.time(),
                ).order_by(Availability.slot_minutes).first()
                if not minutes:
                    form.scheduled_start.errors.append("The provider has no open hours at that time.")
                else:
                    interval = (start - datetime.combine(start.date(), minutes.start_time)).total_seconds() / 60
                    slot_minutes = max(1, minutes.slot_minutes or 60)
                    if interval < 0 or interval % slot_minutes:
                        form.scheduled_start.errors.append("Choose a start time that matches the provider's published slot times.")
                        return render_template("workflows/booking_form.html", profile=profile, form=form,
                            services=services, map_location=provider_map_data(profile))
                    end = start + timedelta(minutes=slot_minutes)
                    ok, message = _availability_for(profile.id, start, end)
                    if not ok:
                        form.scheduled_start.errors.append(message)
                    elif _has_accepted_overlap(profile.id, start, end):
                        form.scheduled_start.errors.append("This time already has a pending or accepted booking. Choose another time.")
                    else:
                        booking = Booking(customer_id=current_user.id, provider_id=profile.id,
                            service_id=service.id, scheduled_start=start, scheduled_end=end,
                            status="pending", customer_note=(form.customer_note.data or "").strip() or None,
                            quoted_price=service.price if service.price is not None else profile.price_min)
                        db.session.add(booking)
                        db.session.flush()
                        _notification(profile.user_id, "new_booking", "New booking request",
                            f"{current_user.full_name} requested {service.name}.", url_for("workflows.provider_bookings"))
                        db.session.commit()
                        flash("Booking request sent. The provider will respond in your bookings page.", "success")
                        return redirect(url_for("workflows.customer_bookings"))
    return render_template("workflows/booking_form.html", profile=profile, form=form, services=services,
                           map_location=provider_map_data(profile))


@workflows_bp.post("/providers/<int:profile_id>/enquire")
@login_required
@role_required("customer")
def send_enquiry(profile_id):
    profile = _approved_profile(profile_id)
    form = EnquiryForm()
    if not form.validate_on_submit():
        for errors in form.errors.values():
            for error in errors:
                flash(error, "error")
        return redirect(url_for("main.provider_profile", provider_id=profile.id))
    enquiry = Enquiry(customer_id=current_user.id, provider_id=profile.id,
        subject=form.subject.data.strip(), message=form.message.data.strip(), status="open")
    db.session.add(enquiry)
    _notification(profile.user_id, "new_enquiry", "New customer enquiry",
        f"{current_user.full_name} sent you an enquiry.", url_for("workflows.provider_enquiries"))
    db.session.commit()
    flash("Your enquiry has been sent.", "success")
    return redirect(url_for("workflows.customer_enquiries"))


@workflows_bp.get("/account/bookings")
@login_required
@role_required("customer")
def customer_bookings():
    rows = Booking.query.filter_by(customer_id=current_user.id).order_by(Booking.scheduled_start.desc()).all()
    map_locations = {booking.id: provider_map_data(booking.provider, exact=booking.status == "accepted")
                     for booking in rows}
    changes = RescheduleRequest.query.filter(RescheduleRequest.booking_id.in_([r.id for r in rows] or [-1])).order_by(RescheduleRequest.created_at.desc()).all()
    reschedule_by_booking = {}
    for change in changes:
        reschedule_by_booking.setdefault(change.booking_id, []).append(change)
    return render_template("workflows/customer_bookings.html", bookings=rows, map_locations=map_locations,
                           generated_job_otp=None, reschedule_by_booking=reschedule_by_booking)


@workflows_bp.post("/account/bookings/<int:booking_id>/arrival-code")
@login_required
@role_required("customer")
def generate_arrival_code(booking_id):
    booking = Booking.query.filter_by(id=booking_id, customer_id=current_user.id).first_or_404()
    now = _local_now()
    if booking.status != "accepted" or booking.scheduled_start.date() != now.date() or booking.job_started_at:
        flash("The arrival code is available on the accepted booking day before the job starts.", "error")
        return redirect(url_for("workflows.customer_bookings"))
    code = f"{secrets.randbelow(1_000_000):06d}"
    expiry = datetime.combine(booking.scheduled_start.date() + timedelta(days=1), datetime.min.time())
    try:
        send_job_otp(booking.customer.email, code, booking.id)
    except EmailDeliveryUnavailable as exc:
        flash(str(exc), "error")
        return redirect(url_for("workflows.customer_bookings"))
    booking.job_otp_hash = generate_password_hash(f"{booking.id}:{code}")
    booking.job_otp_expires_at = expiry
    booking.job_otp_attempts = 0
    db.session.commit()
    rows = Booking.query.filter_by(customer_id=current_user.id).order_by(Booking.scheduled_start.desc()).all()
    maps = {row.id: provider_map_data(row.provider, exact=row.status == "accepted") for row in rows}
    changes = RescheduleRequest.query.filter(RescheduleRequest.booking_id.in_([r.id for r in rows] or [-1])).all()
    change_map = {}
    for change in changes:
        change_map.setdefault(change.booking_id, []).append(change)
    return render_template("workflows/customer_bookings.html", bookings=rows, map_locations=maps,
        generated_job_otp={booking.id: code}, today_iso=now.date().isoformat(), reschedule_by_booking=change_map)


@workflows_bp.post("/provider/bookings/<int:booking_id>/start")
@login_required
@role_required("provider")
def start_job(booking_id):
    booking = Booking.query.filter_by(id=booking_id, provider_id=current_user.provider_profile.id).with_for_update().first_or_404()
    code = (request.form.get("job_otp") or "").strip()
    now = _local_now()
    if booking.status != "accepted" or booking.scheduled_start.date() != now.date() or booking.job_started_at or now < booking.scheduled_start:
        flash("Only an accepted booking scheduled for today can be started.", "error")
    elif booking.job_otp_attempts >= 5:
        flash("This code is locked after five attempts. Ask the customer to generate a new code.", "error")
    elif not booking.job_otp_hash or not booking.job_otp_expires_at or now >= booking.job_otp_expires_at:
        flash("The customer needs to generate a current arrival code.", "error")
    elif not code.isdigit() or len(code) != 6 or not check_password_hash(booking.job_otp_hash, f"{booking.id}:{code}"):
        booking.job_otp_attempts += 1
        db.session.commit()
        flash(f"Incorrect arrival code. {max(0, 5 - booking.job_otp_attempts)} attempts remain.", "error")
    else:
        booking.job_started_at = now
        booking.job_verified_by = current_user.id
        _notification(booking.customer_id, "job_started", "Provider arrived",
            f"{current_user.full_name} verified the arrival code and started the job.", url_for("workflows.customer_bookings"))
        db.session.commit()
        flash("Arrival verified. The job is now active.", "success")
    return redirect(url_for("workflows.provider_bookings"))


@workflows_bp.post("/provider/bookings/<int:booking_id>/sharing")
@login_required
@role_required("provider")
def toggle_live_sharing(booking_id):
    booking = Booking.query.filter_by(id=booking_id, provider_id=current_user.provider_profile.id).first_or_404()
    if booking.status != "accepted" or not booking.job_started_at:
        flash("Location sharing is available only after the job has started.", "error")
    else:
        booking.provider_sharing = request.form.get("sharing") == "on"
        if not booking.provider_sharing:
            booking.provider_live_latitude = None
            booking.provider_live_longitude = None
            booking.provider_live_updated_at = None
        db.session.commit()
        flash("Live location sharing " + ("started." if booking.provider_sharing else "stopped."), "success")
    return redirect(url_for("workflows.provider_bookings"))


@workflows_bp.post("/provider/bookings/<int:booking_id>/location")
@login_required
@role_required("provider")
def update_live_location(booking_id):
    booking = Booking.query.filter_by(id=booking_id, provider_id=current_user.provider_profile.id).first_or_404()
    if booking.status != "accepted" or not booking.job_started_at or not booking.provider_sharing:
        abort(403)
    try:
        latitude, longitude = float(request.form.get("latitude")), float(request.form.get("longitude"))
        if not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
            raise ValueError
    except (TypeError, ValueError):
        abort(400)
    booking.provider_live_latitude = latitude
    booking.provider_live_longitude = longitude
    booking.provider_live_updated_at = _local_now()
    db.session.commit()
    return {"ok": True}


@workflows_bp.get("/account/bookings/<int:booking_id>/live-location")
@login_required
@role_required("customer")
def live_location(booking_id):
    booking = Booking.query.filter_by(id=booking_id, customer_id=current_user.id).first_or_404()
    if booking.status != "accepted" or not booking.job_started_at or not booking.provider_sharing or booking.provider_live_latitude is None:
        return {"sharing": False}
    return {"sharing": True, "latitude": float(booking.provider_live_latitude),
        "longitude": float(booking.provider_live_longitude),
        "updated_at": booking.provider_live_updated_at.isoformat() if booking.provider_live_updated_at else None}


def _request_reschedule(booking, requester):
    if booking.status != "accepted" or booking.job_started_at:
        flash("Only accepted bookings can be rescheduled.", "error")
        return redirect(url_for("workflows.customer_bookings" if requester.role == "customer" else "workflows.provider_bookings"))
    try:
        start = datetime.fromisoformat(request.form.get("scheduled_start", ""))
    except (TypeError, ValueError):
        start = None
    duration = booking.scheduled_end - booking.scheduled_start
    end = start + duration if start else None
    if not start or start.tzinfo or start <= _local_now():
        flash("Choose a valid future date and time.", "error")
    else:
        profile = booking.provider
        ProviderProfile.query.filter_by(id=profile.id).with_for_update().one()
        ok, message = _availability_for(profile.id, start, end)
        if not ok:
            flash(message, "error")
        elif _has_accepted_overlap(profile.id, start, end, booking.id):
            flash("That time conflicts with another booking.", "error")
        else:
            pending = RescheduleRequest.query.filter_by(booking_id=booking.id, status="pending").first()
            if pending:
                flash("This booking already has a pending reschedule request.", "error")
            else:
                db.session.add(RescheduleRequest(booking_id=booking.id, requested_by=requester.id,
                    scheduled_start=start, scheduled_end=end))
                receiver = booking.provider.user_id if requester.role == "customer" else booking.customer_id
                _notification(receiver, "reschedule_request", "Reschedule requested",
                    f"A new time was proposed for booking #{booking.id}.", url_for("workflows.customer_bookings" if requester.role == "provider" else "workflows.provider_bookings"))
                db.session.commit()
                flash("Reschedule request sent for approval.", "success")
    return redirect(url_for("workflows.customer_bookings" if requester.role == "customer" else "workflows.provider_bookings"))


@workflows_bp.post("/account/bookings/<int:booking_id>/reschedule")
@login_required
@role_required("customer")
def customer_reschedule(booking_id):
    booking = Booking.query.filter_by(id=booking_id, customer_id=current_user.id).first_or_404()
    return _request_reschedule(booking, current_user)


@workflows_bp.post("/provider/bookings/<int:booking_id>/reschedule")
@login_required
@role_required("provider")
def provider_reschedule(booking_id):
    booking = Booking.query.filter_by(id=booking_id, provider_id=current_user.provider_profile.id).first_or_404()
    return _request_reschedule(booking, current_user)


@workflows_bp.post("/reschedules/<int:request_id>/decision")
@login_required
def reschedule_decision(request_id):
    change = RescheduleRequest.query.join(Booking).filter(RescheduleRequest.id == request_id).first_or_404()
    booking = change.booking
    is_customer = current_user.role == "customer" and booking.customer_id == current_user.id
    is_provider = current_user.role == "provider" and booking.provider.user_id == current_user.id
    if not (is_customer or is_provider) or change.requested_by == current_user.id or change.status != "pending":
        abort(403)
    action = request.form.get("action")
    if action not in {"accept", "reject"}:
        abort(400)
    if action == "accept":
        ProviderProfile.query.filter_by(id=booking.provider_id).with_for_update().one()
        ok, message = _availability_for(booking.provider_id, change.scheduled_start, change.scheduled_end)
        if not ok or _has_accepted_overlap(booking.provider_id, change.scheduled_start, change.scheduled_end, booking.id):
            flash(message if not ok else "The requested time was booked. Ask for another time.", "error")
            return redirect(url_for("workflows.customer_bookings" if is_customer else "workflows.provider_bookings"))
        booking.scheduled_start, booking.scheduled_end = change.scheduled_start, change.scheduled_end
        change.status = "accepted"
    else:
        change.status = "rejected"
    _notification(change.requester.id, "reschedule_decision", "Reschedule request updated",
        f"Your proposed time for booking #{booking.id} was {change.status}.",
        url_for("workflows.customer_bookings" if change.requester.role == "customer" else "workflows.provider_bookings"))
    db.session.commit()
    flash(f"Reschedule request {change.status}.", "success")
    return redirect(url_for("workflows.customer_bookings" if is_customer else "workflows.provider_bookings"))


@workflows_bp.post("/account/bookings/<int:booking_id>/cancel")
@login_required
@role_required("customer")
def cancel_booking(booking_id):
    booking = Booking.query.filter_by(id=booking_id, customer_id=current_user.id).first_or_404()
    if booking.status not in {"pending", "accepted"} or booking.job_started_at:
        flash("Only pending or accepted bookings can be cancelled by the customer.", "error")
        return redirect(url_for("workflows.customer_bookings"))
    booking.status = "cancelled"
    _notification(booking.provider.user_id, "booking_cancelled", "Booking request cancelled",
                  f"{current_user.full_name} cancelled booking #{booking.id}.", url_for("workflows.provider_bookings"))
    db.session.commit()
    flash("Booking cancelled.", "success")
    return redirect(url_for("workflows.customer_bookings"))


@workflows_bp.post("/account/bookings/<int:booking_id>/review")
@login_required
@role_required("customer")
def submit_review(booking_id):
    booking = Booking.query.filter_by(id=booking_id, customer_id=current_user.id).first_or_404()
    form = ReviewForm()
    if booking.status != "completed" or booking.review:
        flash("Reviews are available once per completed booking.", "error")
        return redirect(url_for("workflows.customer_bookings"))
    if form.validate_on_submit():
        assessment = assess_review(form.body.data.strip(), current_user.id, booking.provider_id,
                                   booking.id, form.rating.data)
        flag_reason = "; ".join(assessment["reasons"]) if assessment["flagged"] else None
        review = Review(booking_id=booking.id, customer_id=current_user.id,
            provider_id=booking.provider_id, rating=form.rating.data,
            body=form.body.data.strip(), moderation_status="flagged" if flag_reason else "approved",
            flag_reason=flag_reason, classifier_score=assessment["score"])
        db.session.add(review)
        db.session.commit()
        flash("Your review was submitted for admin review." if flag_reason else "Thank you. Your review is now published.", "success")
    else:
        for errors in form.errors.values():
            for error in errors:
                flash(error, "error")
    return redirect(url_for("workflows.customer_bookings"))


@workflows_bp.get("/provider/bookings")
@login_required
@role_required("provider")
def provider_bookings():
    profile = current_user.provider_profile
    rows = Booking.query.filter_by(provider_id=profile.id).order_by(Booking.scheduled_start.desc()).all()
    changes = RescheduleRequest.query.filter(RescheduleRequest.booking_id.in_([r.id for r in rows] or [-1])).order_by(RescheduleRequest.created_at.desc()).all()
    change_map = {}
    for change in changes:
        change_map.setdefault(change.booking_id, []).append(change)
    return render_template("workflows/provider_bookings.html", bookings=rows, reschedule_by_booking=change_map)


@workflows_bp.post("/provider/bookings/<int:booking_id>/status")
@login_required
@role_required("provider")
def update_booking_status(booking_id):
    profile = current_user.provider_profile
    booking = Booking.query.filter_by(id=booking_id, provider_id=profile.id).first_or_404()
    action = request.form.get("action")
    allowed = {"pending": {"accept": "accepted", "reject": "rejected"},
               "accepted": {"complete": "completed"}}
    next_status = allowed.get(booking.status, {}).get(action)
    if not next_status:
        flash("That booking status change is not allowed.", "error")
        return redirect(url_for("workflows.provider_bookings"))
    if action == "accept":
        ProviderProfile.query.filter_by(id=profile.id).with_for_update().one()
        db.session.refresh(booking)
        if booking.status != "pending":
            flash("This booking has already changed status. Refresh and try again.", "error")
            return redirect(url_for("workflows.provider_bookings"))
        if _has_accepted_overlap(profile.id, booking.scheduled_start, booking.scheduled_end, booking.id):
            flash("This request overlaps another pending or accepted booking. Reject it or contact the customer.", "error")
            return redirect(url_for("workflows.provider_bookings"))
        booking.status = next_status
        title, message = "Booking accepted", f"Your booking with {current_user.full_name} was accepted."
    elif action == "reject":
        booking.status = next_status
        title, message = "Booking declined", f"Your booking request with {current_user.full_name} was declined."
    else:
        if not booking.job_started_at:
            flash("Verify the customer's arrival code before completing this job.", "error")
            return redirect(url_for("workflows.provider_bookings"))
        booking.status = next_status
        booking.provider_sharing = False
        booking.provider_live_latitude = None
        booking.provider_live_longitude = None
        booking.provider_live_updated_at = None
        title, message = "Job marked complete", f"Your service with {current_user.full_name} is marked complete. You can now leave a review."
    _notification(booking.customer_id, f"booking_{next_status}", title, message,
                  url_for("workflows.customer_bookings"))
    db.session.commit()
    flash(f"Booking marked {next_status}.", "success")
    return redirect(url_for("workflows.provider_bookings"))


@workflows_bp.get("/account/enquiries")
@login_required
@role_required("customer")
def customer_enquiries():
    rows = Enquiry.query.filter_by(customer_id=current_user.id).order_by(Enquiry.created_at.desc()).all()
    return render_template("workflows/customer_enquiries.html", enquiries=rows)


@workflows_bp.get("/provider/enquiries")
@login_required
@role_required("provider")
def provider_enquiries():
    rows = Enquiry.query.filter_by(provider_id=current_user.provider_profile.id).order_by(Enquiry.created_at.desc()).all()
    return render_template("workflows/provider_enquiries.html", enquiries=rows, form=ReplyForm())


@workflows_bp.post("/provider/enquiries/<int:enquiry_id>/reply")
@login_required
@role_required("provider")
def reply_enquiry(enquiry_id):
    enquiry = Enquiry.query.filter_by(id=enquiry_id, provider_id=current_user.provider_profile.id).first_or_404()
    form = ReplyForm()
    if not form.validate_on_submit():
        flash("Write a reply before sending.", "error")
        return redirect(url_for("workflows.provider_enquiries"))
    enquiry.provider_reply = form.provider_reply.data.strip()
    enquiry.replied_at = _local_now()
    enquiry.status = "replied"
    _notification(enquiry.customer_id, "enquiry_reply", "Provider replied to your enquiry",
        f"{current_user.full_name} replied to '{enquiry.subject}'.", url_for("workflows.customer_enquiries"))
    db.session.commit()
    flash("Reply sent.", "success")
    return redirect(url_for("workflows.provider_enquiries"))
