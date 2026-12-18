import os, re, sys, time, json, secrets, threading
from datetime import datetime, timezone, timedelta
from io import BytesIO, StringIO
import csv
from urllib.parse import urlparse, urljoin
import requests
from cryptography.fernet import Fernet, InvalidToken
from flask import Flask, abort, flash, redirect, render_template, request, url_for, jsonify, send_file, make_response, session
from flask_login import LoginManager, UserMixin, current_user, login_required, login_user, logout_user
from flask_sqlalchemy import SQLAlchemy
from flask_wtf.csrf import CSRFProtect
from sqlalchemy import Index, text
from sqlalchemy.exc import IntegrityError
from tracking_utils import telegram_event_id, page_view_already_counted, is_automated_page_view, meta_external_id, valid_meta_pixel_id
from upload_utils import valid_image_signature, resolve_image_content_type
from werkzeug.security import check_password_hash, generate_password_hash
from werkzeug.utils import secure_filename

app = Flask(__name__)
app.config['SECRET_KEY'] = os.environ.get('SECRET_KEY', 'change-this-before-deploying')
database_url = os.environ.get('DATABASE_URL', 'sqlite:///tolipage.db')
if database_url.startswith('postgres://'):
    database_url = database_url.replace('postgres://', 'postgresql+psycopg://', 1)
elif database_url.startswith('postgresql://') and '+psycopg' not in database_url:
    database_url = database_url.replace('postgresql://', 'postgresql+psycopg://', 1)
# PostgreSQL connections can be closed by the database/proxy while idle.
# Pre-ping detects stale pooled connections before a request uses them, and
# recycle replaces long-lived connections proactively. Keep SQLite defaults.
database_engine_options = {}
if database_url.startswith('postgresql'):
    database_engine_options = {
        'pool_pre_ping': True,
        'pool_recycle': 180,
        'pool_timeout': 30,
        'pool_size': 5,
        'max_overflow': 5,
    }

app.config.update(SQLALCHEMY_DATABASE_URI=database_url, SQLALCHEMY_TRACK_MODIFICATIONS=False,
                  SQLALCHEMY_ENGINE_OPTIONS=database_engine_options,
                  MAX_CONTENT_LENGTH=5 * 1024 * 1024, SESSION_COOKIE_HTTPONLY=True,
                  SESSION_COOKIE_SAMESITE='Lax',
                  SESSION_COOKIE_SECURE=os.environ.get('COOKIE_SECURE', 'true').lower() == 'true')
db = SQLAlchemy(app)
csrf = CSRFProtect(app)
login_manager = LoginManager(app)
login_manager.login_view = 'login'
login_manager.login_message = 'Please log in to continue.'

@app.after_request
def add_security_headers(response):
    response.headers.setdefault('X-Content-Type-Options', 'nosniff')
    response.headers.setdefault('X-Frame-Options', 'SAMEORIGIN')
    response.headers.setdefault('Referrer-Policy', 'strict-origin-when-cross-origin')
    response.headers.setdefault('Permissions-Policy', 'camera=(), microphone=(), geolocation=()')
    return response

if app.config['SECRET_KEY'] == 'change-this-before-deploying':
    app.logger.critical('SECURITY WARNING: Set a unique SECRET_KEY environment variable in production.')

def utcnow(): return datetime.now(timezone.utc)

def fernet():
    key = os.environ.get('TOKEN_ENCRYPTION_KEY', '').strip()
    if not key: raise RuntimeError('TOKEN_ENCRYPTION_KEY is not configured in Render.')
    try: return Fernet(key.encode())
    except Exception as exc: raise RuntimeError('TOKEN_ENCRYPTION_KEY is invalid. Generate a Fernet key.') from exc

def encrypt_secret(value): return fernet().encrypt(value.encode()).decode() if value else ''
def decrypt_secret(value):
    if not value: return ''
    try: return fernet().decrypt(value.encode()).decode()
    except (InvalidToken, RuntimeError, ValueError):
        app.logger.exception('Stored credential could not be decrypted')
        return ''

# Serialize invite-link creation per connected bot and keep a conservative
# per-bot request interval. The deployed Gunicorn command runs one worker by
# default; the lock also protects concurrent request threads in that worker.
_telegram_invite_locks = {}
_telegram_invite_locks_guard = threading.Lock()
_telegram_invite_last_call = {}

def _telegram_invite_lock(bot_key):
    with _telegram_invite_locks_guard:
        return _telegram_invite_locks.setdefault(str(bot_key), threading.Lock())

def tg_call(token, method, payload=None):
    payload = payload or {}
    is_invite_creation = method == 'createChatInviteLink'
    lock = _telegram_invite_lock(secrets.token_hex(0) + str(hash(token))) if is_invite_creation else None

    def perform_request():
        try:
            response = requests.post(
                f'https://api.telegram.org/bot{token}/{method}',
                json=payload,
                timeout=35 if is_invite_creation else 18
            )
        except requests.RequestException:
            raise ValueError('Telegram network error. Please retry.') from None
        try:
            body = response.json()
        except ValueError:
            body = {}
        if not response.ok or not body.get('ok'):
            description = (body.get('description') or 'Telegram API request failed')[:400]
            retry_after = (body.get('parameters') or {}).get('retry_after')
            if response.status_code == 429 and retry_after:
                raise TelegramRateLimitError(description, retry_after)
            raise ValueError(description)
        return body.get('result')

    if not is_invite_creation:
        return perform_request()

    # Queue simultaneous requests for the same bot. Telegram's group-level
    # invite-link limits are conservative, so leave at least 3 seconds
    # between createChatInviteLink calls.
    with lock:
        now = time.monotonic()
        last = _telegram_invite_last_call.get(str(hash(token)), 0)
        wait_for = 3.1 - (now - last)
        if wait_for > 0:
            time.sleep(wait_for)
        for attempt in range(4):
            _telegram_invite_last_call[str(hash(token))] = time.monotonic()
            try:
                return perform_request()
            except TelegramRateLimitError as exc:
                if attempt >= 3:
                    raise ValueError(str(exc)) from None
                time.sleep(min(max(exc.retry_after, 1), 120))
        raise ValueError('Telegram invite creation is temporarily unavailable.')

class TelegramRateLimitError(ValueError):
    def __init__(self, description, retry_after):
        super().__init__(description)
        self.retry_after = int(retry_after)

class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    email = db.Column(db.String(180), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(20), default='user', nullable=False)
    meta_access_token_enc = db.Column(db.Text, default='')
    meta_pixel_id = db.Column(db.String(40), default='')
    meta_dataset_id = db.Column(db.String(40), default='')
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow)
    pages = db.relationship('Page', backref='owner', lazy=True, cascade='all, delete-orphan')
    def set_password(self, password): self.password_hash = generate_password_hash(password)
    def check_password(self, password): return check_password_hash(self.password_hash, password)

class TelegramBot(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), unique=True, nullable=False, index=True)
    bot_username = db.Column(db.String(100), default='')
    bot_token_enc = db.Column(db.Text, nullable=False)
    channel_id = db.Column(db.String(80), nullable=False)
    channel_title = db.Column(db.String(180), default='')
    webhook_key = db.Column(db.String(80), unique=True, nullable=False, index=True)
    webhook_secret = db.Column(db.String(100), nullable=False)
    connected = db.Column(db.Boolean, default=True, nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow)
    updated_at = db.Column(db.DateTime(timezone=True), default=utcnow, onupdate=utcnow)

class Page(db.Model):
    __table_args__ = (Index('uq_page_user_smart_tracking', 'user_id', unique=True,
                            sqlite_where=text('smart_tracking = 1'),
                            postgresql_where=text('smart_tracking = true')) ,)
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False, index=True)
    title = db.Column(db.String(120), nullable=False)
    slug = db.Column(db.String(100), unique=True, nullable=False, index=True)
    template = db.Column(db.String(30), default='telegram')
    headline = db.Column(db.String(180), default='Join our community')
    description = db.Column(db.Text, default='Get updates, insights and useful resources.')
    button_text = db.Column(db.String(60), default='Join Telegram')
    button_url = db.Column(db.String(500), default='')
    background = db.Column(db.String(20), default='#101827')
    accent = db.Column(db.String(20), default='#6d5dfc')
    image_url = db.Column(db.String(1000), default='')
    image_style_json = db.Column(db.Text, default='{}', nullable=False)
    design_json = db.Column(db.Text, default='{}', nullable=False)
    pixel_id = db.Column(db.String(40), default='')
    dataset_id = db.Column(db.String(40), default='')
    sections_json = db.Column(db.Text, default='[]', nullable=False)
    status = db.Column(db.String(20), default='draft')
    smart_tracking = db.Column(db.Boolean, default=False, nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow)
    published_at = db.Column(db.DateTime(timezone=True))

