"""Provider profile, service catalog and availability management."""
import secrets
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

from flask import Blueprint, abort, current_app, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from flask_wtf import FlaskForm
from flask_wtf.file import FileField, MultipleFileField
from wtforms import DateField, DecimalField, IntegerField, SelectField, StringField, SubmitField, TextAreaField, TimeField
from wtforms.validators import DataRequired, InputRequired, Length, NumberRange, Optional
from werkzeug.utils import secure_filename

from app import role_required
from app.models import Availability, BlockedDate, Category, Notification, ProviderGalleryPhoto, ProviderProfile, Service
from extensions import db

providers_bp = Blueprint("providers", __name__, url_prefix="/provider")


def _valid_point(latitude, longitude):
    try:
        latitude, longitude = float(latitude), float(longitude)
        return (-90 <= latitude <= 90 and -180 <= longitude <= 180, latitude, longitude)
    except (TypeError, ValueError):
        return False, None, None


@providers_bp.post("/presence")
@login_required
@role_required("provider")
def provider_presence():
    profile = ProviderProfile.query.filter_by(user_id=current_user.id).first_or_404()
    action = request.form.get("action")
    if action == "offline":
        profile.online_opt_in = False
        profile.live_latitude = None
        profile.live_longitude = None
        profile.last_seen_at = None
        db.session.commit()
        return {"online": False}
    valid, latitude, longitude = _valid_point(request.form.get("latitude"), request.form.get("longitude"))
    if action != "online" or not valid or request.form.get("consent") != "yes":
        return {"message": "Choose to go online and allow location sharing first."}, 400
    if profile.approval_status != "approved" or not current_user.is_active:
        return {"message": "Only active, approved provider profiles can go online."}, 403
    profile.online_opt_in = True
    profile.live_latitude = latitude
    profile.live_longitude = longitude
    profile.last_seen_at = datetime.now(timezone.utc).replace(tzinfo=None)
    db.session.commit()
    return {"online": True, "heartbeat_seconds": 30}


@providers_bp.post("/presence/heartbeat")
@login_required
@role_required("provider")
def provider_presence_heartbeat():
    profile = ProviderProfile.query.filter_by(user_id=current_user.id, online_opt_in=True).first_or_404()
    valid, latitude, longitude = _valid_point(request.form.get("latitude"), request.form.get("longitude"))
    if not valid:
        return {"message": "A valid location is required."}, 400
    profile.live_latitude = latitude
    profile.live_longitude = longitude
    profile.last_seen_at = datetime.now(timezone.utc).replace(tzinfo=None)
    db.session.commit()
    return {"online": True}


@providers_bp.post("/presence/offline")
@login_required
@role_required("provider")
def provider_presence_offline():
    profile = ProviderProfile.query.filter_by(user_id=current_user.id).first_or_404()
    profile.online_opt_in = False
    profile.live_latitude = None
    profile.live_longitude = None
    profile.last_seen_at = None
    db.session.commit()
    return {"online": False}


class ProviderProfileForm(FlaskForm):
    headline = StringField("Business name or headline", validators=[DataRequired(), Length(min=3, max=160)])
    category_id = SelectField("Main service category", coerce=int, validators=[DataRequired()])
    description = TextAreaField("About your service", validators=[DataRequired(), Length(min=25, max=5000)])
    experience_years = IntegerField("Years of experience", validators=[NumberRange(min=0, max=80)])
    price_min = DecimalField("Starting price (₹)", places=2, validators=[Optional(), NumberRange(min=0)])
    price_max = DecimalField("Highest typical price (₹)", places=2, validators=[Optional(), NumberRange(min=0)])
    phone = StringField("Public phone number", validators=[DataRequired(), Length(min=7, max=20)])
    address = StringField("Street address", validators=[DataRequired(), Length(min=5, max=255)])
    locality = StringField("Locality", validators=[DataRequired(), Length(min=2, max=120)])
    service_area = StringField("Service area", validators=[DataRequired(), Length(min=2, max=255)])
    latitude = DecimalField("Latitude", places=7, validators=[Optional(), NumberRange(min=-90, max=90)])
    longitude = DecimalField("Longitude", places=7, validators=[Optional(), NumberRange(min=-180, max=180)])
    location_accuracy = DecimalField("Accuracy in metres", places=1, validators=[Optional(), NumberRange(min=0, max=100000)])
    photo = FileField("Profile photo")
    gallery_photos = MultipleFileField("Work gallery photos")
    submit = SubmitField("Save provider profile")


