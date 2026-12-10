"""Administrator authentication and staff dashboard APIs."""

from google.cloud.firestore_v1.base_query import FieldFilter
from datetime import datetime, timezone
import hashlib
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, status
from google.api_core.exceptions import GoogleAPICallError
from google.auth.exceptions import GoogleAuthError
from google.cloud import firestore

from ..accounts import count_patient_accounts, email_ref, find_patient, username_ref
from ..config import get_settings
from ..deps import CurrentUser, get_admin_user
from ..firebase import db, query_equals
from ..queueing import department_queue_key, issue_ticket, sync_queue_day
from ..ratelimit import LoginThrottle
from ..schemas import (
    AdminAnnouncementCreate,
    AdminAppointmentArchive,
    AdminAppointmentOut,
    AdminAppointmentMessageOut,
    AdminAppointmentMessageUpdate,
    AdminAppointmentStatusUpdate,
    AdminCertificateOut,
    AdminCertificateStatusUpdate,
    AdminDashboardOut,
    AdminDoctorCreate,
    AdminDoctorOut,
    AdminLoginRequest,
    AdminLoginResponse,
    AdminPatientOut,
    AdminPatientPasswordReset,
    AdminPatientStatusUpdate,
    AdminQueueOut,
    AnnouncementOut,
)
from ..security import create_token, hash_password, verify_password
from ..serializers import clinic_date, clinic_now, clinic_today, slot_start, to_iso

router = APIRouter(prefix="/api/admin", tags=["admin"])

MAX_ADMIN_ROWS = 500
_settings = get_settings()
_throttle = LoginThrottle(window_seconds=_settings.login_window_seconds)
_DUMMY_HASH = hash_password("not-a-real-password")


def _database_unavailable() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        detail="Admin database unavailable. Check the Firebase service-account credentials.",
    )


def _admin_user_out(doc_id: str, data: dict[str, Any]) -> dict[str, str]:
    return {
        "id": doc_id,
        "name": data.get("name", ""),
        "email": data.get("email", ""),
        "username": data.get("username", ""),
    }


@router.post("/auth/login", response_model=AdminLoginResponse)
def admin_login(payload: AdminLoginRequest, request: Request) -> AdminLoginResponse:
    identifier = payload.identifier.strip().lower()
    client_ip = request.client.host if request.client else "unknown"
    account_key = f"admin-account:{identifier}"
    ip_key = f"admin-ip:{client_ip}"
    _throttle.ensure_allowed(account_key, _settings.login_max_attempts)
    _throttle.ensure_allowed(ip_key, _settings.login_max_attempts * 4)

    try:
        snapshot = find_patient("email", identifier)
        if snapshot is None:
            snapshot = find_patient("username", identifier)
    except (GoogleAPICallError, GoogleAuthError) as error:
        raise _database_unavailable() from error

    data = (snapshot.to_dict() or {}) if snapshot is not None else {}
    password_ok = verify_password(
        payload.password, data.get("password_hash") or _DUMMY_HASH
    )
    if snapshot is None or not password_ok or data.get("role", "patient") != "administrator":
        _throttle.record_failure(account_key)
        _throttle.record_failure(ip_key)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid administrator credentials",
        )

    if data.get("is_active", True) is False:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This administrator account is deactivated.",
        )

    _throttle.clear(account_key)
    return AdminLoginResponse(
        token=create_token(snapshot.id, "administrator"),
        admin=_admin_user_out(snapshot.id, data),
    )


@router.get("/dashboard", response_model=AdminDashboardOut)
def dashboard(_: CurrentUser = Depends(get_admin_user)) -> AdminDashboardOut:
    client = db()
    today = clinic_today()
    total_patients = count_patient_accounts()
    today_appointments = list(
        query_equals("appointments", date_key=today)
        .limit(MAX_ADMIN_ROWS)
        .stream(retry=None, timeout=8)
    )
    pending_certificates = (
        client.collection("certificate_requests")
        .where(filter=FieldFilter("status", "==", "pending"))
        .count()
        .get()[0][0]
        .value
    )
    completed_today = sum(
        1
        for appointment in today_appointments
        if (appointment.to_dict() or {}).get("status") == "completed"
    )
    return AdminDashboardOut(
        total_patients=total_patients,
        todays_appointments=len(today_appointments),
        completed_today=completed_today,
        pending_certificates=pending_certificates,
        today_date=today,
    )


