"""Sign in, registration and account lookup."""

from datetime import datetime, timedelta, timezone

from email_validator import EmailNotValidError, validate_email
from fastapi import APIRouter, BackgroundTasks, HTTPException, Request, status
from google.auth.exceptions import GoogleAuthError
from google.api_core.exceptions import GoogleAPICallError

from ..accounts import find_patient, register_patient
from ..config import get_settings
from ..emailer import hash_code, make_code, send_code, send_password_reset_code
from ..ratelimit import LoginThrottle
from ..schemas import (
    ForgotPasswordRequest,
    LoginRequest,
    LoginResponse,
    RegisterRequest,
    ResendCodeRequest,
    ResetPasswordRequest,
    VerifyEmailRequest,
)
from ..security import create_token, hash_password, verify_password
from ..serializers import patient_out

router = APIRouter(prefix="/api/auth", tags=["auth"])

_settings = get_settings()
_throttle = LoginThrottle(window_seconds=_settings.login_window_seconds)

# Verified against when the account doesn't exist, so response time doesn't
# reveal which emails/usernames are registered.
_DUMMY_HASH = hash_password("not-a-real-password")

DISPOSABLE_DOMAINS = {
    "mailinator.com", "10minutemail.com", "guerrillamail.com",
    "tempmail.com", "yopmail.com", "trashmail.com", "sharklasers.com",
}


def _database_unavailable() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        detail="Patient database unavailable. Check the Firebase service-account credentials.",
    )


def _prepare_code(snapshot) -> str:
    code = make_code()

    snapshot.reference.update({
        "email_verified": False,
        "verify_hash": hash_code(code),
        "verify_expires": datetime.now(timezone.utc) + timedelta(minutes=10),
        "verify_attempts": 0,
    })
    return code


def _issue_code(snapshot, email: str) -> None:
    code = _prepare_code(snapshot)

    try:
        send_code(email, code)

    except Exception as error:
        print(
            f"EMAIL SENDING ERROR: "
            f"{type(error).__name__}: {error}"
        )

        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Account created, but we couldn't send the verification email. Use 'Resend code'.",
        ) from error

@router.post("/login", response_model=LoginResponse)
def login(payload: LoginRequest, request: Request) -> LoginResponse:
    identifier = payload.identifier.strip().lower()
    client_ip = request.client.host if request.client else "unknown"
    account_key, ip_key = f"account:{identifier}", f"ip:{client_ip}"

    _throttle.ensure_allowed(account_key, _settings.login_max_attempts)
    _throttle.ensure_allowed(ip_key, _settings.login_max_attempts * 4)

    try:
        snapshot = find_patient("email", identifier)
        if snapshot is None:
            snapshot = find_patient("username", identifier)
    except (GoogleAPICallError, GoogleAuthError) as error:
        raise _database_unavailable() from error

    data = (snapshot.to_dict() or {}) if snapshot is not None else {}
    password_ok = verify_password(payload.password, data.get("password_hash") or _DUMMY_HASH)

    if snapshot is None or not password_ok:
        _throttle.record_failure(account_key)
        _throttle.record_failure(ip_key)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect email, username or password",
        )

    if data.get("is_active", True) is False:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This account is deactivated. Contact the infirmary for assistance.",
        )

    if data.get("email_verified", True) is False:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Please verify your email first. Check your inbox for the 6-digit code.",
        )

    if data.get("role", "patient") != "patient":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only patient accounts can sign in.",
        )

    _throttle.clear(account_key)
    return LoginResponse(
        token=create_token(snapshot.id, "patient"),
        patient=patient_out(snapshot.id, data),
        role="patient",
    )


@router.post("/register", status_code=status.HTTP_201_CREATED)
def register(payload: RegisterRequest, background_tasks: BackgroundTasks) -> dict:
    # Reject emails whose domain can't receive mail, and throwaway domains.
    try:
        email = validate_email(payload.email, check_deliverability=True).normalized.lower()
    except EmailNotValidError as error:
        raise HTTPException(status_code=400, detail=f"Invalid email: {error}") from error
    if email.split("@")[1] in DISPOSABLE_DOMAINS:
        raise HTTPException(status_code=400, detail="Please use a real email address.")

    try:
        register_patient(
            name=payload.name,
            email=email,
            username=payload.username,
            phone=payload.phone,
            password=payload.password,
        )
        snapshot = find_patient("email", email)
    except (GoogleAPICallError, GoogleAuthError) as error:
        raise _database_unavailable() from error

    code = _prepare_code(snapshot)
    background_tasks.add_task(send_code, email, code)
    return {"requiresVerification": True, "email": email}


