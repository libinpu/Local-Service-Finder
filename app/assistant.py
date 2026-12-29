"""Small local service helper with an optional server-only, PII-filtered LLM mode."""
import json
import re
import time
from threading import Lock
from urllib.request import Request, urlopen

from flask import Blueprint, current_app, request, url_for
from sqlalchemy import func

from app.map_data import provider_map_data
from app.models import Category, ProviderProfile, Review, User
from app.ranking import _distance_km
from config import Config
from extensions import db

assistant_bp = Blueprint("assistant", __name__)
_rates = {}
_rate_lock = Lock()

CATEGORY_TERMS = {
    "plumber": ["plumb", "pipe", "pottunnu", "leak", "tap", "drain", "motor", "vellam", "പൈപ്പ്", "ചോർച്ച", "കുഴൽ"],
    "electrician": ["electric", "fan", "light", "switch", "wire", "current", "shock", "mcb", "cheyyunnilla", "വൈദ്യുതി", "ഫാൻ", "ലൈറ്റ്"],
    "appliance-repair": ["fridge", "refrigerator", "washing machine", "appliance", "mixie", "oven", "കൂളർ", "ഫ്രിഡ്ജ്"],
    "air-conditioner": ["ac ", "ac-", "air condition", "air conditioner", "cooling", "എസി", "തണുപ്പ്"],
    "water-purifier": ["water purifier", "ro filter", "purifier", "filter", "വാട്ടർ പ്യൂരിഫയർ"],
    "home-cleaning": ["clean", "deep clean", "cleaner", "veedu", "വൃത്തിയാക്കൽ", "ക്ലീനിംഗ്"],
    "cleaner": ["clean", "cleaner", "housekeeping", "maid", "വൃത്തിയാക്കൽ"],
    "pest-control": ["pest", "termite", "cockroach", "mosquito", "kothuku", "കൊതുക്", "കീടം"],
    "carpenter": ["carpenter", "furniture", "door repair", "wood", "cupboard", "മരപ്പണി"],
    "painter": ["paint", "painting", "wall", "പെയിന്റ്"],
    "tutor": ["tutor", "tuition", "teacher", "class", "പഠനം", "ട്യൂഷൻ"],
    "two-wheeler-mechanic": ["bike", "scooter", "two wheeler", "mechanic", "puncher", "start", "ബൈക്ക്"],
    "mechanic": ["mechanic", "bike", "scooter", "car", "engine"],
}
FAQ_TERMS = {
    "booking": ("booking", "how booking", "how it works", "how to book", "request now", "book a", "ബുക്കിംഗ്", "എങ്ങനെ"),
    "otp": ("otp", "arrival code", "verification code", "ഒടിപി", "കോഡ്"),
    "cancellation": ("cancel", "cancellation", "refund", "റദ്ദാക്കൽ"),
    "provider": ("become a provider", "join as a provider", "provider signup", "register as provider", "i am a plumber", "i am an electrician", "പ്രൊവൈഡർ"),
    "safety": ("safety", "safe", "privacy", "trust", "verified", "സുരക്ഷ", "സ്വകാര്യത"),
    "help": ("help", "what can you do", "menu", "options", "commands", "സഹായം"),
    "thanks": ("thank", "thanks", "thx", "ty", "great", "awesome", "നന്ദി"),
    "how_are_you": ("how are you", "how r u", "how are u", "hows it going", "sukham", "സുഖമാണോ"),
    "greeting": ("hi", "hii", "hiii", "hello", "hey", "hai", "good morning", "good evening", "good afternoon", "namaskaram", "നമസ്കാരം", "ഹായ്"),
}


def _allow_request():
    now = time.monotonic()
    key = request.remote_addr or "unknown"
    with _rate_lock:
        recent = [stamp for stamp in _rates.get(key, []) if now - stamp < 60]
        if len(recent) >= 12:
            return False
        recent.append(now)
        _rates[key] = recent
        if len(_rates) > 1000:
            _rates.clear()
    return True


