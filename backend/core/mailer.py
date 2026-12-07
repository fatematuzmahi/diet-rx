"""Deploy: send DietRx e-mails over HTTPS when SMTP ports are blocked.

Free cloud hosts (for example Render's free web services) block outbound
SMTP ports 25, 465 and 587, so the verification and password-reset codes
could not be sent from a deployed server. When ``BREVO_API_KEY`` is set,
the message is sent through Brevo's HTTPS e-mail API instead. Without it,
the routers keep using SMTP exactly as before (local development).

Only the Python standard library is used, so no new package is needed.
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request

BREVO_URL = "https://api.brevo.com/v3/smtp/email"


def brevo_enabled() -> bool:
    return bool(os.getenv("BREVO_API_KEY"))


def brevo_payload(sender: str, recipient: str, subject: str, body: str) -> dict:
    return {
        "sender": {"name": os.getenv("MAIL_FROM_NAME", "DietRx"), "email": sender},
        "to": [{"email": recipient}],
        "subject": subject,
        "textContent": body,
    }


def send_via_brevo(sender: str, recipient: str, subject: str, body: str, opener=None) -> None:
    """Send one plain-text e-mail through Brevo. Raises RuntimeError on failure."""
    request = urllib.request.Request(
        BREVO_URL,
        data=json.dumps(brevo_payload(sender, recipient, subject, body)).encode("utf-8"),
        headers={
            "api-key": os.environ["BREVO_API_KEY"],
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
        method="POST",
    )
    open_url = opener or urllib.request.urlopen
    try:
        with open_url(request, timeout=15) as response:
            status = getattr(response, "status", 200)
    except urllib.error.HTTPError as error:  # 4xx/5xx from Brevo
        raise RuntimeError(f"E-mail service refused the message ({error.code}).") from error
    except urllib.error.URLError as error:
        raise RuntimeError("E-mail service could not be reached.") from error
    if status >= 300:
        raise RuntimeError(f"E-mail service refused the message ({status}).")
