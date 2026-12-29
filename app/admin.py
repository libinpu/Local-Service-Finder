"""Administrative provider, account, category and review controls."""
import re
import csv
from io import StringIO
from datetime import datetime, timedelta, timezone

from flask import Blueprint, Response, abort, flash, jsonify, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from flask_wtf import FlaskForm
from wtforms import SelectField, StringField, SubmitField, TextAreaField
from wtforms.validators import DataRequired, Length

from app import role_required
from app.models import AuditLog, Booking, Category, Notification, ProviderProfile, Report, Review, Service, ServiceRequest, User
from extensions import db

admin_bp = Blueprint("admin", __name__, url_prefix="/admin")


class CategoryForm(FlaskForm):
    name = StringField("Category name", validators=[DataRequired(), Length(max=80)])
    description = StringField("Description", validators=[Length(max=300)])
    icon = SelectField("Icon", choices=[
        ("bolt", "Electrician"), ("droplet", "Plumber"), ("hammer", "Carpenter"),
        ("wrench", "Mechanic"), ("paintbrush", "Painter"), ("book-open", "Tutor"),
        ("sparkles", "Cleaner"), ("settings", "Appliance repair"),
    ], validators=[DataRequired()])
    submit = SubmitField("Save category")


def _slug(name):
    return re.sub(r"-+", "-", re.sub(r"[^a-z0-9]+", "-", name.strip().lower())).strip("-")


def _notify(user_id, kind, title, message, target_url=None):
    db.session.add(Notification(user_id=user_id, kind=kind, title=title,
                                message=message, target_url=target_url))


def _audit(action, target_type, target_id, details=""):
    db.session.add(AuditLog(admin_id=current_user.id, action=action,
        target_type=target_type, target_id=target_id, details=details[:500]))


