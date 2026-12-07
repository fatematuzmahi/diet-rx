"""Upgrade 1 tests: cleaner login page, loading feedback, alert bell, faster DB.

1. "Verify email" is no longer on the login page's front; it is on the
   forgot-password page (an unverified login is still sent to it).
2. Every page loads js/loading.js in <head>: a top bar, a "Loading..." chip,
   a spinner on the pressed button and a page-change overlay.
3. Patient pages get a notification bell with an unread badge that rings,
   shows pop-ups and system notifications for new reminders and safety alerts.
4. The database uses a small connection pool (falls back to a direct
   connection), so pages stop waiting for a new cloud connection every call.
"""

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from backend.database import connection as db  # noqa: E402

FRONT = ROOT / "frontend"
PAGES = FRONT / "pages"
JS = FRONT / "js"


def _read(path):
    return path.read_text(encoding="utf-8")


# 1. login page ------------------------------------------------------------------ #
def test_login_front_has_no_verify_link_but_keeps_forgot_password():
    html = _read(PAGES / "login.html")
    assert "verify-email.html" not in html
    assert 'href="forgot-password.html"' in html
    assert "justify-content: flex-end;" in _read(FRONT / "css" / "login.css")


def test_forgot_password_page_offers_email_verification_with_the_typed_email():
    html = _read(PAGES / "forgot-password.html")
    assert 'id="verify-email-link"' in html
    assert "verify-email.html?email=${encodeURIComponent(email)}" in html


def test_unverified_login_still_opens_the_verify_page():
    assert "verify-email.html?email=" in _read(JS / "auth.js")


# 2. loading feedback ----------------------------------------------------------------- #
ALL_PAGES = sorted(p.name for p in PAGES.glob("*.html"))


@pytest.mark.parametrize("name", ALL_PAGES)
def test_every_page_loads_the_loading_script_in_head(name):
    html = _read(PAGES / name)
    head = html[: html.lower().index("</head>")]
    assert '<script src="../js/loading.js"></script>' in head


def test_home_page_loads_the_loading_script():
    assert '<script src="js/loading.js"></script>' in _read(FRONT / "index.html")


def test_loading_script_wraps_fetch_and_marks_buttons():
    script = _read(JS / "loading.js")
    assert "window.fetch = function" in script
    assert "dietrxQuiet" in script            # background checks stay silent
    assert "ld-busy" in script                # spinner on the pressed button
    assert "ld-page" in script                # overlay while the next page opens
    assert 'addEventListener("pageshow"' in script
    assert "SHOW_AFTER_MS = 200" in script    # fast answers show no flicker


# 3. alert bell -------------------------------------------------------------------------- #
def test_nav_script_builds_the_bell_on_patient_pages():
    script = _read(JS / "nav.js")
    assert "data-nav-bell" in script
    assert "nav.insertBefore(wrap, logout || null)" in script
    assert "/api/notifications/feed?client_date=" in script
    assert '"/api/notifications/events/" + id + "/ack"' in script
    assert "BELL_POLL_MS = 60000" in script
    assert "dietrxQuiet: true" in script


def test_bell_alerts_in_every_way_the_browser_allows():
    script = _read(JS / "nav.js")
    assert "new Notification(" in script and "Notification.requestPermission()" in script
    assert "navigator.vibrate" in script
    assert "createOscillator" in script        # short alert tone
    assert "nb-toast" in script                # in-page pop-up
    assert "SEEN_KEY" in script                # each alert only once


def test_bell_styles_exist():
    css = _read(FRONT / "css" / "nav.css")
    for name in (".nav-bell-btn", ".nav-bell-badge", ".nav-bell-panel", ".nb-toast", "@keyframes nb-ring"):
        assert name in css, name


# 4. connection pool ------------------------------------------------------------------------ #
class _FakePool:
    def __init__(self):
        self.lent = 0

    def acquire(self):
        self.lent += 1
        return "pooled-%d" % self.lent


def _fresh(monkeypatch):
    monkeypatch.setattr(db, "_pool", None)
    monkeypatch.setattr(db, "_pool_failed", False)


def _no_direct(**kwargs):
    raise AssertionError("a direct connection was opened")


def test_pool_is_created_once_and_reused(monkeypatch):
    _fresh(monkeypatch)
    monkeypatch.delenv("DB_POOL", raising=False)
    monkeypatch.delenv("DB_POOL_MAX", raising=False)
    made, pool = [], _FakePool()
    monkeypatch.setattr(db.oracledb, "create_pool", lambda **kw: made.append(kw) or pool)
    monkeypatch.setattr(db.oracledb, "connect", _no_direct)
    assert db.get_connection() == "pooled-1"
    assert db.get_connection() == "pooled-2"
    assert len(made) == 1
    assert made[0]["protocol"] == "tcps" and made[0]["max"] == 4 and made[0]["min"] == 1


def test_pool_can_be_turned_off(monkeypatch):
    _fresh(monkeypatch)
    monkeypatch.setenv("DB_POOL", "0")
    monkeypatch.setattr(db.oracledb, "create_pool", lambda **kw: pytest.fail("pool used"))
    monkeypatch.setattr(db.oracledb, "connect", lambda **kw: "direct")
    assert db.get_connection() == "direct"


def test_pool_failure_falls_back_to_a_direct_connection(monkeypatch):
    _fresh(monkeypatch)
    monkeypatch.delenv("DB_POOL", raising=False)
    calls = []

    def broken_pool(**kw):
        calls.append(1)
        raise db.oracledb.Error("pool not allowed")

    monkeypatch.setattr(db.oracledb, "create_pool", broken_pool)
    monkeypatch.setattr(db.oracledb, "connect", lambda **kw: "direct")
    assert db.get_connection() == "direct"
    assert db.get_connection() == "direct"
    assert len(calls) == 1  # the pool is not retried on every request