@router.get("/patients", response_model=list[AdminPatientOut])
def list_patients(_: CurrentUser = Depends(get_admin_user)) -> list[AdminPatientOut]:
    snapshots = db().collection("patients").limit(MAX_ADMIN_ROWS).stream(
        retry=None, timeout=8
    )
    patients = []
    for snapshot in snapshots:
        data = snapshot.to_dict() or {}
        if data.get("role", "patient") != "patient":
            continue
        patients.append(
            AdminPatientOut(
                id=snapshot.id,
                patient_code=data.get("patient_code", ""),
                name=data.get("name", ""),
                username=data.get("username", ""),
                email=data.get("email", ""),
                email_verified=data.get("email_verified", True) is not False,
                phone=data.get("phone", ""),
                is_active=data.get("is_active", True),
                created_at=to_iso(data.get("created_at")),
            )
        )
    patients.sort(key=lambda patient: patient.created_at, reverse=True)
    return patients


@router.patch("/patients/{patient_id}", response_model=AdminPatientOut)
def set_patient_status(
    patient_id: str,
    payload: AdminPatientStatusUpdate,
    admin: CurrentUser = Depends(get_admin_user),
) -> AdminPatientOut:
    if patient_id == admin.id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="You cannot change your own account status",
        )

    reference = db().collection("patients").document(patient_id)
    snapshot = reference.get()
    if not snapshot.exists:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Patient not found")
    data = snapshot.to_dict() or {}
    if data.get("role", "patient") != "patient":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only patient accounts can be managed here",
        )

    reference.update(
        {
            "is_active": payload.is_active,
            "updated_at": datetime.now(timezone.utc),
        }
    )
    return AdminPatientOut(
        id=patient_id,
        patient_code=data.get("patient_code", ""),
        name=data.get("name", ""),
        username=data.get("username", ""),
        email=data.get("email", ""),
        email_verified=data.get("email_verified", True) is not False,
        phone=data.get("phone", ""),
        is_active=payload.is_active,
        created_at=to_iso(data.get("created_at")),
    )


@router.post("/patients/{patient_id}/password")
def reset_patient_password(
    patient_id: str,
    payload: AdminPatientPasswordReset,
    admin: CurrentUser = Depends(get_admin_user),
) -> dict[str, bool]:
    reference = db().collection("patients").document(patient_id)
    snapshot = reference.get()
    if not snapshot.exists:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Patient not found",
        )
    data = snapshot.to_dict() or {}
    if data.get("role", "patient") != "patient":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only patient passwords can be reset here",
        )

    reference.update(
        {
            "password_hash": hash_password(payload.new_password),
            "password_changed_at": datetime.now(timezone.utc),
            "password_reset_by": admin.id,
        }
    )
    return {"ok": True}


def _delete_patient_records(collection_name: str, patient_id: str) -> None:
    client = db()
    batch = client.batch()
    batch_size = 0
    for snapshot in query_equals(collection_name, patient_id=patient_id).stream(
        retry=None, timeout=8
    ):
        batch.delete(snapshot.reference)
        batch_size += 1
        if batch_size == 400:
            batch.commit()
            batch = client.batch()
            batch_size = 0
    if batch_size:
        batch.commit()


@router.delete("/patients/{patient_id}")
def delete_patient(
    patient_id: str,
    admin: CurrentUser = Depends(get_admin_user),
) -> dict[str, bool]:
    if patient_id == admin.id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="You cannot delete your own account",
        )

    client = db()
    patient_reference = client.collection("patients").document(patient_id)
    snapshot = patient_reference.get()
    if not snapshot.exists:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Patient not found")

    data = snapshot.to_dict() or {}
    if data.get("role", "patient") != "patient":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only patient accounts can be deleted here",
        )

    _delete_patient_records("appointments", patient_id)
    _delete_patient_records("certificate_requests", patient_id)

    batch = client.batch()
    reservations = []
    if data.get("email"):
        reservations.append(email_ref(data["email"]))
    if data.get("username"):
        reservations.append(username_ref(data["username"]))
    for reference in reservations:
        reservation = reference.get()
        if reservation.exists and (reservation.to_dict() or {}).get("patient_id") == patient_id:
            batch.delete(reference)
    batch.delete(patient_reference)
    batch.commit()
    return {"deleted": True}