@router.post("/verify-email")
def verify_email(payload: VerifyEmailRequest) -> dict[str, bool]:
    snapshot = find_patient("email", payload.email)
    data = (snapshot.to_dict() or {}) if snapshot is not None else {}
    if snapshot is None or not data.get("verify_hash"):
        raise HTTPException(status_code=400, detail="Invalid or already-used code.")

    attempts = int(data.get("verify_attempts", 0))
    if attempts >= 5:
        raise HTTPException(status_code=429, detail="Too many attempts. Request a new code.")
    if datetime.now(timezone.utc) > data["verify_expires"]:
        raise HTTPException(status_code=400, detail="Code expired. Request a new one.")
    if hash_code(payload.code) != data["verify_hash"]:
        snapshot.reference.update({"verify_attempts": attempts + 1})
        raise HTTPException(status_code=400, detail="Incorrect code.")

    snapshot.reference.update({"email_verified": True, "verify_hash": None})
    return {"ok": True}


@router.post("/forgot-password")
def forgot_password(
    payload: ForgotPasswordRequest,
    background_tasks: BackgroundTasks,
) -> dict[str, bool]:
    email = str(payload.email).strip().lower()
    throttle_key = f"password-reset-send:{email}"
    _throttle.ensure_allowed(throttle_key, 3)
    _throttle.record_failure(throttle_key)

    try:
        snapshot = find_patient("email", email)
    except (GoogleAPICallError, GoogleAuthError) as error:
        raise _database_unavailable() from error

    data = (snapshot.to_dict() or {}) if snapshot is not None else {}
    if (
        snapshot is not None
        and data.get("role", "patient") == "patient"
        and data.get("is_active", True) is not False
        and data.get("email_verified", True) is not False
    ):
        code = make_code()
        snapshot.reference.update(
            {
                "reset_password_hash": hash_code(code),
                "reset_password_expires": datetime.now(timezone.utc)
                + timedelta(minutes=10),
                "reset_password_attempts": 0,
            }
        )
        background_tasks.add_task(send_password_reset_code, email, code)

    return {"ok": True}


@router.post("/reset-password")
def reset_password(payload: ResetPasswordRequest) -> dict[str, bool]:
    email = str(payload.email).strip().lower()
    throttle_key = f"password-reset-confirm:{email}"
    _throttle.ensure_allowed(throttle_key, 5)

    try:
        snapshot = find_patient("email", email)
    except (GoogleAPICallError, GoogleAuthError) as error:
        raise _database_unavailable() from error

    data = (snapshot.to_dict() or {}) if snapshot is not None else {}
    reset_hash = data.get("reset_password_hash")
    expires = data.get("reset_password_expires")
    attempts = int(data.get("reset_password_attempts", 0))
    if attempts >= 5:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many incorrect codes. Request a new reset code.",
        )
    if (
        snapshot is None
        or data.get("role", "patient") != "patient"
        or data.get("email_verified", True) is False
        or not reset_hash
        or not isinstance(expires, datetime)
    ):
        _throttle.record_failure(throttle_key)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or expired password reset code.",
        )

    if expires.tzinfo is None:
        expires = expires.replace(tzinfo=timezone.utc)
    if datetime.now(timezone.utc) > expires:
        snapshot.reference.update(
            {
                "reset_password_hash": None,
                "reset_password_expires": None,
                "reset_password_attempts": 0,
            }
        )
        _throttle.record_failure(throttle_key)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or expired password reset code.",
        )

    if hash_code(payload.code) != reset_hash:
        snapshot.reference.update({"reset_password_attempts": attempts + 1})
        _throttle.record_failure(throttle_key)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or expired password reset code.",
        )

    snapshot.reference.update(
        {
            "password_hash": hash_password(payload.new_password),
            "reset_password_hash": None,
            "reset_password_expires": None,
            "reset_password_attempts": 0,
        }
    )
    _throttle.clear(throttle_key)
    return {"ok": True}


@router.post("/resend-code")
def resend_code(payload: ResendCodeRequest) -> dict[str, bool]:
    key = f"resend:{payload.email}"
    _throttle.ensure_allowed(key, 3)
    _throttle.record_failure(key)  # counts every request toward the limit

    snapshot = find_patient("email", payload.email)
    data = (snapshot.to_dict() or {}) if snapshot is not None else {}
    # Same response either way so emails can't be enumerated.
    if snapshot is not None and data.get("email_verified", True) is False:
        _issue_code(snapshot, payload.email)
    return {"ok": True}


@router.post("/logout")
def logout() -> dict[str, bool]:
    """Sessions are stateless; the client discards its token."""
    return {"ok": True}