@admin_bp.get("/providers")
@login_required
@role_required("admin")
def providers():
    query = ProviderProfile.query.join(User)
    search = request.args.get("q", "").strip()
    status, category, district = request.args.get("status", ""), request.args.get("category", ""), request.args.get("district", "")
    sort = request.args.get("sort", "newest")
    if search:
        query = query.filter((User.full_name.ilike(f"%{search}%")) | (User.email.ilike(f"%{search}%")) | (User.phone.ilike(f"%{search}%")))
    if status == "suspended":
        query = query.filter(User.is_active.is_(False), ProviderProfile.approval_status == "approved")
    elif status in {"pending", "approved", "rejected"}:
        query = query.filter(ProviderProfile.approval_status == status)
    if category.isdigit(): query = query.filter(ProviderProfile.category_id == int(category))
    if district: query = query.filter(User.district == district)
    page = max(1, request.args.get("page", 1, type=int))
    total = query.count()
    if sort == "name": query = query.order_by(User.full_name.asc())
    elif sort == "category": query = query.order_by(ProviderProfile.category_id.asc(), User.full_name.asc())
    elif sort == "oldest": query = query.order_by(ProviderProfile.created_at.asc())
    else: query = query.order_by(ProviderProfile.approval_status != "pending", ProviderProfile.created_at.desc())
    profiles = query.offset((page - 1) * 20).limit(20).all()
    profile_ids = [p.id for p in profiles]
    ratings = dict(db.session.query(Review.provider_id, db.func.avg(Review.rating)).filter(
        Review.provider_id.in_(profile_ids), Review.moderation_status == "approved").group_by(Review.provider_id).all()) if profile_ids else {}
    jobs = dict(db.session.query(Booking.provider_id, db.func.count(Booking.id)).filter(
        Booking.provider_id.in_(profile_ids), Booking.status == "completed").group_by(Booking.provider_id).all()) if profile_ids else {}
    return render_template("admin/providers.html", profiles=profiles, search=search, status=status, sort=sort,
        selected_category=category, district=district, categories=Category.query.order_by(Category.name).all(),
        districts=sorted({x[0] for x in db.session.query(User.district).filter(User.district.isnot(None)).distinct()}),
        page=page, pages=max(1, (total + 19) // 20), total=total,
        pending_total=ProviderProfile.query.filter_by(approval_status="pending").count(), ratings=ratings, jobs=jobs)


@admin_bp.post("/providers/<int:profile_id>/decision")
@login_required
@role_required("admin")
def provider_decision(profile_id):
    profile = db.get_or_404(ProviderProfile, profile_id)
    action = request.form.get("action")
    reason = request.form.get("reason", "").strip()
    if action not in {"approve", "reject", "suspend", "reactivate"}:
        abort(400)
    if action == "approve":
        complete = all([
            profile.headline.strip(), len(profile.description.strip()) >= 25,
            not profile.description.strip().lower().startswith("tell customers"),
            profile.service_area.strip(), profile.address and profile.address.strip(),
            profile.user.phone and profile.user.phone.strip(), profile.user.locality and profile.user.locality.strip(),
            profile.price_min is not None, profile.price_max is not None,
            profile.latitude is not None, profile.longitude is not None,
            Service.query.filter_by(provider_id=profile.id, is_active=True).first() is not None,
        ])
        if not complete:
            flash("Complete the profile, contact, service area, price range, map coordinates and at least one active service before approval.", "error")
            return redirect(url_for("admin.providers"))
        profile.approval_status = "approved"
        profile.approval_reason = None
        profile.approved_at = datetime.now(timezone.utc).replace(tzinfo=None)
        profile.user.is_active = bool(profile.user.email_verified)
        _notify(profile.user_id, "provider_approved", "Provider profile approved",
                "Your provider listing has been approved and is visible in search.", url_for("main.provider_profile", provider_id=profile.id))
        flash(f"Approved {profile.user.full_name}'s provider profile.", "success")
    elif action == "reject":
        if not reason:
            flash("Add a reason before rejecting a provider profile.", "error")
            return redirect(url_for("admin.providers"))
        profile.approval_status = "rejected"
        profile.approval_reason = reason[:500]
        profile.approved_at = None
        profile.user.is_active = False
        _notify(profile.user_id, "provider_rejected", "Provider profile needs changes",
                f"Your provider listing was not approved: {reason[:420]}", url_for("auth.edit_profile"))
        flash(f"Rejected {profile.user.full_name}'s provider profile with feedback.", "success")
    elif action == "suspend":
        if profile.approval_status != "approved": abort(400)
        profile.user.is_active = False
        _notify(profile.user_id, "provider_suspended", "Provider account suspended", "Your provider account has been suspended by an administrator.")
        flash(f"Suspended {profile.user.full_name}.", "success")
    else:
        if profile.approval_status != "approved": abort(400)
        profile.user.is_active = True
        _notify(profile.user_id, "provider_reactivated", "Provider account reactivated", "Your provider account is active again.")
        flash(f"Reactivated {profile.user.full_name}.", "success")
    _audit(action, "provider", profile.id, reason or profile.user.email)
    db.session.commit()
    return redirect(url_for("admin.providers"))


@admin_bp.get("/users")
@login_required
@role_required("admin")
def users():
    query = User.query
    search, role, status = request.args.get("q", "").strip(), request.args.get("role", ""), request.args.get("status", "")
    if search: query = query.filter((User.full_name.ilike(f"%{search}%")) | (User.email.ilike(f"%{search}%")) | (User.phone.ilike(f"%{search}%")))
    if role in {"customer", "provider", "admin"}: query = query.filter_by(role=role)
    if status == "active": query = query.filter_by(is_active=True)
    elif status == "suspended": query = query.filter_by(is_active=False)
    page = max(1, request.args.get("page", 1, type=int)); total = query.count()
    rows = query.order_by(User.created_at.desc(), User.id.desc()).offset((page - 1) * 20).limit(20).all()
    return render_template("admin/users.html", users=rows, search=search, role=role, status=status,
                           page=page, pages=max(1, (total + 19) // 20), total=total)


@admin_bp.post("/users/<int:user_id>/status")
@login_required
@role_required("admin")
def user_status(user_id):
    user = db.get_or_404(User, user_id)
    if user.id == current_user.id:
        flash("You cannot suspend your own administrator account.", "error")
        return redirect(url_for("admin.users"))
    action = request.form.get("action")
    if action not in {"activate", "suspend"}:
        abort(400)
    user.is_active = action == "activate"
    _notify(user.id, "account_status", "Account status updated",
            "Your account has been activated." if user.is_active else "Your account has been suspended.")
    _audit(action, "user", user.id, user.email)
    db.session.commit()
    flash(f"{user.full_name}'s account is now {'active' if user.is_active else 'suspended'}.", "success")
    return redirect(url_for("admin.users"))


@admin_bp.route("/categories", methods=["GET", "POST"])
@login_required
@role_required("admin")
def categories():
    form = CategoryForm()
    if form.validate_on_submit():
        slug = _slug(form.name.data)
        if not slug:
            form.name.errors.append("Enter a category name containing letters or numbers.")
        elif Category.query.filter((Category.name == form.name.data.strip()) | (Category.slug == slug)).first():
            form.name.errors.append("A category with this name already exists.")
        else:
            category = Category(name=form.name.data.strip(), slug=slug,
                description=form.description.data.strip() or None,
                icon=form.icon.data, is_active=True)
            db.session.add(category)
            db.session.flush()
            _audit("create", "category", category.id, category.name)
            db.session.commit()
            flash("Category created.", "success")
            return redirect(url_for("admin.categories"))
    rows = Category.query.order_by(Category.name).all()
    return render_template("admin/categories.html", form=form, categories=rows)


@admin_bp.route("/categories/<int:category_id>/edit", methods=["GET", "POST"])
@login_required
@role_required("admin")
def edit_category(category_id):
    category = db.get_or_404(Category, category_id)
    form = CategoryForm(obj=category)
    if form.validate_on_submit():
        name = form.name.data.strip()
        slug = _slug(name)
        duplicate = Category.query.filter(Category.id != category.id).filter(
            (Category.name == name) | (Category.slug == slug)
        ).first()
        if not slug or duplicate:
            form.name.errors.append("That category name is unavailable.")
        else:
            category.name, category.slug = name, slug
            category.description = form.description.data.strip() or None
            category.icon = form.icon.data
            _audit("edit", "category", category.id, name)
            db.session.commit()
            flash("Category updated.", "success")
            return redirect(url_for("admin.categories"))
    return render_template("admin/category_edit.html", form=form, category=category)


@admin_bp.post("/categories/<int:category_id>/status")
@login_required
@role_required("admin")
def category_status(category_id):
    category = db.get_or_404(Category, category_id)
    action = request.form.get("action")
    if action not in {"activate", "deactivate"}:
        abort(400)
    category.is_active = action == "activate"
    _audit(action, "category", category.id, category.name)
    db.session.commit()
    flash(f"Category {category.name} {'activated' if category.is_active else 'deactivated'}. Existing provider records were kept.", "success")
    return redirect(url_for("admin.categories"))


@admin_bp.get("/reviews")
@login_required
@role_required("admin")
def reviews():
    rows = Review.query.filter_by(moderation_status="flagged").order_by(Review.created_at.asc()).all()
    return render_template("admin/reviews.html", reviews=rows)


@admin_bp.post("/reviews/<int:review_id>/decision")
@login_required
@role_required("admin")
def review_decision(review_id):
    review = db.get_or_404(Review, review_id)
    if review.moderation_status != "flagged":
        flash("Only flagged reviews need a moderation decision.", "error")
        return redirect(url_for("admin.reviews"))
    action = request.form.get("action")
    if action not in {"approve", "remove"}:
        abort(400)
    review.moderation_status = "approved" if action == "approve" else "removed"
    if action == "approve":
        review.flag_reason = None
    _audit(action, "review", review.id, f"Provider #{review.provider_id}")
    db.session.commit()
    flash("Review approved and included in ratings." if action == "approve" else "Review removed from publication.", "success")
    return redirect(url_for("admin.reviews"))


@admin_bp.get("/reports")
@login_required
@role_required("admin")
def reports():
    rows = Report.query.order_by(Report.status.asc(), Report.created_at.asc()).all()
    return render_template("admin/reports.html", reports=rows)


@admin_bp.post("/reports/<int:report_id>/decision")
@login_required
@role_required("admin")
def report_decision(report_id):
    report = db.get_or_404(Report, report_id)
    action = request.form.get("action")
    if action not in {"reviewed", "dismissed"}:
        abort(400)
    report.status = action
    _audit(action, "report", report.id, report.reason)
    db.session.commit()
    flash("Report updated.", "success")
    return redirect(url_for("admin.reports"))


@admin_bp.get("/analytics.csv")
@login_required
@role_required("admin")
def analytics_csv():
    from sqlalchemy import func
    from app.models import Booking
    output = StringIO()
    writer = csv.writer(output)
    writer.writerow(["metric", "value"])
    for role in ("customer", "provider", "admin"):
        writer.writerow([f"users_{role}", User.query.filter_by(role=role).count()])
    for status in ("pending", "accepted", "rejected", "completed", "cancelled"):
        writer.writerow([f"bookings_{status}", Booking.query.filter_by(status=status).count()])
    for status in ("approved", "flagged", "removed", "pending"):
        writer.writerow([f"reviews_{status}", Review.query.filter_by(moderation_status=status).count()])
    writer.writerow(["active_categories", Category.query.filter_by(is_active=True).count()])
    writer.writerow(["open_reports", Report.query.filter_by(status="open").count()])
    writer.writerow([])
    writer.writerow(["bookings_per_day", "count"])
    for day, count in db.session.query(func.date(Booking.created_at), func.count(Booking.id)).group_by(func.date(Booking.created_at)).order_by(func.date(Booking.created_at)).all():
        writer.writerow([day, count])
    writer.writerow([])
    writer.writerow(["bookings_per_category", "count"])
    for name, count in db.session.query(Category.name, func.count(Booking.id)).outerjoin(ProviderProfile, ProviderProfile.category_id == Category.id).outerjoin(Booking, Booking.provider_id == ProviderProfile.id).group_by(Category.id, Category.name).all():
        writer.writerow([name, count])
    writer.writerow([])
    writer.writerow(["bookings_per_district", "count"])
    for district, count in db.session.query(User.district, func.count(Booking.id)).join(ProviderProfile, ProviderProfile.user_id == User.id).outerjoin(Booking, Booking.provider_id == ProviderProfile.id).filter(User.district.isnot(None)).group_by(User.district).all():
        writer.writerow([district, count])
    response = Response(output.getvalue(), mimetype="text/csv")
    response.headers["Content-Disposition"] = "attachment; filename=localmate-analytics.csv"
    return response


@admin_bp.get("/audit")
@login_required
@role_required("admin")
def audit_log():
    entries = AuditLog.query.order_by(AuditLog.created_at.desc(), AuditLog.id.desc()).limit(100).all()
    return render_template("admin/audit.html", entries=entries)


@admin_bp.get("/bookings")
@login_required
@role_required("admin")
def bookings():
    status = request.args.get("status", "")
    bq = Booking.query
    rq = ServiceRequest.query
    if status:
        bq = bq.filter(Booking.status == status)
        rq = rq.filter(ServiceRequest.status == status)
    booking_rows = bq.order_by(Booking.scheduled_start.desc()).limit(200).all()
    request_rows = rq.order_by(ServiceRequest.created_at.desc()).limit(200).all()
    return render_template("admin/bookings.html", bookings=booking_rows, requests=request_rows, selected_status=status)


@admin_bp.get("/live")
@login_required
@role_required("admin")
def live_map():
    cutoff = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(minutes=2)
    profiles = ProviderProfile.query.join(User).filter(
        User.is_active.is_(True), ProviderProfile.approval_status == "approved",
        ProviderProfile.online_opt_in.is_(True), ProviderProfile.last_seen_at >= cutoff,
        ProviderProfile.live_latitude.isnot(None), ProviderProfile.live_longitude.isnot(None),
        ProviderProfile.live_latitude.between(8.1, 12.9), ProviderProfile.live_longitude.between(74.8, 77.5),
    ).order_by(User.district, User.locality, User.full_name).all()
    points = [{"name": p.user.full_name, "district": p.user.district or "Kerala", "locality": p.user.locality or p.service_area,
               "lat": float(p.live_latitude), "lon": float(p.live_longitude)} for p in profiles]
    return render_template("admin/live.html", profiles=profiles, points=points)


@admin_bp.get("/analytics")
@login_required
@role_required("admin")
def analytics():
    from sqlalchemy import func
    daily = db.session.query(func.date(Booking.created_at), func.count(Booking.id)).group_by(func.date(Booking.created_at)).order_by(func.date(Booking.created_at).desc()).limit(30).all()
    by_category = db.session.query(Category.name, func.count(Booking.id)).outerjoin(ProviderProfile, ProviderProfile.category_id == Category.id).outerjoin(Booking, Booking.provider_id == ProviderProfile.id).group_by(Category.id, Category.name).order_by(func.count(Booking.id).desc()).all()
    by_district = db.session.query(User.district, func.count(Booking.id)).join(ProviderProfile, ProviderProfile.user_id == User.id).outerjoin(Booking, Booking.provider_id == ProviderProfile.id).filter(User.district.isnot(None)).group_by(User.district).order_by(func.count(Booking.id).desc()).all()
    return render_template("admin/analytics.html", daily=list(reversed(daily)), by_category=by_category, by_district=by_district)
