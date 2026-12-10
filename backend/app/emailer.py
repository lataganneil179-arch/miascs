
import hashlib
import os
import secrets
import smtplib
from email.message import EmailMessage

from dotenv import load_dotenv

load_dotenv()


def make_code() -> str:
    return f"{secrets.randbelow(1_000_000):06d}"


def hash_code(code: str) -> str:
    return hashlib.sha256(code.encode()).hexdigest()


def _send_email(to: str, subject: str, content: str) -> None:
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = os.environ["SMTP_USER"]
    msg["To"] = to

    msg.set_content(content)

    with smtplib.SMTP(
        os.environ["SMTP_HOST"],
        int(os.environ["SMTP_PORT"]),
        timeout=10,
    ) as server:
        server.starttls()
        server.login(
            os.environ["SMTP_USER"],
            os.environ["SMTP_PASSWORD"]
        )
        server.send_message(msg)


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
