"""Authentication, account editing and role-specific dashboard routes."""
from datetime import date, datetime, timedelta, timezone
from urllib.parse import urljoin, urlparse
from zoneinfo import ZoneInfo

from flask import Blueprint, abort, current_app, flash, redirect, render_template, request, session, url_for
from flask_login import current_user, login_required, login_user, logout_user
from flask_wtf import FlaskForm
from wtforms import BooleanField, DecimalField, FileField, IntegerField, PasswordField, SelectField, StringField, SubmitField, TextAreaField
from wtforms.validators import DataRequired, Email, EqualTo, Length, NumberRange, Optional
from werkzeug.security import check_password_hash, generate_password_hash
from sqlalchemy import func

from app import role_required
from app.email_otp import EmailDeliveryUnavailable, OtpCooldown, issue_email_otp
from app.models import Booking, Category, CustomerAddress, FavoriteProvider, Notification, ProviderProfile, Review, Service, ServiceRequest, User
from extensions import db

auth_bp = Blueprint("auth", __name__)


class RegistrationForm(FlaskForm):
    full_name = StringField("Full name", validators=[DataRequired(), Length(min=2, max=120)])
    email = StringField("Email address", validators=[DataRequired(), Email(), Length(max=255)])
    phone = StringField("Phone number", validators=[Optional(), Length(max=20)])
    locality = StringField("Locality", validators=[Optional(), Length(max=120)])
    password = PasswordField("Password", validators=[DataRequired(), Length(min=10, max=128)])
    confirm_password = PasswordField("Confirm password", validators=[DataRequired(), EqualTo("password", message="Passwords must match.")])
    category_id = SelectField("Main service category", coerce=int, validators=[DataRequired()])
    headline = StringField("Business name or headline", validators=[Optional(), Length(min=3, max=160)])
    description = TextAreaField("About your service", validators=[Optional(), Length(min=25, max=5000)])
    service_area = StringField("Service area", validators=[Optional(), Length(max=255)])
    experience_years = IntegerField("Years of experience", validators=[Optional(), NumberRange(min=0, max=80)])
    price_min = DecimalField("Starting price (₹)", places=2, validators=[Optional(), NumberRange(min=0)])
    price_max = DecimalField("Highest typical price (₹)", places=2, validators=[Optional(), NumberRange(min=0)])
    address = StringField("Street address", validators=[Optional(), Length(max=255)])
    latitude = DecimalField("Latitude", places=7, validators=[Optional(), NumberRange(min=-90, max=90)])
    longitude = DecimalField("Longitude", places=7, validators=[Optional(), NumberRange(min=-180, max=180)])
    service_name = StringField("First service", validators=[Optional(), Length(min=2, max=120)])
    service_price = DecimalField("Service price (₹)", places=2, validators=[Optional(), NumberRange(min=0)])
    service_price_unit = StringField("Price unit", validators=[Optional(), Length(max=40)])
    submit = SubmitField("Create account")


class LoginForm(FlaskForm):
    email = StringField("Email address", validators=[DataRequired(), Email()])
    password = PasswordField("Password", validators=[DataRequired()])
    remember = BooleanField("Keep me signed in")
    submit = SubmitField("Sign in")


class EmailOtpForm(FlaskForm):
    email = StringField("Email address", validators=[DataRequired(), Email(), Length(max=255)])
    otp = StringField("6-digit verification code", validators=[Optional(), Length(min=6, max=6)])
    submit = SubmitField("Verify email")


