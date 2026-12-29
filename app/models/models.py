"""Normalized SQLAlchemy models for marketplace data."""
from datetime import datetime, timezone
from extensions import db


class TimestampMixin:
    # MySQL DATETIME is stored as UTC without a timezone marker.
    created_at = db.Column(db.DateTime, nullable=False, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None), index=True)
    updated_at = db.Column(db.DateTime, nullable=False, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None), onupdate=lambda: datetime.now(timezone.utc).replace(tzinfo=None))


class User(TimestampMixin, db.Model):
    __tablename__ = "users"
    id = db.Column(db.Integer, primary_key=True)
    full_name = db.Column(db.String(120), nullable=False)
    email = db.Column(db.String(255), nullable=False, unique=True, index=True)
    phone = db.Column(db.String(20), nullable=True, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.Enum("customer", "provider", "admin", name="user_role"), nullable=False, index=True)
    is_active = db.Column(db.Boolean, nullable=False, default=True, index=True)
    email_verified = db.Column(db.Boolean, nullable=False, default=True, index=True)
    otp_hash = db.Column(db.String(255), nullable=True)
    otp_expires_at = db.Column(db.DateTime, nullable=True)
    otp_attempts = db.Column(db.SmallInteger, nullable=False, default=0)
    otp_last_sent_at = db.Column(db.DateTime, nullable=True)
    locality = db.Column(db.String(120), nullable=True, index=True)
    city = db.Column(db.String(120), nullable=True, default="Bengaluru")
    district = db.Column(db.String(120), nullable=True, index=True)
    latitude = db.Column(db.Numeric(10, 7), nullable=True)
    longitude = db.Column(db.Numeric(10, 7), nullable=True)
    location_accuracy = db.Column(db.Float, nullable=True)
    photo_path = db.Column(db.String(255), nullable=True)
    provider_profile = db.relationship("ProviderProfile", back_populates="user", uselist=False, cascade="all, delete-orphan")

    def get_id(self):
        return str(self.id)

    @property
    def is_authenticated(self):
        return True

    @property
    def is_anonymous(self):
        return False


class Category(TimestampMixin, db.Model):
    __tablename__ = "categories"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(80), nullable=False, unique=True)
    slug = db.Column(db.String(90), nullable=False, unique=True)
    description = db.Column(db.String(300), nullable=True)
    icon = db.Column(db.String(60), nullable=True)
    name_ml = db.Column(db.String(120), nullable=True)
    is_active = db.Column(db.Boolean, nullable=False, default=True, index=True)
    providers = db.relationship("ProviderProfile", back_populates="category")


class ProviderProfile(TimestampMixin, db.Model):
    __tablename__ = "provider_profiles"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, unique=True)
    category_id = db.Column(db.Integer, db.ForeignKey("categories.id", ondelete="RESTRICT"), nullable=False, index=True)
    headline = db.Column(db.String(160), nullable=False)
    description = db.Column(db.Text, nullable=False)
    photo_path = db.Column(db.String(255), nullable=True)
    experience_years = db.Column(db.SmallInteger, nullable=False, default=0)
    price_min = db.Column(db.Numeric(10, 2), nullable=True)
    price_max = db.Column(db.Numeric(10, 2), nullable=True)
    address = db.Column(db.String(255), nullable=True)
    service_area = db.Column(db.String(255), nullable=False)
    latitude = db.Column(db.Numeric(10, 7), nullable=True)
    longitude = db.Column(db.Numeric(10, 7), nullable=True)
    approval_status = db.Column(db.Enum("pending", "approved", "rejected", name="provider_approval"), nullable=False, default="pending", index=True)
    approval_reason = db.Column(db.String(500), nullable=True)
    approved_at = db.Column(db.DateTime, nullable=True)
    is_available = db.Column(db.Boolean, nullable=False, default=True, index=True)
    online_opt_in = db.Column(db.Boolean, nullable=False, default=False, index=True)
    live_latitude = db.Column(db.Numeric(10, 7), nullable=True)
    live_longitude = db.Column(db.Numeric(10, 7), nullable=True)
    last_seen_at = db.Column(db.DateTime, nullable=True, index=True)
    user = db.relationship("User", back_populates="provider_profile")
    category = db.relationship("Category", back_populates="providers")
    services = db.relationship("Service", back_populates="provider", cascade="all, delete-orphan")
    gallery_photos = db.relationship("ProviderGalleryPhoto", back_populates="provider", cascade="all, delete-orphan")


