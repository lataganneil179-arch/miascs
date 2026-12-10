"""Sign in and registration."""

from fastapi import APIRouter, HTTPException, Request, status
from google.auth.exceptions import GoogleAuthError
from google.api_core.exceptions import GoogleAPICallError

from ..accounts import find_patient, register_patient
from ..config import get_settings
from ..ratelimit import LoginThrottle
from ..schemas import LoginRequest, LoginResponse, RegisterRequest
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
def register(payload: RegisterRequest) -> dict[str, str | bool]:
    email = str(payload.email).strip().lower()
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
    except (GoogleAPICallError, GoogleAuthError) as error:
        raise _database_unavailable() from error

    return {"requiresVerification": False, "email": email}


@router.post("/logout")
def logout() -> dict[str, bool]:
    """Sessions are stateless; the client discards its token."""
    return {"ok": True}