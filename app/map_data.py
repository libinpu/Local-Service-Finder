"""Location presentation rules: exact provider coordinates are opt-in per booking."""
from datetime import datetime, timedelta, timezone
from flask import current_app


def provider_map_data(profile, exact=False):
    user = profile.user
    locality = user.locality or profile.service_area
    if exact and profile.latitude is not None and profile.longitude is not None:
        return {"latitude": float(profile.latitude), "longitude": float(profile.longitude),
                "address": profile.address or locality, "exact": True, "online": False}

    now = datetime.now(timezone.utc).replace(tzinfo=None)
    online = bool(profile.online_opt_in and profile.last_seen_at and
                  profile.last_seen_at >= now - timedelta(minutes=2) and
                  profile.live_latitude is not None and profile.live_longitude is not None)
    if online:
        return {"latitude": round(float(profile.live_latitude), 3),
                "longitude": round(float(profile.live_longitude), 3),
                "address": locality, "exact": False, "online": True}

    coordinates = current_app.config.get("LOCALITY_COORDINATES", {}).get(locality)
    if coordinates is None and profile.latitude is not None and profile.longitude is not None:
        # One decimal place keeps the public map useful at neighbourhood scale
        # without returning the provider's precise pin.
        coordinates = (round(float(profile.latitude), 1), round(float(profile.longitude), 1))
    return {"latitude": float(coordinates[0]) if coordinates else None,
            "longitude": float(coordinates[1]) if coordinates else None,
            "address": locality, "exact": False, "online": False}