class ProfileForm(FlaskForm):
    full_name = StringField("Full name", validators=[DataRequired(), Length(min=2, max=120)])
    phone = StringField("Phone number", validators=[Optional(), Length(max=20)])
    locality = StringField("Locality", validators=[Optional(), Length(max=120)])
    latitude = DecimalField("Latitude", places=7, validators=[Optional(), NumberRange(min=-90, max=90)])
    longitude = DecimalField("Longitude", places=7, validators=[Optional(), NumberRange(min=-180, max=180)])
    location_accuracy = DecimalField("Accuracy in metres", places=1, validators=[Optional(), NumberRange(min=0, max=100000)])
    headline = StringField("Business name or headline", validators=[Optional(), Length(max=160)])
    category_id = SelectField("Main category", coerce=int, validators=[Optional()])
    description = TextAreaField("About your service", validators=[Optional(), Length(max=5000)])
    service_area = StringField("Service area", validators=[Optional(), Length(max=255)])
    experience_years = IntegerField("Years of experience", validators=[Optional(), NumberRange(min=0, max=80)])
    photo = FileField("Profile photo")
    submit = SubmitField("Save changes")


class PasswordForm(FlaskForm):
    current_password = PasswordField("Current password", validators=[DataRequired()])
    new_password = PasswordField("New password", validators=[DataRequired(), Length(min=10, max=128)])
    confirm_password = PasswordField("Confirm new password", validators=[DataRequired(), EqualTo("new_password", message="Passwords must match.")])
    submit = SubmitField("Update password")


def _valid_local_redirect(target):
    if not target:
        return False
    ref = urlparse(urljoin(request.host_url, target))
    return ref.scheme in {"http", "https"} and ref.netloc == request.host


def _dev_otp_autofill_allowed():
    return (current_app.config.get("DEV_OTP_AUTOFILL", False) and
            (current_app.debug or current_app.testing) and request.remote_addr == "127.0.0.1")


@auth_bp.route("/register/customer", methods=["GET", "POST"])
def register_customer():
    return _register("customer")


@auth_bp.route("/register/provider", methods=["GET", "POST"])
def register_provider():
    return _register("provider")