class ProviderGalleryPhoto(TimestampMixin, db.Model):
    __tablename__ = "provider_gallery_photos"
    id = db.Column(db.Integer, primary_key=True)
    provider_id = db.Column(db.Integer, db.ForeignKey("provider_profiles.id", ondelete="CASCADE"), nullable=False, index=True)
    photo_path = db.Column(db.String(255), nullable=False)
    caption = db.Column(db.String(160), nullable=True)
    is_active = db.Column(db.Boolean, nullable=False, default=True, index=True)
    provider = db.relationship("ProviderProfile", back_populates="gallery_photos")


class Service(TimestampMixin, db.Model):
    __tablename__ = "services"
    id = db.Column(db.Integer, primary_key=True)
    provider_id = db.Column(db.Integer, db.ForeignKey("provider_profiles.id", ondelete="CASCADE"), nullable=False, index=True)
    name = db.Column(db.String(120), nullable=False)
    description = db.Column(db.String(300), nullable=True)
    price = db.Column(db.Numeric(10, 2), nullable=True)
    price_unit = db.Column(db.String(40), nullable=True, default="per visit")
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    provider = db.relationship("ProviderProfile", back_populates="services")


class Availability(TimestampMixin, db.Model):
    __tablename__ = "availability"
    id = db.Column(db.Integer, primary_key=True)
    provider_id = db.Column(db.Integer, db.ForeignKey("provider_profiles.id", ondelete="CASCADE"), nullable=False, index=True)
    weekday = db.Column(db.SmallInteger, nullable=False)  # Monday=0
    start_time = db.Column(db.Time, nullable=False)
    end_time = db.Column(db.Time, nullable=False)
    slot_minutes = db.Column(db.SmallInteger, nullable=False, default=60)
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    __table_args__ = (db.UniqueConstraint("provider_id", "weekday", "start_time", name="uq_availability_provider_day_start"), db.CheckConstraint("weekday >= 0 AND weekday <= 6", name="ck_availability_weekday"))


class BlockedDate(TimestampMixin, db.Model):
    __tablename__ = "blocked_dates"
    id = db.Column(db.Integer, primary_key=True)
    provider_id = db.Column(db.Integer, db.ForeignKey("provider_profiles.id", ondelete="CASCADE"), nullable=False, index=True)
    blocked_date = db.Column(db.Date, nullable=False, index=True)
    reason = db.Column(db.String(180), nullable=True)
    is_active = db.Column(db.Boolean, nullable=False, default=True, index=True)
    __table_args__ = (db.UniqueConstraint("provider_id", "blocked_date", name="uq_blocked_provider_date"),)


class Enquiry(TimestampMixin, db.Model):
    __tablename__ = "enquiries"
    id = db.Column(db.Integer, primary_key=True)
    customer_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True)
    provider_id = db.Column(db.Integer, db.ForeignKey("provider_profiles.id", ondelete="RESTRICT"), nullable=False, index=True)
    subject = db.Column(db.String(160), nullable=False)
    message = db.Column(db.Text, nullable=False)
    provider_reply = db.Column(db.Text, nullable=True)
    replied_at = db.Column(db.DateTime, nullable=True)
    status = db.Column(db.Enum("open", "replied", "closed", name="enquiry_status"), nullable=False, default="open", index=True)
    customer = db.relationship("User", foreign_keys=[customer_id])
    provider = db.relationship("ProviderProfile", foreign_keys=[provider_id])


