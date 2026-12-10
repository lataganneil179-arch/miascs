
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


def send_code(to: str, code: str) -> None:
    msg = EmailMessage()
    msg["Subject"] = "Your MIASCS verification code"
    msg["From"] = os.environ["SMTP_USER"]
    msg["To"] = to

    msg.set_content(
        f"Your MIASCS verification code is {code}.\n"
        "It expires in 10 minutes. If you didn't register, ignore this email."
    )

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