def _register(role):
    if current_user.is_authenticated:
        return redirect(url_for("auth.dashboard_redirect"))
    form = RegistrationForm()
    form.category_id.choices = [(c.id, c.name) for c in Category.query.filter_by(is_active=True).order_by(Category.name).all()]
    if role == "customer":
        form.category_id.validators = [Optional()]
    else:
        for field_name in ("phone", "locality", "headline", "description", "service_area", "address", "service_name"):
            getattr(form, field_name).validators = [DataRequired()]
    default_center = (10.5, 76.3)
    if form.validate_on_submit():
        email = form.email.data.strip().lower()
        if User.query.filter_by(email=email).first():
            form.email.errors.append("An account with this email already exists.")
        else:
            if role == "provider":
                if form.price_min.data is None or form.price_max.data is None or form.price_max.data < form.price_min.data:
                    form.price_max.errors.append("Enter a valid price range; highest price must be at least the starting price.")
                if form.latitude.data is None or form.longitude.data is None:
                    form.latitude.errors.append("Choose your service location on the map.")
            if not form.errors:
                locality = (form.locality.data or "").strip() or None
                user = User(full_name=form.full_name.data.strip(), email=email,
                            phone=(form.phone.data or "").strip() or None,
                            locality=locality,
                            district=current_app.config.get("LOCALITY_DISTRICTS", {}).get(locality),
                            password_hash=generate_password_hash(form.password.data), role=role,
                            is_active=False, email_verified=False,
                            latitude=form.latitude.data if role == "provider" else None,
                            longitude=form.longitude.data if role == "provider" else None)
                db.session.add(user)
                if role == "provider":
                    category = db.session.get(Category, form.category_id.data)
                    user.provider_profile = ProviderProfile(
                        category=category, headline=form.headline.data.strip(),
                        description=form.description.data.strip(),
                        service_area=form.service_area.data.strip(),
                        experience_years=form.experience_years.data or 0,
                        price_min=form.price_min.data, price_max=form.price_max.data,
                        address=form.address.data.strip(), latitude=form.latitude.data,
                        longitude=form.longitude.data, approval_status="pending")
                    user.provider_profile.services.append(Service(
                        name=form.service_name.data.strip(), price=form.service_price.data,
                        price_unit=(form.service_price_unit.data or "per visit").strip() or "per visit",
                        is_active=True))
                db.session.commit()
                try:
                    delivery = issue_email_otp(user, enforce_cooldown=False)
                except EmailDeliveryUnavailable:
                    flash("Your account was created, but email delivery is unavailable. Configure SMTP, then resend your verification code.", "error")
                else:
                    flash("Development mode: your verification code was printed in the server terminal." if delivery == "console"
                          else "We sent a verification code to your email address.", "info")
                return redirect(url_for("auth.verify_email", email=email))
    return render_template("auth/register.html", form=form, role=role,
        editor_latitude=float(form.latitude.data) if form.latitude.data is not None else default_center[0],
        editor_longitude=float(form.longitude.data) if form.longitude.data is not None else default_center[1])


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("auth.dashboard_redirect"))
    form = LoginForm()
    if form.validate_on_submit():
        user = User.query.filter_by(email=form.email.data.strip().lower()).first()
        if user and check_password_hash(user.password_hash, form.password.data):
            if not user.email_verified:
                dev_autosubmit = False
                try:
                    delivery = issue_email_otp(user)
                except OtpCooldown as exc:
                    flash(f"Please wait {exc.seconds} seconds before requesting another code. Your previous code may still work.", "error")
                except EmailDeliveryUnavailable:
                    flash("Email delivery is unavailable. Ask the administrator to configure SMTP.", "error")
                else:
                    flash("Development mode: your new verification code was printed in the server terminal." if delivery == "console"
                          else "A new verification code was sent to your email address.", "info")
                    dev_autosubmit = _dev_otp_autofill_allowed()
                return redirect(url_for("auth.verify_email", email=user.email,
                    dev_autosubmit="1" if dev_autosubmit else None))
            if user.role == "provider" and user.provider_profile:
                if user.provider_profile.approval_status == "pending":
                    flash("Your account is waiting for admin approval.", "error")
                    return render_template("auth/login.html", form=form)
                if user.provider_profile.approval_status == "rejected":
                    reason = user.provider_profile.approval_reason or "Please contact the administrator for details."
                    flash(f"Your provider application was rejected: {reason}", "error")
                    return render_template("auth/login.html", form=form)
            if not user.is_active:
                form.password.errors.append("Email or password is incorrect, or this account is inactive.")
                return render_template("auth/login.html", form=form)
            login_user(user, remember=form.remember.data)
            flash(f"Welcome back, {user.full_name.split()[0]}.", "success")
            target = request.args.get("next")
            return redirect(target if _valid_local_redirect(target) else url_for("auth.dashboard_redirect"))
        form.password.errors.append("Email or password is incorrect, or this account is inactive.")
    return render_template("auth/login.html", form=form)


