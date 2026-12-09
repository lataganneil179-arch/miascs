from app.firebase import db
from app.serializers import clinic_today

client = db()
today = clinic_today()

for queue in client.collection("queues").stream():
    highest = 0

    # tickets already issued today for this department
    for snap in (
        client.collection("appointments")
        .where("department_id", "==", queue.id)
        .where("date_key", "==", today)
        .stream()
    ):
        highest = max(highest, int((snap.to_dict() or {}).get("queue_number") or 0))

    # the shared counter used by issue_ticket
    counter = client.collection("queue_counters").document(f"{today}__{queue.id}").get()
    if counter.exists:
        highest = max(highest, int((counter.to_dict() or {}).get("last", 0)))

    client.collection("queues").document(queue.id).update({"last_issued": highest})
    print(queue.to_dict().get("department"), queue.id, "last_issued =", highest)