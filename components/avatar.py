"""Round user avatar: stored photo, else the photo URL, else coloured initials."""

from __future__ import annotations

import base64
from html import escape

import streamlit as st

from services import avatar


def avatar_html(user, size: int = 72) -> str:
    """HTML for a round avatar of ``user`` (``services.auth.CurrentUser``).

    The initials circle is always drawn; a photo is layered on top of it. A photo that fails to
    load leaves the initials visible.
    """
    label = avatar.initials(user.display_name, user.email)
    bg = avatar.color_for(user.email or user.display_name)
    src = None
    if getattr(user, "picture_data", None):
        src = f"data:{user.picture_mime or 'image/jpeg'};base64,{base64.b64encode(user.picture_data).decode()}"
    elif avatar.is_google_photo_url(user.picture_url):
        src = avatar.sized_url(user.picture_url)
    # A CSS background (not <img>): if the URL fails to load, nothing is drawn and the initials stay
    # visible – no broken-image icon, and no JS (Streamlit strips onerror handlers).
    photo = (f'<span style="position:absolute;inset:0;border-radius:50%;background:center/cover no-repeat '
             f'url(&quot;{escape(src, quote=True)}&quot;);"></span>' if src else "")
    return (f'<div role="img" aria-label="Zdjęcie profilowe: {escape(user.display_name, quote=True)}" '
            f'style="position:relative;width:{size}px;height:{size}px;min-width:{size}px;border-radius:50%;'
            f'background:{bg};color:#fff;display:flex;align-items:center;justify-content:center;overflow:hidden;'
            f'font-weight:600;font-size:{round(size * 0.4)}px;line-height:1;user-select:none;">'
            f'<span aria-hidden="true">{escape(label)}</span>{photo}</div>')


def render_avatar(user, size: int = 72, container=None) -> None:
    (container or st).markdown(avatar_html(user, size), unsafe_allow_html=True)