@auth_bp.route("/verify-email", methods=["GET", "POST"])
def verify_email():
    form = EmailOtpForm()
    if request.method == "GET":
        form.email.data = request.args.get("email", "").strip().lower()
    if form.validate_on_submit():
        email = form.email.data.strip().lower()
        user = User.query.filter_by(email=email).with_for_update().first()
        if request.form.get("action") == "resend":
            if user and not user.email_verified:
                try:
                    delivery = issue_email_otp(user)
                except OtpCooldown as exc:
                    flash(f"Please wait {exc.seconds} seconds before requesting another code.", "error")
                except EmailDeliveryUnavailable:
                    flash("Email delivery is unavailable. Ask the administrator to configure SMTP.", "error")
                else:
                    flash("Development mode: the new verification code was printed in the server terminal." if delivery == "console"
                          else "A new verification code was sent.", "info")
            else:
                flash("If the account needs verification, a new code has been sent.", "info")
        elif not user:
            flash("We could not verify that email and code. Check them and try again.", "error")
        elif user.email_verified:
            flash("This email is already verified. You can log in.", "info")
        elif user.otp_attempts >= 5:
            flash("You have used all 5 attempts. Request a new code after the resend timer expires.", "error")
        elif not user.otp_hash or not user.otp_expires_at or datetime.now(timezone.utc).replace(tzinfo=None) > user.otp_expires_at:
            flash("That code has expired. Request a new verification code.", "error")
        elif not form.otp.data or len(form.otp.data) != 6 or not form.otp.data.isdigit():
            flash("Enter the 6-digit code from your email.", "error")
        else:
            user.otp_attempts += 1
            if check_password_hash(user.otp_hash, f"{user.id}:{form.otp.data}"):
                current_app.extensions.get("dev_email_otp_codes", {}).pop(user.id, None)
                user.email_verified = True
                user.otp_hash = None
                user.otp_expires_at = None
                user.otp_attempts = 0
                if user.role == "customer":
                    user.is_active = True
                elif user.role == "provider":
                    user.is_active = bool(user.provider_profile and user.provider_profile.approval_status == "approved")
                db.session.commit()
                if user.is_active:
                    login_user(user)
                    flash("Email verified. Your account is ready.", "success")
                    return redirect(url_for("auth.dashboard_redirect"))
                flash("Email verified. Your account is waiting for admin approval.", "info")
                return redirect(url_for("auth.login"))
            db.session.commit()
            remaining = max(0, 5 - user.otp_attempts)
            flash(f"That code is incorrect. {remaining} attempt{'s' if remaining != 1 else ''} remaining.", "error")
    resend_wait = 0
    current_email = (form.email.data or request.args.get("email", "")).strip().lower()
    pending_user = User.query.filter_by(email=current_email).first() if current_email else None
    dev_otp_autofill = None
    dev_otp_autosubmit = False
    if (request.method == "GET" and pending_user and not pending_user.email_verified and
            pending_user.otp_hash and pending_user.otp_expires_at and pending_user.otp_attempts < 5 and
            _dev_otp_autofill_allowed()):
        stored = current_app.extensions.get("dev_email_otp_codes", {}).get(pending_user.id)
        if (stored and stored.get("expires_at") == pending_user.otp_expires_at and
                datetime.now(timezone.utc).replace(tzinfo=None) <= pending_user.otp_expires_at and
                check_password_hash(pending_user.otp_hash, f"{pending_user.id}:{stored.get('code', '')}")):
            dev_otp_autofill = stored["code"]
            dev_otp_autosubmit = request.args.get("dev_autosubmit") == "1"
    if pending_user and pending_user.otp_last_sent_at:
        elapsed = (datetime.now(timezone.utc).replace(tzinfo=None) - pending_user.otp_last_sent_at).total_seconds()
        resend_wait = max(0, int(60 - elapsed))
    return render_template("auth/verify_email.html", form=form, resend_wait=resend_wait,
                           dev_otp_autofill=dev_otp_autofill,
                           dev_otp_autosubmit=dev_otp_autosubmit)


@auth_bp.post("/logout")
@login_required
def logout():
    logout_user()
    flash("You have been signed out.", "info")
    return redirect(url_for("main.home"))