class ServiceForm(FlaskForm):
    name = StringField("Service name", validators=[DataRequired(), Length(min=2, max=120)])
    description = StringField("Short description", validators=[Optional(), Length(max=300)])
    price = DecimalField("Price (₹)", places=2, validators=[Optional(), NumberRange(min=0)])
    price_unit = StringField("Price unit", validators=[Optional(), Length(max=40)])
    submit = SubmitField("Save service")


class AvailabilityForm(FlaskForm):
    weekday = SelectField("Day", coerce=int, choices=[(0,"Monday"),(1,"Tuesday"),(2,"Wednesday"),(3,"Thursday"),(4,"Friday"),(5,"Saturday"),(6,"Sunday")], validators=[InputRequired()])
    start_time = TimeField("From", validators=[DataRequired()])
    end_time = TimeField("Until", validators=[DataRequired()])
    slot_minutes = SelectField("Appointment length", coerce=int, choices=[(30,"30 minutes"),(60,"1 hour"),(90,"1 hour 30 minutes"),(120,"2 hours")], validators=[DataRequired()])


class BlockDateForm(FlaskForm):
    blocked_date = DateField("Date", validators=[DataRequired()])
    reason = StringField("Reason (optional)", validators=[Optional(), Length(max=180)])


def _profile():
    profile = current_user.provider_profile
    if not profile:
        abort(404)
    return profile


def _profile_completeness(profile, user):
    fields = (profile.headline, profile.description, profile.price_min, profile.address,
        profile.latitude, profile.longitude, user.phone, user.locality, profile.photo_path,
        bool(profile.gallery_photos), bool(profile.services))
    return round(sum(bool(value) for value in fields) / len(fields) * 100)


def _photo_extension(file):
    if not file or not file.filename:
        return None
    filename = secure_filename(file.filename)
    extension = Path(filename).suffix.lower().lstrip(".")
    if extension not in current_app.config["ALLOWED_IMAGE_EXTENSIONS"]:
        raise ValueError("Choose a PNG, JPG, JPEG or WebP image.")
    signature = file.stream.read(12)
    file.stream.seek(0)
    valid = (
        (extension == "png" and signature.startswith(b"\x89PNG\r\n\x1a\n"))
        or (extension in {"jpg", "jpeg"} and signature.startswith(b"\xff\xd8\xff"))
        or (extension == "webp" and signature[:4] == b"RIFF" and signature[8:12] == b"WEBP")
    )
    if not valid:
        raise ValueError("The uploaded file does not match its image type.")
    return extension


def _safe_photo(file):
    extension = _photo_extension(file)
    if not extension:
        return None
    stored = f"provider-{current_user.id}-{secrets.token_hex(12)}.{extension}"
    destination = Path(current_app.config["UPLOAD_FOLDER"]) / stored
    destination.parent.mkdir(parents=True, exist_ok=True)
    file.save(destination)
    return f"uploads/{stored}"


