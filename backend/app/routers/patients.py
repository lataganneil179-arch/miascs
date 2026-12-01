"""The signed-in patient's own profile."""

from datetime import datetime, timezone

from fastapi import APIRouter, Depends

from ..accounts import update_profile
from ..deps import CurrentUser, get_current_user
from ..firebase import db, query_equals
from ..schemas import (
    CertificateRequestCreate,
    PatientCertificateOut,
    PatientOut,
    ProfileUpdate,
)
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
        }
    )
    return PatientCertificateOut(
        id=reference.id,
        certificate_type=payload.certificate_type,
        requested_at=to_iso(requested_at),
        status="pending",
    )