@auth_bp.route("/account/profile", methods=["GET", "POST"])
@login_required
def edit_profile():
    form = ProfileForm(obj=current_user)
    categories = Category.query.filter_by(is_active=True).order_by(Category.name).all()
    form.category_id.choices = [(c.id, c.name) for c in categories]
    profile = current_user.provider_profile
    if profile:
        form.headline.validators = [DataRequired(), Length(max=160)]
        form.category_id.validators = [DataRequired()]
        form.description.validators = [DataRequired(), Length(max=5000)]
        form.service_area.validators = [DataRequired(), Length(max=255)]
        form.experience_years.validators = [Optional(), NumberRange(min=0, max=80)]
        if request.method == "GET":
            form.headline.data = profile.headline
            form.category_id.data = profile.category_id
            form.description.data = profile.description
            form.service_area.data = profile.service_area
            form.experience_years.data = profile.experience_years
    elif request.method == "GET":
        form.latitude.data = current_user.latitude
        form.longitude.data = current_user.longitude
        form.location_accuracy.data = current_user.location_accuracy
    else:
        form.headline.validators = [Optional()]
        form.category_id.validators = [Optional()]
        form.description.validators = [Optional()]
        form.service_area.validators = [Optional()]
        form.experience_years.validators = [Optional()]
    if form.validate_on_submit():
        current_user.full_name = form.full_name.data.strip()
        current_user.phone = (form.phone.data or "").strip() or None
        current_user.locality = (form.locality.data or "").strip() or None
        current_user.district = current_app.config.get("LOCALITY_DISTRICTS", {}).get(current_user.locality)
        if form.latitude.data is not None and not -90 <= float(form.latitude.data) <= 90:
            form.latitude.errors.append("Latitude must be between -90 and 90.")
        if form.longitude.data is not None and not -180 <= float(form.longitude.data) <= 180:
            form.longitude.errors.append("Longitude must be between -180 and 180.")
        if (form.latitude.data is None) != (form.longitude.data is None):
            form.latitude.errors.append("Save both coordinates together.")
        upload = form.photo.data
        photo_path = None
        if upload and upload.filename:
            from app.uploads import save_image
            try:
                photo_path = save_image(upload, f"user-{current_user.id}")
            except ValueError as exc:
                form.photo.errors.append(str(exc))
        if form.errors:
            return render_template("auth/profile.html", form=form, is_provider=bool(profile),
                addresses=CustomerAddress.query.filter_by(user_id=current_user.id).all(),
                favorites=FavoriteProvider.query.filter_by(customer_id=current_user.id).all(),
                editor_latitude=float(current_user.latitude or 12.9716),
                editor_longitude=float(current_user.longitude or 77.5946))
        current_user.latitude = form.latitude.data
        current_user.longitude = form.longitude.data
        current_user.location_accuracy = float(form.location_accuracy.data) if form.location_accuracy.data is not None else None
        if photo_path:
            current_user.photo_path = photo_path
        if profile:
            profile.headline = form.headline.data.strip()
            profile.category_id = form.category_id.data
            profile.description = form.description.data.strip()
            profile.service_area = form.service_area.data.strip()
            profile.experience_years = form.experience_years.data or 0
        db.session.commit()
        flash("Your profile has been updated.", "success")
        return redirect(url_for("auth.edit_profile"))
    completeness = 0
    if profile:
        completeness = round(sum(bool(value) for value in (profile.headline, profile.description, profile.price_min,
            profile.address, profile.latitude, profile.longitude, current_user.phone, current_user.locality,
            profile.photo_path, profile.gallery_photos, profile.services)) / 11 * 100)
    return render_template("auth/profile.html", form=form, is_provider=bool(profile),
        addresses=CustomerAddress.query.filter_by(user_id=current_user.id).all(),
        favorites=FavoriteProvider.query.filter_by(customer_id=current_user.id).all(),
        completeness=completeness, editor_latitude=float(current_user.latitude or 12.9716),
        editor_longitude=float(current_user.longitude or 77.5946))


@auth_bp.post("/account/addresses")
@login_required
@role_required("customer")
def save_address():
    label = (request.form.get("label") or "").strip()[:60]
    address = (request.form.get("address") or "").strip()[:255]
    locality = (request.form.get("locality") or "").strip()[:120]
    try:
        lat, lon = float(request.form.get("latitude")), float(request.form.get("longitude"))
        accuracy = float(request.form.get("accuracy") or 0)
        if not (-90 <= lat <= 90 and -180 <= lon <= 180 and 0 <= accuracy <= 100000):
            raise ValueError
    except (TypeError, ValueError):
        flash("Choose a valid map point and accuracy for this address.", "error")
        return redirect(url_for("auth.edit_profile"))
    if not label or not address or not locality:
        flash("Label, address and locality are required.", "error")
        return redirect(url_for("auth.edit_profile"))
    db.session.add(CustomerAddress(user_id=current_user.id, label=label, address=address,
        locality=locality, latitude=lat, longitude=lon, location_accuracy=accuracy))
    db.session.commit()
    flash("Address saved.", "success")
    return redirect(url_for("auth.edit_profile"))


