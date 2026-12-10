"""Queue ticket allocation shared by booking and staff confirmation."""

import re
from datetime import datetime, timezone
from typing import Any

from fastapi import HTTPException, status
from google.cloud import firestore

from .firebase import db, query_equals
from .serializers import clinic_date, clinic_today


def department_queue_key(data: dict[str, Any]) -> str:
    """Return a stable queue key for a department."""
    department_id = data.get("department_id")
    if department_id:
        return department_id
    return re.sub(r"[^a-z0-9]+", "-", data.get("department", "").lower()).strip("-") or "general"


def issue_ticket(
    transaction: Any, date_key: str, department_key: str, department_id: str | None
) -> int:
    """Assign the next queue number without racing other bookings."""
    counter_ref = db().collection("queue_counters").document(
        f"{date_key}__{department_key}"
    )
    counter = counter_ref.get(transaction=transaction)

    is_today = date_key == clinic_today()
    queue_ref = db().collection("queues").document(department_id) if department_id else None
    queue_snapshot = (
        queue_ref.get(transaction=transaction) if is_today and queue_ref else None
    )

    last = int((counter.to_dict() or {}).get("last", 0)) if counter.exists else 0
    queue_data = {}
    if queue_snapshot is not None and queue_snapshot.exists:
        queue_data = queue_snapshot.to_dict() or {}
    same_queue_day = queue_data.get("queue_date") == date_key
    if same_queue_day:
        last = max(last, int(queue_data.get("last_issued", 0)))

    number = last + 1
    transaction.set(counter_ref, {"last": number})
    if queue_snapshot is not None and queue_snapshot.exists:
        updates: dict[str, Any] = {"last_issued": number, "queue_date": date_key}
        if not same_queue_day:
            updates["now_serving"] = 0
        transaction.update(queue_ref, updates)
    return number


def _rollover_updates(data: dict[str, Any], date_key: str, last_issued: int) -> dict[str, Any]:
    now_serving = 0
    updated_at = data.get("updated_at")
    if data.get("queue_date") is None and isinstance(updated_at, datetime):
        if updated_at.tzinfo is None:
            updated_at = updated_at.replace(tzinfo=timezone.utc)
        if clinic_date(updated_at) == date_key:
            now_serving = min(int(data.get("now_serving", 0)), last_issued)
    return {
        "queue_date": date_key,
        "now_serving": now_serving,
        "last_issued": last_issued,
        "updated_at": datetime.now(timezone.utc),
    }


@firestore.transactional
def _sync_queue_day_txn(
    transaction: Any, reference: Any, queue_id: str, date_key: str
) -> dict[str, Any]:
    snapshot = reference.get(transaction=transaction)
    if not snapshot.exists:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Queue not found"
        )
    data = snapshot.to_dict() or {}
    if data.get("queue_date") == date_key:
        return data

    last_issued = 0
    counter_ref = db().collection("queue_counters").document(f"{date_key}__{queue_id}")
    counter = counter_ref.get(transaction=transaction)
    if counter.exists:
        last_issued = int((counter.to_dict() or {}).get("last", 0))

    appointments = query_equals(
        "appointments", department_id=queue_id, date_key=date_key
    ).stream(transaction=transaction)
    for appointment in appointments:
        last_issued = max(
            last_issued, int((appointment.to_dict() or {}).get("queue_number") or 0)
        )

    updates = _rollover_updates(data, date_key, last_issued)
    transaction.update(reference, updates)
    return {**data, **updates}


def sync_queue_day(queue_id: str, date_key: str | None = None) -> dict[str, Any]:
    """Return a queue initialised for the clinic's current day."""
    date_key = date_key or clinic_today()
    reference = db().collection("queues").document(queue_id)
    snapshot = reference.get()
    if not snapshot.exists:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Queue not found"
        )
    data = snapshot.to_dict() or {}
    if data.get("queue_date") == date_key:
        return data
    return _sync_queue_day_txn(db().transaction(), reference, queue_id, date_key)
