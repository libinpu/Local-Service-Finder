# Local Service Finder

LocalMate is a Flask marketplace for customers and local service providers. It includes email OTP verification, admin approval for providers, location-aware search, booking and review workflows, and provider dashboards.

## Requirements

- Windows 10/11
- Python 3.12
- MySQL 8.0+

Use the project virtual environment in PowerShell:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
```

Windows Application Control may block SQLAlchemy's compiled extensions on some machines. This project can use SQLAlchemy installed from source with its C extensions disabled. Set the variable before installing SQLAlchemy:

```powershell
$env:DISABLE_SQLALCHEMY_CEXT = "1"
python -m pip install --no-binary SQLAlchemy "SQLAlchemy>=2.0,<3.0"
python -m pip install -r requirements.txt
```

`scikit-learn==1.7.2` and `regex==2024.11.6` remain pinned. The SQLAlchemy C extension workaround is an environment setting used during installation; it is not required to run the application once the working installation is present.

## Configure MySQL and email

Create a database and a user with access to it:

```sql
CREATE DATABASE local_service_finder CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
CREATE USER 'lsf_user'@'localhost' IDENTIFIED BY 'choose-a-local-password';
GRANT ALL PRIVILEGES ON local_service_finder.* TO 'lsf_user'@'localhost';
```

Copy the environment template and set `DATABASE_URL` and a long random `SECRET_KEY`:

```powershell
Copy-Item .env.example .env
notepad .env
```

Configure these email settings in `.env` for real email delivery:

```text
SMTP_HOST=smtp.example.com
SMTP_PORT=587
SMTP_USER=your-smtp-user
SMTP_PASSWORD=your-smtp-password
SMTP_SENDER=LocalMate <noreply@example.com>
SMTP_USE_TLS=1
SMTP_USE_SSL=0
NOMINATIM_CONTACT=you@example.com
```

Use TLS on port 587 or SSL on port 465 (`SMTP_USE_SSL=1`). Production requires a configured encrypted SMTP connection. It will not print or bypass OTP verification when SMTP is missing. In development mode (`FLASK_DEBUG=1`), if SMTP is not configured, registration and arrival OTPs are printed in the Flask server terminal; the page says this. Email verification boxes can auto-fill the current email code only when `DEV_OTP_AUTOFILL=true`, the app is in debug/testing mode, and the request is from `127.0.0.1`; the setting defaults to off and has no effect in production. Phone OTP by SMS is not implemented. Set `NOMINATIM_CONTACT` to an operator contact address; address searches use an app-specific User-Agent, a one-request-per-second limit, an in-memory cache, and visible OpenStreetMap attribution.

## Initialize or safely migrate the database

Run the initializer from the project root:

```powershell
python -m scripts.init_db
```

It creates missing tables and applies only additive changes: existing users receive `email_verified=TRUE`, new account and booking columns are added, and customer address, favourites, reschedule, report, audit and provider gallery tables are created. Existing application rows are retained. The migration is also available on its own and can be safely repeated:

```powershell
python -m scripts.migrate_additive
```

These migrations only add missing columns and tables. They do not drop or rewrite existing customer, provider, booking, review, category or notification rows. The automated migration test runs the additive upgrade twice and checks existing rows remain intact.

Optionally load fictional demo records into an empty database:

```powershell
python seed.py
```

For a fresh empty database, `python seed.py` loads the Kerala demo marketplace. For an initialized database with existing users, add Kerala rows without replacing anything:

```powershell
python -m scripts.init_db
python -m scripts.add_kerala_demo
```

The repeatable Kerala seed adds clearly labeled fictional providers and customers with `@example.com` emails and the placeholder password `KeralaDemo123!`. It migrates existing Kerala demo account emails in place, preserving their IDs and linked data, and does not delete rows. These are local demo credentials only; replace them before exposing a seeded database. `scripts/update_demo_coordinates.py` remains for the older Bengaluru demo accounts only.

```powershell
python scripts/update_demo_coordinates.py
```

## Create an administrator

Public registration does not offer the admin role. Create one from the Flask CLI:

```powershell
python -m flask --app app:create_app create-admin
```

The command prompts for email, name, and a password of at least 10 characters.

## Start the application

With MySQL running and `.env` configured:

```powershell
.\.venv\Scripts\Activate.ps1
python -m scripts.init_db
python -m flask --app app:create_app run --debug
```

Open <http://127.0.0.1:5000>. `Ctrl+C` stops the development server. Use the same `python -m flask --app app:create_app run --debug` command when restarting after changing code.

## Verify the features

The automated suite uses temporary in-memory SQLite databases, not your configured MySQL data:

```powershell
python -m compileall -q app scripts tests
python -m unittest discover -s tests -v
```

The tests cover provider approval and rejection, nearest search and radius filters, map privacy, customer address validation and provider coordinate saving, registration and arrival OTP expiration/attempts/resend/hash behavior, SMTP delivery, additive migration preservation, marketplace filters and pagination, reports/CSV/audit, Nominatim caching, reschedule approval, provider presence consent and freshness, repeatable Kerala seed, dispatch offer selection/radius expiry, and notification polling.

The suite covers the provider/customer/admin journey, email OTP and approval, booking wizard and location parameters, request offers and auto-assign, review moderation, admin pages and CSV export. A passing run is reported by `unittest` as `OK`.

## Review model training

The committed CSV contains fictional synthetic English and Manglish examples. Retrain the demonstration classifier and refresh its report with:

```powershell
python scripts/train_review_model.py
```

The command writes `models/fake_review_model.joblib` and `docs/review_model_report.md`. The report includes grouped holdout metrics, grouped five-fold cross-validation and example errors. Synthetic data is small and cannot establish production accuracy; flagged reviews require admin moderation.

## Known limitations

- Email OTP delivery needs SMTP configuration; SMS OTP is not implemented. Development mode may print OTPs in the server terminal.
- Browser push after closing the site is not configured; in-app polling works while a page is open.
- Review classification and provider ranking are demonstrations; synthetic review metrics do not predict real-world performance, and Malayalam sentiment is neutral when VADER cannot evaluate it.
- Automated tests use SQLite and do not validate MySQL-specific behavior or real SMTP, maps and browser permission prompts.

## Profile, location and booking tools

- Customer profiles support profile photos, saved addresses, favourites, recent providers, booking history and notifications. Providers can edit service details, pricing, hours, map point and portfolio; the editor shows profile completeness.

In-app notifications poll while a signed-in page is open. Browser notifications also work while the site is open after the user grants permission. True browser push after the site is closed is not configured; it can be added later with VAPID keys and the optional `pywebpush` package.
- Photo inputs accept PNG, JPG and WebP up to 5 MB per request. The browser resizes images to a maximum 1600-pixel edge before upload, and the server checks image signatures and assigns random names.
- Provider and customer profile editors use high-accuracy browser location with retry, show measured accuracy, ask for confirmation above 500 metres, and allow marker adjustment. Address lookup goes through a cached, throttled Nominatim endpoint. Saved coordinates are range-validated server-side.
- Arrival codes are generated from the customer booking page on the accepted booking date, sent by email, displayed once, and stored only as a hash. A provider must verify the code to start a job; completion is blocked until then. Five wrong attempts lock the code until the customer regenerates it.
- Live location is off until the provider explicitly consents. After the job starts, the provider can share a position from the bookings page; the customer's accepted booking page polls every 10 seconds. Sharing stops on completion.
- Accepted bookings support reschedule requests and the other party must approve a new time. Booking cards show status timelines, cancellation policy text and a printable receipt after completion.
- Admin reports are available at `/admin/reports`; the admin dashboard links to report handling and a database-count CSV export. Admin decisions are recorded in the audit log. Login and OTP endpoints have in-process rate limits and the app sets baseline security headers.
- The site has a remembered light/dark theme, accessible focus states, a service worker with an offline fallback, a web app manifest, an XML sitemap and custom 404/429/500 pages. Dynamic and account pages are never cached by the service worker.

### Manual checks in Chrome

Run the app, then use a regular Chrome window at `http://127.0.0.1:5000`.