@auth_bp.post("/account/addresses/<int:address_id>/delete")
@login_required
@role_required("customer")
def delete_address(address_id):
    address = CustomerAddress.query.filter_by(id=address_id, user_id=current_user.id).first_or_404()
    db.session.delete(address)
    db.session.commit()
    flash("Address removed.", "success")
    return redirect(url_for("auth.edit_profile"))


@auth_bp.route("/account/password", methods=["GET", "POST"])
@login_required
def change_password():
    form = PasswordForm()
    if form.validate_on_submit():
        if not check_password_hash(current_user.password_hash, form.current_password.data):
            form.current_password.errors.append("That password does not match your current password.")
        else:
            current_user.password_hash = generate_password_hash(form.new_password.data)
            db.session.commit()
            flash("Your password has been changed.", "success")
            return redirect(url_for("auth.dashboard_redirect"))
    return render_template("auth/password.html", form=form)


@auth_bp.get("/dashboard")
@login_required
def dashboard_redirect():
    return redirect(url_for(f"auth.{current_user.role}_dashboard"))


@auth_bp.get("/dashboard/customer")
@login_required
@role_required("customer")
def customer_dashboard():
    bookings = Booking.query.filter_by(customer_id=current_user.id).order_by(Booking.scheduled_start.desc()).limit(5).all()
    recent_ids = session.get("recent_provider_ids", [])
    recent_providers = ProviderProfile.query.filter(ProviderProfile.id.in_(recent_ids or [-1]),
        ProviderProfile.approval_status == "approved").all()
    recent_by_id = {profile.id: profile for profile in recent_providers}
    recent_providers = [recent_by_id[item] for item in recent_ids if item in recent_by_id]
    return render_template("dashboards/customer.html", bookings=bookings,
                           booking_count=Booking.query.filter_by(customer_id=current_user.id).count(),
                           recent_providers=recent_providers)


@auth_bp.get("/dashboard/provider")
@login_required
@role_required("provider")
def provider_dashboard():
    profile = current_user.provider_profile
    bookings = Booking.query.filter_by(provider_id=profile.id).order_by(Booking.scheduled_start.desc()).limit(5).all() if profile else []
    completed = Booking.query.filter_by(provider_id=profile.id, status="completed").count() if profile else 0
    review_query = Review.query.filter_by(provider_id=profile.id, moderation_status="approved") if profile else Review.query.filter_by(id=-1)
    review_count = review_query.count()
    average_rating = db.session.query(func.avg(Review.rating)).filter_by(
        provider_id=profile.id, moderation_status="approved"
    ).scalar() if profile else None
    earnings_estimate = db.session.query(func.coalesce(func.sum(Booking.quoted_price), 0)).filter_by(
        provider_id=profile.id, status="completed").scalar() if profile else 0
    recent_reviews = review_query.order_by(Review.created_at.desc()).limit(4).all()
    local_today = datetime.now(ZoneInfo("Asia/Kolkata")).date()
    current_month = date(local_today.year, local_today.month, 1)
    monthly_bookings = []
    for offset in range(5, -1, -1):
        absolute_month = current_month.year * 12 + current_month.month - 1 - offset
        year, month_index = divmod(absolute_month, 12)
        month_start = datetime(year, month_index + 1, 1)
        next_year, next_month_index = divmod(absolute_month + 1, 12)
        month_end = datetime(next_year, next_month_index + 1, 1)
        count = Booking.query.filter(
            Booking.provider_id == profile.id, Booking.created_at >= month_start,
            Booking.created_at < month_end,
        ).count() if profile else 0
        monthly_bookings.append({"label": month_start.strftime("%b"), "count": count})
    chart_max = max((item["count"] for item in monthly_bookings), default=0)
    for item in monthly_bookings:
        item["width"] = round(item["count"] / chart_max * 100) if chart_max else 0
    return render_template("dashboards/provider.html", profile=profile, bookings=bookings,
                           booking_count=Booking.query.filter_by(provider_id=profile.id).count() if profile else 0,
                           completed_count=completed, review_count=review_count,
                           average_rating=round(float(average_rating), 1) if average_rating is not None else None,
                           earnings_estimate=float(earnings_estimate or 0),
                           recent_reviews=recent_reviews, monthly_bookings=monthly_bookings)


