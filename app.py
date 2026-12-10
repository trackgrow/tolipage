import os
import re
import secrets
from datetime import datetime, timezone
from io import BytesIO
from urllib.parse import urlparse

import requests
from flask import Flask, abort, flash, redirect, render_template, request, url_for, jsonify, send_file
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

class JoinEvent(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    page_id = db.Column(db.Integer, db.ForeignKey("page.id"), nullable=False, index=True)
    telegram_user_id = db.Column(db.String(80), nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow)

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
    import json
    try:
        page.sections = json.loads(page.sections_json or "[]")
    except (ValueError, TypeError):
        page.sections = []
    return render_template("public_page.html", page=page)

@app.get("/go/<slug>")
def page_click(slug):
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
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "")
    channel_id = os.environ.get("TELEGRAM_CHANNEL_ID", "")
    if not token or not channel_id:
        if page.button_url:
            return redirect(page.button_url)
        abort(503, description="Telegram tracking has not been configured yet.")
    api = f"https://api.telegram.org/bot{token}/createChatInviteLink"
    try:
        response = requests.post(api, json={
            "chat_id": channel_id,
            "member_limit": 1,
            "name": f"tolipage-{page.slug}-{int(datetime.now().timestamp())}"
        }, timeout=12)
        data = response.json()
        if not response.ok or not data.get("ok"):
            app.logger.warning("Telegram invite creation failed: %s", data)
            if page.button_url:
                return redirect(page.button_url)
            abort(502, description="Could not create a Telegram invite link.")
        invite_url = data["result"]["invite_link"]
        db.session.add(TelegramInvite(page_id=page.id, invite_url=invite_url))
        db.session.commit()
        db.session.add(PageClick(page_id=page.id, source="telegram_join"))
        db.session.commit()
        return redirect(invite_url)
    except requests.RequestException:
        app.logger.exception("Telegram API request failed")
        if page.button_url:
            return redirect(page.button_url)
        abort(502)

@app.post("/telegram/webhook")
@csrf.exempt
def telegram_webhook():
    secret = os.environ.get("TELEGRAM_WEBHOOK_SECRET", "")
    if secret and request.headers.get("X-Telegram-Bot-Api-Secret-Token") != secret:
        abort(403)
    payload = request.get_json(silent=True) or {}
    update = payload.get("chat_member") or payload.get("my_chat_member")
    if not update:
        return {"ok": True, "ignored": True}
    invite = (update.get("invite_link") or {}).get("invite_link")
    new_status = (update.get("new_chat_member") or {}).get("status")
    user_id = (update.get("new_chat_member") or {}).get("user", {}).get("id")
    if invite and user_id and new_status in ("member", "administrator", "creator"):
        invite_row = TelegramInvite.query.filter_by(invite_url=invite).first()
        if invite_row:
            exists = JoinEvent.query.filter_by(
                page_id=invite_row.page_id, telegram_user_id=str(user_id)
            ).first()
            if not exists:
                db.session.add(JoinEvent(page_id=invite_row.page_id, telegram_user_id=str(user_id)))
                db.session.commit()
    return {"ok": True}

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
        if "page" in inspector.get_table_names():
            columns = {column["name"] for column in inspector.get_columns("page")}
            if "sections_json" not in columns:
                with db.engine.begin() as connection:
                    connection.execute(db.text("ALTER TABLE page ADD COLUMN sections_json TEXT NOT NULL DEFAULT '[]'"))
        admin_email = os.environ.get("ADMIN_EMAIL", "").strip().lower()
        admin_password = os.environ.get("ADMIN_PASSWORD", "")
        if admin_email and admin_password and not User.query.filter_by(email=admin_email).first():
            admin_user = User(name="Tolipage Admin", email=admin_email, role="admin")
            admin_user.set_password(admin_password)
            db.session.add(admin_user)
            db.session.commit()

bootstrap()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)), debug=False)