class UploadedAsset(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    page_id = db.Column(db.Integer, db.ForeignKey('page.id'), nullable=False, index=True)
    filename = db.Column(db.String(180), nullable=False)
    content_type = db.Column(db.String(40), nullable=False)
    data = db.Column(db.LargeBinary, nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow)

class PageView(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    page_id = db.Column(db.Integer, db.ForeignKey('page.id'), nullable=False, index=True)
    source = db.Column(db.String(100), default='direct')
    utm_campaign = db.Column(db.String(250), default='')
    utm_medium = db.Column(db.String(250), default='')
    utm_content = db.Column(db.String(250), default='')
    utm_term = db.Column(db.String(250), default='')
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow)

class PageClick(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    page_id = db.Column(db.Integer, db.ForeignKey('page.id'), nullable=False, index=True)
    source = db.Column(db.String(100), default='direct')
    utm_campaign = db.Column(db.String(250), default='')
    utm_medium = db.Column(db.String(250), default='')
    utm_content = db.Column(db.String(250), default='')
    utm_term = db.Column(db.String(250), default='')
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow)

class TelegramInvite(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    page_id = db.Column(db.Integer, db.ForeignKey('page.id'), nullable=False, index=True)
    telegram_bot_id = db.Column(db.Integer, db.ForeignKey('telegram_bot.id'), nullable=True, index=True)
    chat_id = db.Column(db.String(80), default='')
    invite_url = db.Column(db.String(1000), unique=True, nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow)
    source = db.Column(db.String(100), default='direct')
    utm_campaign = db.Column(db.String(250), default='')
    utm_medium = db.Column(db.String(250), default='')
    utm_content = db.Column(db.String(250), default='')
    utm_term = db.Column(db.String(250), default='')
    fbc = db.Column(db.String(500), default='')
    fbp = db.Column(db.String(500), default='')
    client_ip = db.Column(db.String(80), default='')
    user_agent = db.Column(db.String(1000), default='')
    event_source_url = db.Column(db.String(1500), default='')
    consented = db.Column(db.Boolean, default=False, nullable=False)
    event_id = db.Column(db.String(80), unique=True, nullable=True)

class JoinRequestEvent(db.Model):
    __table_args__ = (db.UniqueConstraint('page_id', 'telegram_user_id', name='uq_join_request_page_user'),)
    id = db.Column(db.Integer, primary_key=True)
    page_id = db.Column(db.Integer, db.ForeignKey('page.id'), nullable=False, index=True)
    telegram_user_id = db.Column(db.String(80), nullable=False)
    invite_id = db.Column(db.Integer, db.ForeignKey('telegram_invite.id'), nullable=False, index=True)
    event_id = db.Column(db.String(80), unique=True, nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow)
    meta_status = db.Column(db.String(30), default='not_sent')
    meta_response = db.Column(db.Text, default='')

class JoinEvent(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    page_id = db.Column(db.Integer, db.ForeignKey('page.id'), nullable=False, index=True)
    telegram_user_id = db.Column(db.String(80), nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow)
    invite_id = db.Column(db.Integer, db.ForeignKey('telegram_invite.id'), nullable=True)
    event_id = db.Column(db.String(80), unique=True, nullable=True)
    meta_status = db.Column(db.String(30), default='not_sent')
    meta_response = db.Column(db.Text, default='')

class AdSpend(db.Model):
    __table_args__ = (db.UniqueConstraint(
        'user_id', 'period', 'ad_name', 'campaign', 'source', 'medium',
        name='uq_ad_spend_user_period_ad'
    ),)
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False, index=True)
    period = db.Column(db.String(20), nullable=False, default='today')
    ad_name = db.Column(db.String(250), nullable=False, default='(not set)')
    campaign = db.Column(db.String(250), nullable=False, default='(not set)')
    source = db.Column(db.String(100), nullable=False, default='direct')
    medium = db.Column(db.String(250), nullable=False, default='(not set)')
    spend = db.Column(db.Float, nullable=False, default=0)
    revenue = db.Column(db.Float, nullable=False, default=0)
    updated_at = db.Column(db.DateTime(timezone=True), default=utcnow, onupdate=utcnow)


@login_manager.user_loader
def load_user(user_id): return db.session.get(User, int(user_id))

@app.context_processor
def inject_globals():
    from flask_wtf.csrf import generate_csrf
    tg_connected = current_user.is_authenticated and request.endpoint in ('dashboard', 'my_pages') and TelegramBot.query.filter_by(user_id=current_user.id, connected=True).first() is not None
    return {'tg_connected': tg_connected, 'csrf_token': generate_csrf, 'now_year': datetime.now().year}

def safe_next_url(target):
    if not target or '\\' in target or any(ord(c) < 32 for c in target): return None
    host, test = urlparse(request.host_url), urlparse(urljoin(request.host_url, target))
    return target if test.scheme in ('http', 'https') and host.netloc == test.netloc else None

def client_ip():
    return (request.headers.get('CF-Connecting-IP') or request.headers.get('X-Forwarded-For', '').split(',')[0].strip() or request.remote_addr or '')[:80]

_hits = {}

@app.before_request
def rate_limit():
    limits = {'login': 10, 'register': 5, 'forgot_password': 5, 'telegram_join': 30}
    ep = request.endpoint
    if ep not in limits or (ep != 'telegram_join' and request.method != 'POST'): return
    now, key = time.time(), (ep, client_ip())
    recent = [t for t in _hits.get(key, []) if now - t < 600]
    if len(recent) >= limits[ep]: abort(429, description='Too many attempts. Try again in a few minutes.')
    if len(_hits) > 10000: _hits.clear()
    _hits[key] = recent + [now]

def page_limit_reached():
    limit = int(os.environ.get('MAX_PAGES', '3'))
    return current_user.role != 'admin' and Page.query.filter_by(user_id=current_user.id).count() >= limit

def slugify(value): return re.sub(r'[^a-zA-Z0-9-]+', '-', value.strip().lower()).strip('-')[:70] or secrets.token_hex(4)
def unique_slug(value):
    base, candidate = slugify(value), slugify(value)
    while Page.query.filter_by(slug=candidate).first(): candidate = f'{base}-{secrets.token_hex(2)}'
    return candidate


def page_stats(page, start_utc=None, end_utc=None):
    def count_for(model, **extra_filters):
        query = model.query.filter_by(
            page_id=page.id,
            **extra_filters
        )

        if start_utc is not None:
            query = query.filter(model.created_at >= start_utc)

        if end_utc is not None:
            query = query.filter(model.created_at < end_utc)

        return query.count()

    views = count_for(PageView)
    clicks = count_for(PageClick)
    joins = count_for(JoinEvent)
    join_requests = count_for(JoinRequestEvent)

    subscribe_sent = count_for(JoinRequestEvent, meta_status='sent')
    subscribe_failed = count_for(JoinRequestEvent, meta_status='failed')
    subscribe_pending = count_for(JoinRequestEvent, meta_status='pending')

    registration_sent = count_for(JoinEvent, meta_status='sent')
    registration_failed = count_for(JoinEvent, meta_status='failed')
    registration_pending = count_for(JoinEvent, meta_status='pending')

    return {
        'views': views,
        'clicks': clicks,
        'joins': joins,
        'join_requests': join_requests,
        'rate': round(joins / views * 100, 1) if views else 0,
        'subscribe_sent': subscribe_sent,
        'subscribe_failed': subscribe_failed,
        'subscribe_pending': subscribe_pending,
        'registration_sent': registration_sent,
        'registration_failed': registration_failed,
        'registration_pending': registration_pending,
        'subscribe_tracking_disabled': count_for(JoinRequestEvent, meta_status='tracking_disabled'),
        'registration_tracking_disabled': count_for(JoinEvent, meta_status='tracking_disabled'),
        'subscribe_no_consent': count_for(JoinRequestEvent, meta_status='no_consent'),
        'subscribe_not_configured': count_for(JoinRequestEvent, meta_status='not_configured'),
        'registration_no_consent': count_for(JoinEvent, meta_status='no_consent'),
        'registration_not_configured': count_for(JoinEvent, meta_status='not_configured')
    }


def clean_image_style(raw):
    defaults = {"shape": "rounded", "size": "medium", "custom_width": 520,
                "zoom": 1.0, "x": 50, "y": 50, "fit": "cover"}
    try:
        value = json.loads(raw) if isinstance(raw, str) else (raw or {})
        if not isinstance(value, dict): value = {}
    except (ValueError, TypeError):
        value = {}
    shape = value.get("shape")
    size = value.get("size")
    fit = value.get("fit")
    defaults["shape"] = shape if shape in ("circle", "square", "rounded") else "rounded"
    defaults["size"] = size if size in ("small", "medium", "large", "custom") else "medium"
    defaults["fit"] = fit if fit in ("cover", "contain") else "cover"
    try: defaults["custom_width"] = max(120, min(1000, int(value.get("custom_width", 520))))
    except (ValueError, TypeError): pass
    try: defaults["zoom"] = round(max(1.0, min(3.0, float(value.get("zoom", 1)))), 2)
    except (ValueError, TypeError): pass
    for key in ("x", "y"):
        try: defaults[key] = max(0, min(100, int(value.get(key, 50))))
        except (ValueError, TypeError): pass
    return defaults


def image_style_width(style):
    return {"small": 240, "medium": 520, "large": 820}.get(style.get("size"), style.get("custom_width", 520))

def clean_design(raw):
    try:
        data = json.loads(raw) if isinstance(raw, str) else (raw or {})
        if not isinstance(data, dict): data = {}
    except (ValueError, TypeError): data = {}
    def color(key, default):
        value = str(data.get(key, default)).strip()
        return value if re.fullmatch(r'#[0-9a-fA-F]{6}', value) else default
    bg_type = data.get('bg_type', 'solid')
    if bg_type not in ('solid', 'gradient', 'image'): bg_type = 'solid'
    try: angle = max(0, min(360, int(data.get('gradient_angle', 135))))
    except (ValueError, TypeError): angle = 135
    bg_image = str(data.get('bg_image', '')).strip()[:1000]
    bg_image = re.sub(r'["\'<>\\\s{};]', '', bg_image)
    if bg_image and not bg_image.startswith(('https://', 'http://', '/')): bg_image = ''
    return {
        'bg_type': bg_type, 'bg_color': color('bg_color', '#101827'),
        'gradient1': color('gradient1', '#667eea'), 'gradient2': color('gradient2', '#764ba2'),
        'gradient_angle': angle, 'bg_image': bg_image,
        'heading_color': color('heading_color', '#ffffff'), 'text_color': color('text_color', '#cbd5e1'),
        'button_color': color('button_color', '#6d5dfc'), 'button_text_color': color('button_text_color', '#ffffff'),
        'hero_bg': color('hero_bg', '#182238'), 'features_bg': color('features_bg', '#182238'),
        'pricing_bg': color('pricing_bg', '#182238'), 'footer_bg': color('footer_bg', '#101827')
    }



def owned_page(slug): return Page.query.filter_by(slug=slug, user_id=current_user.id).first_or_404()
def base_url(): return os.environ.get('RENDER_EXTERNAL_URL', '').rstrip('/') or request.url_root.rstrip('/')

@app.get('/')
def home(): return render_template('home.html')

@app.route('/register', methods=['GET', 'POST'])
def register():
    if current_user.is_authenticated: return redirect(url_for('dashboard'))
    if request.method == 'POST':
        name, email, password = request.form.get('name', '').strip(), request.form.get('email', '').strip().lower(), request.form.get('password', '')
        if not name or len(name) > 100 or not email or len(password) < 8: flash('Enter your name, a valid email and a password of at least 8 characters.', 'error')
        elif User.query.filter_by(email=email).first(): flash('An account with this email already exists.', 'error')
        else:
            user = User(name=name, email=email); user.set_password(password); db.session.add(user); db.session.commit(); login_user(user)
            flash('Your Tolipage account is ready.', 'success'); return redirect(url_for('dashboard'))
    return render_template('auth.html', mode='register')

@app.route('/login', methods=['GET', 'POST'])
def login():
    if current_user.is_authenticated: return redirect(url_for('dashboard'))
    if request.method == 'POST':
        user = User.query.filter_by(email=request.form.get('email', '').strip().lower()).first()
        if user and user.check_password(request.form.get('password', '')):
            login_user(user); return redirect(safe_next_url(request.args.get('next')) or url_for('dashboard'))
        flash('Email or password is incorrect.', 'error')
    return render_template('auth.html', mode='login')

@app.post('/logout')
@login_required
def logout(): logout_user(); flash('You have been logged out.', 'success'); return redirect(url_for('home'))

@app.get('/dashboard')
@login_required
def dashboard():
    pages = Page.query.filter_by(user_id=current_user.id).order_by(Page.created_at.desc()).all(); totals = {'views': 0, 'clicks': 0, 'joins': 0, 'join_requests': 0}
    for page in pages:
        page.metrics = page_stats(page)
        for key in totals: totals[key] += page.metrics[key]
    totals['rate'] = round(totals['joins'] / totals['views'] * 100, 1) if totals['views'] else 0
    return render_template('dashboard.html', pages=pages, totals=totals)
@app.get('/my-pages')
@login_required
def my_pages():
    pages = Page.query.filter_by(user_id=current_user.id).order_by(Page.created_at.desc()).all()

    for page in pages:
        page.metrics = page_stats(page)

    return render_template('my_pages.html', pages=pages)
    
@app.post('/page/<slug>/delete')
@login_required
def delete_landing_page(slug):
    page = Page.query.filter_by(
        slug=slug,
        user_id=current_user.id
    ).first_or_404()

    try:
        JoinRequestEvent.query.filter_by(page_id=page.id).delete(synchronize_session=False)
        JoinEvent.query.filter_by(page_id=page.id).delete(synchronize_session=False)
        TelegramInvite.query.filter_by(page_id=page.id).delete(synchronize_session=False)
        UploadedAsset.query.filter_by(page_id=page.id).delete(synchronize_session=False)
        PageView.query.filter_by(page_id=page.id).delete(synchronize_session=False)
        PageClick.query.filter_by(page_id=page.id).delete(synchronize_session=False)

        db.session.delete(page)
        db.session.commit()

        flash('Landing page deleted successfully.', 'success')

    except Exception:
        db.session.rollback()
        app.logger.exception('Page deletion failed')
        flash('Could not delete landing page.', 'danger')

    return redirect(url_for('my_pages'))
    
@app.route('/pages/new', methods=['GET', 'POST'])
@login_required
def new_page():
    if request.method == 'POST':
        if page_limit_reached():
            flash('Free plan page limit reached.', 'error'); return redirect(url_for('my_pages'))
        title = request.form.get('title', 'My new page').strip()[:120] or 'My new page'; template = request.form.get('template', 'telegram')
        if template not in ('telegram', 'digital', 'course', 'agency', 'blank'): template = 'telegram'
        page = Page(user_id=current_user.id, title=title, slug=unique_slug(title), template=template,
                    headline='Join our Telegram community' if template == 'telegram' else f'Welcome to {title}',
                    description='Get updates, insights and useful resources. Join our community today.')
        db.session.add(page); db.session.commit(); flash('Page created. Customize it in the editor.', 'success')
        return redirect(url_for('edit_page', slug=page.slug))
    return render_template('new_page.html')

@app.route('/editor/<slug>', methods=['GET', 'POST'])
@login_required
def edit_page(slug):
    page = owned_page(slug)
    # Telegram is connected once per account and shared by all landing pages.
    telegram_bot = TelegramBot.query.filter_by(
        user_id=current_user.id,
        connected=True
    ).first()
    active_tracking_page = Page.query.filter_by(user_id=current_user.id, smart_tracking=True).first()
    if request.method == 'POST':
        page.title = request.form.get('title', page.title).strip()[:120] or page.title
        page.headline = request.form.get('headline', page.headline).strip()[:180]
        page.description = request.form.get('description', page.description).strip()[:3000]
        page.button_text = request.form.get('button_text', page.button_text).strip()[:60] or 'Continue'
        page.button_url = request.form.get('button_url', '').strip()[:500]
        page.background = request.form.get('background', '#101827'); page.accent = request.form.get('accent', '#6d5dfc')
        page.image_url = request.form.get('image_url', '').strip()[:1000]; page.image_style_json = json.dumps(clean_image_style(request.form.get('image_style_json', '{}'))); page.design_json = json.dumps(clean_design(request.form.get('design_json', '{}'))); page.pixel_id = request.form.get('pixel_id', '').strip()[:40]; page.dataset_id = request.form.get('dataset_id', '').strip()[:40]
        try:
            sections = json.loads(request.form.get('sections_json', '[]'))
            if not isinstance(sections, list) or len(sections) > 20: raise ValueError()
            page.sections_json = json.dumps([{'type': x['type'], 'title': str(x.get('title', ''))[:160], 'body': str(x.get('body', ''))[:1500], 'button_text': str(x.get('button_text', ''))[:60], 'image_url': str(x.get('image_url', ''))[:1000]} for x in sections if isinstance(x, dict) and x.get('type') in {'text', 'feature', 'testimonial', 'cta'}], ensure_ascii=False)
        except (ValueError, TypeError, KeyError):
            flash('Sections data was not valid. Please check the section editor.', 'error'); return render_template('editor.html', page=page, telegram_bot=telegram_bot, active_tracking_page=active_tracking_page)
        if page.button_url and not page.button_url.startswith(('https://', 'http://')): flash('Button destination must start with https:// or http://.', 'error')
        elif page.dataset_id and not re.fullmatch(r'\d{5,30}', page.dataset_id): flash('Meta Dataset ID must contain 5 to 30 digits.', 'error')
        else:
            if request.form.get('publish'): page.status, page.published_at = 'published', utcnow()
            db.session.commit(); flash('Your changes have been saved.', 'success'); return redirect(url_for('edit_page', slug=page.slug))
    try: page.sections = json.loads(page.sections_json or '[]')
    except (ValueError, TypeError): page.sections = []
    page.image_style = clean_image_style(page.image_style_json or '{}')
    page.design = clean_design(page.design_json or '{}')
    return render_template('editor.html', page=page, telegram_bot=telegram_bot, active_tracking_page=active_tracking_page)


@app.post('/pages/<slug>/smart-tracking')
@login_required
def toggle_smart_tracking(slug):
    page = owned_page(slug)
    action = request.form.get('action', '').strip().lower()
    if action == 'enable':
        active_page = Page.query.filter_by(user_id=current_user.id, smart_tracking=True).filter(Page.id != page.id).first()
        if active_page:
            flash(f'Smart Tracking is already active on “{active_page.title}”. Turn it off on that page first; this page was not enabled.', 'error')
            return redirect(url_for('edit_page', slug=page.slug))
        page.smart_tracking = True
        try:
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            active_page = Page.query.filter_by(user_id=current_user.id, smart_tracking=True).first()
            active_title = active_page.title if active_page else 'another page'
            flash(f'Smart Tracking is already active on “{active_title}”. Turn it off there first; this page was not enabled.', 'error')
            return redirect(url_for('edit_page', slug=page.slug))
        flash('Smart Tracking enabled for this page.', 'success')
    elif action == 'disable':
        page.smart_tracking = False
        db.session.commit()
        flash('Smart Tracking disabled for this page.', 'success')
    else:
        abort(400, description='Invalid Smart Tracking action.')
    return redirect(url_for('edit_page', slug=page.slug))


@app.post('/pages/<slug>/upload-image')
@login_required
def upload_page_image(slug):
    page = owned_page(slug)
    uploaded = request.files.get('image')

    if not uploaded or not uploaded.filename:
        return jsonify(error='Choose an image first.'), 400

    content_type = resolve_image_content_type(uploaded.filename, uploaded.mimetype)

    if content_type not in {
        'image/jpeg', 'image/png', 'image/webp', 'image/gif'
    }:
        return jsonify(error='Use JPG, PNG, WEBP or GIF image.'), 400

    data = uploaded.read(3 * 1024 * 1024 + 1)

    if not data or len(data) > 3 * 1024 * 1024:
        return jsonify(error='Image must be smaller than 3 MB.'), 400

    if not valid_image_signature(data, content_type):
        return jsonify(error='The file content does not match a supported image format.'), 400

    asset = UploadedAsset(
        page_id=page.id,
        filename=secure_filename(uploaded.filename)[:180] or 'image',
        content_type=content_type,
        data=data
    )

    db.session.add(asset)
    db.session.commit()

    image_url = base_url().rstrip('/') + url_for(
        'page_asset',
        asset_id=asset.id
    )

    return jsonify(
        url=image_url,
        filename=asset.filename
    )

@app.get('/media/<int:asset_id>')
def page_asset(asset_id):
    asset = db.session.get(UploadedAsset, asset_id)
    if not asset: abort(404)
    return send_file(BytesIO(asset.data), mimetype=asset.content_type, download_name=asset.filename, max_age=86400)

@app.post('/pages/<slug>/duplicate')
@login_required
def duplicate_landing_page(slug):
    original = owned_page(slug)
    if page_limit_reached():
        flash('Free plan page limit reached.', 'error'); return redirect(url_for('my_pages'))

    try:
        copy_title = f'{original.title} Copy'[:120]

        duplicate = Page(
            user_id=current_user.id,
            title=copy_title,
            slug=unique_slug(copy_title),
            template=original.template,
            headline=original.headline,
            description=original.description,
            button_text=original.button_text,
            button_url=original.button_url,
            background=original.background,
            accent=original.accent,
            image_url=original.image_url or '',
            image_style_json=original.image_style_json or '{}',
            design_json=original.design_json or '{}',
            pixel_id=original.pixel_id or '',
            sections_json=original.sections_json or '[]',
            status='draft',
            published_at=None
        )

        db.session.add(duplicate)
        db.session.flush()

        # Copy uploaded images with new asset IDs
        assets = UploadedAsset.query.filter_by(
            page_id=original.id
        ).all()

        for old_asset in assets:
            new_asset = UploadedAsset(
                page_id=duplicate.id,
                filename=old_asset.filename,
                content_type=old_asset.content_type,
                data=old_asset.data
            )

            db.session.add(new_asset)
            db.session.flush()

            old_url = f'/media/{old_asset.id}'
            new_url = f'/media/{new_asset.id}'

            duplicate.image_url = (
                duplicate.image_url or ''
            ).replace(old_url, new_url)

            duplicate.sections_json = (
                duplicate.sections_json or '[]'
            ).replace(old_url, new_url)

        db.session.commit()

        flash('Page duplicated successfully. Edit your new draft.', 'success')
        return redirect(url_for('edit_page', slug=duplicate.slug))

    except Exception:
        db.session.rollback()
        app.logger.exception('Page duplication failed')
        flash('Could not duplicate this page.', 'danger')
        return redirect(url_for('my_pages'))
        
@app.post('/pages/<slug>/publish')
@login_required
def publish_page(slug):
    page = owned_page(slug)
    if request.form.get('image_style_json') is not None:
        page.image_style_json = json.dumps(clean_image_style(request.form.get('image_style_json', '{}')))
    if request.form.get('design_json') is not None:
        page.design_json = json.dumps(clean_design(request.form.get('design_json', '{}')))
    page.status = 'published'
    page.published_at = utcnow()
    db.session.commit()
    flash('Your page is live.', 'success')
    return redirect(url_for('edit_page', slug=page.slug))

@app.post('/pages/<slug>/unpublish')
@login_required
def unpublish_page(slug):
    page = owned_page(slug); page.status = 'draft'; db.session.commit(); flash('Page moved back to draft.', 'success')
    return redirect(url_for('edit_page', slug=page.slug))

@app.post('/pages/<slug>/delete')
@login_required
def delete_page(slug):
    page = owned_page(slug)
    PageView.query.filter_by(page_id=page.id).delete(); PageClick.query.filter_by(page_id=page.id).delete()
    JoinRequestEvent.query.filter_by(page_id=page.id).delete(); JoinEvent.query.filter_by(page_id=page.id).delete(); TelegramInvite.query.filter_by(page_id=page.id).delete(); UploadedAsset.query.filter_by(page_id=page.id).delete()
    db.session.delete(page); db.session.commit(); flash('Page deleted.', 'success'); return redirect(url_for('dashboard'))

@app.get('/p/<slug>')
def public_page(slug):
    page = Page.query.filter_by(slug=slug).first_or_404()

    if page.status != 'published':
        abort(404, description='This page is not published.')

    source = re.sub(
        r'[^a-zA-Z0-9_.-]',
        '',
        request.args.get('utm_source') or request.args.get('src') or 'direct'
    )[:100] or 'direct'
    previous_attribution = session.get('tp_attribution', {})
    if not isinstance(previous_attribution, dict):
        previous_attribution = {}
    campaign_values = {
        key: (request.args.get(key, '').strip()[:250] or previous_attribution.get(key, '')[:250])
        for key in ('utm_campaign', 'utm_medium', 'utm_content', 'utm_term')
    }

    # Ignore known automated link previews, social crawlers and search bots.
    # Real visitors in Facebook/Instagram in-app browsers are not blocked.
    if not is_automated_page_view(request.user_agent.string, request.method):
        # Count one page view per page per browser session. Refreshes and
        # back/forward navigation in the same session should not inflate views.
        viewed_pages = session.get('tp_viewed_pages', [])
        page_view_key = str(page.id)
        if not page_view_already_counted(viewed_pages, page.id):
            db.session.add(PageView(page_id=page.id, source=source, **campaign_values))
            db.session.commit()
            viewed_pages = (viewed_pages + [page_view_key])[-100:]
            session['tp_viewed_pages'] = viewed_pages

    # Preserve the original ad-click attribution throughout the browser
    # session. A later page refresh/navigation without fbclid must not erase it.
    incoming_fbclid = request.args.get('fbclid', '').strip()[:500]
    attribution_fbclid = incoming_fbclid or previous_attribution.get('fbclid', '')
    fbclid_timestamp = (
        int(time.time() * 1000)
        if incoming_fbclid and incoming_fbclid != previous_attribution.get('fbclid')
        else previous_attribution.get('fbclid_timestamp') or (
            int(time.time() * 1000) if incoming_fbclid else 0
        )
    )
    session['tp_attribution'] = {
        'source': source if source != 'direct' else previous_attribution.get('source', source),
        'event_source_url': (
            request.url[:1500]
            if incoming_fbclid or not previous_attribution.get('event_source_url')
            else previous_attribution.get('event_source_url', '')[:1500]
        ),
        'fbclid': attribution_fbclid,
        'fbclid_timestamp': fbclid_timestamp,
        'utm_campaign': request.args.get('utm_campaign', '')[:250] or previous_attribution.get('utm_campaign', ''),
        'utm_medium': request.args.get('utm_medium', '')[:250] or previous_attribution.get('utm_medium', ''),
        'utm_content': campaign_values['utm_content'],
        'utm_term': campaign_values['utm_term']
    }

    try:
        page.sections = json.loads(page.sections_json or '[]')
    except (ValueError, TypeError):
        page.sections = []

    bot = TelegramBot.query.filter_by(
        user_id=page.user_id,
        connected=True
    ).first()

    page.image_style = clean_image_style(page.image_style_json or '{}')
    page.image_style_width = image_style_width(page.image_style)
    page.design = clean_design(page.design_json or '{}')

    owner = db.session.get(User, page.user_id)
    pixel = (page.pixel_id or owner.meta_pixel_id or '').strip()

    return render_template(
        'public_page.html',
        pixel_id=pixel if page.smart_tracking and pixel.isdigit() else '',
        design_default=clean_design('{}'),
        style_default=clean_image_style('{}'),
        page=page,
        telegram_connected=bool(bot)
    )


@app.get('/go/<slug>')
def page_click(slug):
    page = Page.query.filter_by(slug=slug).first_or_404()

    if page.status != 'published':
        abort(404, description='This page is not published.')

    source = re.sub(
        r'[^a-zA-Z0-9_.-]',
        '',
        request.args.get('utm_source') or request.args.get('src') or 'direct'
    )[:100] or 'direct'

    if True:
        attr = session.get('tp_attribution', {})
        db.session.add(PageClick(
            page_id=page.id, source=source,
            utm_campaign=(request.args.get('utm_campaign', '')[:250] or attr.get('utm_campaign', '')),
            utm_medium=(request.args.get('utm_medium', '')[:250] or attr.get('utm_medium', '')),
            utm_content=(request.args.get('utm_content', '')[:250] or attr.get('utm_content', '')),
            utm_term=(request.args.get('utm_term', '')[:250] or attr.get('utm_term', ''))
        ))
        db.session.commit()

    destination = page.button_url or os.environ.get('DEFAULT_TELEGRAM_URL', '')

    if not destination:
        abort(404, description='This page owner has not configured a destination link yet.')

    return redirect(destination)


@app.route('/telegram/connect', methods=['GET', 'POST'])
@login_required
def telegram_connect():
    bot = TelegramBot.query.filter_by(user_id=current_user.id).first()
    if request.method == 'POST':
        token = request.form.get('bot_token', '').strip(); channel_id = request.form.get('channel_id', '').strip()
        meta_token = request.form.get('meta_access_token', '').strip()
        meta_pixel_id = request.form.get('meta_pixel_id', '').strip()
        if meta_pixel_id and not re.fullmatch(r'\d{5,30}', meta_pixel_id):
            flash('Meta Pixel ID must contain 5 to 30 digits.', 'error')
        elif not token and (not channel_id or (bot and bot.connected and channel_id == bot.channel_id)):
            # Meta settings can be saved independently without reconnecting Telegram.
            if meta_token:
                current_user.meta_access_token_enc = encrypt_secret(meta_token)
            if meta_pixel_id:
                current_user.meta_pixel_id = meta_pixel_id
            db.session.commit()
            flash('Meta settings saved successfully.', 'success')
            return redirect(url_for('telegram_connect'))
        elif not token or not channel_id:
            flash('Bot token and channel ID are required for a new Telegram connection.', 'error')
        elif not re.fullmatch(r'-?\d{5,25}', channel_id):
            flash('Channel ID format is invalid. Private channel IDs usually start with -100.', 'error')
        else:
            try:
                me = tg_call(token, 'getMe'); chat = tg_call(token, 'getChat', {'chat_id': channel_id})
                member = tg_call(token, 'getChatMember', {'chat_id': channel_id, 'user_id': me['id']})
                if member.get('status') not in ('administrator', 'creator'): raise ValueError('Add the bot as a channel administrator first.')
                if member.get('can_invite_users') is False: raise ValueError('Give the bot permission to invite users via links.')
                if chat.get('type') not in ('channel', 'supergroup'): raise ValueError('This must be a Telegram channel or supergroup.')
                new_key, new_secret = secrets.token_urlsafe(24), secrets.token_urlsafe(32)
                hook_url = f'{base_url()}/telegram/webhook/{new_key}'
                tg_call(token, 'setWebhook', {'url': hook_url, 'allowed_updates': ['chat_member', 'chat_join_request'], 'secret_token': new_secret, 'drop_pending_updates': False})
                if bot:
                    old_token = decrypt_secret(bot.bot_token_enc)
                    if old_token and old_token != token:
                        try: tg_call(old_token, 'deleteWebhook', {'drop_pending_updates': False})
                        except Exception: app.logger.warning('Old customer webhook cleanup failed')
                    bot.bot_username = me.get('username', ''); bot.bot_token_enc = encrypt_secret(token); bot.channel_id = channel_id
                    bot.channel_title = chat.get('title', ''); bot.webhook_key = new_key; bot.webhook_secret = new_secret; bot.connected = True
                else:
                    bot = TelegramBot(user_id=current_user.id, bot_username=me.get('username', ''), bot_token_enc=encrypt_secret(token),
                        channel_id=channel_id, channel_title=chat.get('title', ''), webhook_key=new_key, webhook_secret=new_secret, connected=True)
                    db.session.add(bot)
                if meta_token: current_user.meta_access_token_enc = encrypt_secret(meta_token)
                if meta_pixel_id: current_user.meta_pixel_id = meta_pixel_id
                db.session.commit(); flash('Telegram channel connected successfully.', 'success'); return redirect(url_for('telegram_connect'))
            except (requests.RequestException, ValueError, RuntimeError, KeyError) as exc:
                db.session.rollback(); app.logger.warning('Telegram connection failed for user %s: %s', current_user.id, str(exc))
                flash(f'Connection failed: {str(exc)[:250]}', 'error')
    return render_template('telegram_connect.html', bot=bot, meta_configured=bool(current_user.meta_access_token_enc),
                           pixel_configured=bool(current_user.meta_pixel_id), meta_pixel_id=current_user.meta_pixel_id or '')

@app.post('/meta/test-connection')
@login_required
def meta_test_connection():
    pixel_id = (current_user.meta_pixel_id or '').strip()
    access_token = decrypt_secret(current_user.meta_access_token_enc)
    test_code = (request.form.get('test_event_code') or '').strip()
    if not re.fullmatch(r'\d{5,30}', pixel_id):
        flash('Meta test failed: enter a valid Pixel ID first.', 'error')
        return redirect(url_for('telegram_connect'))
    if not access_token:
        flash('Meta test failed: save a CAPI access token first.', 'error')
        return redirect(url_for('telegram_connect'))
    if not re.fullmatch(r'[A-Za-z0-9_-]{3,100}', test_code):
        flash('Meta test failed: enter the Test Event Code shown in Events Manager → Test Events.', 'error')
        return redirect(url_for('telegram_connect'))

    version = os.environ.get('META_API_VERSION', 'v25.0').strip()
    endpoint = f'https://graph.facebook.com/{version}/{pixel_id}/events'
    # A CAPI token may be write-only. Verify it by sending a harmless,
    # clearly-labelled test event to Meta Test Events, not by reading the Pixel.
    test_external_id = meta_external_id(f'tolipage-test-connection:{current_user.id}')
    body = {
        'data': [{
            'event_name': 'TestConnection',
            'event_time': int(datetime.now(timezone.utc).timestamp()),
            'event_id': f'tolipage-test-{secrets.token_hex(12)}',
            'action_source': 'website',
            'user_data': {'external_id': [test_external_id]},
            'custom_data': {'content_name': 'Tolipage Meta CAPI connection test'}
        }],
        'test_event_code': test_code
    }
    try:
        sent, response_text = post_meta_capi(pixel_id, access_token, body, 'TestConnection')
        try:
            result = json.loads(response_text or '{}')
        except (TypeError, ValueError):
            result = {}
        if sent:
            flash('Meta CAPI test event accepted. Open Events Manager → Test Events and confirm TestConnection appears.', 'success')
        else:
            error = result.get('error') if isinstance(result, dict) else None
            message = error.get('message') if isinstance(error, dict) else ''
            flash(f'Meta CAPI test failed: {str(message or response_text or "Meta rejected the test event")[:350]}', 'error')
    except requests.RequestException:
        app.logger.warning('Meta CAPI test event failed due to network error for user %s', current_user.id)
        flash('Meta CAPI test failed: could not reach Meta. Please try again.', 'error')
    return redirect(url_for('telegram_connect'))

@app.route('/meta/integration', methods=['GET', 'POST'])
@login_required
def meta_integration():
    if request.method == 'POST':
        pixel_id = (request.form.get('meta_pixel_id') or '').strip()
        dataset_id = (request.form.get('meta_dataset_id') or '').strip()
        access_token = (request.form.get('meta_access_token') or '').strip()
        if pixel_id and not re.fullmatch(r'\d{5,30}', pixel_id):
            flash('Meta Pixel ID must contain 5 to 30 digits.', 'error')
        elif dataset_id and not re.fullmatch(r'\d{5,30}', dataset_id):
            flash('Meta Dataset ID must contain 5 to 30 digits.', 'error')
        else:
            current_user.meta_pixel_id = pixel_id
            current_user.meta_dataset_id = dataset_id
            if access_token:
                current_user.meta_access_token_enc = encrypt_secret(access_token)
            db.session.commit()
            flash('Your Meta integration settings have been saved securely.', 'success')
            return redirect(url_for('meta_integration'))
    return render_template('meta_integration.html',
        meta_pixel_id=current_user.meta_pixel_id or '',
        meta_dataset_id=current_user.meta_dataset_id or '',
        meta_configured=bool(current_user.meta_access_token_enc))

@app.post('/meta/integration/test')
@login_required
def meta_integration_test():
    dataset_id = (current_user.meta_dataset_id or current_user.meta_pixel_id or '').strip()
    access_token = decrypt_secret(current_user.meta_access_token_enc)
    test_code = (request.form.get('test_event_code') or '').strip()
    if not valid_meta_pixel_id(dataset_id):
        flash('Test failed: save a valid Meta Dataset ID first.', 'error')
        return redirect(url_for('meta_integration'))
    if not access_token:
        flash('Test failed: save your Meta CAPI access token first.', 'error')
        return redirect(url_for('meta_integration'))
    if not re.fullmatch(r'[A-Za-z0-9_-]{3,100}', test_code):
        flash('Test failed: enter the Test Event Code from your own Events Manager → Test Events.', 'error')
        return redirect(url_for('meta_integration'))
    test_external_id = meta_external_id(f'tolipage-test-connection:{current_user.id}')
    body = {'data': [{
        'event_name': 'TestConnection',
        'event_time': int(datetime.now(timezone.utc).timestamp()),
        'event_id': f'tolipage-test-{secrets.token_hex(12)}',
        'action_source': 'website',
        'user_data': {'external_id': [test_external_id]},
        'custom_data': {'content_name': 'Tolipage customer Meta CAPI connection test'}
    }], 'test_event_code': test_code}
    try:
        sent, response_text = post_meta_capi(dataset_id, access_token, body, 'TestConnection')
        try: result = json.loads(response_text or '{}')
        except (TypeError, ValueError): result = {}
        if sent:
            flash('Test event accepted by Meta. Open this customer’s Events Manager → Test Events and confirm TestConnection.', 'success')
        else:
            error = result.get('error') if isinstance(result, dict) else None
            message = error.get('message') if isinstance(error, dict) else ''
            flash(f'Meta rejected the test event: {str(message or response_text or "Unknown Meta error")[:300]}', 'error')
    except requests.RequestException:
        app.logger.warning('Customer Meta test event failed for user %s', current_user.id)
        flash('Could not reach Meta. Please try again.', 'error')
    return redirect(url_for('meta_integration'))


@app.post('/telegram/disconnect')
@login_required
def telegram_disconnect():
    bot = TelegramBot.query.filter_by(user_id=current_user.id).first()
    if bot:
        token = decrypt_secret(bot.bot_token_enc)
        if token:
            try: tg_call(token, 'deleteWebhook', {'drop_pending_updates': False})
            except Exception: app.logger.warning('Customer webhook deletion failed')
        bot.connected = False; db.session.commit()
    flash('Telegram connection disconnected.', 'success'); return redirect(url_for('telegram_connect'))

@app.get('/join/<slug>')
def telegram_join(slug):
    page = Page.query.filter_by(slug=slug).first_or_404()

    if page.status != 'published':
        abort(404, description='This page is not published.')

    bot = TelegramBot.query.filter_by(
        user_id=page.user_id,
        connected=True
    ).first()

    if not bot:
        abort(503, description='The page owner has not connected Telegram tracking yet.')

    token = decrypt_secret(bot.bot_token_enc)

    if not token:
        abort(503, description='Telegram credentials unavailable. Ask the page owner to reconnect.')

    # Reuse this browser session's invite for this page. The opaque database
    # ID is stored in the signed session; the secret invite URL stays in DB.
    cached_invites = session.get('tp_invite_cache', {})
    cached_id = cached_invites.get(str(page.id)) if isinstance(cached_invites, dict) else None
    if cached_id:
        cached_invite = TelegramInvite.query.filter_by(
            id=cached_id, page_id=page.id, telegram_bot_id=bot.id
        ).first()
        if cached_invite:
            return redirect(cached_invite.invite_url)

    try:
        result = tg_call(
            token,
            'createChatInviteLink',
            {
                'chat_id': bot.channel_id,
                'creates_join_request': True,
                'name': f'tp-{page.slug[:20]}-{secrets.token_hex(4)}'
            }
        )

        # Ad identifiers are stored only after the visitor accepts tracking.
        consented = bool(page.smart_tracking and (request.args.get('meta_consent') == '1' or request.cookies.get('tp_consent') == '1'))
        attr = session.get('tp_attribution', {})
        fbc = fbp = ip = agent = ''
        if consented:
            # Use the timestamp from the original landing-page ad click,
            # not the later Telegram button click, when constructing fbc.
            fbc = request.cookies.get('_fbc', '')[:500] or (
                f"fb.1.{int(attr.get('fbclid_timestamp') or int(time.time() * 1000))}.{attr['fbclid']}"
                if attr.get('fbclid') else ''
            )
            fbp = request.cookies.get('_fbp', '')[:500]
            ip, agent = client_ip(), request.user_agent.string[:1000]

        invite = TelegramInvite(
            page_id=page.id,
            telegram_bot_id=bot.id,
            chat_id=bot.channel_id,
            invite_url=result['invite_link'],
            source=attr.get('source', 'direct'),
            utm_campaign=attr.get('utm_campaign', '')[:250],
            utm_medium=attr.get('utm_medium', '')[:250],
            utm_content=attr.get('utm_content', '')[:250],
            utm_term=attr.get('utm_term', '')[:250],
            fbc=fbc[:500],
            fbp=fbp,
            client_ip=ip,
            user_agent=agent,
            event_source_url=attr.get('event_source_url', request.url)[:1500],
            consented=consented,
            event_id=secrets.token_hex(16)
        )

        db.session.add(invite)
        db.session.add(PageClick(
            page_id=page.id, source=attr.get('source', 'direct'),
            utm_campaign=attr.get('utm_campaign', '')[:250],
            utm_medium=attr.get('utm_medium', '')[:250],
            utm_content=attr.get('utm_content', '')[:250],
            utm_term=attr.get('utm_term', '')[:250]
        ))
        db.session.commit()

        cached_invites = dict(cached_invites) if isinstance(cached_invites, dict) else {}
        cached_invites[str(page.id)] = invite.id
        # Keep the cookie small and bounded as visitors open multiple pages.
        if len(cached_invites) > 20:
            cached_invites = dict(list(cached_invites.items())[-20:])
        session['tp_invite_cache'] = cached_invites

        return redirect(result['invite_link'])

    except ValueError as exc:
        # Telegram returns HTTP 429 with a retry_after hint when invite-link
        # creation is rate-limited. Surface this as a temporary rate limit,
        # not a server error, and tell browsers when to retry.
        detail = str(exc)
        retry_match = re.search(r'retry after\s+(\d+)', detail, re.IGNORECASE)
        if retry_match:
            retry_after = max(1, min(int(retry_match.group(1)), 3600))
            app.logger.warning(
                'Telegram rate-limited invite creation for page %s; retry after %s seconds',
                page.slug, retry_after
            )
            response = make_response(render_template(
                'error.html',
                code=429,
                message=f'Telegram is receiving too many requests right now. Please wait {retry_after} seconds, then try again.'
            ), 429)
            response.headers['Retry-After'] = str(retry_after)
            return response
        app.logger.exception('Tracked invite creation failed for page %s', page.slug)
        abort(503, description='Telegram could not create a tracked invite link right now. Please try again shortly.')
    except (requests.RequestException, KeyError):
        app.logger.exception(
            'Tracked invite creation failed for page %s',
            page.slug
        )
        abort(
            503,
            description='Telegram could not create a tracked invite link right now. Please try again shortly.'
        )

def post_meta_capi(pixel_id, access_token, body, event_name):
    """Send one server event to Meta and preserve the complete API response for diagnostics."""
    version = os.environ.get('META_API_VERSION', 'v25.0').strip()
    endpoint = f'https://graph.facebook.com/{version}/{pixel_id}/events'
    # Meta's direct CAPI integration expects the access token as a request
    # parameter, separate from the event JSON payload.
    response = requests.post(
        endpoint,
        params={'access_token': access_token},
        json=body,
        timeout=20
    )
    response_text = (response.text or '')[:3000]
    try:
        result = response.json()
    except ValueError:
        result = {}
    api_error = result.get('error') if isinstance(result, dict) else None
    accepted = (
        response.ok
        and not api_error
        and isinstance(result, dict)
        and int(result.get('events_received') or 0) > 0
    )
    if not accepted:
        detail = api_error or result or response_text or 'Unknown Meta API response'
        app.logger.error(
            'Meta CAPI rejected %s for Pixel %s (HTTP %s): %s',
            event_name, pixel_id, response.status_code, str(detail)[:1200]
        )
    else:
        app.logger.info(
            'Meta CAPI accepted %s for Pixel %s; events_received=%s',
            event_name, pixel_id, result.get('events_received')
        )
    return accepted, response_text


def send_meta_join(event, invite):
    if not invite.consented:
        event.meta_status = 'no_consent'; db.session.commit(); return
    page = db.session.get(Page, event.page_id)
    if not page: event.meta_status = 'failed'; db.session.commit(); return
    owner = db.session.get(User, page.user_id); access_token = decrypt_secret(owner.meta_access_token_enc) if owner else ''
    pixel_id = (page.dataset_id or (owner.meta_dataset_id if owner else '') or page.pixel_id or (owner.meta_pixel_id if owner else '') or '').strip()
    if not valid_meta_pixel_id(pixel_id) or not access_token: event.meta_status = 'not_configured'; db.session.commit(); return
    tg_user_id = str(event.telegram_user_id or '')
    user_data = {'external_id': [meta_external_id(tg_user_id)]} if tg_user_id else {}
    if invite.fbc: user_data['fbc'] = invite.fbc
    if invite.fbp: user_data['fbp'] = invite.fbp
    if invite.client_ip: user_data['client_ip_address'] = invite.client_ip
    if invite.user_agent: user_data['client_user_agent'] = invite.user_agent
    body = {'data': [{'event_name': 'CompleteRegistration', 'event_time': int(datetime.now(timezone.utc).timestamp()),
        'event_id': event.event_id or secrets.token_hex(16), 'action_source': 'chat',
        'user_data': user_data,
        'custom_data': {'content_name': 'Verified Telegram channel join', 'content_category': 'telegram_join'}}]}
    test_code = os.environ.get('META_TEST_EVENT_CODE', '').strip()
    if test_code: body['test_event_code'] = test_code
    version = os.environ.get('META_API_VERSION', 'v25.0')
    try:
        sent, meta_response = post_meta_capi(pixel_id, access_token, body, 'CompleteRegistration')
        event.meta_response = meta_response
        event.meta_status = 'sent' if sent else 'failed'
    except (requests.RequestException, ValueError): app.logger.exception('Meta CAPI event delivery failed'); event.meta_status = 'failed'
    db.session.commit()

def send_meta_join_request(request_event, invite):
    if not invite.consented:
        request_event.meta_status = 'no_consent'; db.session.commit(); return
    page = db.session.get(Page, request_event.page_id)
    if not page:
        request_event.meta_status = 'failed'; db.session.commit(); return
    owner = db.session.get(User, page.user_id)
    access_token = decrypt_secret(owner.meta_access_token_enc) if owner else ''
    pixel_id = (page.dataset_id or (owner.meta_dataset_id if owner else '') or page.pixel_id or (owner.meta_pixel_id if owner else '') or '').strip()
    if not valid_meta_pixel_id(pixel_id) or not access_token:
        request_event.meta_status = 'not_configured'; db.session.commit(); return
    tg_user_id = str(request_event.telegram_user_id or '')
    user_data = {'external_id': [meta_external_id(tg_user_id)]} if tg_user_id else {}
    if invite.fbc: user_data['fbc'] = invite.fbc
    if invite.fbp: user_data['fbp'] = invite.fbp
    if invite.client_ip: user_data['client_ip_address'] = invite.client_ip
    if invite.user_agent: user_data['client_user_agent'] = invite.user_agent
    body = {'data': [{'event_name': 'Subscribe', 'event_time': int(datetime.now(timezone.utc).timestamp()),
        'event_id': request_event.event_id, 'action_source': 'chat',
        'user_data': user_data,
        'custom_data': {'content_name': 'Telegram Join Request', 'content_category': 'telegram_join_request'}}]}
    test_code = os.environ.get('META_TEST_EVENT_CODE', '').strip()
    if test_code: body['test_event_code'] = test_code
    version = os.environ.get('META_API_VERSION', 'v25.0')
    try:
        sent, meta_response = post_meta_capi(pixel_id, access_token, body, 'Subscribe')
        request_event.meta_response = meta_response
        request_event.meta_status = 'sent' if sent else 'failed'
    except (requests.RequestException, ValueError):
        app.logger.exception('Meta CAPI join-request delivery failed'); request_event.meta_status = 'failed'
    db.session.commit()

@app.post('/telegram/webhook/<hook_key>')
@csrf.exempt
def telegram_customer_webhook(hook_key):
    bot = TelegramBot.query.filter_by(webhook_key=hook_key, connected=True).first()
    if not bot: abort(404)
    supplied = request.headers.get('X-Telegram-Bot-Api-Secret-Token', '')
    if not secrets.compare_digest(supplied, bot.webhook_secret): abort(403)
    payload = request.get_json(silent=True) or {}
    join_request = payload.get('chat_join_request')
    if join_request:
        if str((join_request.get('chat') or {}).get('id', '')) != str(bot.channel_id):
            return {'ok': True, 'ignored': True}
        tg_user = join_request.get('from') or {}
        tg_id = tg_user.get('id')
        invite_url = (join_request.get('invite_link') or {}).get('invite_link')
        if not tg_id or tg_user.get('is_bot') or not invite_url:
            return {'ok': True, 'unattributed': True}
        invite = TelegramInvite.query.filter_by(invite_url=invite_url, telegram_bot_id=bot.id, chat_id=str(bot.channel_id)).first()
        if not invite:
            return {'ok': True, 'unattributed': True}
        page = db.session.get(Page, invite.page_id)
        if not page or page.user_id != bot.user_id:
            return {'ok': True, 'ignored': True}
        # Count one join request per Telegram account per landing page, even if
        # the same account requests again through a newly generated invite link.
        existing_request = JoinRequestEvent.query.filter_by(page_id=page.id, telegram_user_id=str(tg_id)).first()
        if existing_request:
            # A repeated Telegram update for the same account/page must never
            # trigger another Subscribe API call, even if the first delivery
            # failed. This keeps one incoming join request = at most one send.
            return {'ok': True, 'duplicate_request': True}
        req_event = JoinRequestEvent(page_id=invite.page_id, telegram_user_id=str(tg_id), invite_id=invite.id,
            event_id=telegram_event_id(invite.id, tg_id),
            meta_status='pending')
        db.session.add(req_event)
        try:
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            duplicate_request = JoinRequestEvent.query.filter_by(
                page_id=page.id,
                telegram_user_id=str(tg_id)
            ).first()
            if duplicate_request:
                return {'ok': True, 'duplicate_request': True}
            raise
        if page.smart_tracking:
            send_meta_join_request(req_event, invite)
        else:
            req_event.meta_status = 'tracking_disabled'
            db.session.commit()
        return {'ok': True, 'join_request_tracked': True, 'meta_status': req_event.meta_status}
    update = payload.get('chat_member')
    if not update: return {'ok': True, 'ignored': True}
    if str((update.get('chat') or {}).get('id', '')) != str(bot.channel_id): return {'ok': True, 'ignored': True}
    old, new = update.get('old_chat_member') or {}, update.get('new_chat_member') or {}
    old_status, new_status = old.get('status', 'left'), new.get('status', 'left')
    is_member = new_status in ('member', 'administrator', 'creator') or (new_status == 'restricted' and bool(new.get('is_member')))
    was_member = old_status in ('member', 'administrator', 'creator') or (old_status == 'restricted' and bool(old.get('is_member')))
    tg_user = new.get('user') or {}; tg_id = tg_user.get('id')
    if not is_member or was_member or not tg_id or tg_user.get('is_bot'): return {'ok': True, 'ignored': True}
    invite_url = (update.get('invite_link') or {}).get('invite_link')
    invite = TelegramInvite.query.filter_by(invite_url=invite_url, telegram_bot_id=bot.id, chat_id=str(bot.channel_id)).first() if invite_url else None
    if not invite: return {'ok': True, 'unattributed': True}
    page = db.session.get(Page, invite.page_id)
    if not page or page.user_id != bot.user_id: return {'ok': True, 'ignored': True}
    existing = JoinEvent.query.filter_by(invite_id=invite.id, telegram_user_id=str(tg_id)).first()
    if existing:
        if page.smart_tracking and existing.meta_status == 'failed': send_meta_join(existing, invite)
        return {'ok': True, 'duplicate': True}
    # A tracked invite can be used by many people. Each verified member needs
    # a distinct Meta event ID; reusing invite.event_id caused UNIQUE collisions.
    verified_event_id = telegram_event_id(invite.id, tg_id)
    event = JoinEvent(
        page_id=invite.page_id,
        telegram_user_id=str(tg_id),
        invite_id=invite.id,
        event_id=verified_event_id,
        meta_status='pending'
    )
    db.session.add(event)
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        duplicate_join = JoinEvent.query.filter_by(
            invite_id=invite.id,
            telegram_user_id=str(tg_id)
        ).first()
        if duplicate_join:
            return {'ok': True, 'duplicate': True}
        raise
    if page.smart_tracking:
        send_meta_join(event, invite)
    else:
        event.meta_status = 'tracking_disabled'
        db.session.commit()
    return {'ok': True, 'verified_join': True}

@app.post('/telegram/webhook')
@csrf.exempt
def legacy_telegram_webhook(): return {'ok': True, 'ignored': True, 'message': 'Connect your own bot in Telegram settings.'}

@app.post('/analytics/ad-spend')
@login_required
def save_ad_spend():
    period = request.form.get('period', 'today').strip().lower()
    if period not in ('today', 'yesterday', '7', '30', 'all'):
        abort(400)

    def money_value(field):
        raw = request.form.get(field, '0').strip() or '0'
        try:
            value = float(raw)
        except (TypeError, ValueError):
            abort(400, description='Enter a valid non-negative amount.')
        if value != value or value < 0 or value > 1000000000000:
            abort(400, description='Enter a valid non-negative amount.')
        return round(value, 2)

    ad_name = (request.form.get('ad_name') or '(not set)').strip()[:250] or '(not set)'
    campaign = (request.form.get('campaign') or '(not set)').strip()[:250] or '(not set)'
    source = (request.form.get('source') or 'direct').strip()[:100] or 'direct'
    medium = (request.form.get('medium') or '(not set)').strip()[:250] or '(not set)'
    spend = money_value('spend')
    revenue = money_value('revenue')

    record = AdSpend.query.filter_by(
        user_id=current_user.id, period=period, ad_name=ad_name,
        campaign=campaign, source=source, medium=medium
    ).first()
    if record is None:
        record = AdSpend(
            user_id=current_user.id, period=period, ad_name=ad_name,
            campaign=campaign, source=source, medium=medium
        )
        db.session.add(record)
    record.spend = spend
    record.revenue = revenue
    db.session.commit()
    flash('Ad spend and revenue saved for this reporting period.', 'success')
    return redirect(url_for('analytics', period=period))


@app.get('/analytics')
@login_required
def analytics():
    period = request.args.get('period', 'today').strip().lower()

    allowed_periods = ['today', 'yesterday', '7', '30', 'all']
    if period not in allowed_periods:
        period = 'today'

    ist = timezone(timedelta(hours=5, minutes=30))
    local_now = datetime.now(timezone.utc).astimezone(ist)

    today_start = local_now.replace(
        hour=0, minute=0, second=0, microsecond=0
    )

    start_local = None
    end_local = None

    if period == 'today':
        start_local = today_start
        end_local = today_start + timedelta(days=1)

    elif period == 'yesterday':
        start_local = today_start - timedelta(days=1)
        end_local = today_start

    elif period == '7':
        start_local = today_start - timedelta(days=6)
        end_local = today_start + timedelta(days=1)

    elif period == '30':
        start_local = today_start - timedelta(days=29)
        end_local = today_start + timedelta(days=1)

    start_utc = start_local.astimezone(timezone.utc) if start_local else None
    end_utc = end_local.astimezone(timezone.utc) if end_local else None

    pages = Page.query.filter_by(user_id=current_user.id).all()

    rows = [
        {'page': page, **page_stats(page, start_utc, end_utc)}
        for page in pages
    ]

    # Traffic-source breakdown uses only source values already recorded by
    # Tolipage. Join conversions are attributed through their tracked invite.
    page_ids = [page.id for page in pages]
    source_totals = {}
    def add_source(source, metric, count):
        key = ('direct' if (source or '').lower() == 'telegram_join' else (source or 'direct'))[:100]
        item = source_totals.setdefault(key, {
            'source': key, 'views': 0, 'clicks': 0,
            'join_requests': 0, 'joins': 0
        })
        item[metric] += int(count or 0)

    if page_ids:
        view_query = db.session.query(PageView.source, db.func.count(PageView.id)).filter(
            PageView.page_id.in_(page_ids)
        )
        click_query = db.session.query(PageClick.source, db.func.count(PageClick.id)).filter(
            PageClick.page_id.in_(page_ids)
        )
        request_query = db.session.query(TelegramInvite.source, db.func.count(JoinRequestEvent.id)).join(
            JoinRequestEvent, JoinRequestEvent.invite_id == TelegramInvite.id
        ).filter(JoinRequestEvent.page_id.in_(page_ids))
        join_query = db.session.query(TelegramInvite.source, db.func.count(JoinEvent.id)).join(
            JoinEvent, JoinEvent.invite_id == TelegramInvite.id
        ).filter(JoinEvent.page_id.in_(page_ids))

        grouped_queries = (
            (view_query, PageView, PageView.source, 'views'),
            (click_query, PageClick, PageClick.source, 'clicks'),
            (request_query, JoinRequestEvent, TelegramInvite.source, 'join_requests'),
            (join_query, JoinEvent, TelegramInvite.source, 'joins')
        )
        for query, model, source_column, metric in grouped_queries:
            if start_utc is not None:
                query = query.filter(model.created_at >= start_utc)
            if end_utc is not None:
                query = query.filter(model.created_at < end_utc)
            for source_value, count in query.group_by(source_column).all():
                add_source(source_value, metric, count)

    source_rows = sorted(
        source_totals.values(),
        key=lambda item: (item['joins'], item['join_requests'], item['clicks'], item['views']),
        reverse=True
    )
    for item in source_rows:
        item['join_rate'] = round(item['joins'] / item['join_requests'] * 100, 1) if item['join_requests'] else 0
        item['request_rate'] = round(item['join_requests'] / item['views'] * 100, 1) if item['views'] else 0

    # UTM campaign report: campaign attribution is stored on each recorded
    # view/click/invite. Existing historical rows remain unattributed.
    campaign_totals = {}
    def add_campaign(campaign, source_value, medium, metric, count):
        key = (campaign or '(not set)', 'direct' if (source_value or '').lower() == 'telegram_join' else (source_value or 'direct'), medium or '(not set)')
        item = campaign_totals.setdefault(key, {
            'campaign': key[0], 'source': key[1], 'medium': key[2],
            'views': 0, 'clicks': 0, 'join_requests': 0, 'joins': 0
        })
        item[metric] += int(count or 0)

    if page_ids:
        campaign_queries = (
            (db.session.query(PageView.utm_campaign, PageView.source, PageView.utm_medium,
                              db.func.count(PageView.id)).filter(PageView.page_id.in_(page_ids)),
             PageView, PageView.utm_campaign, PageView.source, PageView.utm_medium, 'views'),
            (db.session.query(PageClick.utm_campaign, PageClick.source, PageClick.utm_medium,
                              db.func.count(PageClick.id)).filter(PageClick.page_id.in_(page_ids)),
             PageClick, PageClick.utm_campaign, PageClick.source, PageClick.utm_medium, 'clicks'),
            (db.session.query(TelegramInvite.utm_campaign, TelegramInvite.source, TelegramInvite.utm_medium,
                              db.func.count(JoinRequestEvent.id)).join(
                 JoinRequestEvent, JoinRequestEvent.invite_id == TelegramInvite.id
             ).filter(JoinRequestEvent.page_id.in_(page_ids)),
             JoinRequestEvent, TelegramInvite.utm_campaign, TelegramInvite.source, TelegramInvite.utm_medium, 'join_requests'),
            (db.session.query(TelegramInvite.utm_campaign, TelegramInvite.source, TelegramInvite.utm_medium,
                              db.func.count(JoinEvent.id)).join(
                 JoinEvent, JoinEvent.invite_id == TelegramInvite.id
             ).filter(JoinEvent.page_id.in_(page_ids)),
             JoinEvent, TelegramInvite.utm_campaign, TelegramInvite.source, TelegramInvite.utm_medium, 'joins')
        )
        for query, model, campaign_col, source_col, medium_col, metric in campaign_queries:
            if start_utc is not None:
                query = query.filter(model.created_at >= start_utc)
            if end_utc is not None:
                query = query.filter(model.created_at < end_utc)
            for campaign, source_value, medium, count in query.group_by(
                campaign_col, source_col, medium_col
            ).all():
                add_campaign(campaign, source_value, medium, metric, count)

    campaign_rows = sorted(
        campaign_totals.values(),
        key=lambda item: (item['joins'], item['join_requests'], item['clicks'], item['views']),
        reverse=True
    )
    campaign_financials = {}
    for record in AdSpend.query.filter_by(user_id=current_user.id, period=period).all():
        key = (record.campaign or '(not set)', record.source or 'direct', record.medium or '(not set)')
        totals = campaign_financials.setdefault(key, {'spend': 0.0, 'revenue': 0.0})
        totals['spend'] += float(record.spend or 0)
        totals['revenue'] += float(record.revenue or 0)

    for item in campaign_rows:
        item['join_rate'] = round(item['joins'] / item['join_requests'] * 100, 1) if item['join_requests'] else 0
        item['request_rate'] = round(item['join_requests'] / item['views'] * 100, 1) if item['views'] else 0
        financials = campaign_financials.get((item['campaign'], item['source'], item['medium']), {})
        item['spend'] = round(financials.get('spend', 0.0), 2)
        item['revenue'] = round(financials.get('revenue', 0.0), 2)
        item['cost_per_join'] = round(item['spend'] / item['joins'], 2) if item['joins'] else None
        item['roas'] = round(item['revenue'] / item['spend'], 2) if item['spend'] else None
        item['roi'] = round((item['revenue'] - item['spend']) / item['spend'] * 100, 1) if item['spend'] else None


    # Ad-level report groups the already captured utm_content (Meta ad name).
    ad_totals = {}
    def add_ad(ad_name, campaign, source_value, medium, metric, count):
        key = (ad_name or '(not set)', campaign or '(not set)',
               'direct' if (source_value or '').lower() == 'telegram_join' else (source_value or 'direct'),
               medium or '(not set)')
        item = ad_totals.setdefault(key, {'ad_name': key[0], 'campaign': key[1], 'source': key[2],
            'medium': key[3], 'views': 0, 'clicks': 0, 'join_requests': 0, 'joins': 0})
        item[metric] += int(count or 0)

    if page_ids:
        ad_queries = (
            (db.session.query(PageView.utm_content, PageView.utm_campaign, PageView.source, PageView.utm_medium, db.func.count(PageView.id)).filter(PageView.page_id.in_(page_ids)), PageView, PageView.utm_content, PageView.utm_campaign, PageView.source, PageView.utm_medium, 'views'),
            (db.session.query(PageClick.utm_content, PageClick.utm_campaign, PageClick.source, PageClick.utm_medium, db.func.count(PageClick.id)).filter(PageClick.page_id.in_(page_ids)), PageClick, PageClick.utm_content, PageClick.utm_campaign, PageClick.source, PageClick.utm_medium, 'clicks'),
            (db.session.query(TelegramInvite.utm_content, TelegramInvite.utm_campaign, TelegramInvite.source, TelegramInvite.utm_medium, db.func.count(JoinRequestEvent.id)).join(JoinRequestEvent, JoinRequestEvent.invite_id == TelegramInvite.id).filter(JoinRequestEvent.page_id.in_(page_ids)), JoinRequestEvent, TelegramInvite.utm_content, TelegramInvite.utm_campaign, TelegramInvite.source, TelegramInvite.utm_medium, 'join_requests'),
            (db.session.query(TelegramInvite.utm_content, TelegramInvite.utm_campaign, TelegramInvite.source, TelegramInvite.utm_medium, db.func.count(JoinEvent.id)).join(JoinEvent, JoinEvent.invite_id == TelegramInvite.id).filter(JoinEvent.page_id.in_(page_ids)), JoinEvent, TelegramInvite.utm_content, TelegramInvite.utm_campaign, TelegramInvite.source, TelegramInvite.utm_medium, 'joins')
        )
        for query, model, ad_col, campaign_col, source_col, medium_col, metric in ad_queries:
            if start_utc is not None:
                query = query.filter(model.created_at >= start_utc)
            if end_utc is not None:
                query = query.filter(model.created_at < end_utc)
            for ad_name, campaign, source_value, medium, count in query.group_by(ad_col, campaign_col, source_col, medium_col).all():
                add_ad(ad_name, campaign, source_value, medium, metric, count)

    ad_rows = sorted(ad_totals.values(), key=lambda item: (item['joins'], item['join_requests'], item['clicks'], item['views']), reverse=True)
    saved_ad_spend = {
        (record.ad_name, record.campaign, record.source, record.medium): record
        for record in AdSpend.query.filter_by(user_id=current_user.id, period=period).all()
    }
    for item in ad_rows:
        item['join_rate'] = round(item['joins'] / item['join_requests'] * 100, 1) if item['join_requests'] else 0
        spend_record = saved_ad_spend.get((item['ad_name'], item['campaign'], item['source'], item['medium']))
        item['spend'] = spend_record.spend if spend_record else 0
        item['revenue'] = spend_record.revenue if spend_record else 0
        item['cost_per_join'] = round(item['spend'] / item['joins'], 2) if item['joins'] else None
        item['roas'] = round(item['revenue'] / item['spend'], 2) if item['spend'] else None
        item['roi'] = round((item['revenue'] - item['spend']) / item['spend'] * 100, 1) if item['spend'] else None

    period_labels = {
        'today': 'Today',
        'yesterday': 'Yesterday',
        '7': 'Last 7 Days',
        '30': 'Last 30 Days',
        'all': 'All Time'
    }

    return render_template(
        'analytics.html',
        rows=rows,
        source_rows=source_rows,
        campaign_rows=campaign_rows,
        ad_rows=ad_rows,
        period=period,
        period_label=period_labels[period]
    )


@app.get('/admin')
@login_required
def admin():
    if current_user.role != 'admin': abort(403)
    return render_template('admin.html', users=User.query.order_by(User.created_at.desc()).all(), pages=Page.query.order_by(Page.created_at.desc()).all())

@app.get('/admin/customers/<int:user_id>')
@login_required
def admin_customer_detail(user_id):
    if current_user.role != 'admin': abort(403)
    customer = db.session.get(User, user_id) or abort(404)
    pages = Page.query.filter_by(user_id=customer.id).order_by(Page.created_at.desc()).all()
    page_rows = []
    totals = {'views': 0, 'clicks': 0, 'join_requests': 0, 'joins': 0}
    for page in pages:
        metrics = page_stats(page)
        page_rows.append({'page': page, 'metrics': metrics})
        for key in totals:
            totals[key] += metrics[key]
    bot = TelegramBot.query.filter_by(user_id=customer.id).first()
    ad_spend = AdSpend.query.filter_by(user_id=customer.id).order_by(AdSpend.updated_at.desc()).all()
    spend_total = sum(item.spend or 0 for item in ad_spend)
    revenue_total = sum(item.revenue or 0 for item in ad_spend)
    return render_template('admin_customer.html', customer=customer, page_rows=page_rows,
                           totals=totals, bot=bot, ad_spend=ad_spend,
                           spend_total=spend_total, revenue_total=revenue_total)


@app.get('/admin/customers/export.csv')
@login_required
def admin_customers_export():
    if current_user.role != 'admin': abort(403)
    output = StringIO()
    writer = csv.writer(output)
    writer.writerow(['Customer ID', 'Name', 'Email', 'Role', 'Account Created',
                     'Telegram Connected', 'Meta Pixel ID', 'Page Title', 'Page Slug',
                     'Page Status', 'Page Created', 'Views', 'Clicks', 'Join Requests',
                     'Verified Joins'])
    customers = User.query.order_by(User.created_at.desc()).all()
    for customer in customers:
        bot = TelegramBot.query.filter_by(user_id=customer.id).first()
        pages = Page.query.filter_by(user_id=customer.id).order_by(Page.created_at.desc()).all()
        if not pages:
            writer.writerow([customer.id, customer.name, customer.email, customer.role,
                             customer.created_at.isoformat() if customer.created_at else '',
                             'Yes' if bot and bot.connected else 'No', customer.meta_pixel_id or '',
                             '', '', '', '', 0, 0, 0, 0])
        for page in pages:
            metrics = page_stats(page)
            writer.writerow([customer.id, customer.name, customer.email, customer.role,
                             customer.created_at.isoformat() if customer.created_at else '',
                             'Yes' if bot and bot.connected else 'No', customer.meta_pixel_id or '',
                             page.title, page.slug, page.status,
                             page.created_at.isoformat() if page.created_at else '',
                             metrics['views'], metrics['clicks'], metrics['join_requests'],
                             metrics['joins']])
    response = make_response('\ufeff' + output.getvalue())
    response.headers['Content-Type'] = 'text/csv; charset=utf-8'
    response.headers['Content-Disposition'] = 'attachment; filename=tolipage-customers.csv'
    return response


@app.post('/admin/users/<int:user_id>/role')
@login_required
def admin_role(user_id):
    if current_user.role != 'admin': abort(403)
    user = db.session.get(User, user_id) or abort(404)
    if user.id != current_user.id: user.role = 'admin' if request.form.get('role') == 'admin' else 'user'; db.session.commit()
    return redirect(url_for('admin'))

@app.get('/health')
def health():
    try: db.session.execute(db.text('SELECT 1')); return {'status': 'ok', 'database': 'connected'}
    except Exception: app.logger.exception('Health check failed'); return {'status': 'error', 'database': 'unavailable'}, 503

@app.errorhandler(403)
def forbidden(_): return render_template('error.html', code=403, message='You do not have permission to view this page.'), 403
@app.errorhandler(404)
def not_found(_): return render_template('error.html', code=404, message='The page you requested could not be found.'), 404

def bootstrap():
    with app.app_context():
        db.create_all()
        from sqlalchemy import inspect
        migrations = {
            'user': {'meta_access_token_enc': "TEXT DEFAULT ''", 'meta_pixel_id': "VARCHAR(40) DEFAULT ''", 'meta_dataset_id': "VARCHAR(40) DEFAULT ''"},
            'page': {'dataset_id': "VARCHAR(40) DEFAULT ''", 'sections_json': "TEXT NOT NULL DEFAULT '[]'", 'image_style_json': "TEXT NOT NULL DEFAULT '{}'", 'design_json': "TEXT NOT NULL DEFAULT '{}'", 'smart_tracking': 'BOOLEAN NOT NULL DEFAULT FALSE'},
            'page_view': {'utm_campaign': "VARCHAR(250) DEFAULT ''", 'utm_medium': "VARCHAR(250) DEFAULT ''", 'utm_content': "VARCHAR(250) DEFAULT ''", 'utm_term': "VARCHAR(250) DEFAULT ''"},
            'page_click': {'utm_campaign': "VARCHAR(250) DEFAULT ''", 'utm_medium': "VARCHAR(250) DEFAULT ''", 'utm_content': "VARCHAR(250) DEFAULT ''", 'utm_term': "VARCHAR(250) DEFAULT ''"},
            'telegram_invite': {'source': "VARCHAR(100) DEFAULT 'direct'", 'utm_campaign': "VARCHAR(250) DEFAULT ''", 'utm_medium': "VARCHAR(250) DEFAULT ''", 'utm_content': "VARCHAR(250) DEFAULT ''", 'utm_term': "VARCHAR(250) DEFAULT ''", 'fbc': "VARCHAR(500) DEFAULT ''", 'fbp': "VARCHAR(500) DEFAULT ''",
                'client_ip': "VARCHAR(80) DEFAULT ''", 'user_agent': "VARCHAR(1000) DEFAULT ''", 'event_source_url': "VARCHAR(1500) DEFAULT ''",
                'consented': 'BOOLEAN NOT NULL DEFAULT FALSE', 'event_id': 'VARCHAR(80)', 'telegram_bot_id': 'INTEGER', 'chat_id': "VARCHAR(80) DEFAULT ''"},
            'join_event': {'invite_id': 'INTEGER', 'event_id': 'VARCHAR(80)', 'meta_status': "VARCHAR(30) DEFAULT 'not_sent'", 'meta_response': "TEXT DEFAULT ''"}}
        with db.engine.begin() as conn:
            for table, additions in migrations.items():
                insp = inspect(db.engine)
                if table not in insp.get_table_names(): continue
                present = {c['name'] for c in insp.get_columns(table)}
                for col, definition in additions.items():
                    if col not in present: conn.execute(db.text(f'ALTER TABLE "{table}" ADD COLUMN "{col}" {definition}'))
        # Historical data may contain duplicate requests from the same Telegram
        # account through different invite links. Keep the earliest event per page/account.
        with db.engine.begin() as conn:
            conn.execute(db.text(
                "DELETE FROM join_request_event WHERE id NOT IN "
                "(SELECT MIN(id) FROM join_request_event GROUP BY page_id, telegram_user_id)"
            ))
            conn.execute(db.text(
                "CREATE UNIQUE INDEX IF NOT EXISTS uq_join_request_page_user "
                "ON join_request_event (page_id, telegram_user_id)"
            ))
        admin_email = os.environ.get('ADMIN_EMAIL', '').strip().lower()
        admin_password = os.environ.get('ADMIN_PASSWORD', '')
        if admin_email:
            admin_user = User.query.filter_by(email=admin_email).first()
            if admin_user:
                if admin_user.role != 'admin':
                    admin_user.role = 'admin'
                    db.session.commit()
            elif admin_password:
                admin_user = User(name='Tolipage Admin', email=admin_email, role='admin')
                admin_user.set_password(admin_password)
                db.session.add(admin_user)
                db.session.commit()

# Run schema creation/migrations after Gunicorn has bound its HTTP port.
# The homepage and health probe remain lightweight during service startup.
_bootstrap_ready = False
_bootstrap_lock = threading.Lock()

@app.before_request
def ensure_database_ready():
    global _bootstrap_ready
    if request.endpoint in ('home', 'health', 'static'):
        return None
    if _bootstrap_ready:
        return None
    with _bootstrap_lock:
        if not _bootstrap_ready:
            try:
                bootstrap()
                _bootstrap_ready = True
            except Exception:
                db.session.rollback()
                app.logger.exception('Database bootstrap/migration failed on first data request')
                return jsonify(error='Database setup is temporarily unavailable. Please retry shortly.'), 503
    return None
sys.modules.setdefault('app', sys.modules[__name__])
import auth_patch
if __name__ == '__main__':
    app.run(host='0.0.0.0', port=int(os.environ.get('PORT', 5000)), debug=False)