@router.get("/doctors", response_model=list[AdminDoctorOut])
def list_doctors(_: CurrentUser = Depends(get_admin_user)) -> list[AdminDoctorOut]:
    snapshots = db().collection("doctors").limit(MAX_ADMIN_ROWS).stream(
        retry=None, timeout=8
    )
    doctors = []
    for snapshot in snapshots:
        data = snapshot.to_dict() or {}
        doctors.append(
            AdminDoctorOut(
                id=snapshot.id,
                name=data.get("name", ""),
                department=data.get("department", ""),
                department_id=data.get("department_id", ""),
            )
        )
    doctors.sort(key=lambda doctor: (doctor.department.lower(), doctor.name.lower()))
    return doctors


@router.post("/doctors", response_model=AdminDoctorOut, status_code=201)
def create_doctor(
    payload: AdminDoctorCreate,
    _: CurrentUser = Depends(get_admin_user),
) -> AdminDoctorOut:
    client = db()
    department_key = payload.department.casefold()
    departments = list(
        client.collection("departments").limit(MAX_ADMIN_ROWS).stream(
            retry=None, timeout=8
        )
    )
    department_snapshot = next(
        (
            snapshot
            for snapshot in departments
            if (snapshot.to_dict() or {}).get("name", "").strip().casefold()
            == department_key
        ),
        None,
    )
    department_ref = None
    if department_snapshot:
        department_id = department_snapshot.id
        department_name = (department_snapshot.to_dict() or {})["name"].strip()
    else:
        department_id = f"custom-{hashlib.sha256(department_key.encode('utf-8')).hexdigest()[:24]}"
        department_name = payload.department
        department_ref = client.collection("departments").document(department_id)
        existing_department = department_ref.get()
        if existing_department.exists:
            department_data = existing_department.to_dict() or {}
            department_name = department_data.get("name", department_name)

    reference = client.collection("doctors").document()
    batch = client.batch()
    if department_ref is not None and not existing_department.exists:
        order = max(
            (int((snapshot.to_dict() or {}).get("order", 0)) for snapshot in departments),
            default=0,
        )
        batch.set(department_ref, {"name": department_name, "order": order + 1})
    batch.set(
        reference,
        {
            "name": payload.name,
            "department": department_name,
            "department_id": department_id,
            "created_at": datetime.now(timezone.utc),
        },
    )
    batch.commit()
    return AdminDoctorOut(
        id=reference.id,
        name=payload.name,
        department=department_name,
        department_id=department_id,
    )

@router.patch("/appointments/{appointment_id}/archive")
def set_appointment_archived(
    appointment_id: str,
    payload: AdminAppointmentArchive,
    admin: CurrentUser = Depends(get_admin_user),
):
    reference = db().collection("appointments").document(appointment_id)
    snapshot = reference.get()
    if not snapshot.exists:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Appointment not found")
    if payload.archived and (snapshot.to_dict() or {}).get("status") in ("pending", "confirmed"):
        raise HTTPException(status_code=400, detail="Complete or cancel the appointment first")
    reference.update({
        "archived": payload.archived,
        "archived_at": datetime.now(timezone.utc) if payload.archived else None,
        "updated_at": datetime.now(timezone.utc),
    })
    return {"id": appointment_id, "archived": payload.archived}


@router.delete("/appointments/{appointment_id}")
def delete_appointment(appointment_id: str, admin: CurrentUser = Depends(get_admin_user)):
    reference = db().collection("appointments").document(appointment_id)
    snapshot = reference.get()
    if not snapshot.exists:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Appointment not found")
    if (snapshot.to_dict() or {}).get("status") in ("pending", "confirmed"):
        raise HTTPException(status_code=400, detail="Cancel or complete the appointment first")
    reference.delete()
    return {"id": appointment_id, "deleted": True}


# History per patient ACCOUNT
@router.get("/patients/{patient_id}/appointments")
def patient_appointment_history(
    patient_id: str,
    archived: bool = False,
    admin: CurrentUser = Depends(get_admin_user),
):
    docs = db().collection("appointments").where(filter=FieldFilter("patient_id", "==", patient_id)).stream()
    items = [{"id": d.id, **d.to_dict()} for d in docs]
    return [a for a in items if bool(a.get("archived", False)) == archived]

@router.delete("/doctors/{doctor_id}")
def delete_doctor(
    doctor_id: str,
    _: CurrentUser = Depends(get_admin_user),
) -> dict[str, bool]:
    reference = db().collection("doctors").document(doctor_id)
    if not reference.get().exists:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Doctor not found")
    reference.delete()
    return {"deleted": True}


