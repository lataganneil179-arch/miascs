from app.firebase import db

client = db()
count = 0
for dept in client.collection("departments").stream():
    count += 1
    data = dept.to_dict() or {}
    ref = client.collection("queues").document(dept.id)
    if ref.get().exists:
        print("already exists:", data.get("name"), dept.id)
    else:
        ref.set({
            "department": data.get("name", ""),
            "now_serving": 0,
            "last_issued": 0,
            "avg_service_minutes": 7,
            "is_live": True,
        })
        print("created queue for", data.get("name"), dept.id)

print("departments found:", count)