# Tolipage — Complete ready-to-deploy project

A Flask landing-page builder with per-customer Telegram bot connections, Telegram join-request tracking, verified member tracking, and optional Meta Conversions API events.

## Included

- Responsive Tolipage marketing site and pricing section
- Registration, login, customer dashboard and admin area
- Telegram, digital product, course, agency and blank page templates
- Visual page builder with section blocks, live preview and desktop/mobile preview
- Image URL and direct image upload (JPG, PNG, WEBP, GIF; max 3 MB)
- Publish/unpublish, public page, page views and click attribution
- Each customer connects their own Telegram bot and channel; no global shared customer bot
- Unique Telegram invite link per landing-page visit, created as a join-request link
- Immediate `Lead` Meta CAPI event when Telegram delivers `chat_join_request`, subject to consent and customer Pixel/CAPI setup
- Separate `CompleteRegistration` event only after Telegram confirms actual membership
- Deduplication for repeated Telegram webhook deliveries
- PostgreSQL/SQLite support and deferred database bootstrap to avoid Gunicorn import-time startup hangs

## Important feature boundaries

- Paid pricing is displayed as planned pricing; payment checkout and automatic plan limits are not enabled in this build. Do not accept subscription payments until billing is implemented and tested.
- A join request is not a verified member join. Dashboard metrics keep them separate.
- Meta events are sent only when the visitor has accepted optional tracking, the page has a Pixel ID, and the account has a Meta CAPI token.
- The customer must create their own bot with @BotFather, add it as a channel administrator, and grant permission to invite users.
- Each account currently connects one bot and one channel.

## Existing Tolipage Render service — safe update

If you are updating the existing `trackgrow/tolipage` GitHub repository and existing Render service:

1. Back up the Render PostgreSQL database before deploying.
2. Keep the existing Render environment variables and database. **Do not change `DATABASE_URL`, `SECRET_KEY`, or `TOKEN_ENCRYPTION_KEY`.** Changing the encryption key can make already-saved customer bot tokens and Meta tokens unreadable.
3. Replace the repository files with the contents of this project folder. Keep the folder structure exactly as shown (`app.py`, `templates/`, `static/`, `requirements.txt`). Do not upload the outer ZIP as `app.py`.
4. Ensure Render build command is `pip install -r requirements.txt` and start command is `gunicorn app:app`. Health check path: `/health`.
5. Commit the complete file set together and wait for Render to show **Live**. The app creates/migrates tables on the first data-backed request after Gunicorn has bound the port.
6. Open the dashboard and then `/telegram/connect`. Each customer must reconnect their own bot once after this update so Telegram registers `chat_join_request` in the webhook. Webhook setup preserves queued Telegram updates (`drop_pending_updates=false`), but reconnect during a quiet period is still recommended so the webhook transition can be monitored.
7. Test using a private test channel and a test Meta Pixel/Test Events code before running ads.

## Fresh Render setup

For a brand-new deployment, you can use the included `render.yaml` Blueprint. Supply `ADMIN_EMAIL`, `ADMIN_PASSWORD`, and `TOKEN_ENCRYPTION_KEY` when prompted. For a fresh encryption key, generate one locally with:

```bash
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

Store the generated key securely. Never commit it to GitHub or paste it into chat.

## Connect a customer's Telegram bot

1. Customer creates a bot in Telegram using `@BotFather`.
2. Customer adds that bot as an administrator to their channel and allows it to invite users.
3. Customer signs in to Tolipage and opens **Connect Telegram**.
4. Customer enters their own bot token and channel ID in the secure form. Never share these credentials in chat or support messages.
5. Tolipage verifies the bot/channel, encrypts credentials at rest, and registers a per-customer webhook.

## Meta setup

1. Add the customer's Meta Pixel ID in the page editor.
2. Add that customer's Meta Conversions API access token in Telegram connection settings.
3. The visitor must accept optional tracking on the public page.
4. When a visitor submits a Telegram join request through a Tolipage invite link, Tolipage records one request and sends a `Lead` event. Later approval/rejection does not change that request event.
5. A separate `CompleteRegistration` event is sent only after Telegram reports a new member transition.

## Local run

- Python 3.11+
- `pip install -r requirements.txt`
- Set `SECRET_KEY`, `TOKEN_ENCRYPTION_KEY`, and optionally `ADMIN_EMAIL` / `ADMIN_PASSWORD`.
- Run `python app.py`, then open `http://127.0.0.1:5000`.

## Security and production notes

Use HTTPS, strong secrets, PostgreSQL backups, and a secure admin password. Never commit `.env`, credentials, bot tokens, or customer data. Review privacy notices and cookie consent language with a qualified adviser before public commercial use. Add billing, email verification, password reset, rate limiting, audit logging and object storage before scaling beyond an MVP.