@router.get("/appointments", response_model=list[AdminAppointmentOut])
def list_appointments(_: CurrentUser = Depends(get_admin_user)) -> list[AdminAppointmentOut]:
    appointment_docs = list(
        db().collection("appointments")
        .limit(MAX_ADMIN_ROWS)
        .stream(retry=None, timeout=8)
    )
    patient_ids = {
        (doc.to_dict() or {}).get("patient_id", "")
        for doc in appointment_docs
        if (doc.to_dict() or {}).get("patient_id")
    }
    patient_refs = [
        db().collection("patients").document(patient_id)
        for patient_id in patient_ids
    ]
    patient_docs = {
        snapshot.id: snapshot.to_dict() or {}
        for snapshot in db().get_all(patient_refs, retry=None, timeout=8)
        if snapshot.exists
    }

    items = []
    for snapshot in appointment_docs:
        data = snapshot.to_dict() or {}
        patient_id = data.get("patient_id", "")
        patient = patient_docs.get(patient_id, {})
        items.append(
            AdminAppointmentOut(
                id=snapshot.id,
                patient_id=patient_id,
                patient_name=patient.get("name", "Unknown patient"),
                patient_code=patient.get("patient_code", ""),
                doctor_name=data.get("doctor_name", ""),
                department=data.get("department", ""),
                date=to_iso(data.get("date")),
                time=data.get("time", ""),
                status=data.get("status", "confirmed"),
                queue_number=data.get("queue_number"),
                admin_message=data.get("admin_message"),
            )
        )
    now = clinic_now()
    items.sort(key=lambda appointment: _appointment_sort_key(appointment, now))
    return items


@firestore.transactional
def _transition_appointment(
    transaction: Any, reference: Any, new_status: str
) -> dict[str, Any]:
    snapshot = reference.get(transaction=transaction)
    if not snapshot.exists:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Appointment not found")

    data = snapshot.to_dict() or {}
    current_status = data.get("status", "confirmed")
    if current_status == new_status:
        return data

    transitions = {
        "pending": {"confirmed", "cancelled"},
        "confirmed": {"completed", "cancelled"},
    }
    if new_status not in transitions.get(current_status, set()):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot change appointment from {current_status} to {new_status}",
        )

    date_key = data.get("date_key") or clinic_date(data["date"])
    scheduled = slot_start(date_key, data.get("time", "00:00"))
    now = clinic_now()
    if new_status == "confirmed" and scheduled <= now:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This booking time has passed and can no longer be confirmed",
        )
    if new_status == "completed" and scheduled > now:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An appointment can only be completed after its booked date and time",
        )

    updates: dict[str, Any] = {
        "status": new_status,
        "updated_at": datetime.now(timezone.utc),
    }
    if new_status == "confirmed":
        updates["queue_number"] = issue_ticket(
            transaction,
            date_key,
            department_queue_key(data),
            data.get("department_id"),
        )
        updates["confirmed_at"] = updates["updated_at"]
    elif new_status == "completed":
        updates["completed_at"] = updates["updated_at"]
    else:
        updates["cancelled_at"] = updates["updated_at"]

    transaction.update(reference, updates)
    return {**data, **updates}


@router.patch("/appointments/{appointment_id}", response_model=AdminAppointmentOut)
def update_appointment_status(
    appointment_id: str,
    payload: AdminAppointmentStatusUpdate,
    _: CurrentUser = Depends(get_admin_user),
) -> AdminAppointmentOut:
    reference = db().collection("appointments").document(appointment_id)
    data = _transition_appointment(db().transaction(), reference, payload.status)

    patient_id = data.get("patient_id", "")
    patient_snapshot = db().collection("patients").document(patient_id).get()
    patient = patient_snapshot.to_dict() if patient_snapshot.exists else {}
    return AdminAppointmentOut(
        id=appointment_id,
        patient_id=patient_id,
        patient_name=(patient or {}).get("name", "Unknown patient"),
        patient_code=(patient or {}).get("patient_code", ""),
        doctor_name=data.get("doctor_name", ""),
        department=data.get("department", ""),
        date=to_iso(data.get("date")),
        time=data.get("time", ""),
        status=data.get("status", "confirmed"),
        queue_number=data.get("queue_number"),
        admin_message=data.get("admin_message"),
    )