@providers_bp.route("/profile", methods=["GET", "POST"])
@login_required
@role_required("provider")
def edit_provider_profile():
    profile = _profile()
    form = ProviderProfileForm()
    form.category_id.choices = [(c.id, c.name) for c in Category.query.filter_by(is_active=True).order_by(Category.name).all()]
    if request.method == "GET":
        form.headline.data = profile.headline
        form.category_id.data = profile.category_id
        form.description.data = profile.description
        form.experience_years.data = profile.experience_years
        form.price_min.data = profile.price_min
        form.price_max.data = profile.price_max
        form.phone.data = current_user.phone
        form.address.data = profile.address
        form.locality.data = current_user.locality
        form.service_area.data = profile.service_area
        form.latitude.data = profile.latitude or current_user.latitude
        form.longitude.data = profile.longitude or current_user.longitude
        form.location_accuracy.data = current_user.location_accuracy
    if form.validate_on_submit():
        if form.price_min.data is not None and form.price_max.data is not None and form.price_max.data < form.price_min.data:
            form.price_max.errors.append("Highest typical price must be at least the starting price.")
        else:
            gallery_uploads = [photo for photo in (form.gallery_photos.data or []) if photo and photo.filename]
            current_gallery_count = ProviderGalleryPhoto.query.filter_by(provider_id=profile.id, is_active=True).count()
            if current_gallery_count + len(gallery_uploads) > 8:
                flash("Your gallery can contain up to 8 active photos.", "error")
                return redirect(url_for("providers.edit_provider_profile"))
            uploads = [photo for photo in [form.photo.data] + gallery_uploads if photo and photo.filename]
            try:
                for upload in uploads:
                    _photo_extension(upload)
            except ValueError as exc:
                form.gallery_photos.errors.append(str(exc))
            else:
                photo_path = _safe_photo(form.photo.data)
                gallery_paths = [_safe_photo(photo) for photo in gallery_uploads]
                profile.headline = form.headline.data.strip()
                profile.category_id = form.category_id.data
                profile.description = form.description.data.strip()
                profile.experience_years = form.experience_years.data or 0
                profile.price_min = form.price_min.data
                profile.price_max = form.price_max.data
                profile.address = form.address.data.strip()
                profile.service_area = form.service_area.data.strip()
                profile.latitude = form.latitude.data
                profile.longitude = form.longitude.data
                if (form.latitude.data is None) != (form.longitude.data is None):
                    form.latitude.errors.append("Save both coordinates together.")
                    db.session.rollback()
                    return render_template("providers/profile.html", form=form, profile=profile,
                        completeness=_profile_completeness(profile, current_user),
                        editor_latitude=float(profile.latitude or 12.9716), editor_longitude=float(profile.longitude or 77.5946))
                current_user.phone = form.phone.data.strip()
                current_user.locality = form.locality.data.strip()
                current_user.district = current_app.config.get("LOCALITY_DISTRICTS", {}).get(current_user.locality)
                current_user.latitude = form.latitude.data
                current_user.longitude = form.longitude.data
                current_user.location_accuracy = float(form.location_accuracy.data) if form.location_accuracy.data is not None else None
                if photo_path:
                    profile.photo_path = photo_path
                for path in gallery_paths:
                    db.session.add(ProviderGalleryPhoto(provider_id=profile.id, photo_path=path))
                if profile.approval_status == "approved":
                    profile.approval_status = "pending"
                    profile.approval_reason = None
                    profile.approved_at = None
                    db.session.add(Notification(user_id=current_user.id, kind="provider_profile_updated",
                        title="Profile sent for review", message="Your updated provider profile is being reviewed."))
                db.session.commit()
                flash("Provider profile saved.", "success")
                return redirect(url_for("providers.edit_provider_profile"))
    if profile.latitude is not None and profile.longitude is not None:
        editor_latitude, editor_longitude = float(profile.latitude), float(profile.longitude)
    elif current_user.latitude is not None and current_user.longitude is not None:
        editor_latitude, editor_longitude = float(current_user.latitude), float(current_user.longitude)
    else:
        editor_latitude, editor_longitude = current_app.config["LOCALITY_COORDINATES"].get(
            current_user.locality or "", (12.9716, 77.5946))
    return render_template("providers/profile.html", form=form, profile=profile,
                           completeness=_profile_completeness(profile, current_user),
                           editor_latitude=editor_latitude, editor_longitude=editor_longitude)


@providers_bp.post("/gallery/<int:photo_id>/status")
@login_required
@role_required("provider")
def gallery_photo_status(photo_id):
    profile = _profile()
    photo = ProviderGalleryPhoto.query.filter_by(id=photo_id, provider_id=profile.id).first_or_404()
    active_count = ProviderGalleryPhoto.query.filter_by(provider_id=profile.id, is_active=True).count()
    if not photo.is_active and active_count >= 8:
        flash("Your gallery already has 8 active photos.", "error")
    else:
        photo.is_active = not photo.is_active
        db.session.commit()
        flash("Gallery photo visibility updated.", "success")
    return redirect(url_for("providers.edit_provider_profile"))


@providers_bp.route("/services", methods=["GET", "POST"])
@login_required
@role_required("provider")
def services():
    profile = _profile()
    form = ServiceForm()
    if form.validate_on_submit():
        service = Service(provider_id=profile.id, name=form.name.data.strip(),
                          description=(form.description.data or "").strip() or None,
                          price=form.price.data, price_unit=(form.price_unit.data or "per visit").strip() or "per visit")
        db.session.add(service)
        if profile.approval_status == "approved":
            profile.approval_status = "pending"
            profile.approved_at = None
            db.session.add(Notification(user_id=current_user.id, kind="provider_profile_updated", title="Services updated", message="Your service list changed and your profile is awaiting review."))
        db.session.commit()
        flash("Service added.", "success")
        return redirect(url_for("providers.services"))
    service_rows = Service.query.filter_by(provider_id=profile.id).order_by(Service.is_active.desc(), Service.name).all()
    return render_template("providers/services.html", form=form, services=service_rows)


