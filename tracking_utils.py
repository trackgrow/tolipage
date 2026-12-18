import hashlib


def telegram_event_id(invite_id, telegram_user_id):
    """Return a stable, fixed-length event ID unique to an invite/user pair."""
    value = f"{invite_id}:{telegram_user_id}".encode("utf-8")
    return hashlib.sha256(value).hexdigest()


def page_view_already_counted(viewed_pages, page_id):
    """Whether this browser session has already counted this page view."""
    if not isinstance(viewed_pages, list):
        return False
    return str(page_id) in viewed_pages


def meta_external_id(value):
    """Return Meta's SHA-256 external_id value for a Telegram user identifier."""
    import hashlib
    normalized = str(value or '').strip().lower()
    return hashlib.sha256(normalized.encode('utf-8')).hexdigest() if normalized else ''


def valid_meta_pixel_id(value):
    """Meta Pixel IDs are numeric strings, not arbitrary URL fragments."""
    import re
    return bool(re.fullmatch(r'\d{5,30}', str(value or '').strip()))

def is_automated_page_view(user_agent, method="GET"):
    """Identify common non-human page fetches that should not count as visits.

    This is a conservative UA-based filter for link previews and crawlers.
    It intentionally does not block Facebook/Instagram in-app browsers.
    """
    if str(method or "").upper() == "HEAD":
        return True
    ua = str(user_agent or "").strip().lower()
    if not ua:
        return True
    automated_markers = (
        "facebookexternalhit",
        "facebot",
        "meta-externalagent",
        "meta-externalfetcher",
        "facebookcatalog",
        "whatsapp",
        "telegrambot",
        "twitterbot",
        "linkedinbot",
        "slackbot",
        "discordbot",
        "googlebot",
        "bingbot",
        "yandexbot",
        "baiduspider",
        "duckduckbot",
        "applebot",
        "pinterestbot",
        "crawler",
        "spider",
        "preview",
    )
    return any(marker in ua for marker in automated_markers)