@router.patch(
    "/appointments/{appointment_id}/message",
    response_model=AdminAppointmentMessageOut,
)
def update_appointment_message(
    appointment_id: str,
    payload: AdminAppointmentMessageUpdate,
    _: CurrentUser = Depends(get_admin_user),
) -> AdminAppointmentMessageOut:
    reference = db().collection("appointments").document(appointment_id)
    snapshot = reference.get()
    if not snapshot.exists:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Appointment not found"
        )

    sent_at = datetime.now(timezone.utc)
    reference.update({"admin_message": payload.message, "admin_message_at": sent_at})
    return AdminAppointmentMessageOut(
        id=appointment_id,
        message=payload.message,
        sent_at=to_iso(sent_at),
    )


def _queue_out(doc_id: str, data: dict[str, Any]) -> AdminQueueOut:
    return AdminQueueOut(
        id=doc_id,
        department=data.get("department", "General Medicine"),
        now_serving=int(data.get("now_serving", 0)),
        last_issued=int(data.get("last_issued", 0)),
        avg_service_minutes=int(data.get("avg_service_minutes", 7)),
        is_live=bool(data.get("is_live", True)),
    )


def _appointment_sort_key(
    appointment: AdminAppointmentOut, now: datetime
) -> tuple[int, float]:
    try:
        scheduled = slot_start(appointment.date[:10], appointment.time)
    except (TypeError, ValueError):
        return (2, 0)
    timestamp = scheduled.timestamp()
    return (0, timestamp) if scheduled >= now else (1, -timestamp)


@router.get("/queues", response_model=list[AdminQueueOut])
def list_queues(_: CurrentUser = Depends(get_admin_user)) -> list[AdminQueueOut]:
    snapshots = db().collection("queues").limit(MAX_ADMIN_ROWS).stream(
        retry=None, timeout=8
    )
    today = clinic_today()
    queues = []
    for snapshot in snapshots:
        data = sync_queue_day(snapshot.id, today)
        queues.append(_queue_out(snapshot.id, data))
    queues.sort(key=lambda queue: queue.department.lower())
    return queues


@firestore.transactional
def _advance_queue(transaction: Any, reference: Any) -> dict[str, Any]:
    snapshot = reference.get(transaction=transaction)
    if not snapshot.exists:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Queue not found")
    data = snapshot.to_dict() or {}
    if data.get("queue_date") != clinic_today():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Queue was refreshed for a new day. Refresh and try again.",
        )
    now_serving = int(data.get("now_serving", 0))
    last_issued = int(data.get("last_issued", 0))
    if now_serving >= last_issued:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="There are no waiting patients in this queue",
        )
    updated = {
        **data,
        "now_serving": now_serving + 1,
        "updated_at": datetime.now(timezone.utc),
    }
    transaction.update(
        reference,
        {
            "now_serving": updated["now_serving"],
            "updated_at": updated["updated_at"],
        },
    )
    return updated


@router.post("/queues/{queue_id}/next", response_model=AdminQueueOut)
def call_next_patient(
    queue_id: str, _: CurrentUser = Depends(get_admin_user)
) -> AdminQueueOut:
    sync_queue_day(queue_id)
    reference = db().collection("queues").document(queue_id)
    updated = _advance_queue(db().transaction(), reference)
    return _queue_out(queue_id, updated)


@router.get("/certificate-requests", response_model=list[AdminCertificateOut])
def list_certificate_requests(
    _: CurrentUser = Depends(get_admin_user),
) -> list[AdminCertificateOut]:
    snapshots = list(
        db().collection("certificate_requests")
        .limit(MAX_ADMIN_ROWS)
        .stream(retry=None, timeout=8)
    )
    patient_ids = {
        data["patient_id"]
        for snapshot in snapshots
        if (data := snapshot.to_dict() or {}).get("patient_id")
    }
    patient_refs = [
        db().collection("patients").document(patient_id)
        for patient_id in patient_ids
    ]
    patients = {
        snapshot.id: snapshot.to_dict() or {}
        for snapshot in db().get_all(patient_refs, retry=None, timeout=8)
        if snapshot.exists
    }
    items = []
    for snapshot in snapshots:
        data = snapshot.to_dict() or {}
        patient = patients.get(data.get("patient_id", ""), {})
        items.append(
            AdminCertificateOut(
                id=snapshot.id,
                patient_id=data.get("patient_id", ""),
                patient_name=patient.get("name", "Unknown patient"),
                patient_code=patient.get("patient_code", ""),
                certificate_type=data.get("certificate_type", data.get("type", "Certificate")),
                requested_at=to_iso(data.get("requested_at") or data.get("created_at")),
                status=data.get("status", "pending"),
                claim_date=(
                    data["claim_date"].isoformat()
                    if hasattr(data.get("claim_date"), "isoformat")
                    else data.get("claim_date")
                ),
                completed_at=to_iso(data.get("completed_at")) if data.get("completed_at") else None,
            )
        )
    items.sort(key=lambda item: item.requested_at, reverse=True)
    return items


