import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from fastapi import HTTPException
from starlette.requests import Request

from app.accounts import count_patient_accounts
from app.deps import CurrentUser, get_admin_user, get_current_user
from app.main import app
from app.routers.admin import admin_login
from app.routers.patients import create_certificate_request
from app.schemas import AdminLoginRequest, CertificateRequestCreate
from app.security import hash_password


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
    def test_patient_count_excludes_admin_records(self) -> None:
        with (
            patch("app.accounts.db", return_value=FakeDatabase()),
            patch("app.accounts.query_equals", return_value=FakeCountQuery(1)),
        ):
            self.assertEqual(count_patient_accounts(), 13)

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
