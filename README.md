# NAPS Student Living — redesigned capstone
Original design inspired by https://www.sydney.edu.au/study/accommodation.html: editorial split hero, warm red-orange/charcoal/white palette, accommodation categories, application and support sections. The residence image is an original illustration, not a real NAPS property.

## Start on macOS (new folder)
Stop the old Flask server with Control+C. Extract the entire ZIP, and open NAPS_Redesign in VS Code. Do not move individual files or open HTML directly.

```
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cp .env.example .env
```
If you already have a configured `.env` in your old project, copy it instead of creating a blank one. Set ADMIN_EMAIL, ADMIN_PASSWORD (12+ characters) and FLASK_SECRET_KEY. Generate a random secret with `python -c "import secrets; print(secrets.token_hex(32))"`. Do not share `.env`.

```
python3 app.py
```
Open http://127.0.0.1:8000/ in Chrome. The database is created automatically. The initial admin is created on startup when credentials are valid. Existing admin passwords are not overwritten. If you want to keep previous records, copy your old `naps.db` into this folder before first launch, after backing it up. Use the same admin credentials as the existing database.

## Separate pages
- `/` public accommodation homepage
- `/student/login` student sign-in
- `/student/register` student registration
- `/student/dashboard` student dashboard (student role required)
- `/admin/login` administrator/staff sign-in (no public admin registration)
- `/admin/dashboard` staff dashboard (admin/staff role required)

Admin setup: sign in at `/admin/login`, add approved accommodation with prices and capacity, then open T1/T2/T3 and set each limit in Trimester rules. Student setup: register a different email, sign in, choose an available place and reserve. The hold lasts 15 minutes. Test payment requires Stripe test credentials; no real money is collected.

## Source files
- templates/base.html: shared header, navigation, footer and asset paths
- templates/index.html: public home page
- templates/auth.html: three separate account routes using shared form markup
- templates/dashboard.html: protected student and admin dashboard layout
- static/css/style.css: original responsive design
- static/css/bootstrap-custom.css: Bootstrap overrides (Bootstrap CDN requires internet)
- static/js/app.js: client-side page actions and API requests
- static/images/residence.svg: original bundled architectural illustration
- app.py: Python Flask backend, role checks, booking logic and API connections
- schema.sql: SQLite schema

## Integrations and limitations
Configure GOOGLE_MAPS_KEY (restrict browser key), OPENWEATHER_KEY, RESEND_API_KEY, EMAIL_FROM, DEMO_EMAIL_TO, STRIPE_SECRET_KEY (sk_test_ only) in `.env`. Maps has a link fallback. Weather shows Sydney. Email is manually triggered to a configured test recipient after a confirmed booking. Payment verification is via Stripe test checkout return; production webhook, payment expiry reconciliation and idempotency still require work. No invented accommodation inventory is included; use approved room details or clearly labelled test records. No enrolment verification, password reset or live payment. Bookings are trimester-wide. This is a functional development build, not an authorised production NAPS service. Do not use real student data until policy, privacy and security review, testing and deployment are complete.

## Checks
Python and JavaScript syntax, six Jinja template renders, local asset paths, SVG and SQL schema checked in authoring environment. Flask could not be installed there. Run `python test_project.py` on your Mac after dependency installation for route, login, role, asset and reservation checks using an isolated temporary database. This does not test real API providers, browser appearance or concurrent booking.
CONTRIBUTOR: SURAJ THAPA