@providers_bp.route("/services/<int:service_id>/edit", methods=["GET", "POST"])
@login_required
@role_required("provider")
def edit_service(service_id):
    profile = _profile()
    service = Service.query.filter_by(id=service_id, provider_id=profile.id).first_or_404()
    form = ServiceForm(obj=service)
    if form.validate_on_submit():
        service.name = form.name.data.strip()
        service.description = (form.description.data or "").strip() or None
        service.price = form.price.data
        service.price_unit = (form.price_unit.data or "per visit").strip() or "per visit"
        if profile.approval_status == "approved":
            profile.approval_status = "pending"
            profile.approved_at = None
        db.session.commit()
        flash("Service updated.", "success")
        return redirect(url_for("providers.services"))
    return render_template("providers/service_edit.html", form=form, service=service)


@providers_bp.post("/services/<int:service_id>/status")
@login_required
@role_required("provider")
def service_status(service_id):
    profile = _profile()
    service = Service.query.filter_by(id=service_id, provider_id=profile.id).first_or_404()
    action = request.form.get("action")
    if action not in {"activate", "deactivate"}:
        abort(400)
    service.is_active = action == "activate"
    if profile.approval_status == "approved":
        profile.approval_status = "pending"
        profile.approved_at = None
    db.session.commit()
    flash(f"Service {action}d.", "success")
    return redirect(url_for("providers.services"))


@providers_bp.route("/availability", methods=["GET", "POST"])
@login_required
@role_required("provider")
def availability():
    profile = _profile()
    schedule_form, block_form = AvailabilityForm(), BlockDateForm()
    if request.form.get("form_action") == "schedule" and schedule_form.validate_on_submit():
        if schedule_form.end_time.data <= schedule_form.start_time.data:
            schedule_form.end_time.errors.append("End time must be after start time.")
        else:
            schedule = Availability(provider_id=profile.id, weekday=schedule_form.weekday.data,
                start_time=schedule_form.start_time.data, end_time=schedule_form.end_time.data,
                slot_minutes=schedule_form.slot_minutes.data, is_active=True)
            db.session.add(schedule)
            try:
                db.session.commit()
            except Exception:
                db.session.rollback()
                schedule_form.start_time.errors.append("That weekly time window already exists.")
            else:
                flash("Weekly availability added.", "success")
                return redirect(url_for("providers.availability"))
    elif request.form.get("form_action") == "block" and block_form.validate_on_submit():
        existing = BlockedDate.query.filter_by(provider_id=profile.id, blocked_date=block_form.blocked_date.data).first()
        if existing:
            existing.reason = (block_form.reason.data or "").strip() or None
            existing.is_active = True
        else:
            db.session.add(BlockedDate(provider_id=profile.id, blocked_date=block_form.blocked_date.data,
                reason=(block_form.reason.data or "").strip() or None, is_active=True))
        db.session.commit()
        flash("Date blocked.", "success")
        return redirect(url_for("providers.availability"))
    schedules = Availability.query.filter_by(provider_id=profile.id).order_by(Availability.weekday, Availability.start_time).all()
    blocked_dates = BlockedDate.query.filter_by(provider_id=profile.id).order_by(BlockedDate.blocked_date.desc()).all()
    return render_template("providers/availability.html", schedule_form=schedule_form,
                           block_form=block_form, schedules=schedules, blocked_dates=blocked_dates)


@providers_bp.post("/availability/<int:availability_id>/status")
@login_required
@role_required("provider")
def availability_status(availability_id):
    schedule = Availability.query.filter_by(id=availability_id, provider_id=_profile().id).first_or_404()
    schedule.is_active = not schedule.is_active
    db.session.commit()
    flash("Weekly time window updated.", "success")
    return redirect(url_for("providers.availability"))


@providers_bp.post("/blocked-dates/<int:blocked_id>/status")
@login_required
@role_required("provider")
def blocked_date_status(blocked_id):
    blocked = BlockedDate.query.filter_by(id=blocked_id, provider_id=_profile().id).first_or_404()
    blocked.is_active = not blocked.is_active
    db.session.commit()
    flash("Blocked date updated.", "success")
    return redirect(url_for("providers.availability"))