class Booking(TimestampMixin, db.Model):
    __tablename__ = "bookings"
    id = db.Column(db.Integer, primary_key=True)
    customer_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True)
    provider_id = db.Column(db.Integer, db.ForeignKey("provider_profiles.id", ondelete="RESTRICT"), nullable=False, index=True)
    service_id = db.Column(db.Integer, db.ForeignKey("services.id", ondelete="SET NULL"), nullable=True, index=True)
    scheduled_start = db.Column(db.DateTime, nullable=False, index=True)
    scheduled_end = db.Column(db.DateTime, nullable=False)
    status = db.Column(db.Enum("pending", "accepted", "rejected", "completed", "cancelled", name="booking_status"), nullable=False, default="pending", index=True)
    customer_note = db.Column(db.Text, nullable=True)
    service_address = db.Column(db.String(500), nullable=True)
    quoted_price = db.Column(db.Numeric(10, 2), nullable=True)
    job_otp_hash = db.Column(db.String(255), nullable=True)
    job_otp_expires_at = db.Column(db.DateTime, nullable=True)
    job_otp_attempts = db.Column(db.SmallInteger, nullable=False, default=0)
    job_started_at = db.Column(db.DateTime, nullable=True)
    job_verified_by = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    provider_sharing = db.Column(db.Boolean, nullable=False, default=False)
    provider_live_latitude = db.Column(db.Numeric(10, 7), nullable=True)
    provider_live_longitude = db.Column(db.Numeric(10, 7), nullable=True)
    provider_live_updated_at = db.Column(db.DateTime, nullable=True)
    customer = db.relationship("User", foreign_keys=[customer_id])
    provider = db.relationship("ProviderProfile", foreign_keys=[provider_id])
    service = db.relationship("Service", foreign_keys=[service_id])
    review = db.relationship("Review", back_populates="booking", uselist=False)
    __table_args__ = (db.CheckConstraint("scheduled_end > scheduled_start", name="ck_booking_positive_duration"), db.Index("ix_booking_provider_slot_status", "provider_id", "scheduled_start", "scheduled_end", "status"))


class Review(TimestampMixin, db.Model):
    __tablename__ = "reviews"
    id = db.Column(db.Integer, primary_key=True)
    booking_id = db.Column(db.Integer, db.ForeignKey("bookings.id", ondelete="RESTRICT"), nullable=False, unique=True, index=True)
    customer_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True)
    provider_id = db.Column(db.Integer, db.ForeignKey("provider_profiles.id", ondelete="RESTRICT"), nullable=False, index=True)
    rating = db.Column(db.SmallInteger, nullable=False)
    body = db.Column(db.Text, nullable=False)
    moderation_status = db.Column(db.Enum("pending", "approved", "flagged", "removed", name="review_moderation"), nullable=False, default="pending", index=True)
    flag_reason = db.Column(db.String(500), nullable=True)
    classifier_score = db.Column(db.Numeric(5, 4), nullable=True)
    customer = db.relationship("User", foreign_keys=[customer_id])
    provider = db.relationship("ProviderProfile", foreign_keys=[provider_id])
    booking = db.relationship("Booking", back_populates="review")
    __table_args__ = (db.CheckConstraint("rating >= 1 AND rating <= 5", name="ck_review_rating"), db.Index("ix_review_provider_moderation", "provider_id", "moderation_status"))


class Notification(TimestampMixin, db.Model):
    __tablename__ = "notifications"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    kind = db.Column(db.String(50), nullable=False, index=True)
    title = db.Column(db.String(160), nullable=False)
    message = db.Column(db.String(500), nullable=False)
    target_url = db.Column(db.String(255), nullable=True)
    is_read = db.Column(db.Boolean, nullable=False, default=False, index=True)
    read_at = db.Column(db.DateTime, nullable=True)


class CustomerAddress(TimestampMixin, db.Model):
    __tablename__ = "customer_addresses"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    label = db.Column(db.String(60), nullable=False)
    address = db.Column(db.String(255), nullable=False)
    locality = db.Column(db.String(120), nullable=False)
    latitude = db.Column(db.Numeric(10, 7), nullable=True)
    longitude = db.Column(db.Numeric(10, 7), nullable=True)
    location_accuracy = db.Column(db.Float, nullable=True)
    user = db.relationship("User")


class FavoriteProvider(TimestampMixin, db.Model):
    __tablename__ = "favorite_providers"
    id = db.Column(db.Integer, primary_key=True)
    customer_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    provider_id = db.Column(db.Integer, db.ForeignKey("provider_profiles.id", ondelete="CASCADE"), nullable=False, index=True)
    __table_args__ = (db.UniqueConstraint("customer_id", "provider_id", name="uq_favorite_customer_provider"),)
    provider = db.relationship("ProviderProfile")


