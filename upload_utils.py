"""Strict checks for uploaded image file signatures.

This is a lightweight format check, not a substitute for full image decoding.
"""
from typing import Optional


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
