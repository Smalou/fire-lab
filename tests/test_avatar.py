"""Profile pictures: Google photo cached in the database, initials when there is none."""

from __future__ import annotations

import sqlite3

from components.avatar import avatar_html
from services import avatar
from services.auth import CurrentUser
from services.db import SCHEMA_VERSION, Database

PHOTO = "https://lh3.googleusercontent.com/a/ACg8ocK-abc=s96-c"


def test_initials():
    assert avatar.initials("Sylwia Kowalska") == "SK"
    assert avatar.initials("ala") == "A"
    assert avatar.initials("Jan Maria Rokita") == "JR"
    assert avatar.initials("", "ala.nowak@example.com") == "AN"
    assert avatar.initials(None) == "?"


def test_sized_url_and_host_check():
    assert avatar.sized_url(PHOTO) == "https://lh3.googleusercontent.com/a/ACg8ocK-abc=s192-c"
    assert avatar.sized_url("https://lh3.googleusercontent.com/a/x").endswith("x=s192-c")
    assert avatar.is_google_photo_url(PHOTO)
    assert not avatar.is_google_photo_url("http://lh3.googleusercontent.com/a/x")
    assert not avatar.is_google_photo_url("https://evil.example.com/googleusercontent.com")
    assert avatar.fetch_picture("https://evil.example.com/x.png") is None


def test_avatar_html_prefers_stored_photo_then_url_then_initials():
    stored = CurrentUser(1, "Ala Nowak", "google", "ala@example.com", PHOTO, b"\x89PNG", "image/png")
    html = avatar_html(stored)
    assert "data:image/png;base64," in html and "AN" in html
    url_only = CurrentUser(1, "Ala Nowak", "google", "ala@example.com", PHOTO)
    html = avatar_html(url_only)
    assert "url(&quot;https://lh3.googleusercontent.com/a/ACg8ocK-abc=s192-c&quot;)" in html
    html = avatar_html(CurrentUser(1, "Ala <b>", "local"))
    assert "url(" not in html and "&lt;b&gt;" in html and ">A<" in html


def test_migration_adds_picture_columns(tmp_path):
    path = tmp_path / "old.db"
    con = sqlite3.connect(path)
    from services.db import MIGRATIONS

    con.executescript(MIGRATIONS[0])
    con.execute("PRAGMA user_version = 1")
    con.execute("INSERT INTO users (provider, subject, email, display_name, picture_url, created_at, last_login_at) "
                "VALUES ('google', 's', 'a@b.c', 'A', NULL, 'x', 'x')")
    con.commit()
    con.close()
    db = Database(path)
    u = db.list_users()[0]
    assert u.picture_data is None and SCHEMA_VERSION >= 2
    db.set_user_picture(u.id, b"img", "image/jpeg")
    u = db.get_user(u.id)
    assert (u.picture_data, u.picture_mime) == (b"img", "image/jpeg")
    assert "picture_data" not in db.export_user(u.id)["user"]
    # a new sign-in (upsert) must not wipe the stored copy
    u = db.upsert_user("google", "s", "A", "a@b.c", PHOTO)
    assert u.picture_data == b"img"