1. **Provider approval:** Register a provider with complete profile details, verify the terminal/email OTP, and try logging in. It should say the account is waiting. Create an admin with the CLI command, approve the provider from the admin dashboard, then log in as the provider. Repeat with a rejected provider and confirm the rejection reason appears at login.
2. **Nearest search:** Open `/search`, choose a locality, select **Nearest first**, and switch the radius among 5, 10, and 25 km. Click **Use my location** and allow location access. In Chrome site controls, deny location and retry; the locality selector should remain usable and use saved locality coordinates. Cards should show distance when coordinates are available.
3. **Maps and privacy:** Open a provider profile signed out; the map should show the approximate area and hide the street address. Register/login as a customer and request a booking; the booking form still shows the approximate area. Have the provider accept it; the customer's bookings page then shows the exact map/address and a Google Maps directions link. In the provider profile editor, drag/click the marker, save, and confirm the coordinates changed.
4. **Email OTP:** Register a customer. In development without SMTP, read the OTP in the Flask terminal; with SMTP configured, check the inbox. Verify the email, try a wrong code five times, and confirm it locks until the resend cooldown. Codes expire after 10 minutes and resend becomes available after 60 seconds. Production without encrypted SMTP must fail closed and never print a code.
5. **Profiles and extras:** Edit the customer profile photo, location pin and saved addresses; favourite a provider and visit the dashboard to see recent profiles. As a provider, edit the profile, services, hours and gallery and check completeness. Submit a provider or review report as a customer, then resolve it and download CSV from the admin dashboard. Propose a new booking time from either booking page and accept it from the other account. Print a completed booking receipt.
6. **Arrival and live location:** Create an accepted booking for today (set weekly hours for today in the provider editor). On the customer bookings page generate the arrival code and confirm it appears once and is emailed or shown in the server terminal in development. Enter it as the provider; check that wrong attempts lock after five and customer regeneration resets it. Start sharing only after verifying the code, grant Chrome location permission, and watch the customer's accepted booking map update. Complete the booking and verify sharing stops.
7. **Responsive, theme and offline:** In Chrome DevTools set a 360 px viewport, navigate the main pages with Tab and Enter, and check visible focus indicators. Toggle dark mode and reload to confirm it is remembered. Visit `/sitemap.xml`, then use DevTools > Application to inspect the manifest and service worker. In DevTools > Network choose Offline and reload a page to see the offline fallback.

