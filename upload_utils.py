"""Strict checks for uploaded image file signatures.

This is a lightweight format check, not a substitute for full image decoding.
"""
from typing import Optional
from pathlib import Path


_IMAGE_EXTENSIONS = {
    ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
    ".png": "image/png", ".webp": "image/webp", ".gif": "image/gif",
}


def resolve_image_content_type(filename: str, declared_type: Optional[str]) -> Optional[str]:
    """Resolve Android/octet-stream uploads using extension; signature is checked separately."""
    declared = str(declared_type or "").split(";", 1)[0].strip().lower()
    if declared in _IMAGE_SIGNATURES:
        return declared
    if declared not in ("", "application/octet-stream", "binary/octet-stream"):
        return None
    return _IMAGE_EXTENSIONS.get(Path(str(filename or "")).suffix.lower())


_IMAGE_SIGNATURES = {
    "image/jpeg": lambda data: data.startswith(b"\xff\xd8\xff"),
    "image/png": lambda data: data.startswith(b"\x89PNG\r\n\x1a\n"),
    "image/gif": lambda data: data.startswith((b"GIF87a", b"GIF89a")),
    "image/webp": lambda data: (
        len(data) >= 12
        and data.startswith(b"RIFF")
        and data[8:12] == b"WEBP"
    ),
}


def valid_image_signature(data: bytes, content_type: Optional[str]) -> bool:
    """Return True only when the declared MIME type matches the file header."""
    if not isinstance(data, (bytes, bytearray)) or not data:
        return False
    checker = _IMAGE_SIGNATURES.get(str(content_type or "").lower())
    return bool(checker and checker(data))