@router.patch("/certificate-requests/{request_id}", response_model=AdminCertificateOut)
def update_certificate_status(
    request_id: str,
    payload: AdminCertificateStatusUpdate,
    admin: CurrentUser = Depends(get_admin_user),
) -> AdminCertificateOut:
    reference = db().collection("certificate_requests").document(request_id)
    snapshot = reference.get()
    if not snapshot.exists:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Certificate request not found",
        )
    data = snapshot.to_dict() or {}
    current_status = data.get("status", "pending")
    completed_at = None
    if payload.status == "completed":
        if current_status != "approved":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Only approved certificate requests can be completed",
            )
        completed_at = datetime.now(timezone.utc)
        claim_date = data.get("claim_date")
        changes = {
            "status": "completed",
            "completed_at": completed_at,
            "completed_by": admin.id,
        }
    elif current_status != "pending":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Only pending certificate requests can be updated",
        )
    elif payload.status == "approved":
        if not payload.claim_date:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Choose a claim date before approving this request",
            )
        try:
            claim_date = datetime.strptime(payload.claim_date, "%Y-%m-%d").date()
        except ValueError as error:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Claim date must be a valid date",
            ) from error
        if payload.claim_date < clinic_today():
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Claim date cannot be in the past",
            )
    else:
        claim_date = None
    if payload.status != "completed":
        changes = {
            "status": payload.status,
            "claim_date": claim_date.isoformat() if claim_date else None,
            "reviewed_at": datetime.now(timezone.utc),
        }
    reference.update(changes)
    patient_id = data.get("patient_id", "")
    patient_snapshot = db().collection("patients").document(patient_id).get()
    patient = patient_snapshot.to_dict() if patient_snapshot.exists else {}
    return AdminCertificateOut(
        id=request_id,
        patient_id=patient_id,
        patient_name=(patient or {}).get("name", "Unknown patient"),
        patient_code=(patient or {}).get("patient_code", ""),
        certificate_type=data.get("certificate_type", data.get("type", "Certificate")),
        requested_at=to_iso(data.get("requested_at") or data.get("created_at")),
        status=payload.status,
        claim_date=(
            claim_date.isoformat()
            if hasattr(claim_date, "isoformat")
            else claim_date
        ),
        completed_at=to_iso(completed_at) if completed_at else None,
    )


@router.delete("/certificate-requests/{request_id}")
def delete_certificate_request(
    request_id: str,
    _: CurrentUser = Depends(get_admin_user),
) -> dict[str, bool]:
    reference = db().collection("certificate_requests").document(request_id)
    if not reference.get().exists:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Certificate request not found",
        )
    reference.delete()
    return {"deleted": True}


@router.post("/announcements", response_model=AnnouncementOut, status_code=201)
def create_announcement(
    payload: AdminAnnouncementCreate,
    admin: CurrentUser = Depends(get_admin_user),
) -> AnnouncementOut:
    now = datetime.now(timezone.utc)
    reference = db().collection("announcements").document()
    reference.set(
        {
            "category": payload.category,
            "title": payload.title,
            "body": payload.body,
            "pinned": payload.pinned,
            "published_at": now,
            "created_by": admin.id,
        }
    )
    return AnnouncementOut(
        id=reference.id,
        category=payload.category,
        title=payload.title,
        body=payload.body,
        published_at=to_iso(now),
        pinned=payload.pinned,
    )


@router.delete("/announcements/{announcement_id}")
def delete_announcement(
    announcement_id: str,
    _: CurrentUser = Depends(get_admin_user),
) -> dict[str, bool]:
    reference = db().collection("announcements").document(announcement_id)
    if not reference.get().exists:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Announcement not found",
        )
    reference.delete()
    return {"deleted": True}
