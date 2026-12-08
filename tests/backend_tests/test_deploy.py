"""Deploy tests: the app can run on one public address.

1. The web pages call the API on their own address when deployed, and on
   127.0.0.1:8000 with VS Code Live Server (port 5500), as before.
2. The FastAPI server also serves the frontend folder (/frontend) and /app.
3. E-mails can go through Brevo's HTTPS API when SMTP ports are blocked.
"""

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from backend.core import mailer  # noqa: E402  (standard library only)

JS = ROOT / "frontend" / "js"
PAGES = ROOT / "frontend" / "pages"


def _read(path):
    return path.read_text(encoding="utf-8")


# 1. API address ----------------------------------------------------------------- #
def test_api_js_uses_own_origin_when_deployed():
    script = _read(JS / "api.js")
    assert 'window.location.port === "5500"' in script
    assert "window.location.origin" in script
    assert 'const API_BASE_URL = "http://127.0.0.1:8000";' not in script


@pytest.mark.parametrize("name", ["forgot-password.html", "reset-password.html"])
def test_password_pages_use_the_same_rule(name):
    html = _read(PAGES / name)
    assert "window.location.origin" in html
    assert 'fetch("http://127.0.0.1:8000' not in html


def test_no_page_or_script_has_a_fixed_api_address():
    for path in list(PAGES.glob("*.html")) + list(JS.glob("*.js")):
        text = _read(path)
        if "127.0.0.1:8000" in text:
            # only the Live Server fallback inside the address rule is allowed
            assert 'window.location.port === "5500"' in text, path.name


# 2. one server for pages and API ----------------------------------------------------- #
def test_main_serves_the_frontend_and_app_link():
    main = _read(ROOT / "backend" / "main.py")
    assert 'app.mount("/frontend", StaticFiles(directory=FRONTEND_DIR, html=True)' in main
    assert '@app.get("/app", include_in_schema=False)' in main
    assert 'RedirectResponse(url="/frontend/pages/login.html")' in main
    assert 'os.getenv("ALLOWED_ORIGINS", "")' in main
    # the frontend mount comes after every API router, so it never hides an API path
    assert main.index('app.mount("/frontend"') > main.index("app.include_router(admin_router)")


def test_frontend_folder_has_the_login_page():
    assert (PAGES / "login.html").is_file()


# 3. e-mail over HTTPS ------------------------------------------------------------------ #
def test_brevo_is_off_without_a_key(monkeypatch):
    monkeypatch.delenv("BREVO_API_KEY", raising=False)
    assert mailer.brevo_enabled() is False


def test_brevo_payload_shape(monkeypatch):
    monkeypatch.delenv("MAIL_FROM_NAME", raising=False)
    payload = mailer.brevo_payload("team@example.com", "user@example.com", "Subject", "Body 123")
    assert payload == {
        "sender": {"name": "DietRx", "email": "team@example.com"},
        "to": [{"email": "user@example.com"}],
        "subject": "Subject",
        "textContent": "Body 123",
    }


class _FakeResponse:
    def __init__(self, status):
        self.status = status

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def test_send_via_brevo_posts_json_with_the_key(monkeypatch):
    monkeypatch.setenv("BREVO_API_KEY", "test-key")
    seen = {}

    def opener(request, timeout):
        seen["url"] = request.full_url
        seen["method"] = request.get_method()
        seen["key"] = request.get_header("Api-key")
        seen["body"] = json.loads(request.data.decode("utf-8"))
        seen["timeout"] = timeout
        return _FakeResponse(201)

    mailer.send_via_brevo("team@example.com", "user@example.com", "Hi", "Code 123456", opener=opener)
    assert seen["url"] == "https://api.brevo.com/v3/smtp/email"
    assert seen["method"] == "POST"
    assert seen["key"] == "test-key"
    assert seen["body"]["to"] == [{"email": "user@example.com"}]
    assert seen["body"]["textContent"] == "Code 123456"
    assert seen["timeout"] == 15


def test_send_via_brevo_raises_on_refusal(monkeypatch):
    monkeypatch.setenv("BREVO_API_KEY", "test-key")
    with pytest.raises(RuntimeError):
        mailer.send_via_brevo("a@example.com", "b@example.com", "s", "b",
                              opener=lambda request, timeout: _FakeResponse(400))


@pytest.mark.parametrize("router", ["auth_router.py", "password_router.py"])
def test_both_mail_senders_use_the_https_api_when_configured(router):
    source = _read(ROOT / "backend" / "routers" / router)
    assert "from backend.core.mailer import http_mail_enabled, send_via_http_api" in source
    assert "if sender and http_mail_enabled():" in source


def test_mailjet_needs_both_keys(monkeypatch):
    monkeypatch.delenv("BREVO_API_KEY", raising=False)
    monkeypatch.setenv("MAILJET_API_KEY", "k")
    monkeypatch.delenv("MAILJET_SECRET_KEY", raising=False)
    assert mailer.mailjet_enabled() is False and mailer.http_mail_enabled() is False
    monkeypatch.setenv("MAILJET_SECRET_KEY", "s")
    assert mailer.mailjet_enabled() is True and mailer.http_mail_enabled() is True


def test_send_via_mailjet_posts_basic_auth_json(monkeypatch):
    monkeypatch.setenv("MAILJET_API_KEY", "key1")
    monkeypatch.setenv("MAILJET_SECRET_KEY", "secret1")
    seen = {}

    def opener(request, timeout):
        seen["url"] = request.full_url
        seen["auth"] = request.get_header("Authorization")
        seen["body"] = json.loads(request.data.decode("utf-8"))
        return _FakeResponse(200)

    mailer.send_via_http_api("team@example.com", "user@example.com", "Hi", "Code 654321", opener=opener)
    assert seen["url"] == "https://api.mailjet.com/v3.1/send"
    assert seen["auth"] == "Basic a2V5MTpzZWNyZXQx"  # base64 of key1:secret1
    message = seen["body"]["Messages"][0]
    assert message["From"]["Email"] == "team@example.com"
    assert message["To"] == [{"Email": "user@example.com"}]
    assert message["TextPart"] == "Code 654321"


def test_brevo_is_used_when_only_brevo_is_set(monkeypatch):
    monkeypatch.delenv("MAILJET_API_KEY", raising=False)
    monkeypatch.delenv("MAILJET_SECRET_KEY", raising=False)
    monkeypatch.setenv("BREVO_API_KEY", "b")
    seen = {}
    mailer.send_via_http_api("a@example.com", "b@example.com", "s", "b",
                             opener=lambda request, timeout: seen.setdefault("url", request.full_url) and _FakeResponse(201))
    assert seen["url"] == "https://api.brevo.com/v3/smtp/email"
