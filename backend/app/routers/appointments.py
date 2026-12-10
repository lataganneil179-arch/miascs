"""Appointment listing, booking, rescheduling and cancellation.

Booking and rescheduling run inside Firestore transactions so that queue
numbers are never duplicated and a doctor's time slot can't be double-booked.

Rescheduling sends the visit back to "pending" (and clears its queue number)
so an administrator has to confirm the new schedule again.
"""

from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from google.cloud import firestore

from ..deps import CurrentUser, ensure_owner, get_current_user
from ..firebase import db, query_equals
from ..schemas import AppointmentArchive, AppointmentCreate, AppointmentOut, AppointmentUpdate
from ..serializers import (
    appointment_out,
    clinic_date,
    clinic_now,
    clinic_today,
    parse_date,
    slot_start,
)

router = APIRouter(prefix="/api/appointments", tags=["appointments"])

COLLECTION = "appointments"


def _bad_request(detail: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=detail)


def _validate_slot(date_key: str, slot: str) -> None:
    if date_key < clinic_today():
        raise _bad_request("Choose today or a later date")
    if slot_start(date_key, slot) < clinic_now():
        raise _bad_request("That time has already passed")


def _slot_taken(
    transaction: Any, doctor_id: str, date_key: str, slot: str, exclude_id: str | None = None
) -> bool:
    query = query_equals(COLLECTION, doctor_id=doctor_id, date_key=date_key)
    for doc in query.stream(transaction=transaction):
        if doc.id == exclude_id:
            continue
        data = doc.to_dict() or {}
        if data.get("status") in {"pending", "confirmed"} and data.get("time") == slot:
            return True
    return False


@firestore.transactional
def _book_txn(
    transaction: Any, record: dict[str, Any]
) -> tuple[str, dict[str, Any]]:
    if _slot_taken(transaction, record["doctor_id"], record["date_key"], record["time"]):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="That time slot is already booked. Please choose another.",
        )
    saved = {**record, "queue_number": None}
    reference = db().collection(COLLECTION).document()
    transaction.set(reference, saved)
    return reference.id, saved


@firestore.transactional
def _reschedule_txn(
    transaction: Any,
    reference: Any,
    user: CurrentUser,
    scheduled: datetime,
    date_key: str,
    slot: str,
) -> dict[str, Any]:
    snapshot = reference.get(transaction=transaction)
    if not snapshot.exists:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Appointment not found")

    data = snapshot.to_dict() or {}
    ensure_owner(user, data.get("patient_id", ""))
    if data.get("status") not in {"pending", "confirmed"}:
        raise _bad_request("Only pending or confirmed visits can be rescheduled")

    if date_key == data.get("date_key") and slot == data.get("time"):
        raise _bad_request("Choose a different date or time to reschedule")

    if _slot_taken(transaction, data.get("doctor_id", ""), date_key, slot, exclude_id=reference.id):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="That time slot is already booked. Please choose another.",
        )

    # The new schedule needs the administrator's approval again. The old queue
    # ticket is released; a new one is issued when the visit is confirmed.
    updates: dict[str, Any] = {
        "date": scheduled,
        "date_key": date_key,
        "time": slot,
        "status": "pending",
        "queue_number": None,
        "updated_at": datetime.now(timezone.utc),
    }

    transaction.update(reference, updates)
    return {**data, **updates}


@router.get("", response_model=list[AppointmentOut])
def list_appointments(user: CurrentUser = Depends(get_current_user)) -> list[AppointmentOut]:
    snapshot = query_equals(COLLECTION, patient_id=user.id).stream()
    items = [appointment_out(doc.id, doc.to_dict() or {}) for doc in snapshot]
    items.sort(key=lambda item: (item.date, item.time))
    return items


@router.post("", response_model=AppointmentOut, status_code=status.HTTP_201_CREATED)
def create_appointment(
    payload: AppointmentCreate, user: CurrentUser = Depends(get_current_user)
) -> AppointmentOut:
    doctor_snapshot = db().collection("doctors").document(payload.doctor_id).get()
    if not doctor_snapshot.exists:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Doctor not found")

    doctor = doctor_snapshot.to_dict() or {}
    scheduled = parse_date(payload.date)
    date_key = clinic_date(scheduled)
    _validate_slot(date_key, payload.time)

    record = {
        "patient_id": user.id,
        "doctor_id": payload.doctor_id,
        "doctor_name": doctor.get("name", ""),
        "department": doctor.get("department", ""),
        "department_id": doctor.get("department_id", ""),
        "date": scheduled,
        "date_key": date_key,
        "time": payload.time,
        "status": "pending",
        "queue_number": None,
        "created_at": datetime.now(timezone.utc),
    }
    appointment_id, saved = _book_txn(db().transaction(), record)
    return appointment_out(appointment_id, saved)


@router.patch("/{appointment_id}", response_model=AppointmentOut)
def reschedule_appointment(
    appointment_id: str,
    payload: AppointmentUpdate,
    user: CurrentUser = Depends(get_current_user),
) -> AppointmentOut:
    scheduled = parse_date(payload.date)
    date_key = clinic_date(scheduled)
    _validate_slot(date_key, payload.time)

    reference = db().collection(COLLECTION).document(appointment_id)
    updated = _reschedule_txn(
        db().transaction(), reference, user, scheduled, date_key, payload.time
    )
    return appointment_out(appointment_id, updated)


@router.post("/{appointment_id}/cancel", response_model=AppointmentOut)
def cancel_appointment(
    appointment_id: str, user: CurrentUser = Depends(get_current_user)
) -> AppointmentOut:
    reference = db().collection(COLLECTION).document(appointment_id)
    snapshot = reference.get()
    if not snapshot.exists:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Appointment not found")

    data = snapshot.to_dict() or {}
    ensure_owner(user, data.get("patient_id", ""))

    current = data.get("status")
    if current == "completed":
        raise _bad_request("Completed visits can't be cancelled")
    if current == "cancelled":
        return appointment_out(appointment_id, data)  # already cancelled: idempotent

    reference.update({"status": "cancelled", "cancelled_at": datetime.now(timezone.utc)})
    return appointment_out(appointment_id, {**data, "status": "cancelled"})

@router.patch("/{appointment_id}/archive", response_model=AppointmentOut)
def archive_appointment(
    appointment_id: str,
    payload: AppointmentArchive,
    user: CurrentUser = Depends(get_current_user),
) -> AppointmentOut:
    reference = db().collection(COLLECTION).document(appointment_id)
    snapshot = reference.get()
    if not snapshot.exists:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Appointment not found")

    data = snapshot.to_dict() or {}
    ensure_owner(user, data.get("patient_id", ""))

    if payload.archived and data.get("status") in ("pending", "confirmed"):
        raise _bad_request("Cancel or complete the appointment before archiving")

    changes = {
        "archived": payload.archived,
        "archived_at": datetime.now(timezone.utc) if payload.archived else None,
    }
    reference.update(changes)
    return appointment_out(appointment_id, {**data, **changes})


@router.delete("/{appointment_id}")
def delete_appointment(
    appointment_id: str,
    user: CurrentUser = Depends(get_current_user),
) -> dict[str, bool]:
    reference = db().collection(COLLECTION).document(appointment_id)
    snapshot = reference.get()
    if not snapshot.exists:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Appointment not found")

    data = snapshot.to_dict() or {}
    ensure_owner(user, data.get("patient_id", ""))

    if data.get("status") in ("pending", "confirmed"):
        raise _bad_request("Cancel or complete the appointment before deleting")

    reference.delete()
    return {"deleted": True}