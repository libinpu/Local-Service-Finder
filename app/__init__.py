"""Local Service Finder application package."""
from functools import wraps
from datetime import datetime
from time import monotonic
from zoneinfo import ZoneInfo
import click
from flask import Flask, abort, redirect, render_template, request, send_from_directory, url_for
from flask_login import LoginManager, current_user
from flask_wtf.csrf import CSRFProtect
from config import Config
from extensions import db

login_manager = LoginManager()
login_manager.login_view = "auth.login"
login_manager.login_message_category = "info"
csrf = CSRFProtect()


def role_required(*roles):
    def decorator(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            if not current_user.is_authenticated:
                return redirect(url_for("auth.login", next=request.url))
            if current_user.role not in roles:
                abort(403)
            return view(*args, **kwargs)
        return wrapped
    return decorator


def create_app(config_object=Config):
    app = Flask(__name__)
    app.config.from_object(config_object)
    db.init_app(app)
    login_manager.init_app(app)
    csrf.init_app(app)
    rate_buckets = {}

    @app.before_request
    def limit_auth_and_otp_attempts():
        protected = request.endpoint in {"auth.login", "auth.verify_email", "workflows.generate_arrival_code", "workflows.start_job"}
        if not protected:
            return None
        now = monotonic()
        key = (request.endpoint, request.remote_addr or "unknown")
        bucket = rate_buckets.setdefault(key, [])
        bucket[:] = [stamp for stamp in bucket if now - stamp < 300]
        limit = 15 if request.endpoint == "auth.login" else (20 if request.endpoint == "auth.verify_email" else 8)
        if len(bucket) >= limit:
            return render_template("errors/429.html"), 429
        bucket.append(now)
        return None

    @app.after_request
    def add_security_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault("Permissions-Policy", "geolocation=(self), camera=(), microphone=()")
        if request.is_secure:
            response.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
        return response

    from app.models import Category, User

    @login_manager.user_loader
    def load_user(user_id):
        try:
            return db.session.get(User, int(user_id))
        except (TypeError, ValueError):
            return None

    from app.auth import auth_bp
    from app.admin import admin_bp
    from app.main import main_bp
    from app.providers import providers_bp
    from app.workflows import workflows_bp
    from app.dispatch import dispatch_bp
    from app.assistant import assistant_bp
    app.register_blueprint(auth_bp)
    app.register_blueprint(admin_bp)
    app.register_blueprint(providers_bp)
    app.register_blueprint(workflows_bp)
    app.register_blueprint(dispatch_bp)
    app.register_blueprint(assistant_bp)
    app.register_blueprint(main_bp)

    @app.context_processor
    def inject_navigation_data():
        unread_count = 0
        notification_high_water = 0
        if current_user.is_authenticated:
            from app.models import Notification
            unread_count = Notification.query.filter_by(user_id=current_user.id, is_read=False).count()
            notification_high_water = db.session.query(db.func.max(Notification.id)).filter_by(user_id=current_user.id).scalar() or 0
        local_now = datetime.now(ZoneInfo("Asia/Kolkata"))
        return {"unread_count": unread_count, "notification_high_water": notification_high_water,
                "today_iso": local_now.date().isoformat(),
                "now_local": local_now.strftime("%Y-%m-%dT%H:%M")}

    @app.cli.command("create-admin")
    @click.option("--email", prompt=True, help="Administrator email address")
    @click.option("--name", "full_name", prompt="Full name", help="Administrator name")
    @click.password_option(confirmation_prompt=True)
    def create_admin(email, full_name, password):
        """Create an administrator account from the command line."""
        from werkzeug.security import generate_password_hash
        email = email.strip().lower()
        if User.query.filter_by(email=email).first():
            raise click.ClickException("An account with that email already exists.")
        if len(password) < 10:
            raise click.ClickException("Password must contain at least 10 characters.")
        user = User(full_name=full_name.strip(), email=email,
                    password_hash=generate_password_hash(password), role="admin", is_active=True,
                    email_verified=True)
        db.session.add(user)
        db.session.commit()
        click.echo(f"Administrator account created for {email}.")

    @app.cli.command("reset-admin-password")
    @click.option("--email", prompt="Email of existing admin", help="Email address of the existing administrator.")
    @click.password_option("--password", confirmation_prompt="Repeat new password")
    def reset_admin_password(email, password):
        """Reset an existing administrator password from the CLI."""
        from werkzeug.security import generate_password_hash
        normalized_email = email.strip().lower()
        user = User.query.filter_by(email=normalized_email, role="admin").first()
        if user is None:
            raise click.ClickException("No admin account exists with that email.")
        if len(password) < 10:
            raise click.ClickException("Password must contain at least 10 characters.")
        user.password_hash = generate_password_hash(password)
        user.otp_attempts = 0
        user.otp_last_sent_at = None
        db.session.commit()
        click.echo(f"Administrator password reset for {normalized_email}.")

    @app.errorhandler(403)
    def forbidden(_error):
        return render_template("errors/403.html"), 403

    @app.errorhandler(404)
    def not_found(_error):
        return render_template("errors/404.html"), 404

    @app.errorhandler(429)
    def too_many_requests(_error):
        return render_template("errors/429.html"), 429

    @app.errorhandler(500)
    def server_error(_error):
        db.session.rollback()
        return render_template("errors/500.html"), 500

    @app.get("/health")
    def health():
        return {"status": "ok", "service": "Local Service Finder"}

    @app.get("/favicon.ico")
    def favicon():
        return send_from_directory(app.static_folder, "images/localmate-favicon.svg",
                                   mimetype="image/svg+xml", max_age=86400)

    @app.get("/offline")
    def offline():
        return render_template("errors/offline.html")

    @app.get("/service-worker.js")
    def service_worker():
        from flask import send_from_directory
        response = send_from_directory(app.static_folder, "service-worker.js", mimetype="application/javascript")
        response.headers["Service-Worker-Allowed"] = "/"
        response.headers["Cache-Control"] = "no-cache"
        return response

    @app.get("/sitemap.xml")
    def sitemap():
        from flask import Response
        from app.models import ProviderProfile
        urls = [url_for("main.home", _external=True), url_for("main.search", _external=True),
            url_for("main.about", _external=True), url_for("main.contact", _external=True)]
        urls.extend(url_for("main.provider_profile", provider_id=p.id, _external=True)
            for p in ProviderProfile.query.filter_by(approval_status="approved", is_available=True).all())
        body = '<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">' + ''.join(
            f"<url><loc>{url}</loc></url>" for url in urls) + "</urlset>"
        return Response(body, mimetype="application/xml")

    return app
