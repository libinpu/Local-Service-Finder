"""Application configuration. Secrets and database URLs come from the environment."""
import os
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")


class Config:
    SECRET_KEY = os.getenv("SECRET_KEY", "dev-only-change-me")
    DEV_OTP_AUTOFILL = os.getenv("DEV_OTP_AUTOFILL", "false").lower() in {"1", "true", "yes"}
    SQLALCHEMY_DATABASE_URI = os.getenv(
        "DATABASE_URL", "mysql+pymysql://root:password@localhost/local_service_finder"
    )
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    MAX_CONTENT_LENGTH = 5 * 1024 * 1024
    SMTP_HOST = os.getenv("SMTP_HOST")
    SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))
    SMTP_USER = os.getenv("SMTP_USER")
    SMTP_PASSWORD = os.getenv("SMTP_PASSWORD")
    SMTP_SENDER = os.getenv("SMTP_SENDER")
    SMTP_USE_TLS = os.getenv("SMTP_USE_TLS", "1").lower() not in {"0", "false", "no"}
    SMTP_USE_SSL = os.getenv("SMTP_USE_SSL", "0").lower() in {"1", "true", "yes"}
    LLM_API_KEY = os.getenv("LLM_API_KEY", "")
    LLM_MODEL = os.getenv("LLM_MODEL", "")
    LLM_API_URL = os.getenv("LLM_API_URL", "")
    UPLOAD_FOLDER = str(BASE_DIR / "app" / "static" / "uploads")
    NOMINATIM_CONTACT = os.getenv("NOMINATIM_CONTACT", "")
    ALLOWED_IMAGE_EXTENSIONS = {"png", "jpg", "jpeg", "webp"}
    # Ranking weights are centralized for later search implementation.
    RANKING_WEIGHTS = {"rating": 0.40, "sentiment": 0.20, "distance": 0.25, "availability": 0.15}
    RANKING_PRIOR_RATING = 4.0
    RANKING_PRIOR_REVIEW_COUNT = 5
    RANKING_MAX_DISTANCE_KM = 25
    RANKING_DISTANCE_RADIUS_KM = 25
    RANKING_AVAILABILITY_TARGET_SLOTS = 5
    RANKING_ONLINE_BONUS = 5
    FAKE_REVIEW_THRESHOLD = 0.65
    LOCALITY_COORDINATES = {
        "Indiranagar": (12.9784, 77.6408), "Koramangala": (12.9352, 77.6245),
        "Whitefield": (12.9698, 77.7500), "Jayanagar": (12.9250, 77.5838),
        "HSR Layout": (12.9116, 77.6389), "Malleshwaram": (13.0031, 77.5643),
        "BTM Layout": (12.9166, 77.6101), "Marathahalli": (12.9592, 77.6974),
        "Kowdiar": (8.5231, 76.9635), "Pattom": (8.5241, 76.9418), "Kazhakkoottam": (8.5718, 76.8682),
        "Edappally": (10.0261, 76.3089), "Kakkanad": (10.0159, 76.3419), "Vyttila": (9.9674, 76.3188),
        "Fort Kochi": (9.9658, 76.2421), "Aluva": (10.1076, 76.3516), "Thrissur": (10.5276, 76.2144),
        "Nadakkavu": (11.2783, 75.7793), "Feroke": (11.1788, 75.8414), "Mavoor Road": (11.2588, 75.7869),
        "Kannur": (11.8745, 75.3704), "Kollam": (8.8932, 76.6141), "Kottayam": (9.5916, 76.5222),
        "Alappuzha": (9.4981, 76.3388), "Palakkad": (10.7867, 76.6548), "Malappuram": (11.0730, 76.0740),
    }
    LOCALITY_DISTRICTS = {
        "Kowdiar": "Thiruvananthapuram", "Pattom": "Thiruvananthapuram", "Kazhakkoottam": "Thiruvananthapuram",
        "Edappally": "Ernakulam", "Kakkanad": "Ernakulam", "Vyttila": "Ernakulam", "Fort Kochi": "Ernakulam", "Aluva": "Ernakulam",
        "Thrissur": "Thrissur", "Nadakkavu": "Kozhikode", "Feroke": "Kozhikode", "Mavoor Road": "Kozhikode",
        "Kannur": "Kannur", "Kollam": "Kollam", "Kottayam": "Kottayam", "Alappuzha": "Alappuzha",
        "Palakkad": "Palakkad", "Malappuram": "Malappuram",
    }
    KERALA_DISTRICTS = ["Thiruvananthapuram", "Kollam", "Alappuzha", "Kottayam", "Ernakulam", "Thrissur", "Palakkad", "Malappuram", "Kozhikode", "Kannur"]
