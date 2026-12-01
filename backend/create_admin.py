"""Create a separate administrator account.

Run from the backend folder with the configured Firebase credentials:
    python create_admin.py
"""

from datetime import datetime, timezone
from getpass import getpass

from google.cloud import firestore
from pydantic import ValidationError

from app.accounts import email_ref, find_patient, username_ref
from app.firebase import db
from app.schemas import RegisterRequest
from app.security import hash_password


def main() -> None:
    name = input("Administrator name: ").strip()
    email = input("Administrator email: ").strip().lower()
    username = input("Administrator username: ").strip().lower()
    phone = input("Phone (optional): ").strip()
    password = getpass("Password: ")
    if password != getpass("Confirm password: "):
        raise SystemExit("Passwords do not match.")

    try:
        account = RegisterRequest(
            name=name,
            email=email,
            username=username,
            phone=phone,
            password=password,
        )
    except ValidationError as error:
        raise SystemExit(f"Invalid administrator details:\n{error}") from error

    if find_patient("email", email) or find_patient("username", username):
        raise SystemExit("That email or username is already in use.")

    client = db()
    patient_ref = client.collection("patients").document()
    email_reservation = email_ref(email)
    username_reservation = username_ref(username)
    record = {
        "name": account.name,
        "email": email,
        "username": username,
        "phone": phone,
        "role": "administrator",
        "is_active": True,
        "password_hash": hash_password(password),
        "created_at": datetime.now(timezone.utc),
    }

    @firestore.transactional
    def save_admin(transaction: firestore.Transaction) -> None:
        email_snapshot = email_reservation.get(transaction=transaction)
        username_snapshot = username_reservation.get(transaction=transaction)
        if email_snapshot.exists or username_snapshot.exists:
            raise ValueError("That email or username is already in use.")
        transaction.set(
            email_reservation,
            {"patient_id": patient_ref.id, "email": email},
        )
        transaction.set(
            username_reservation,
            {"patient_id": patient_ref.id, "username": username},
        )
        transaction.set(patient_ref, record)

    save_admin(client.transaction())
    print(f"Administrator account created for {email}.")


if __name__ == "__main__":
    main()
