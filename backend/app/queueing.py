"""Queue ticket allocation shared by booking and staff confirmation."""

import re
from typing import Any

from .firebase import db
from .serializers import clinic_today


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
    if queue_snapshot is not None and queue_snapshot.exists:
        last = max(last, int((queue_snapshot.to_dict() or {}).get("last_issued", 0)))

    number = last + 1
    transaction.set(counter_ref, {"last": number})
    if queue_snapshot is not None and queue_snapshot.exists:
        transaction.update(queue_ref, {"last_issued": number})
    return number
