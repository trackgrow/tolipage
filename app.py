import os
import re
import secrets
from datetime import datetime, timezone
from io import BytesIO
from urllib.parse import urlparse

import requests
from flask import Flask, abort, flash, redirect, render_template, request, url_for, jsonify, send_file, make_response, session
from flask_login import (
    LoginManager, UserMixin, current_user, login_required, login_user, logout_user
)
from flask_sqlalchemy import SQLAlchemy
from flask_wtf.csrf import CSRFProtect
from werkzeug.security import check_password_hash, generate_password_hash
from werkzeug.utils import secure_filename

app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY", "change-this-before-deploying")
database_url = os.environ.get("DATABASE_URL", "sqlite:///tolipage.db")
if database_url.startswith("postgres://"):
    database_url = database_url.replace("postgres://", "postgresql+psycopg://", 1)
elif database_url.startswith("postgresql://") and "+psycopg" not in database_url:
    database_url = database_url.replace("postgresql://", "postgresql+psycopg://", 1)

app.config.update(
    SQLALCHEMY_DATABASE_URI=database_url,
    SQLALCHEMY_TRACK_MODIFICATIONS=False,
    MAX_CONTENT_LENGTH=5 * 1024 * 1024,
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=os.environ.get("COOKIE_SECURE", "false").lower() == "true",
)
db = SQLAlchemy(app)
csrf = CSRFProtect(app)
login_manager = LoginManager(app)
login_manager.login_view = "login"
login_manager.login_message = "Please log in to continue."

def utcnow():
    return datetime.now(timezone.utc)

class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    email = db.Column(db.String(180), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(20), default="user", nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow)
    pages = db.relationship("Page", backref="owner", lazy=True, cascade="all, delete-orphan")

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)

class Page(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False, index=True)
    title = db.Column(db.String(120), nullable=False)
    slug = db.Column(db.String(100), unique=True, nullable=False, index=True)
    template = db.Column(db.String(30), default="telegram")
    headline = db.Column(db.String(180), default="Join our community")
    description = db.Column(db.Text, default="Get updates, insights and useful resources.")
    button_text = db.Column(db.String(60), default="Join Telegram")
    button_url = db.Column(db.String(500), default="")
    background = db.Column(db.String(20), default="#101827")
    accent = db.Column(db.String(20), default="#6d5dfc")
    image_url = db.Column(db.String(1000), default="")
    pixel_id = db.Column(db.String(40), default="")
    sections_json = db.Column(db.Text, default="[]", nullable=False)
    status = db.Column(db.String(20), default="draft")
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow)
    published_at = db.Column(db.DateTime(timezone=True), nullable=True)

