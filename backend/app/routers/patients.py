"""The signed-in patient's own profile."""

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator

from ..accounts import update_profile
from ..config import get_settings
from ..deps import CurrentUser, get_current_user
from ..firebase import db, query_equals
from ..ratelimit import LoginThrottle
from ..schemas import (
    CertificateRequestCreate,
    PatientCertificateOut,
    PatientOut,
    ProfileUpdate,
)
from ..security import hash_password, password_strength_error, verify_password
from ..serializers import patient_out, to_iso

router = APIRouter(prefix="/api", tags=["patients"])


@router.get("/me", response_model=PatientOut)
def read_me(user: CurrentUser = Depends(get_current_user)) -> PatientOut:
    return patient_out(
        user.id,
        {
            "patient_code": user.patient_code,
            "name": user.name,
            "email": user.email,
            "phone": user.phone,
        },
    )


@router.patch("/me", response_model=PatientOut)
def update_me(
    payload: ProfileUpdate, user: CurrentUser = Depends(get_current_user)
) -> PatientOut:
    changes = payload.model_dump(exclude_none=True)
    data = update_profile(user.id, changes)
    return patient_out(user.id, data)


PATIENTS_COLLECTION = "patients"

_settings = get_settings()
_password_throttle = LoginThrottle(window_seconds=_settings.login_window_seconds)


class PasswordChange(BaseModel):
    current_password: str = Field(min_length=1, max_length=72)
    new_password: str = Field(min_length=12, max_length=72)

    @field_validator("new_password")
    @classmethod
    def _fits_bcrypt(cls, value: str) -> str:
        error = password_strength_error(value)
        if error:
            raise ValueError(error)
        return value


@router.post("/me/password")
def change_password(
    payload: PasswordChange, user: CurrentUser = Depends(get_current_user)
) -> dict[str, bool]:
    key = f"password-change:{user.id}"
    _password_throttle.ensure_allowed(key, _settings.login_max_attempts)

    reference = db().collection(PATIENTS_COLLECTION).document(user.id)
    snapshot = reference.get()
    stored_hash = ((snapshot.to_dict() or {}).get("password_hash") or "") if snapshot.exists else ""

    if not stored_hash or not verify_password(payload.current_password, stored_hash):
        _password_throttle.record_failure(key)
        raise HTTPException(status_code=400, detail="Current password is incorrect")

    if verify_password(payload.new_password, stored_hash):
        raise HTTPException(status_code=400, detail="New password must be different from the current one")

    reference.update(
        {
            "password_hash": hash_password(payload.new_password),
            "password_changed_at": datetime.now(timezone.utc),
        }
    )
    _password_throttle.clear(key)
    return {"ok": True}


@router.get(
    "/certificate-requests",
    response_model=list[PatientCertificateOut],
)
def list_my_certificate_requests(
    user: CurrentUser = Depends(get_current_user),
) -> list[PatientCertificateOut]:
    snapshots = query_equals(
        "certificate_requests", patient_id=user.id
    ).limit(50).stream(retry=None, timeout=8)
    requests = [
        PatientCertificateOut(
            id=snapshot.id,
            certificate_type=(data := snapshot.to_dict() or {}).get(
                "certificate_type", "Medical Certificate"
            ),
            requested_at=to_iso(data.get("requested_at")),
            status=data.get("status", "pending"),
            claim_date=(
                data["claim_date"].isoformat()
                if hasattr(data.get("claim_date"), "isoformat")
                else data.get("claim_date")
            ),
            completed_at=to_iso(data.get("completed_at")) if data.get("completed_at") else None,
        )
        for snapshot in snapshots
    ]
    requests.sort(key=lambda request: request.requested_at, reverse=True)
    return requests


@router.post(
    "/certificate-requests",
    response_model=PatientCertificateOut,
    status_code=201,
)
def create_certificate_request(
    payload: CertificateRequestCreate,
    user: CurrentUser = Depends(get_current_user),
) -> PatientCertificateOut:
    requested_at = datetime.now(timezone.utc)
    reference = db().collection("certificate_requests").document()
    reference.set(
        {
            "patient_id": user.id,
            "certificate_type": payload.certificate_type,
            "requested_at": requested_at,
            "status": "pending",
            "claim_date": None,
        }
    )
    return PatientCertificateOut(
        id=reference.id,
        certificate_type=payload.certificate_type,
        requested_at=to_iso(requested_at),
        status="pending",
        claim_date=None,
        completed_at=None,
    )