def _safe_llm_text(message):
    safe = re.sub(r"(?<!\w)\+?\d[\d\s().-]{6,}\d(?!\w)", "[removed]", message)
    safe = re.sub(r"\b(?:flat|house|door|address|road|street|lane|building|apartment|house no\.?|h\.? no\.?)\b[^,;.]*",
                  "[address removed]", safe, flags=re.IGNORECASE)
    return safe[:500]


def _optional_llm(language, safe_text, faq_key, category_name, locality):
    api_key = current_app.config.get("LLM_API_KEY")
    model = current_app.config.get("LLM_MODEL")
    if not api_key or not model:
        return None
    endpoint = current_app.config.get("LLM_API_URL") or "https://api.openai.com/v1/chat/completions"
    context = {"language": language, "faq": faq_key, "category": category_name,
               "locality": locality, "sanitized_message": safe_text}
    payload = json.dumps({"model": model, "temperature": 0.2, "max_tokens": 120,
        "messages": [{"role": "system", "content": "You are a clearly labeled home services assistant for Kerala, India. Reply in the requested language in at most two short sentences. Never claim to be a person, never invent provider availability or prices, and never book or choose a provider. Exact addresses and phone numbers have been removed and must not be requested."},
                      {"role": "user", "content": json.dumps(context, ensure_ascii=False)}]}).encode()
    req = Request(endpoint, data=payload, headers={"Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json", "Accept": "application/json"}, method="POST")
    try:
        with urlopen(req, timeout=5) as response:
            result = json.loads(response.read(256_000).decode("utf-8"))
        text = result["choices"][0]["message"]["content"].strip()
        return text[:700] if text else None
    except Exception:
        current_app.logger.warning("Optional LLM assistant request failed; using local response.")
        return None