class UploadedAsset(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    page_id = db.Column(db.Integer, db.ForeignKey("page.id"), nullable=False, index=True)
    filename = db.Column(db.String(180), nullable=False)
    content_type = db.Column(db.String(40), nullable=False)
    data = db.Column(db.LargeBinary, nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow)

class PageView(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    page_id = db.Column(db.Integer, db.ForeignKey("page.id"), nullable=False, index=True)
    source = db.Column(db.String(100), default="direct")
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow)

class PageClick(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    page_id = db.Column(db.Integer, db.ForeignKey("page.id"), nullable=False, index=True)
    source = db.Column(db.String(100), default="direct")
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow)

class TelegramInvite(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    page_id = db.Column(db.Integer, db.ForeignKey("page.id"), nullable=False, index=True)
    invite_url = db.Column(db.String(1000), unique=True, nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow)
    source = db.Column(db.String(100), default="direct")
    fbc = db.Column(db.String(500), default="")
    fbp = db.Column(db.String(500), default="")
    client_ip = db.Column(db.String(80), default="")
    user_agent = db.Column(db.String(1000), default="")
    event_source_url = db.Column(db.String(1500), default="")
    consented = db.Column(db.Boolean, default=False, nullable=False)
    event_id = db.Column(db.String(80), unique=True, nullable=True)

class JoinEvent(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    page_id = db.Column(db.Integer, db.ForeignKey("page.id"), nullable=False, index=True)
    telegram_user_id = db.Column(db.String(80), nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow)
    invite_id = db.Column(db.Integer, db.ForeignKey("telegram_invite.id"), nullable=True)
    event_id = db.Column(db.String(80), unique=True, nullable=True)
    meta_status = db.Column(db.String(30), default="not_sent")
    meta_response = db.Column(db.Text, default="")

@login_manager.user_loader
def load_user(user_id):
    return db.session.get(User, int(user_id))

@app.context_processor
def inject_globals():
    from flask_wtf.csrf import generate_csrf
    return {"csrf_token": generate_csrf, "now_year": datetime.now().year}

def safe_next_url(target):
    if not target:
        return None
    host = urlparse(request.host_url)
    test = urlparse(target)
    if test.scheme in ("http", "https") and host.netloc == test.netloc:
        return target
    return None

def slugify(value):
    value = re.sub(r"[^a-zA-Z0-9-]+", "-", value.strip().lower()).strip("-")
    return value[:70] or secrets.token_hex(4)

def unique_slug(value):
    base = slugify(value)
    candidate = base
    while Page.query.filter_by(slug=candidate).first():
        candidate = f"{base}-{secrets.token_hex(2)}"
    return candidate

def page_stats(page):
    views = PageView.query.filter_by(page_id=page.id).count()
    clicks = PageClick.query.filter_by(page_id=page.id).count()
    joins = JoinEvent.query.filter_by(page_id=page.id).count()
    return {"views": views, "clicks": clicks, "joins": joins,
            "rate": round((joins / views) * 100, 1) if views else 0}

def owned_page(slug):
    page = Page.query.filter_by(slug=slug, user_id=current_user.id).first_or_404()
    return page

@app.get("/")
def home():
    return render_template("home.html")

@app.route("/register", methods=["GET", "POST"])
def register():
    if current_user.is_authenticated:
        return redirect(url_for("dashboard"))
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        if not name or len(name) > 100 or not email or len(password) < 8:
            flash("Enter your name, a valid email and a password of at least 8 characters.", "error")
        elif User.query.filter_by(email=email).first():
            flash("An account with this email already exists.", "error")
        else:
            user = User(name=name, email=email)
            user.set_password(password)
            db.session.add(user)
            db.session.commit()
            login_user(user)
            flash("Your Tolipage account is ready.", "success")
            return redirect(url_for("dashboard"))
    return render_template("auth.html", mode="register")

@app.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("dashboard"))
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        user = User.query.filter_by(email=email).first()
        if user and user.check_password(password):
            login_user(user)
            return redirect(safe_next_url(request.args.get("next")) or url_for("dashboard"))
        flash("Email or password is incorrect.", "error")
    return render_template("auth.html", mode="login")

@app.post("/logout")
@login_required
def logout():
    logout_user()
    flash("You have been logged out.", "success")
    return redirect(url_for("home"))

@app.get("/dashboard")
@login_required
def dashboard():
    pages = Page.query.filter_by(user_id=current_user.id).order_by(Page.created_at.desc()).all()
    totals = {"views": 0, "clicks": 0, "joins": 0}
    for page in pages:
        page.metrics = page_stats(page)
        for key in totals:
            totals[key] += page.metrics[key]
    totals["rate"] = round(totals["joins"] / totals["views"] * 100, 1) if totals["views"] else 0
    return render_template("dashboard.html", pages=pages, totals=totals)

@app.route("/pages/new", methods=["GET", "POST"])
@login_required
def new_page():
    if request.method == "POST":
        title = request.form.get("title", "My new page").strip()[:120] or "My new page"
        template = request.form.get("template", "telegram")
        if template not in ("telegram", "digital", "course", "agency", "blank"):
            template = "telegram"
        page = Page(
            user_id=current_user.id, title=title, slug=unique_slug(title),
            template=template,
            headline="Join our Telegram community" if template == "telegram" else f"Welcome to {title}",
            description="Get updates, insights and useful resources. Join our community today.",
        )
        db.session.add(page)
        db.session.commit()
        flash("Page created. Customize it in the editor.", "success")
        return redirect(url_for("edit_page", slug=page.slug))
    return render_template("new_page.html")

@app.route("/editor/<slug>", methods=["GET", "POST"])
@login_required
def edit_page(slug):
    page = owned_page(slug)
    if request.method == "POST":
        page.title = request.form.get("title", page.title).strip()[:120] or page.title
        page.headline = request.form.get("headline", page.headline).strip()[:180]
        page.description = request.form.get("description", page.description).strip()[:3000]
        page.button_text = request.form.get("button_text", page.button_text).strip()[:60] or "Continue"
        page.button_url = request.form.get("button_url", "").strip()[:500]
        page.background = request.form.get("background", "#101827")
        page.accent = request.form.get("accent", "#6d5dfc")
        page.image_url = request.form.get("image_url", "").strip()[:1000]
        page.pixel_id = request.form.get("pixel_id", "").strip()[:40]
        raw_sections = request.form.get("sections_json", "[]")
        try:
            import json
            parsed_sections = json.loads(raw_sections)
            if not isinstance(parsed_sections, list) or len(parsed_sections) > 20:
                raise ValueError("Invalid sections")
            clean_sections = []
            allowed_types = {"text", "feature", "testimonial", "cta"}
            for item in parsed_sections:
                if not isinstance(item, dict) or item.get("type") not in allowed_types:
                    continue
                clean_sections.append({
                    "type": item["type"],
                    "title": str(item.get("title", ""))[:160],
                    "body": str(item.get("body", ""))[:1500],
                    "button_text": str(item.get("button_text", ""))[:60],
                    "image_url": str(item.get("image_url", ""))[:1000],
                })
            page.sections_json = json.dumps(clean_sections, ensure_ascii=False)
        except (ValueError, TypeError):
            flash("Sections data was not valid. Please check the section editor.", "error")
            return render_template("editor.html", page=page)
        if page.button_url and not page.button_url.startswith(("https://", "http://")):
            flash("Button destination must start with https:// or http://.", "error")
        else:
            db.session.commit()
            flash("Your changes have been saved.", "success")
            return redirect(url_for("edit_page", slug=page.slug))
    import json
    try:
        page.sections = json.loads(page.sections_json or "[]")
    except (ValueError, TypeError):
        page.sections = []
    return render_template("editor.html", page=page)

@app.post("/pages/<slug>/upload-image")
@login_required
def upload_page_image(slug):
    page = owned_page(slug)
    uploaded = request.files.get("image")
    if not uploaded or not uploaded.filename:
        return jsonify(error="Choose an image first."), 400
    allowed = {"image/jpeg", "image/png", "image/webp", "image/gif"}
    content_type = (uploaded.mimetype or "").lower()
    if content_type not in allowed:
        return jsonify(error="Use JPG, PNG, WEBP or GIF image."), 400
    data = uploaded.read(3 * 1024 * 1024 + 1)
    if not data or len(data) > 3 * 1024 * 1024:
        return jsonify(error="Image must be smaller than 3 MB."), 400
    asset = UploadedAsset(page_id=page.id, filename=secure_filename(uploaded.filename)[:180] or "image", content_type=content_type, data=data)
    db.session.add(asset)
    db.session.commit()
    return jsonify(url=url_for("page_asset", asset_id=asset.id), filename=asset.filename)

@app.get("/media/<int:asset_id>")
def page_asset(asset_id):
    asset = db.session.get(UploadedAsset, asset_id)
    if not asset:
        abort(404)
    return send_file(BytesIO(asset.data), mimetype=asset.content_type, download_name=asset.filename, max_age=86400)

@app.post("/pages/<slug>/publish")
@login_required
def publish_page(slug):
    page = owned_page(slug)
    page.status = "published"
    page.published_at = utcnow()
    db.session.commit()
    flash("Your page is live.", "success")
    return redirect(url_for("edit_page", slug=page.slug))

@app.post("/pages/<slug>/unpublish")
@login_required
def unpublish_page(slug):
    page = owned_page(slug)
    page.status = "draft"
    db.session.commit()
    flash("Page moved back to draft.", "success")
    return redirect(url_for("edit_page", slug=page.slug))

@app.post("/pages/<slug>/delete")
@login_required
def delete_page(slug):
    page = owned_page(slug)
    PageView.query.filter_by(page_id=page.id).delete()
    PageClick.query.filter_by(page_id=page.id).delete()
    TelegramInvite.query.filter_by(page_id=page.id).delete()
    JoinEvent.query.filter_by(page_id=page.id).delete()
    db.session.delete(page)
    db.session.commit()
    flash("Page deleted.", "success")
    return redirect(url_for("dashboard"))

@app.get("/p/<slug>")
def public_page(slug):
    page = Page.query.filter_by(slug=slug, status="published").first_or_404()
    source = request.args.get("utm_source") or request.args.get("src") or "direct"
    source = re.sub(r"[^a-zA-Z0-9_.-]", "", source)[:100] or "direct"
    db.session.add(PageView(page_id=page.id, source=source))
    db.session.commit()
    # Keep only campaign identifiers in the signed session; ad cookies are read only after consent.
    session["tp_attribution"] = {
        "source": source,
        "event_source_url": request.url[:1500],
        "fbclid": request.args.get("fbclid", "")[:500],
        "utm_campaign": request.args.get("utm_campaign", "")[:250],
        "utm_medium": request.args.get("utm_medium", "")[:250],
        "utm_content": request.args.get("utm_content", "")[:250],
    }
    import json
    try:
        page.sections = json.loads(page.sections_json or "[]")
    except (ValueError, TypeError):
        page.sections = []
    return render_template("public_page.html", page=page)

@app.post("/tracking-consent")
def tracking_consent():
    consent = request.form.get("consent") == "yes"
    response = make_response(redirect(request.referrer or url_for("home")))
    response.set_cookie("tp_tracking_consent", "yes" if consent else "no", max_age=60*60*24*180, httponly=True, secure=request.is_secure, samesite="Lax")
    return response

@app.get("/go/<slug>")
def page_click(slug):
    # Legacy click route; it is not counted as a verified Telegram join.
    page = Page.query.filter_by(slug=slug, status="published").first_or_404()
    source = request.args.get("utm_source") or request.args.get("src") or "direct"
    source = re.sub(r"[^a-zA-Z0-9_.-]", "", source)[:100] or "direct"
    db.session.add(PageClick(page_id=page.id, source=source))
    db.session.commit()
    destination = page.button_url or os.environ.get("DEFAULT_TELEGRAM_URL", "")
    if not destination:
        abort(404, description="This page owner has not configured a destination link yet.")
    return redirect(destination)

@app.get("/join/<slug>")
def telegram_join(slug):
    page = Page.query.filter_by(slug=slug, status="published").first_or_404()
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    channel_id = os.environ.get("TELEGRAM_CHANNEL_ID", "").strip()
    if not token or not channel_id:
        abort(503, description="Telegram tracking is not configured. Please contact the page owner.")
    api = f"https://api.telegram.org/bot{token}/createChatInviteLink"
    try:
        response = requests.post(api, json={"chat_id": channel_id, "member_limit": 1,
            "name": f"tp-{page.slug}-{secrets.token_hex(4)}"}, timeout=15)
        data = response.json()
        if not response.ok or not data.get("ok"):
            app.logger.error("Telegram invite creation failed: %s", data)
            abort(502, description="Telegram could not create a tracked invite link. Please try again later.")
        invite_url = data["result"]["invite_link"]
        consented = request.cookies.get("tp_tracking_consent") == "yes"
        attr = session.get("tp_attribution", {})
        fbclid = attr.get("fbclid", "") if consented else ""
        fbc = request.cookies.get("_fbc", "") if consented else ""
        if not fbc and fbclid:
            fbc = f"fb.1.{int(datetime.now().timestamp()*1000)}.{fbclid}"
        invite = TelegramInvite(page_id=page.id, invite_url=invite_url,
            source=attr.get("source", "direct"), fbc=fbc[:500],
            fbp=(request.cookies.get("_fbp", "") if consented else "")[:500],
            client_ip=(request.headers.get("X-Forwarded-For", request.remote_addr or "").split(",")[0].strip() if consented else "")[:80],
            user_agent=(request.headers.get("User-Agent", "") if consented else "")[:1000],
            event_source_url=attr.get("event_source_url", request.url)[:1500],
            consented=consented, event_id=secrets.token_hex(16))
        db.session.add(invite)
        db.session.add(PageClick(page_id=page.id, source="telegram_join"))
        db.session.commit()
        return redirect(invite_url)
    except requests.RequestException:
        app.logger.exception("Telegram API request failed")
        abort(502, description="Could not contact Telegram. Please try again later.")

@app.post("/telegram/webhook")
@csrf.exempt
def telegram_webhook():
    secret = os.environ.get("TELEGRAM_WEBHOOK_SECRET", "")
    if not secret or request.headers.get("X-Telegram-Bot-Api-Secret-Token") != secret:
        abort(403)
    payload = request.get_json(silent=True) or {}
    update = payload.get("chat_member")
    if not update:
        return {"ok": True, "ignored": True}
    expected_chat = str(os.environ.get("TELEGRAM_CHANNEL_ID", ""))
    if str((update.get("chat") or {}).get("id", "")) != expected_chat:
        return {"ok": True, "ignored": True}
    old_member = update.get("old_chat_member") or {}
    new_member = update.get("new_chat_member") or {}
    old_status = old_member.get("status", "left")
    new_status = new_member.get("status", "left")
    is_member = new_status in ("member", "administrator", "creator") or (new_status == "restricted" and bool(new_member.get("is_member")))
    was_member = old_status in ("member", "administrator", "creator") or (old_status == "restricted" and bool(old_member.get("is_member")))
    user = new_member.get("user") or {}
    user_id = user.get("id")
    if not is_member or was_member or not user_id or user.get("is_bot"):
        return {"ok": True, "ignored": True}
    invite_url = (update.get("invite_link") or {}).get("invite_link")
    invite = TelegramInvite.query.filter_by(invite_url=invite_url).first() if invite_url else None
    if not invite:
        return {"ok": True, "unattributed": True}
    existing = JoinEvent.query.filter_by(invite_id=invite.id, telegram_user_id=str(user_id)).first()
    if existing:
        if existing.meta_status == "failed":
            send_meta_join(existing, invite)
        return {"ok": True, "duplicate": True}
    event = JoinEvent(page_id=invite.page_id, telegram_user_id=str(user_id), invite_id=invite.id,
        event_id=invite.event_id, meta_status="pending" if invite.consented else "not_sent")
    db.session.add(event)
    db.session.commit()
    if invite.consented:
        send_meta_join(event, invite)
    return {"ok": True, "verified_join": True}

def send_meta_join(event, invite):
    pixel_id = (db.session.get(Page, event.page_id).pixel_id or "").strip()
    access_token = os.environ.get("META_ACCESS_TOKEN", "").strip()
    if not pixel_id or not access_token:
        event.meta_status = "not_configured"
        db.session.commit()
        return
    user_data = {}
    if invite.fbc: user_data["fbc"] = invite.fbc
    if invite.fbp: user_data["fbp"] = invite.fbp
    if invite.client_ip: user_data["client_ip_address"] = invite.client_ip
    if invite.user_agent: user_data["client_user_agent"] = invite.user_agent
    body = {"data": [{"event_name": "CompleteRegistration", "event_time": int(datetime.now(timezone.utc).timestamp()),
        "event_id": event.event_id or secrets.token_hex(16), "action_source": "website",
        "event_source_url": invite.event_source_url or "https://tolipage.onrender.com/", "user_data": user_data,
        "custom_data": {"content_name": "Verified Telegram channel join", "content_category": "telegram_join"}}]}
    test_code = os.environ.get("META_TEST_EVENT_CODE", "").strip()
    if test_code: body["test_event_code"] = test_code
    version = os.environ.get("META_API_VERSION", "v25.0")
    try:
        r = requests.post(f"https://graph.facebook.com/{version}/{pixel_id}/events",
            params={"access_token": access_token}, json=body, timeout=15)
        event.meta_response = r.text[:3000]
        event.meta_status = "sent" if r.ok and r.json().get("events_received", 0) > 0 else "failed"
    except (requests.RequestException, ValueError):
        app.logger.exception("Meta CAPI event delivery failed")
        event.meta_status = "failed"
    db.session.commit()

@app.get("/analytics")
@login_required
def analytics():
    pages = Page.query.filter_by(user_id=current_user.id).all()
    rows = []
    for page in pages:
        rows.append({"page": page, **page_stats(page)})
    return render_template("analytics.html", rows=rows)

@app.get("/admin")
@login_required
def admin():
    if current_user.role != "admin":
        abort(403)
    users = User.query.order_by(User.created_at.desc()).all()
    pages = Page.query.order_by(Page.created_at.desc()).all()
    return render_template("admin.html", users=users, pages=pages)

@app.post("/admin/users/<int:user_id>/role")
@login_required
def admin_role(user_id):
    if current_user.role != "admin":
        abort(403)
    user = db.session.get(User, user_id) or abort(404)
    if user.id != current_user.id:
        user.role = "admin" if request.form.get("role") == "admin" else "user"
        db.session.commit()
    return redirect(url_for("admin"))

@app.get("/health")
def health():
    try:
        db.session.execute(db.text("SELECT 1"))
        return {"status": "ok", "database": "connected"}
    except Exception:
        app.logger.exception("Health check failed")
        return {"status": "error", "database": "unavailable"}, 503

@app.errorhandler(403)
def forbidden(_):
    return render_template("error.html", code=403, message="You do not have permission to view this page."), 403

@app.errorhandler(404)
def not_found(_):
    return render_template("error.html", code=404, message="The page you requested could not be found."), 404

def bootstrap():
    with app.app_context():
        db.create_all()
        # Safe additive migration for databases created before the visual section editor.
        from sqlalchemy import inspect
        inspector = inspect(db.engine)
        migrations = {
            "page": {"sections_json": "TEXT NOT NULL DEFAULT '[]'"},
            "telegram_invite": {
                "source": "VARCHAR(100) DEFAULT 'direct'", "fbc": "VARCHAR(500) DEFAULT ''",
                "fbp": "VARCHAR(500) DEFAULT ''", "client_ip": "VARCHAR(80) DEFAULT ''",
                "user_agent": "VARCHAR(1000) DEFAULT ''", "event_source_url": "VARCHAR(1500) DEFAULT ''",
                "consented": "BOOLEAN NOT NULL DEFAULT FALSE", "event_id": "VARCHAR(80)"},
            "join_event": {"invite_id": "INTEGER", "event_id": "VARCHAR(80)",
                "meta_status": "VARCHAR(30) DEFAULT 'not_sent'", "meta_response": "TEXT DEFAULT ''"},
        }
        with db.engine.begin() as connection:
            for table, additions in migrations.items():
                if table not in inspector.get_table_names():
                    continue
                existing_columns = {column["name"] for column in inspect(db.engine).get_columns(table)}
                for column, definition in additions.items():
                    if column not in existing_columns:
                        connection.execute(db.text(f"ALTER TABLE {table} ADD COLUMN {column} {definition}"))
        admin_email = os.environ.get("ADMIN_EMAIL", "").strip().lower()
        admin_password = os.environ.get("ADMIN_PASSWORD", "")
        if admin_email and admin_password and not User.query.filter_by(email=admin_email).first():
            admin_user = User(name="Tolipage Admin", email=admin_email, role="admin")
            admin_user.set_password(admin_password)
            db.session.add(admin_user)
            db.session.commit()
        # Register Telegram webhook automatically on Render after deploy.
        bot_token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
        webhook_secret = os.environ.get("TELEGRAM_WEBHOOK_SECRET", "").strip()
        base_url = os.environ.get("RENDER_EXTERNAL_URL", "").rstrip("/")
        if bot_token and webhook_secret and base_url:
            try:
                wh = requests.post(f"https://api.telegram.org/bot{bot_token}/setWebhook", json={
                    "url": base_url + "/telegram/webhook", "allowed_updates": ["chat_member"],
                    "secret_token": webhook_secret}, timeout=12)
                if not wh.ok or not wh.json().get("ok"):
                    app.logger.error("Telegram webhook registration failed: %s", wh.text[:1000])
                else:
                    app.logger.info("Telegram webhook registered successfully")
            except requests.RequestException:
                app.logger.exception("Telegram webhook registration request failed")

bootstrap()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)), debug=False)
