import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from app import create_app
from app.email_otp import EmailDeliveryUnavailable, issue_email_otp
from app.models import Category, User
from config import Config
from extensions import db
from werkzeug.security import check_password_hash, generate_password_hash


class EmailOtpTest(unittest.TestCase):
    def setUp(self):
        test_config = type("TestConfig", (Config,), {
            "TESTING": True, "WTF_CSRF_ENABLED": False, "DEV_OTP_AUTOFILL": False,
            "SQLALCHEMY_DATABASE_URI": "sqlite://", "SECRET_KEY": "otp-test-secret",
        })
        self.app = create_app(test_config)
        self.client = self.app.test_client()
        self.context = self.app.app_context()
        self.context.push()
        db.create_all()

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.context.pop()

    def register_customer(self, email="otp@example.com", code=123456):
        with patch("app.email_otp.secrets.randbelow", return_value=code):
            response = self.client.post("/register/customer", data={
                "full_name": "OTP Customer", "email": email, "phone": "9876543210",
                "locality": "Indiranagar", "password": "OtpPass12345!",
                "confirm_password": "OtpPass12345!",
            }, follow_redirects=True)
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"verification code was printed in the server terminal", response.data)
        return User.query.filter_by(email=email).one()

    def verify(self, email, code):
        return self.client.post("/verify-email", data={"email": email, "otp": str(code),
            "action": "verify"}, follow_redirects=True)

    def test_customer_registration_requires_verified_otp_and_activates_account(self):
        user = self.register_customer()
        self.assertFalse(user.email_verified)
        self.assertFalse(user.is_active)
        self.assertIsNotNone(user.otp_hash)
        self.assertNotEqual(user.otp_hash, "123456")
        now_utc = datetime.now(timezone.utc).replace(tzinfo=None)
        self.assertAlmostEqual((user.otp_expires_at - now_utc).total_seconds(), 600, delta=5)

        login_response = self.client.post("/login", data={"email": user.email,
            "password": "OtpPass12345!"}, follow_redirects=True)
        self.assertIn(b"Please wait", login_response.data)
        self.assertIn(b"Your previous code may still work", login_response.data)
        self.assertFalse(user.email_verified)

        verified = self.verify(user.email, 123456)
        self.assertEqual(verified.status_code, 200)
        db.session.refresh(user)
        self.assertTrue(user.email_verified)
        self.assertTrue(user.is_active)
        self.assertIsNone(user.otp_hash)
        self.assertEqual(self.client.get("/dashboard/customer").status_code, 200)

    def test_five_attempt_limit_expiry_cooldown_and_resend(self):
        user = self.register_customer("attempts@example.com", 111222)
        cooldown = self.client.post("/verify-email", data={"email": user.email, "otp": "", "action": "resend"}, follow_redirects=True)
        self.assertIn(b"Please wait", cooldown.data)
        self.assertIn(b"data-resend-seconds", cooldown.data)

        for _ in range(5):
            self.verify(user.email, "000000")
        db.session.refresh(user)
        self.assertEqual(user.otp_attempts, 5)
        locked = self.verify(user.email, 111222)
        self.assertIn(b"used all 5 attempts", locked.data)
        self.assertFalse(user.email_verified)
        user.otp_last_sent_at = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(seconds=61)
        db.session.commit()
        with patch("app.email_otp.secrets.randbelow", return_value=333444):
            resent = self.client.post("/verify-email", data={"email": user.email, "otp": "", "action": "resend"}, follow_redirects=True)
        self.assertEqual(resent.status_code, 200)
        db.session.refresh(user)
        self.assertEqual(user.otp_attempts, 0)
        self.assertNotEqual(user.otp_hash, "333444")
        user.otp_expires_at = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(seconds=1)
        db.session.commit()
        expired = self.verify(user.email, 333444)
        self.assertIn(b"code has expired", expired.data)
        self.assertFalse(user.email_verified)

    def test_dev_otp_autofill_is_opt_in_and_local_only(self):
        # The default remains off, even though the request is local and this is a test app.
        off_user = self.register_customer("autofill-off@example.com", 654321)
        off_response = self.client.get(f"/verify-email?email={off_user.email}")
        self.assertNotIn(b"654321", off_response.data)
        self.assertNotIn(b"Development mode</small>", off_response.data)

        self.app.config["DEV_OTP_AUTOFILL"] = True
        local_user = self.register_customer("autofill-on@example.com", 123456)
        local_response = self.client.get(f"/verify-email?email={local_user.email}")
        self.assertIn(b"Development mode</small>", local_response.data)
        self.assertIn(b'id="otp-1"', local_response.data)
        for index, digit in enumerate("123456", start=1):
            self.assertIn(f'id="otp-{index}" type="text"'.encode(), local_response.data)
            self.assertIn(f'value="{digit}"'.encode(), local_response.data)

        self.app.config.update(TESTING=False, DEBUG=False)
        production = self.app.test_client().get("/verify-email?email=autofill-on@example.com",
            environ_base={"REMOTE_ADDR": "127.0.0.1"})
        self.assertNotIn(b"123456", production.data)
        self.assertNotIn(b"Development mode</small>", production.data)

        self.app.config.update(TESTING=True, DEBUG=False)
        remote = self.app.test_client().get("/verify-email?email=autofill-on@example.com",
            environ_base={"REMOTE_ADDR": "192.0.2.15"})
        self.assertNotIn(b"123456", remote.data)
        self.assertNotIn(b"Development mode</small>", remote.data)

    def test_unverified_login_issues_new_otp_only_after_password_and_cooldown(self):
        user = self.register_customer("login-unverified@example.com", 111222)
        original_hash = user.otp_hash
        original_sent_at = user.otp_last_sent_at

        plain_get = self.client.get(f"/verify-email?email={user.email}")
        self.assertEqual(plain_get.status_code, 200)
        self.assertEqual(user.otp_hash, original_hash)
        self.assertEqual(user.otp_last_sent_at, original_sent_at)

        wrong_password = self.client.post("/login", data={"email": user.email,
            "password": "incorrect-password"}, follow_redirects=False)
        self.assertEqual(wrong_password.status_code, 200)
        self.assertEqual(user.otp_hash, original_hash)
        self.assertEqual(user.otp_last_sent_at, original_sent_at)

        with patch("app.email_otp.secrets.randbelow", return_value=222333):
            cooldown = self.client.post("/login", data={"email": user.email,
                "password": "OtpPass12345!"}, follow_redirects=False)
        self.assertIn("/verify-email", cooldown.location)
        self.assertNotIn("dev_autosubmit", cooldown.location)
        self.assertEqual(user.otp_hash, original_hash)
        self.assertEqual(user.otp_last_sent_at, original_sent_at)

        user.otp_last_sent_at = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(seconds=61)
        user.otp_attempts = 5
        db.session.commit()
        with patch("app.email_otp.secrets.randbelow", return_value=222333):
            resent = self.client.post("/login", data={"email": user.email,
                "password": "OtpPass12345!"}, follow_redirects=False)
        self.assertEqual(resent.status_code, 302)
        self.assertIn("/verify-email", resent.location)
        db.session.refresh(user)
        self.assertNotEqual(user.otp_hash, original_hash)
        self.assertEqual(user.otp_attempts, 0)
        self.assertTrue(check_password_hash(user.otp_hash, f"{user.id}:222333"))

    def test_dev_autofill_login_redirect_autosubmits_once_then_disarms(self):
        self.app.config["DEV_OTP_AUTOFILL"] = True
        user = self.register_customer("login-autofill@example.com", 111222)
        user.otp_last_sent_at = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(seconds=61)
        db.session.commit()

        with patch("app.email_otp.secrets.randbelow", return_value=333444):
            login = self.client.post("/login", data={"email": user.email,
                "password": "OtpPass12345!"}, follow_redirects=False)
        self.assertEqual(login.status_code, 302)
        self.assertIn("dev_autosubmit=1", login.location)
        verification = self.client.get(login.location)
        self.assertIn(b'data-dev-autosubmit="true"', verification.data)
        self.assertIn(b"Development mode</small>", verification.data)
        for index, digit in enumerate("333444", start=1):
            self.assertIn(f'id="otp-{index}" type="text"'.encode(), verification.data)
            self.assertIn(f'value="{digit}"'.encode(), verification.data)

        failed_post = self.client.post(login.location, data={"email": user.email,
            "otp": "000000", "action": "verify"}, follow_redirects=False)
        self.assertEqual(failed_post.status_code, 200)
        self.assertIn(b'data-dev-autosubmit="false"', failed_post.data)
        self.assertNotIn(b"Development mode</small>", failed_post.data)
        db.session.refresh(user)
        self.assertEqual(user.otp_attempts, 1)


    def test_production_fails_closed_without_smtp_and_smtp_delivery_uses_tls(self):
        user = User(full_name="Mail User", email="mail@example.com",
            password_hash=generate_password_hash("OtpPass12345!"), role="customer", is_active=False)
        db.session.add(user)
        db.session.commit()
        self.app.config["TESTING"] = False
        self.app.config["DEBUG"] = False
        with self.assertRaises(EmailDeliveryUnavailable):
            issue_email_otp(user, enforce_cooldown=False)
        self.assertIsNone(user.otp_hash)

        class FakeSmtp:
            def __init__(self, *args, **kwargs): self.sent = False
            def __enter__(self): return self
            def __exit__(self, *args): return False
            def starttls(self, **kwargs): self.tls = True
            def login(self, username, password): self.logged_in = (username, password)
            def send_message(self, message): self.sent = True

        self.app.config.update(SMTP_HOST="smtp.example.com", SMTP_PORT=587,
            SMTP_USER="mail-user", SMTP_PASSWORD="mail-password", SMTP_SENDER="noreply@example.com",
            SMTP_USE_TLS=True, SMTP_USE_SSL=False)
        with patch("app.email_otp.smtplib.SMTP", FakeSmtp):
            delivery = issue_email_otp(user, enforce_cooldown=False)
        self.assertEqual(delivery, "email")
        self.assertTrue(user.otp_hash)


if __name__ == "__main__":
    unittest.main()