@auth_bp.get("/dashboard/admin")
@login_required
@role_required("admin")
def admin_dashboard():
    from datetime import datetime, timedelta, timezone
    cutoff = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(minutes=2)
    online_count = ProviderProfile.query.filter(
        ProviderProfile.approval_status == "approved", ProviderProfile.online_opt_in.is_(True),
        ProviderProfile.last_seen_at >= cutoff,
    ).count()
    return render_template("dashboards/admin.html", user_count=User.query.count(),
                           provider_count=ProviderProfile.query.count(),
                           pending_count=ProviderProfile.query.filter_by(approval_status="pending").count(),
                           booking_count=Booking.query.filter(Booking.status.in_(["pending", "accepted"])).count(),
                           flagged_count=Review.query.filter_by(moderation_status="flagged").count(),
                           category_count=Category.query.count(), online_count=online_count)


@auth_bp.get("/account/notifications")
@login_required
def notifications():
    items = Notification.query.filter_by(user_id=current_user.id).order_by(Notification.created_at.desc()).limit(50).all()
    return render_template("dashboards/notifications.html", notifications=items)


@auth_bp.get("/api/notifications/poll")
@login_required
def poll_notifications():
    after_id = max(0, request.args.get("after", 0, type=int))
    items = Notification.query.filter(Notification.user_id == current_user.id,
        Notification.id > after_id).order_by(Notification.id.asc()).limit(25).all()
    unread = Notification.query.filter_by(user_id=current_user.id, is_read=False).count()
    return {"unread": unread, "notifications": [{"id": item.id, "title": item.title,
        "message": item.message, "target_url": item.target_url if item.target_url and item.target_url.startswith("/") and not item.target_url.startswith("//") else url_for("auth.notifications")}
        for item in items]}


@auth_bp.post("/account/location/delete")
@login_required
def delete_location_data():
    current_user.latitude = None
    current_user.longitude = None
    current_user.location_accuracy = None
    for address in CustomerAddress.query.filter_by(user_id=current_user.id).all():
        address.address = "Location removed by user"
        address.locality = "Location removed"
        address.latitude = None
        address.longitude = None
        address.location_accuracy = None
    for booking in Booking.query.filter_by(customer_id=current_user.id).all():
        booking.service_address = None
    if current_user.role == "provider" and current_user.provider_profile:
        profile = current_user.provider_profile
        profile.online_opt_in = False
        profile.live_latitude = None
        profile.live_longitude = None
        profile.last_seen_at = None
    for service_request in ServiceRequest.query.filter_by(customer_id=current_user.id).all():
        coordinates = current_app.config.get("LOCALITY_COORDINATES", {}).get(service_request.locality)
        service_request.service_address = f"{service_request.locality}, {service_request.district or 'Kerala'}"
        if coordinates:
            service_request.latitude, service_request.longitude = coordinates
    db.session.commit()
    flash("Your saved precise location data was removed. Booking and request records were retained with approximate locality only.", "success")
    return redirect(request.referrer or url_for("auth.dashboard_redirect"))


@auth_bp.post("/account/notifications/<int:notification_id>/read")
@login_required
def mark_notification_read(notification_id):
    item = Notification.query.filter_by(id=notification_id, user_id=current_user.id).first_or_404()
    item.is_read = True
    item.read_at = datetime.now(timezone.utc).replace(tzinfo=None)
    db.session.commit()
    target = item.target_url if item.target_url and item.target_url.startswith("/") and not item.target_url.startswith("//") else url_for("auth.notifications")
    return redirect(target)