class RescheduleRequest(TimestampMixin, db.Model):
    __tablename__ = "reschedule_requests"
    id = db.Column(db.Integer, primary_key=True)
    booking_id = db.Column(db.Integer, db.ForeignKey("bookings.id", ondelete="CASCADE"), nullable=False, index=True)
    requested_by = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    scheduled_start = db.Column(db.DateTime, nullable=False)
    scheduled_end = db.Column(db.DateTime, nullable=False)
    status = db.Column(db.Enum("pending", "accepted", "rejected", "cancelled", name="reschedule_status"), nullable=False, default="pending")
    booking = db.relationship("Booking")
    requester = db.relationship("User")


class Report(TimestampMixin, db.Model):
    __tablename__ = "reports"
    id = db.Column(db.Integer, primary_key=True)
    reporter_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True)
    provider_id = db.Column(db.Integer, db.ForeignKey("provider_profiles.id", ondelete="SET NULL"), nullable=True, index=True)
    review_id = db.Column(db.Integer, db.ForeignKey("reviews.id", ondelete="SET NULL"), nullable=True, index=True)
    reason = db.Column(db.String(500), nullable=False)
    status = db.Column(db.Enum("open", "reviewed", "dismissed", name="report_status"), nullable=False, default="open", index=True)
    reporter = db.relationship("User")
    provider = db.relationship("ProviderProfile")
    review = db.relationship("Review")


class AuditLog(TimestampMixin, db.Model):
    __tablename__ = "audit_logs"
    id = db.Column(db.Integer, primary_key=True)
    admin_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    action = db.Column(db.String(100), nullable=False)
    target_type = db.Column(db.String(60), nullable=False)
    target_id = db.Column(db.Integer, nullable=True)
    details = db.Column(db.String(500), nullable=True)
    admin = db.relationship("User")


class ServiceRequest(TimestampMixin, db.Model):
    __tablename__ = "service_requests"
    id = db.Column(db.Integer, primary_key=True)
    customer_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True)
    category_id = db.Column(db.Integer, db.ForeignKey("categories.id", ondelete="RESTRICT"), nullable=False, index=True)
    description = db.Column(db.String(2000), nullable=False)
    photo_path = db.Column(db.String(255), nullable=True)
    budget = db.Column(db.Numeric(10, 2), nullable=True)
    locality = db.Column(db.String(120), nullable=False, index=True)
    district = db.Column(db.String(120), nullable=True, index=True)
    latitude = db.Column(db.Numeric(10, 7), nullable=False)
    longitude = db.Column(db.Numeric(10, 7), nullable=False)
    service_address = db.Column(db.String(500), nullable=False)
    radius_km = db.Column(db.SmallInteger, nullable=False, default=5)
    status = db.Column(db.Enum("open", "confirmed", "expired", "cancelled", name="service_request_status"), nullable=False, default="open", index=True)
    chosen_provider_id = db.Column(db.Integer, db.ForeignKey("provider_profiles.id", ondelete="SET NULL"), nullable=True)
    expires_at = db.Column(db.DateTime, nullable=False, index=True)
    customer = db.relationship("User", foreign_keys=[customer_id])
    category = db.relationship("Category")
    chosen_provider = db.relationship("ProviderProfile", foreign_keys=[chosen_provider_id])
    offers = db.relationship("RequestOffer", back_populates="service_request", cascade="all, delete-orphan")


class RequestOffer(TimestampMixin, db.Model):
    __tablename__ = "request_offers"
    id = db.Column(db.Integer, primary_key=True)
    request_id = db.Column(db.Integer, db.ForeignKey("service_requests.id", ondelete="CASCADE"), nullable=False, index=True)
    provider_id = db.Column(db.Integer, db.ForeignKey("provider_profiles.id", ondelete="RESTRICT"), nullable=False, index=True)
    distance_km = db.Column(db.Numeric(7, 3), nullable=False)
    status = db.Column(db.Enum("pending", "accepted", "declined", "chosen", "not_chosen", "expired", name="request_offer_status"), nullable=False, default="pending", index=True)
    quote = db.Column(db.Numeric(10, 2), nullable=True)
    arrival_minutes = db.Column(db.SmallInteger, nullable=True)
    responded_at = db.Column(db.DateTime, nullable=True)
    service_request = db.relationship("ServiceRequest", back_populates="offers")
    provider = db.relationship("ProviderProfile")
    __table_args__ = (db.UniqueConstraint("request_id", "provider_id", name="uq_request_offer_provider"),)
