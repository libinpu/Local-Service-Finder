"""Small, signature-checked image uploads without extra dependencies."""
import secrets
from pathlib import Path

from flask import current_app


def save_image(file, prefix):
    if not file or not file.filename:
        return None
    data = file.read()
    file.seek(0)
    if len(data) > 5 * 1024 * 1024:
        raise ValueError("Images must be 5 MB or smaller.")
    ext = Path(file.filename).suffix.lower().lstrip(".")
    valid = ((ext == "png" and data.startswith(b"\x89PNG\r\n\x1a\n")) or
        (ext in {"jpg", "jpeg"} and data.startswith(b"\xff\xd8\xff")) or
        (ext == "webp" and data[:4] == b"RIFF" and data[8:12] == b"WEBP"))
    if not valid:
        raise ValueError("Use a valid PNG, JPG or WebP image.")
    stored = f"{prefix}-{secrets.token_hex(16)}.{ext}"
    destination = Path(current_app.config["UPLOAD_FOLDER"]) / stored
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_bytes(data)
    return f"uploads/{stored}"