@assistant_bp.post("/api/assistant/chat")
def assistant_chat():
    if not _allow_request():
        return {"message": "Please wait a moment before asking another question."}, 429
    payload = request.get_json(silent=True) or {}
    message = str(payload.get("message", "")).strip()[:600]
    language = "ml" if payload.get("language") == "ml" else "en"
    if len(message) < 2:
        return {"message": "Tell me what home service you need."}, 400
    lowered = message.casefold()
    locality = next((name for name in sorted(Config.LOCALITY_DISTRICTS, key=len, reverse=True)
                     if name.casefold() in lowered), None)
    padded = f" {lowered} "
    category = None
    for slug, terms in CATEGORY_TERMS.items():
        if any(term in padded for term in terms):
            category = Category.query.filter_by(slug=slug, is_active=True).first()
            if category:
                break
    # Also check exact "ac" token separately to avoid matching words like "place".
    if category is None and re.search(r"\bac\b", lowered):
        category = Category.query.filter_by(slug="air-conditioner", is_active=True).first()
    faq_key = None
    for key in ("booking", "otp", "cancellation", "provider", "safety", "help", "thanks", "how_are_you", "greeting"):
        terms = FAQ_TERMS[key]
        if any(re.search(r"(?<!\w)" + re.escape(term) + r"(?!\w)", lowered) if term.isascii() and len(term) <= 4 else term in lowered for term in terms):
            faq_key = key
            break
    faq = {
        "greeting": ("Hi! I'm the LocalMate assistant. Tell me the service and locality you need (for example, 'plumber in Edappally'), or ask how booking, OTP, or cancellation works.", "നമസ്കാരം! ഞാൻ LocalMate അസിസ്റ്റന്റാണ്. ആവശ്യമുള്ള സേവനവും പ്രദേശവും പറയൂ (ഉദാ: 'എടപ്പള്ളിയിൽ പ്ലംബർ'), അല്ലെങ്കിൽ ബുക്കിംഗ്/OTP/റദ്ദാക്കൽ എന്നിവ ചോദിക്കാം."),
        "how_are_you": ("Doing great and ready to help! What home service are you looking for today?", "സുഖമാണ്, സഹായിക്കാൻ തയ്യാർ! ഇന്ന് ഏത് ഹോം സർവീസാണ് ആവശ്യം?"),
        "thanks": ("You're welcome! Let me know if you need another service or have questions about a booking.", "സ്വാഗതം! വേറെ ഏതെങ്കിലും സേവനം ആവശ്യമുണ്ടെങ്കിൽ പറയൂ."),
        "help": ("Here's what I can help with:\n• Find providers by service & locality (e.g. 'pipe pottunnu Edappally', 'fan work cheyyunnilla Kakkanad')\n• How booking & 'Request now' work\n• Arrival OTP verification\n• Cancellation rules\n• How to become a provider", "എനിക്ക് സഹായിക്കാൻ കഴിയുന്നവ:\n• സേവനവും പ്രദേശവും അനുസരിച്ച് പ്രൊഫഷണലുകളെ കണ്ടെത്തുക (ഉദാ: 'pipe pottunnu Edappally')\n• ബുക്കിംഗ് എങ്ങനെ പ്രവർത്തിക്കുന്നു\n• വരവ് OTP പരിശോധന\n• റദ്ദാക്കൽ നിയമങ്ങൾ\n• പ്രൊവൈഡർ ആകുന്ന വിധം"),
        "booking": ("Send a scheduled booking to one provider, or send a Request now to nearby online providers. You choose from the offers; no provider is assigned automatically.", "ഒരു പ്രൊഫഷണലിന് സമയം തിരഞ്ഞെടുത്ത് ബുക്ക് ചെയ്യാം, അല്ലെങ്കിൽ സമീപമുള്ള ഓൺലൈൻ പ്രൊഫഷണലുകൾക്ക് ഇപ്പോൾ അഭ്യർത്ഥിക്കാം. ലഭിക്കുന്ന ഓഫറുകളിൽ നിന്ന് നിങ്ങൾക്കാണ് തിരഞ്ഞെടുക്കേണ്ടത്."),
        "otp": ("The customer arrival OTP is available on the accepted booking date. The provider verifies it before starting the job.", "അംഗീകരിച്ച ബുക്കിംഗ് ദിവസമാണ് ഉപഭോക്താവിന്റെ വരവ് OTP ലഭിക്കുക. ജോലി തുടങ്ങുന്നതിന് മുമ്പ് പ്രൊഫഷണൽ അത് പരിശോധിക്കും."),
        "cancellation": ("Pending bookings can be cancelled. Accepted booking cancellation is available before the scheduled start; check the booking page for its current status.", "കാത്തിരിക്കുന്ന ബുക്കിംഗ് റദ്ദാക്കാം. അംഗീകരിച്ച ബുക്കിംഗ് ആരംഭസമയത്തിന് മുമ്പ് റദ്ദാക്കാം; നിലവിലെ നില ബുക്കിംഗ് പേജിൽ പരിശോധിക്കുക."),
        "provider": ("Local professionals can create a provider account, verify email OTP, and submit a profile for admin review before going online.", "പ്രാദേശിക പ്രൊഫഷണലുകൾക്ക് അക്കൗണ്ട് സൃഷ്ടിച്ച് ഇമെയിൽ OTP സ്ഥിരീകരിച്ച് അഡ്മിൻ പരിശോധനയ്ക്കായി പ്രൊഫൈൽ സമർപ്പിക്കാം."),
        "safety": ("Provider profiles are admin-approved, public reviews are moderated, and exact provider location is shared only after an accepted booking.", "പ്രൊഫഷണൽ പ്രൊഫൈലുകൾ അഡ്മിൻ പരിശോധിക്കുന്നു, റിവ്യൂകൾ മോഡറേറ്റ് ചെയ്യുന്നു, അംഗീകരിച്ച ബുക്കിംഗിന് ശേഷമേ കൃത്യമായ സ്ഥലം പങ്കിടൂ."),
    }
    suggestions = []
    if faq_key in faq and not category:
        local_reply = faq[faq_key][0 if language == "en" else 1]
        if faq_key == "help":
            suggestions = [
                {"label": "Find a plumber", "message": "Find a plumber"},
                {"label": "Electrician", "message": "Electrician"},
                {"label": "Cleaner", "message": "Cleaner"},
                {"label": "Become a provider", "url": url_for("auth.register_provider")},
            ]
    elif not category:
        local_reply = ("I didn't quite catch that. Try a service and locality (e.g. 'pipe pottunnu Edappally'), or pick a quick option below:", "ക്ഷമിക്കണം, എനിക്ക് മനസ്സിലായില്ല. സേവനവും പ്രദേശവും പറയൂ, അല്ലെങ്കിൽ താഴെയുള്ള ബട്ടണുകൾ തിരഞ്ഞെടുക്കൂ:")[0 if language == "en" else 1]
        suggestions = [
            {"label": "Find a plumber", "message": "Find a plumber"},
            {"label": "Electrician", "message": "Electrician"},
            {"label": "Cleaner", "message": "Cleaner"},
            {"label": "Become a provider", "url": url_for("auth.register_provider")},
        ]
    else:
        local_reply = ""
    providers = []
    request_url = None
    if category:
        if not locality:
            local_reply = (f"I found {category.name}. Which Kerala locality should I search?", f"{category.name_ml or category.name} സേവനം കണ്ടെത്തി. കേരളത്തിലെ ഏത് പ്രദേശത്ത് തിരയണം?")[0 if language == "en" else 1]
        else:
            district = Config.LOCALITY_DISTRICTS[locality]
            query = ProviderProfile.query.join(User).filter(ProviderProfile.category_id == category.id,
                ProviderProfile.approval_status == "approved", ProviderProfile.is_available.is_(True),
                User.is_active.is_(True), User.locality == locality)
            profiles = query.limit(10).all()
            origin = Config.LOCALITY_COORDINATES.get(locality)
            for profile in profiles:
                map_point = provider_map_data(profile, exact=False)
                distance = round(_distance_km(*origin, float(profile.latitude), float(profile.longitude)), 1) if origin and profile.latitude is not None and profile.longitude is not None else None
                rating = db.session.query(func.avg(Review.rating)).filter_by(provider_id=profile.id, moderation_status="approved").scalar()
                review_count = Review.query.filter_by(provider_id=profile.id, moderation_status="approved").count()
                providers.append({"id": profile.id, "name": profile.user.full_name,
                    "rating": round(float(rating), 1) if rating is not None else None,
                    "review_count": review_count, "distance_km": distance,
                    "online": map_point["online"], "profile_url": url_for("main.provider_profile", provider_id=profile.id)})
            request_url = url_for("dispatch.new_request", category_id=category.id, district=district, locality=locality)
            if providers:
                local_reply = (f"I found {len(providers)} {category.name} provider listing(s) near {locality}. Review their profiles or start a request; no booking happens until you choose.",
                    f"{locality} സമീപം {len(providers)} {category.name_ml or category.name} പ്രൊഫൈലുകൾ കണ്ടെത്തി. പ്രൊഫൈലുകൾ നോക്കുകയോ അഭ്യർത്ഥന തുടങ്ങുകയോ ചെയ്യാം; നിങ്ങൾ തിരഞ്ഞെടുക്കുന്നതുവരെ ബുക്കിംഗ് ഉണ്ടാകില്ല.")[0 if language == "en" else 1]
            else:
                local_reply = (f"I didn't find an approved {category.name} listing in {locality}. Try a nearby locality or broader search.",
                    f"{locality} പ്രദേശത്ത് അംഗീകരിച്ച {category.name_ml or category.name} പ്രൊഫൈൽ കണ്ടെത്തിയില്ല. സമീപ പ്രദേശം തിരഞ്ഞെടുക്കുക.")[0 if language == "en" else 1]
    # Free-form user text can include identifying information; send only the
    # recognized intent fields to the optional model.
    llm_context = f"Recognized service: {category.name if category else 'none'}. Recognized locality: {locality or 'none'}. Recognized help topic: {faq_key or 'general'}."
    llm_reply = _optional_llm(language, llm_context, faq_key,
        category.name if category else None, locality)
    return {"message": llm_reply or local_reply, "assistant": "LocalMate assistant",
            "intent": faq_key or ("search" if category else "fallback"),
            "providers": providers, "request_url": request_url, "suggestions": suggestions}
