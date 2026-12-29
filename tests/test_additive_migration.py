import unittest

from sqlalchemy import create_engine, text

from scripts.db_migrations import apply_additive_migrations


class AdditiveMigrationTest(unittest.TestCase):
    def test_existing_user_and_blocked_date_rows_survive_idempotent_migration(self):
        engine = create_engine("sqlite://")
        with engine.begin() as connection:
            connection.execute(text("CREATE TABLE users (id INTEGER PRIMARY KEY, full_name VARCHAR(120) NOT NULL)"))
            connection.execute(text("INSERT INTO users (id, full_name) VALUES (7, 'Existing Account')"))
            connection.execute(text("CREATE TABLE blocked_dates (id INTEGER PRIMARY KEY, reason VARCHAR(100))"))
            connection.execute(text("INSERT INTO blocked_dates (id, reason) VALUES (3, 'Existing block')"))
            connection.execute(text("CREATE TABLE bookings (id INTEGER PRIMARY KEY, status VARCHAR(20) NOT NULL)"))
            connection.execute(text("INSERT INTO bookings (id, status) VALUES (11, 'accepted')"))
            connection.execute(text("CREATE TABLE categories (id INTEGER PRIMARY KEY, name VARCHAR(80) NOT NULL)"))
            connection.execute(text("CREATE TABLE provider_profiles (id INTEGER PRIMARY KEY)"))
            connection.execute(text("INSERT INTO provider_profiles (id) VALUES (13)"))
            connection.execute(text("CREATE TABLE request_offers (id INTEGER PRIMARY KEY, status VARCHAR(20) NOT NULL)"))
            connection.execute(text("INSERT INTO request_offers (id, status) VALUES (17, 'expired')"))

        apply_additive_migrations(engine)
        apply_additive_migrations(engine)
        with engine.connect() as connection:
            user = connection.execute(text("SELECT id, full_name, email_verified, otp_attempts, otp_hash FROM users WHERE id=7")).one()
            blocked_date = connection.execute(text("SELECT id, reason, is_active FROM blocked_dates WHERE id=3")).one()
            booking = connection.execute(text("SELECT id, status, job_otp_hash, job_otp_attempts, provider_sharing FROM bookings WHERE id=11")).one()
            provider = connection.execute(text("SELECT id, online_opt_in, last_seen_at FROM provider_profiles WHERE id=13")).one()
            expired_offer = connection.execute(text("SELECT id, status FROM request_offers WHERE id=17")).one()
            category_columns = {column["name"] for column in __import__("sqlalchemy").inspect(connection).get_columns("categories")}
            user_columns = {column["name"] for column in __import__("sqlalchemy").inspect(connection).get_columns("users")}
        self.assertEqual(tuple(user), (7, "Existing Account", 1, 0, None))
        self.assertEqual(tuple(blocked_date), (3, "Existing block", 1))
        self.assertEqual(tuple(booking), (11, "accepted", None, 0, 0))
        self.assertEqual(tuple(provider), (13, 0, None))
        self.assertEqual(tuple(expired_offer), (17, "expired"))
        self.assertIn("name_ml", category_columns)
        self.assertIn("district", user_columns)
        engine.dispose()


if __name__ == "__main__":
    unittest.main()
