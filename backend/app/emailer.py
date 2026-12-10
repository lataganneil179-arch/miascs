import hashlib
import json
import os
import secrets
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from dotenv import load_dotenv

load_dotenv()

RESEND_EMAILS_URL = "https://api.resend.com/emails"


def make_code() -> str:
    return f"{secrets.randbelow(1_000_000):06d}"


def hash_code(code: str) -> str:
    return hashlib.sha256(code.encode()).hexdigest()


def _send_email(to: str, subject: str, content: str) -> None:
    api_key = os.getenv("RESEND_API_KEY")
    from_email = os.getenv("RESEND_FROM_EMAIL")
    if not api_key or not from_email:
        raise RuntimeError(
            "RESEND_API_KEY and RESEND_FROM_EMAIL must be configured to send email"
        )

    payload = json.dumps(
        {
            "from": from_email,
            "to": [to],
            "subject": subject,
            "text": content,
        }
    ).encode("utf-8")
    request = Request(
        RESEND_EMAILS_URL,
        data=payload,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
        method="POST",
    )

    try:
        with urlopen(request, timeout=10):
            return
    except HTTPError as error:
        try:
            response_body = json.loads(error.read().decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            response_body = {}
        detail = response_body.get("message") if isinstance(response_body, dict) else None
        error_name = response_body.get("name") if isinstance(response_body, dict) else None
        reason = ": ".join(
            value for value in (error_name, detail) if isinstance(value, str) and value
        )
        raise RuntimeError(
            f"Resend rejected the email request with HTTP {error.code}"
            + (f" ({reason})" if reason else "")
        ) from error
    except URLError as error:
        raise RuntimeError("Unable to connect to the Resend email API") from error


def send_code(to: str, code: str) -> None:
    _send_email(
        to,
        "Your MIASCS verification code",
        f"Your MIASCS verification code is {code}.\n"
        "It expires in 10 minutes. If you didn't register, ignore this email.",
    )


def send_password_reset_code(to: str, code: str) -> None:
    _send_email(
        to,
        "Your MIASCS password reset code",
        f"Your MIASCS password reset code is {code}.\n"
        "It expires in 10 minutes. If you didn't request a password change, ignore this email.",
    )
