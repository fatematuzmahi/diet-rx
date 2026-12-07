"""Deploy: send DietRx e-mails over HTTPS when SMTP ports are blocked.

Free cloud hosts (for example Render's free web services) block outbound
SMTP ports 25, 465 and 587, so the verification and password-reset codes
could not be sent from a deployed server. These e-mails can instead go
through an HTTPS e-mail API:

* Mailjet  - set MAILJET_API_KEY and MAILJET_SECRET_KEY
* Brevo    - set BREVO_API_KEY

When neither is set, the routers keep using SMTP exactly as before (local
development). Only the Python standard library is used.
"""

from __future__ import annotations

import base64
import json
import os
import urllib.error
import urllib.request

BREVO_URL = "https://api.brevo.com/v3/smtp/email"
MAILJET_URL = "https://api.mailjet.com/v3.1/send"


def _from_name() -> str:
    return os.getenv("MAIL_FROM_NAME", "DietRx")


# --------------------------------------------------------------------------- #
# Which provider is configured
# --------------------------------------------------------------------------- #
def mailjet_enabled() -> bool:
    return bool(os.getenv("MAILJET_API_KEY") and os.getenv("MAILJET_SECRET_KEY"))


def brevo_enabled() -> bool:
    return bool(os.getenv("BREVO_API_KEY"))


def http_mail_enabled() -> bool:
    """True when an HTTPS e-mail API (Mailjet or Brevo) is configured."""
    return mailjet_enabled() or brevo_enabled()


# --------------------------------------------------------------------------- #
# Request bodies
# --------------------------------------------------------------------------- #
def brevo_payload(sender: str, recipient: str, subject: str, body: str) -> dict:
    return {
        "sender": {"name": _from_name(), "email": sender},
        "to": [{"email": recipient}],
        "subject": subject,
        "textContent": body,
    }


def mailjet_payload(sender: str, recipient: str, subject: str, body: str) -> dict:
    return {
        "Messages": [
            {
                "From": {"Email": sender, "Name": _from_name()},
                "To": [{"Email": recipient}],
                "Subject": subject,
                "TextPart": body,
            }
        ]
    }


# --------------------------------------------------------------------------- #
# Sending
# --------------------------------------------------------------------------- #
def _post(url: str, payload: dict, headers: dict, opener=None) -> None:
    request = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", "Accept": "application/json", **headers},
        method="POST",
    )
    open_url = opener or urllib.request.urlopen
    try:
        with open_url(request, timeout=15) as response:
            status = getattr(response, "status", 200)
    except urllib.error.HTTPError as error:  # 4xx/5xx from the e-mail service
        raise RuntimeError(f"E-mail service refused the message ({error.code}).") from error
    except urllib.error.URLError as error:
        raise RuntimeError("E-mail service could not be reached.") from error
    if status >= 300:
        raise RuntimeError(f"E-mail service refused the message ({status}).")


def send_via_brevo(sender: str, recipient: str, subject: str, body: str, opener=None) -> None:
    """Send one plain-text e-mail through Brevo. Raises RuntimeError on failure."""
    _post(BREVO_URL, brevo_payload(sender, recipient, subject, body),
          {"api-key": os.environ["BREVO_API_KEY"]}, opener)


def send_via_mailjet(sender: str, recipient: str, subject: str, body: str, opener=None) -> None:
    """Send one plain-text e-mail through Mailjet. Raises RuntimeError on failure."""
    pair = f"{os.environ['MAILJET_API_KEY']}:{os.environ['MAILJET_SECRET_KEY']}"
    token = base64.b64encode(pair.encode("utf-8")).decode("ascii")
    _post(MAILJET_URL, mailjet_payload(sender, recipient, subject, body),
          {"Authorization": f"Basic {token}"}, opener)


def send_via_http_api(sender: str, recipient: str, subject: str, body: str, opener=None) -> None:
    """Send through the configured HTTPS provider (Mailjet first, then Brevo)."""
    if mailjet_enabled():
        send_via_mailjet(sender, recipient, subject, body, opener)
    else:
        send_via_brevo(sender, recipient, subject, body, opener)
