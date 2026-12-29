"""Import model classes here so SQLAlchemy sees every table at startup."""
from .models import (  # noqa: F401
    User, Category, ProviderProfile, ProviderGalleryPhoto, Service, Availability, BlockedDate,
    Enquiry, Booking, Review, Notification, CustomerAddress, FavoriteProvider,
    RescheduleRequest, Report, AuditLog, ServiceRequest, RequestOffer,
)
