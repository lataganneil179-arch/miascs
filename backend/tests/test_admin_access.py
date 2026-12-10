import unittest
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import Mock, patch

from fastapi import BackgroundTasks, HTTPException
from starlette.requests import Request

from app.accounts import count_patient_accounts
from app.deps import CurrentUser, get_admin_user, get_current_user
from app.main import app
from app.routers.admin import (
    admin_login,
    _appointment_sort_key,
    create_doctor,
    delete_appointment,
    delete_announcement,
    delete_certificate_request,
    delete_doctor,
    delete_patient,
    list_patients,
    update_appointment_message,
    update_certificate_status,
)
from app.routers.appointments import _slot_taken, create_appointment
from app.routers.patients import create_certificate_request, list_my_certificate_requests
from app.routers.auth import (
    forgot_password,
    register,
    reset_password,
    verify_email,
)
from app.queueing import _rollover_updates, issue_ticket
from app.schemas import (
    AdminAppointmentOut,
    AdminAppointmentStatusUpdate,
    AdminAppointmentMessageUpdate,
    AdminCertificateStatusUpdate,
    AdminDoctorCreate,
    AdminLoginRequest,
    AppointmentCreate,
    CertificateRequestCreate,
    ForgotPasswordRequest,
    RegisterRequest,
    ResetPasswordRequest,
    VerifyEmailRequest,
)
from app.security import hash_password, password_strength_error
from app.emailer import hash_code


class FakeSnapshot:
    id = "admin-test-id"

    def __init__(self, account: dict[str, object]) -> None:
        self.account = account

    def to_dict(self) -> dict[str, object]:
        return self.account


class FakeCountQuery:
    def __init__(self, value: int) -> None:
        self.value = value

    def count(self) -> "FakeCountQuery":
        return self

    def get(self) -> list[list[SimpleNamespace]]:
        return [[SimpleNamespace(value=self.value)]]


class FakeDatabase:
    def collection(self, name: str) -> FakeCountQuery:
        if name != "patients":
            raise AssertionError("Unexpected Firestore collection")
        return FakeCountQuery(14)


def make_request() -> Request:
    return Request(
        {
            "type": "http",
            "method": "POST",
            "path": "/api/admin/auth/login",
            "headers": [],
            "client": ("127.0.0.1", 1234),
            "server": ("localhost", 80),
            "scheme": "http",
            "query_string": b"",
            "http_version": "1.1",
        }
    )


