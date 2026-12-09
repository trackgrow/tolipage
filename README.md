# Tolipage — ready-to-deploy starter

Tolipage is a fresh Flask SaaS MVP for building and publishing landing pages, viewing page analytics, and optionally tracking Telegram joins through unique invite links.

## Included

- Public marketing website
- Email/password registration and login
- User dashboard
- Create and edit landing pages
- Publish/unpublish and public page URLs
- Page view and CTA click analytics with UTM source capture
- Optional Telegram bot integration using one-use invite links
- Telegram membership webhook
- Admin dashboard and user role management
- SQLite local database; PostgreSQL support through `DATABASE_URL`
- Render deployment files and health check

## Important scope notes

This is a working MVP foundation, not a finished enterprise platform. The visual editor currently uses a simple settings panel with live preview, not a full drag-and-drop block editor. Image URL input is included; direct file uploads, custom domains, payment subscriptions, wallet, Meta Conversions API, team accounts, and password reset/email verification are not included yet. The UI does not claim those features are active.

Telegram tracking requires the bot to be an administrator in the target channel with permission to create invite links, and Telegram webhook updates must include `chat_member`. The bot can only attribute joins that use Tolipage-generated invite links. Test with a private test channel before using with customers.

## Run locally

1. Install Python 3.11 or newer.
2. Unzip this project and open a terminal in the `tolipage` folder.
3. Create a virtual environment:
   - Windows: `py -m venv .venv` then `.venv\\Scripts\\activate`
   - macOS/Linux: `python3 -m venv .venv` then `source .venv/bin/activate`
4. Install dependencies: `pip install -r requirements.txt`
5. Copy `.env.example` to `.env` and set a long random `SECRET_KEY`.
6. Export the variables from `.env` in your terminal (or use a local environment loader of your choice).
7. Run: `python app.py`
8. Open `http://127.0.0.1:5000`.

For a quick local test without a `.env` loader, set environment variables in the terminal before running the app. The app defaults to SQLite.

## Deploy on Render

1. Create a new GitHub repository named `tolipage`.
2. Upload the contents of this folder to the repository root (not the outer zip folder).
3. In Render, choose **New + → Blueprint** and connect the repository.
4. Render reads `render.yaml`. Enter `ADMIN_EMAIL` and `ADMIN_PASSWORD` when prompted.
5. Deploy. Open the generated `https://...onrender.com` URL.
6. Sign in using the admin email and password you supplied.

The Render blueprint provisions a PostgreSQL database. If you deploy manually instead, set:
- Build command: `pip install -r requirements.txt`
- Start command: `gunicorn app:app`
- Health check path: `/health`
- `SECRET_KEY`: long random secret
- `DATABASE_URL`: PostgreSQL connection string
- `COOKIE_SECURE=true`
- `ADMIN_EMAIL` and `ADMIN_PASSWORD`

**Never commit `.env`, bot tokens, database credentials, or real customer data to GitHub.** If a secret is exposed, rotate it immediately.

## Configure Telegram join tracking

1. Create a Telegram bot with BotFather and copy its token.
2. Add the bot as an administrator to your private Telegram channel. Give it permission to invite users.
3. Set `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHANNEL_ID` (normally starts with `-100`), and a long random `TELEGRAM_WEBHOOK_SECRET` in Render environment variables.
4. Set the webhook from a terminal (replace values):
   ```bash
   curl -X POST "https://api.telegram.org/botYOUR_BOT_TOKEN/setWebhook" \
     -d "url=https://YOUR-APP.onrender.com/telegram/webhook" \
     -d "secret_token=YOUR_WEBHOOK_SECRET" \
     -d 'allowed_updates=["chat_member"]'
   ```
5. Create a published Tolipage page. Set its button URL to a fallback destination if desired. For tracking, set the button link in the public page to `/join/your-page-slug` (the app's page CTA can be configured to this URL using the absolute app URL).
6. Test using a second Telegram account. Confirm the join is recorded in Analytics.

The current MVP uses one `TELEGRAM_CHANNEL_ID` for all Telegram pages. A multi-channel-per-customer connection flow is a future feature.

## Routes

- `/` marketing site
- `/register`, `/login`
- `/dashboard`
- `/pages/new`
- `/editor/<slug>`
- `/p/<slug>` public published page
- `/go/<slug>` click tracking then redirect to configured destination
- `/join/<slug>` create one-time Telegram invite and redirect
- `/analytics`
- `/admin` admin-only
- `/health`

## Production checklist

- Use a strong `SECRET_KEY` and strong admin password.
- Use PostgreSQL with automated backups.
- Configure HTTPS and `COOKIE_SECURE=true`.
- Configure Telegram webhook secret and test channel membership events.
- Add rate limiting, email verification, password reset, billing, file storage, privacy policy review, and audit logging before onboarding paying customers.
- Review applicable privacy, consumer, tax, and data-protection obligations in your operating regions.


## Visual editor upgrade
This release adds editable content sections (text, feature, testimonial, and CTA) with live preview. Existing page records are preserved: startup performs an additive `sections_json` column migration if needed. The editor allows up to 20 sections per page.