The browser Geolocation API requires permission. `localhost` is a secure context in Chrome; a deployed site must use HTTPS.

### Request now with two browser sessions

1. In Chrome, register and verify two provider accounts in the same category and nearby localities. Ask an admin to approve both. In each provider dashboard, switch live availability on and grant location permission; confirm the online indicator appears.
2. Open a second browser profile (or an Incognito window) and sign in as a customer. Create a **Request now**, choose a category/locality, adjust the approximate map pin if needed, and submit an exact address. Confirm the request page says it is searching and the provider pages show a request without exposing the customer's exact address.
3. In both provider sessions, enter a quote and arrival estimate and accept the request before the one-minute offer deadline. In the customer session, verify both offers, then choose one. Confirm one accepted booking is created, the chosen provider sees the exact address, and the other provider is marked not chosen.
4. Repeat once without accepting an offer: confirm the search radius expands at one and two minutes and the request expires after ten minutes. Use the cancel control to stop a request early.
5. Verify the provider online status goes stale after two minutes without heartbeats and that switching offline clears the live coordinate. Check the public map uses approximate points and only an accepted booking exposes an exact location.

### Marketplace and responsive checks

Use Chrome DevTools device emulation at **360, 390, 768, 1024 and 1366 px**. Check home, search/list and map, provider profile, request form/status, and customer/provider/admin dashboards. Switch light and dark mode; verify no page scrolls horizontally, controls remain reachable, and dashboard tables become readable cards on phone widths. Open the profile menu with keyboard and mouse, then test outside-click and Escape dismissal. Test district/locality filtering and the location-denied fallback. Use Lighthouse Accessibility and Performance audits on the home and search pages; record results on the machine where you run them.

## Main routes

- `/register/customer`, `/register/provider`, `/verify-email`, `/login`
- `/dashboard/customer`, `/dashboard/provider`, `/dashboard/admin`
- `/admin/providers`, `/admin/users`, `/admin/categories`, `/admin/reviews`
- `/search`, `/providers/<id>`, `/providers/<id>/book`
- `/account/bookings`, `/provider/bookings`, provider profile/services/availability pages

## Project layout

```text
app/
  auth.py                 Authentication, email verification, dashboards
  email_otp.py            SMTP and development-terminal OTP delivery
  main.py                 Public home, distance search and provider profiles
  map_data.py             Approximate/exact map privacy rules
  models/                 SQLAlchemy models
  providers.py            Provider profile, gallery, services and availability
  workflows.py            Enquiries, bookings and review workflows
  admin.py                Approval, account, category and review moderation
  static/css/             Responsive design system and marketplace styles
  static/js/              Geolocation, map and interactive UI behavior
scripts/
  init_db.py              Create tables and apply additive migrations
  migrate_additive.py     Repeatable, non-destructive schema migration command
  db_migrations.py        Migration helpers
schema.sql                MySQL schema for new installations
requirements.txt          Dependency constraints; pinned packages unchanged
```