class AdminAccessTests(unittest.TestCase):
    def test_admin_patient_list_includes_verification_status(self) -> None:
        snapshots = [
            SimpleNamespace(
                id="unverified",
                to_dict=lambda: {
                    "role": "patient",
                    "email_verified": False,
                    "name": "Unverified Patient",
                },
            ),
            SimpleNamespace(
                id="verified",
                to_dict=lambda: {
                    "role": "patient",
                    "email_verified": True,
                    "name": "Verified Patient",
                },
            ),
            SimpleNamespace(
                id="legacy",
                to_dict=lambda: {"role": "patient", "name": "Legacy Patient"},
            ),
            SimpleNamespace(
                id="administrator",
                to_dict=lambda: {"role": "administrator", "name": "Admin"},
            ),
        ]
        collection = Mock()
        collection.limit.return_value.stream.return_value = snapshots
        client = Mock()
        client.collection.return_value = collection

        with patch("app.routers.admin.db", return_value=client):
            patients = list_patients()

        self.assertEqual(
            {patient.id for patient in patients},
            {"unverified", "verified", "legacy"},
        )
        patients_by_id = {patient.id: patient for patient in patients}
        self.assertFalse(patients_by_id["unverified"].email_verified)
        self.assertTrue(patients_by_id["verified"].email_verified)
        self.assertTrue(patients_by_id["legacy"].email_verified)

    def test_patient_count_excludes_admin_records(self) -> None:
        with (
            patch("app.accounts.db", return_value=FakeDatabase()),
            patch("app.accounts.query_equals", return_value=FakeCountQuery(1)),
        ):
            self.assertEqual(count_patient_accounts(), 13)

    def test_password_strength_requires_secure_password(self) -> None:
        self.assertIsNotNone(password_strength_error("password123"))
        self.assertIsNotNone(password_strength_error("Password123"))
        self.assertIsNone(password_strength_error("StrongP@ssword123"))

    def test_email_verification_code_marks_patient_verified(self) -> None:
        snapshot = Mock()
        snapshot.to_dict.return_value = {
            "verify_hash": hash_code("123456"),
            "verify_attempts": 0,
            "verify_expires": datetime.now(timezone.utc) + timedelta(minutes=10),
        }
        snapshot.reference = Mock()

        with patch("app.routers.auth.find_patient", return_value=snapshot):
            result = verify_email(
                VerifyEmailRequest(email="patient.test@example.com", code="123456")
            )

        snapshot.reference.update.assert_called_once()
        updates = snapshot.reference.update.call_args.args[0]
        self.assertTrue(updates["email_verified"])
        self.assertIsNone(updates["verify_hash"])
        self.assertEqual(result, {"ok": True})

    def test_registration_schedules_verification_email_in_background(self) -> None:
        email = "patient.test@example.com"
        snapshot = Mock()
        background_tasks = BackgroundTasks()
        payload = RegisterRequest(
            name="Test Patient",
            email=email,
            username="patient.test",
            phone="09123456789",
            password="StrongP@ssword123",
        )

        with (
            patch(
                "app.routers.auth.validate_email",
                return_value=SimpleNamespace(normalized=email),
            ),
            patch("app.routers.auth.register_patient"),
            patch("app.routers.auth.find_patient", return_value=snapshot),
            patch("app.routers.auth.make_code", return_value="123456"),
        ):
            result = register(payload, background_tasks)

        self.assertEqual(result, {"requiresVerification": True, "email": email})
        self.assertEqual(len(background_tasks.tasks), 1)
        task = background_tasks.tasks[0]
        self.assertEqual(task.args[0], email)
        self.assertEqual(task.args[1], "123456")

    def test_forgot_password_schedules_code_for_verified_patient(self) -> None:
        email = "patient.test@example.com"
        snapshot = Mock()
        snapshot.to_dict.return_value = {
            "role": "patient",
            "email_verified": True,
            "is_active": True,
        }
        snapshot.reference = Mock()
        background_tasks = BackgroundTasks()

        with (
            patch("app.routers.auth.find_patient", return_value=snapshot),
            patch("app.routers.auth.make_code", return_value="123456"),
            patch("app.routers.auth._throttle.ensure_allowed"),
            patch("app.routers.auth._throttle.record_failure"),
        ):
            result = forgot_password(
                ForgotPasswordRequest(email=email),
                background_tasks,
            )

        self.assertEqual(result, {"ok": True})
        updates = snapshot.reference.update.call_args.args[0]
        self.assertEqual(updates["reset_password_hash"], hash_code("123456"))
        self.assertEqual(updates["reset_password_attempts"], 0)
        self.assertEqual(len(background_tasks.tasks), 1)
        self.assertEqual(background_tasks.tasks[0].args, (email, "123456"))

    def test_forgot_password_does_not_send_for_unverified_patient(self) -> None:
        snapshot = Mock()
        snapshot.to_dict.return_value = {
            "role": "patient",
            "email_verified": False,
        }
        background_tasks = BackgroundTasks()

        with (
            patch("app.routers.auth.find_patient", return_value=snapshot),
            patch("app.routers.auth._throttle.ensure_allowed"),
            patch("app.routers.auth._throttle.record_failure"),
        ):
            result = forgot_password(
                ForgotPasswordRequest(email="patient.test@example.com"),
                background_tasks,
            )

        self.assertEqual(result, {"ok": True})
        snapshot.reference.update.assert_not_called()
        self.assertEqual(background_tasks.tasks, [])

    def test_reset_password_updates_hash_and_consumes_code(self) -> None:
        snapshot = Mock()
        snapshot.to_dict.return_value = {
            "role": "patient",
            "email_verified": True,
            "reset_password_hash": hash_code("123456"),
            "reset_password_expires": datetime.now(timezone.utc) + timedelta(minutes=10),
            "reset_password_attempts": 0,
        }
        snapshot.reference = Mock()

        with (
            patch("app.routers.auth.find_patient", return_value=snapshot),
            patch("app.routers.auth.hash_password", return_value="new-password-hash"),
            patch("app.routers.auth._throttle.ensure_allowed"),
            patch("app.routers.auth._throttle.clear"),
        ):
            result = reset_password(
                ResetPasswordRequest(
                    email="patient.test@example.com",
                    code="123456",
                    new_password="StrongP@ssword123",
                )
            )

        self.assertEqual(result, {"ok": True})
        updates = snapshot.reference.update.call_args.args[0]
        self.assertEqual(updates["password_hash"], "new-password-hash")
        self.assertIsNone(updates["reset_password_hash"])
        self.assertIsNone(updates["reset_password_expires"])
        self.assertEqual(updates["reset_password_attempts"], 0)

    def test_reset_password_rejects_wrong_code_and_counts_attempt(self) -> None:
        snapshot = Mock()
        snapshot.to_dict.return_value = {
            "role": "patient",
            "email_verified": True,
            "reset_password_hash": hash_code("123456"),
            "reset_password_expires": datetime.now(timezone.utc) + timedelta(minutes=10),
            "reset_password_attempts": 0,
        }
        snapshot.reference = Mock()

        with (
            patch("app.routers.auth.find_patient", return_value=snapshot),
            patch("app.routers.auth._throttle.ensure_allowed"),
            patch("app.routers.auth._throttle.record_failure"),
        ):
            with self.assertRaises(HTTPException) as raised:
                reset_password(
                    ResetPasswordRequest(
                        email="patient.test@example.com",
                        code="654321",
                        new_password="StrongP@ssword123",
                    )
                )

        self.assertEqual(raised.exception.status_code, 400)
        snapshot.reference.update.assert_called_once_with(
            {"reset_password_attempts": 1}
        )

    def test_certificate_request_uses_authenticated_patient_id(self) -> None:
        reference = Mock(id="certificate-123")
        client = Mock()
        client.collection.return_value.document.return_value = reference

        with patch("app.routers.patients.db", return_value=client):
            result = create_certificate_request(
                CertificateRequestCreate(certificate_type="Medical Certificate"),
                CurrentUser(id="patient-123", role="patient"),
            )

        saved = reference.set.call_args.args[0]
        self.assertEqual(saved["patient_id"], "patient-123")
        self.assertEqual(saved["status"], "pending")
        self.assertEqual(result.id, "certificate-123")

    def test_completed_certificate_is_returned_for_patient_history(self) -> None:
        completed_at = datetime(2030, 1, 2, 10, 0, tzinfo=timezone.utc)
        snapshot = Mock(id="certificate-123")
        snapshot.to_dict.return_value = {
            "certificate_type": "Medical Certificate",
            "requested_at": completed_at,
            "status": "completed",
            "claim_date": "2030-01-02",
            "completed_at": completed_at,
        }
        query = Mock()
        query.limit.return_value.stream.return_value = [snapshot]

        with patch("app.routers.patients.query_equals", return_value=query):
            records = list_my_certificate_requests(
                CurrentUser(id="patient-123", role="patient")
            )

        self.assertEqual(records[0].status, "completed")
        self.assertEqual(records[0].completed_at, completed_at.isoformat())

    def test_admin_login_returns_admin_token_for_admin_account(self) -> None:
        password = "safe-test-password"
        snapshot = FakeSnapshot(
            {
                "name": "Test Admin",
                "email": "admin.test@example.com",
                "username": "admin.test",
                "role": "administrator",
                "is_active": True,
                "password_hash": hash_password(password),
            }
        )
        with patch("app.routers.admin.find_patient", return_value=snapshot):
            result = admin_login(
                AdminLoginRequest(identifier="admin.test", password=password),
                make_request(),
            )

        self.assertEqual(result.role, "administrator")
        self.assertEqual(result.admin.id, snapshot.id)
        self.assertTrue(result.token)

    def test_patient_credentials_cannot_sign_in_to_admin_portal(self) -> None:
        password = "safe-test-password"
        snapshot = FakeSnapshot(
            {
                "name": "Test Patient",
                "email": "patient.test@example.com",
                "username": "patient.test",
                "role": "patient",
                "is_active": True,
                "password_hash": hash_password(password),
            }
        )
        with patch("app.routers.admin.find_patient", return_value=snapshot):
            with self.assertRaises(HTTPException) as raised:
                admin_login(
                    AdminLoginRequest(identifier="patient.test", password=password),
                    make_request(),
                )

        self.assertEqual(raised.exception.status_code, 401)

    def test_admin_can_add_doctor_to_existing_department(self) -> None:
        department_snapshot = Mock()
        department_snapshot.id = "dept_general"
        department_snapshot.exists = True
        department_snapshot.to_dict.return_value = {"name": "General Medicine"}
        department_collection = Mock()
        department_collection.limit.return_value.stream.return_value = [department_snapshot]
        doctor_reference = Mock(id="doctor-123")
        doctor_collection = Mock()
        doctor_collection.document.return_value = doctor_reference
        batch = Mock()
        client = Mock()
        client.collection.side_effect = lambda name: {
            "departments": department_collection,
            "doctors": doctor_collection,
        }[name]
        client.batch.return_value = batch

        with patch("app.routers.admin.db", return_value=client):
            result = create_doctor(
                AdminDoctorCreate(name="Dr. Test Doctor", department="general medicine"),
                CurrentUser(id="admin-id", role="administrator"),
            )

        self.assertEqual(result.id, "doctor-123")
        self.assertEqual(result.department_id, "dept_general")
        self.assertEqual(result.department, "General Medicine")
        self.assertEqual(
            batch.set.call_args.args[1]["department_id"],
            "dept_general",
        )
        batch.commit.assert_called_once()

    def test_admin_adds_department_when_adding_doctor(self) -> None:
        department_collection = Mock()
        department_collection.limit.return_value.stream.return_value = []
        department_reference = Mock()
        department_reference.get.return_value.exists = False
        department_collection.document.return_value = department_reference
        doctor_reference = Mock(id="doctor-456")
        doctor_collection = Mock()
        doctor_collection.document.return_value = doctor_reference
        batch = Mock()
        client = Mock()
        client.collection.side_effect = lambda name: {
            "departments": department_collection,
            "doctors": doctor_collection,
        }[name]
        client.batch.return_value = batch

        with patch("app.routers.admin.db", return_value=client):
            result = create_doctor(
                AdminDoctorCreate(name="Dr. New Doctor", department="Family Medicine"),
                CurrentUser(id="admin-id", role="administrator"),
            )

        self.assertEqual(result.department, "Family Medicine")
        self.assertTrue(result.department_id.startswith("custom-"))
        self.assertEqual(batch.set.call_count, 2)
        batch.commit.assert_called_once()

    def test_booking_starts_pending_without_queue_ticket(self) -> None:
        doctor_snapshot = Mock()
        doctor_snapshot.exists = True
        doctor_snapshot.to_dict.return_value = {
            "name": "Dr. Test Doctor",
            "department": "General Medicine",
            "department_id": "dept_general",
        }
        client = Mock()
        client.collection.return_value.document.return_value.get.return_value = doctor_snapshot
        payload = AppointmentCreate(
            doctor_id="doctor-123",
            date="2030-01-01",
            time="10:00",
        )

        with (
            patch("app.routers.appointments.db", return_value=client),
            patch("app.routers.appointments._book_txn", side_effect=lambda _, record: ("appointment-123", record)) as book,
            patch("app.routers.appointments._validate_slot"),
        ):
            result = create_appointment(
                payload,
                CurrentUser(id="patient-123", role="patient"),
            )

        saved = book.call_args.args[1]
        self.assertEqual(saved["status"], "pending")
        self.assertIsNone(saved["queue_number"])
        self.assertEqual(result.status, "pending")

    def test_pending_booking_reserves_its_doctor_slot(self) -> None:
        appointment = Mock()
        appointment.id = "appointment-123"
        appointment.to_dict.return_value = {
            "status": "pending",
            "time": "10:00",
        }
        query = Mock()
        query.stream.return_value = [appointment]
        with patch("app.routers.appointments.query_equals", return_value=query):
            self.assertTrue(
                _slot_taken(
                    Mock(),
                    doctor_id="doctor-123",
                    date_key="2030-01-01",
                    slot="10:00",
                )
            )

    def test_admin_can_remove_doctor_from_booking_directory(self) -> None:
        reference = Mock()
        reference.get.return_value.exists = True
        client = Mock()
        client.collection.return_value.document.return_value = reference

        with patch("app.routers.admin.db", return_value=client):
            result = delete_doctor(
                "doctor-123",
                CurrentUser(id="admin-id", role="administrator"),
            )

        reference.delete.assert_called_once()
        self.assertEqual(result, {"deleted": True})

    def test_admin_can_delete_completed_appointment(self) -> None:
        snapshot = Mock()
        snapshot.exists = True
        snapshot.to_dict.return_value = {"status": "completed"}
        reference = Mock()
        reference.get.return_value = snapshot
        client = Mock()
        client.collection.return_value.document.return_value = reference

        with patch("app.routers.admin.db", return_value=client):
            result = delete_appointment(
                "appointment-123",
                CurrentUser(id="admin-id", role="administrator"),
            )

        reference.delete.assert_called_once()
        self.assertEqual(result, {"id": "appointment-123", "deleted": True})

    def test_admin_cannot_delete_pending_appointment(self) -> None:
        snapshot = Mock()
        snapshot.exists = True
        snapshot.to_dict.return_value = {"status": "pending"}
        reference = Mock()
        reference.get.return_value = snapshot
        client = Mock()
        client.collection.return_value.document.return_value = reference

        with patch("app.routers.admin.db", return_value=client):
            with self.assertRaises(HTTPException) as raised:
                delete_appointment(
                    "appointment-123",
                    CurrentUser(id="admin-id", role="administrator"),
                )

        reference.delete.assert_not_called()
        self.assertEqual(raised.exception.status_code, 400)

    def test_admin_can_delete_certificate_request(self) -> None:
        reference = Mock()
        reference.get.return_value.exists = True
        client = Mock()
        client.collection.return_value.document.return_value = reference

        with patch("app.routers.admin.db", return_value=client):
            result = delete_certificate_request(
                "certificate-123",
                CurrentUser(id="admin-id", role="administrator"),
            )

        reference.delete.assert_called_once()
        self.assertEqual(result, {"deleted": True})

    def test_admin_can_delete_announcement(self) -> None:
        reference = Mock()
        reference.get.return_value.exists = True
        client = Mock()
        client.collection.return_value.document.return_value = reference

        with patch("app.routers.admin.db", return_value=client):
            result = delete_announcement(
                "announcement-123",
                CurrentUser(id="admin-id", role="administrator"),
            )

        reference.delete.assert_called_once()
        self.assertEqual(result, {"deleted": True})

    def test_admin_delete_patient_removes_account_and_related_records(self) -> None:
        patient_snapshot = Mock()
        patient_snapshot.exists = True
        patient_snapshot.to_dict.return_value = {
            "role": "patient",
            "email": "patient.test@example.com",
            "username": "patient.test",
        }
        patient_reference = Mock()
        patient_reference.get.return_value = patient_snapshot
        client = Mock()
        client.collection.return_value.document.return_value = patient_reference
        batch = Mock()
        client.batch.return_value = batch

        appointment_ref = Mock()
        certificate_ref = Mock()
        appointment_doc = Mock(reference=appointment_ref)
        certificate_doc = Mock(reference=certificate_ref)
        appointment_query = Mock()
        appointment_query.stream.return_value = [appointment_doc]
        certificate_query = Mock()
        certificate_query.stream.return_value = [certificate_doc]

        email_reference = Mock(id="email-key")
        email_reference.get.return_value.exists = True
        email_reference.get.return_value.to_dict.return_value = {"patient_id": "patient-123"}
        username_reference = Mock(id="username-key")
        username_reference.get.return_value.exists = True
        username_reference.get.return_value.to_dict.return_value = {"patient_id": "patient-123"}

        with (
            patch("app.routers.admin.db", return_value=client),
            patch(
                "app.routers.admin.query_equals",
                side_effect=lambda name, **_: {
                    "appointments": appointment_query,
                    "certificate_requests": certificate_query,
                }[name],
            ),
            patch("app.routers.admin.email_ref", return_value=email_reference),
            patch("app.routers.admin.username_ref", return_value=username_reference),
        ):
            result = delete_patient(
                "patient-123",
                CurrentUser(id="admin-id", role="administrator"),
            )

        self.assertEqual(result, {"deleted": True})
        self.assertEqual(batch.delete.call_count, 5)
        self.assertEqual(batch.commit.call_count, 3)

    def test_admin_cannot_delete_own_account(self) -> None:
        with patch("app.routers.admin.db") as database:
            with self.assertRaises(HTTPException) as raised:
                delete_patient(
                    "admin-id",
                    CurrentUser(id="admin-id", role="administrator"),
                )

        database.assert_not_called()
        self.assertEqual(raised.exception.status_code, 400)

    def test_admin_can_confirm_booking_status(self) -> None:
        self.assertEqual(
            AdminAppointmentStatusUpdate(status="confirmed").status,
            "confirmed",
        )

    def test_today_queue_ticket_rolls_over_stale_counters(self) -> None:
        today = "2030-01-02"
        transaction = Mock()
        counter_reference = Mock()
        counter_snapshot = Mock(exists=False)
        counter_reference.get.return_value = counter_snapshot
        queue_reference = Mock()
        queue_snapshot = Mock(exists=True)
        queue_snapshot.to_dict.return_value = {
            "queue_date": "2030-01-01",
            "now_serving": 8,
            "last_issued": 14,
        }
        queue_reference.get.return_value = queue_snapshot
        client = Mock()
        client.collection.side_effect = lambda name: {
            "queue_counters": Mock(document=Mock(return_value=counter_reference)),
            "queues": Mock(document=Mock(return_value=queue_reference)),
        }[name]

        with (
            patch("app.queueing.db", return_value=client),
            patch("app.queueing.clinic_today", return_value=today),
        ):
            number = issue_ticket(transaction, today, "dept-123", "dept-123")

        self.assertEqual(number, 1)
        queue_updates = transaction.update.call_args.args[1]
        self.assertEqual(queue_updates["queue_date"], today)
        self.assertEqual(queue_updates["now_serving"], 0)
        self.assertEqual(queue_updates["last_issued"], 1)

    def test_queue_rollover_resets_previous_day_progress(self) -> None:
        updates = _rollover_updates(
            {
                "queue_date": "2030-01-01",
                "now_serving": 8,
                "last_issued": 14,
            },
            "2030-01-02",
            3,
        )

        self.assertEqual(updates["queue_date"], "2030-01-02")
        self.assertEqual(updates["now_serving"], 0)
        self.assertEqual(updates["last_issued"], 3)

    def test_admin_appointment_output_has_schedule_fields(self) -> None:
        appointment = AdminAppointmentOut(
            id="appointment-123",
            patient_id="patient-123",
            patient_name="Test Patient",
            doctor_name="Dr. Test",
            department="General Medicine",
            date="2030-01-01",
            time="10:00",
            status="confirmed",
        )
        self.assertEqual(appointment.date, "2030-01-01")
        self.assertEqual(appointment.time, "10:00")

    def test_admin_appointment_sort_places_upcoming_visits_first(self) -> None:
        now = datetime(2030, 1, 2, 12, 0, tzinfo=timezone(timedelta(hours=8)))
        visits = [
            SimpleNamespace(date="2030-01-01T00:00:00+00:00", time="09:00"),
            SimpleNamespace(date="2030-01-03T00:00:00+00:00", time="09:00"),
            SimpleNamespace(date="2030-01-02T00:00:00+00:00", time="14:00"),
            SimpleNamespace(date="2030-01-02T00:00:00+00:00", time="11:00"),
        ]

        ordered = sorted(visits, key=lambda visit: _appointment_sort_key(visit, now))

        self.assertEqual(
            [(visit.date[:10], visit.time) for visit in ordered],
            [
                ("2030-01-02", "14:00"),
                ("2030-01-03", "09:00"),
                ("2030-01-02", "11:00"),
                ("2030-01-01", "09:00"),
            ],
        )

    def test_admin_can_save_message_for_appointment(self) -> None:
        reference = Mock()
        reference.get.return_value.exists = True
        client = Mock()
        client.collection.return_value.document.return_value = reference

        with patch("app.routers.admin.db", return_value=client):
            result = update_appointment_message(
                "appointment-123",
                AdminAppointmentMessageUpdate(message="Please bring your ID."),
                CurrentUser(id="admin-id", role="administrator"),
            )

        saved = reference.update.call_args.args[0]
        self.assertEqual(saved["admin_message"], "Please bring your ID.")
        self.assertIn("admin_message_at", saved)
        self.assertEqual(result.id, "appointment-123")
        self.assertEqual(result.message, "Please bring your ID.")
        self.assertTrue(result.sent_at)

    def test_admin_approval_requires_claim_date(self) -> None:
        snapshot = Mock()
        snapshot.exists = True
        snapshot.to_dict.return_value = {"status": "pending", "patient_id": "patient-123"}
        reference = Mock()
        reference.get.return_value = snapshot
        client = Mock()
        client.collection.return_value.document.return_value = reference

        with patch("app.routers.admin.db", return_value=client):
            with self.assertRaises(HTTPException) as raised:
                update_certificate_status(
                    "certificate-123",
                    AdminCertificateStatusUpdate(status="approved"),
                    CurrentUser(id="admin-id", role="administrator"),
                )

        reference.update.assert_not_called()
        self.assertEqual(raised.exception.status_code, 422)

    def test_admin_approval_saves_claim_date(self) -> None:
        claim_date = (datetime.now(timezone.utc).date() + timedelta(days=1)).isoformat()
        certificate_snapshot = Mock()
        certificate_snapshot.exists = True
        certificate_snapshot.to_dict.return_value = {"status": "pending", "patient_id": "patient-123"}
        certificate_reference = Mock()
        certificate_reference.get.return_value = certificate_snapshot
        patient_snapshot = Mock()
        patient_snapshot.exists = True
        patient_snapshot.to_dict.return_value = {"name": "Test Patient"}
        client = Mock()

        def collection(name: str) -> Mock:
            collection_mock = Mock()
            if name == "certificate_requests":
                collection_mock.document.return_value = certificate_reference
            else:
                collection_mock.document.return_value.get.return_value = patient_snapshot
            return collection_mock

        client.collection.side_effect = collection
        with patch("app.routers.admin.db", return_value=client):
            result = update_certificate_status(
                "certificate-123",
                AdminCertificateStatusUpdate(status="approved", claim_date=claim_date),
                CurrentUser(id="admin-id", role="administrator"),
            )

        self.assertEqual(certificate_reference.update.call_args.args[0]["claim_date"], claim_date)
        self.assertEqual(result.claim_date, claim_date)
        self.assertEqual(result.status, "approved")

    def test_admin_can_complete_approved_certificate_request(self) -> None:
        certificate_snapshot = Mock()
        certificate_snapshot.exists = True
        certificate_snapshot.to_dict.return_value = {
            "status": "approved",
            "patient_id": "patient-123",
            "claim_date": "2030-01-02",
        }
        certificate_reference = Mock()
        certificate_reference.get.return_value = certificate_snapshot
        patient_snapshot = Mock()
        patient_snapshot.exists = True
        patient_snapshot.to_dict.return_value = {"name": "Test Patient"}
        client = Mock()

        def collection(name: str) -> Mock:
            collection_mock = Mock()
            if name == "certificate_requests":
                collection_mock.document.return_value = certificate_reference
            else:
                collection_mock.document.return_value.get.return_value = patient_snapshot
            return collection_mock

        client.collection.side_effect = collection
        with patch("app.routers.admin.db", return_value=client):
            result = update_certificate_status(
                "certificate-123",
                AdminCertificateStatusUpdate(status="completed"),
                CurrentUser(id="admin-id", role="administrator"),
            )

        changes = certificate_reference.update.call_args.args[0]
        self.assertEqual(changes["status"], "completed")
        self.assertEqual(changes["completed_by"], "admin-id")
        self.assertIn("completed_at", changes)
        self.assertEqual(result.claim_date, "2030-01-02")
        self.assertEqual(result.status, "completed")
        self.assertTrue(result.completed_at)

    def test_admin_cannot_complete_pending_certificate_request(self) -> None:
        snapshot = Mock()
        snapshot.exists = True
        snapshot.to_dict.return_value = {"status": "pending", "patient_id": "patient-123"}
        reference = Mock()
        reference.get.return_value = snapshot
        client = Mock()
        client.collection.return_value.document.return_value = reference

        with patch("app.routers.admin.db", return_value=client):
            with self.assertRaises(HTTPException) as raised:
                update_certificate_status(
                    "certificate-123",
                    AdminCertificateStatusUpdate(status="completed"),
                    CurrentUser(id="admin-id", role="administrator"),
                )

        reference.update.assert_not_called()
        self.assertEqual(raised.exception.status_code, 409)

    def test_admin_and_patient_api_dependencies_are_separate(self) -> None:
        patient = CurrentUser(id="patient-id", role="patient")
        admin = CurrentUser(id="admin-id", role="administrator")

        self.assertIs(get_admin_user(admin), admin)
        self.assertIs(get_current_user(patient), patient)
        with self.assertRaises(HTTPException) as patient_admin_error:
            get_admin_user(patient)
        with self.assertRaises(HTTPException) as admin_patient_error:
            get_current_user(admin)

        self.assertEqual(patient_admin_error.exception.status_code, 403)
        self.assertEqual(admin_patient_error.exception.status_code, 401)

    def test_admin_data_routes_require_admin_dependency(self) -> None:
        for route in app.routes:
            if (
                getattr(route, "path", "").startswith("/api/admin/")
                and route.path != "/api/admin/auth/login"
            ):
                with self.subTest(path=route.path):
                    self.assertTrue(
                        any(
                            dependency.call is get_admin_user
                            for dependency in route.dependant.dependencies
                        )
                    )


if __name__ == "__main__":
    unittest.main()
