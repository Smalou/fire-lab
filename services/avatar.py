"""Profile pictures: fetch the Google photo once on sign-in and keep a copy in the database.

Why not just ``<img src="https://lh3.googleusercontent.com/...">``? Google's photo host rejects
many requests that carry a ``Referer`` from another site (hotlink protection, HTTP 403) and the
URLs from the ID token change or stop working over time. The app therefore downloads the picture
on the server when the user signs in and shows it as an inline ``data:`` URI. If the download
fails, the previously stored copy is kept; the browser then tries the URL directly (without a
referrer) and the initials avatar underneath shows through when that fails too.
"""

from __future__ import annotations

import hashlib
import re
import urllib.request
from urllib.parse import urlparse

ALLOWED_HOST_SUFFIXES = (".googleusercontent.com", ".ggpht.com")
MAX_BYTES = 1_000_000
TIMEOUT_S = 4.0
SIZE_PX = 192  # requested from Google; shown at 72 px on the profile page (sharp on HiDPI screens)


def sized_url(url: str, size: int = SIZE_PX) -> str:
    """Ask Google for a larger square crop (``=s96-c`` is the default in the ID token)."""
    if re.search(r"=s\d+(-c)?$", url):
        return re.sub(r"=s\d+(-c)?$", f"=s{size}-c", url)
    if re.search(r"=[\w-]+$", url):  # some other size/option suffix – leave it alone
        return url
    return f"{url}=s{size}-c"


def is_google_photo_url(url: str | None) -> bool:
    if not url:
        return False
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    return parsed.scheme == "https" and any(host.endswith(s) for s in ALLOWED_HOST_SUFFIXES)


def fetch_picture(url: str | None) -> tuple[bytes, str] | None:
    """Download a Google profile photo. Returns ``(bytes, mime)`` or ``None`` on any problem."""
    if not is_google_photo_url(url):
        return None
    req = urllib.request.Request(sized_url(url), headers={"User-Agent": "FIRE-Lab", "Accept": "image/*"})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT_S) as resp:  # noqa: S310 - https + host checked above
            mime = (resp.headers.get_content_type() or "").lower()
            data = resp.read(MAX_BYTES + 1)
    except Exception:  # noqa: BLE001 - network errors must never break sign-in
        return None
    if not mime.startswith("image/") or not data or len(data) > MAX_BYTES:
        return None
    return data, mime


# ------------------------------------------------------------------ initials fallback
PALETTE = ("#1E88E5", "#43A047", "#8E24AA", "#F4511E", "#00897B", "#5E35B1", "#C0CA33", "#6D4C41")


def initials(name: str | None, email: str | None = None) -> str:
    """'Sylwia Kowalska' -> 'SK', 'ala' -> 'A', nothing -> '?'."""
    words = [w for w in re.split(r"[\s._-]+", (name or "").strip()) if w and w[0].isalnum()]
    if not words and email:
        words = [w for w in re.split(r"[._-]+", email.split("@")[0]) if w and w[0].isalnum()]
    if not words:
        return "?"
    letters = words[0][0] + (words[-1][0] if len(words) > 1 else "")
    return letters.upper()


def color_for(key: str | None) -> str:
    digest = hashlib.sha256((key or "").encode("utf-8")).digest()
    return PALETTE[digest[0] % len(PALETTE)]
