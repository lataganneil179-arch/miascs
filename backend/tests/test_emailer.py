import json
import os
import unittest
from io import BytesIO
from unittest.mock import MagicMock, patch
from urllib.error import HTTPError

from app.emailer import send_code, send_password_reset_code


class EmailerTests(unittest.TestCase):
    @patch.dict(
        os.environ,
        {
            "RESEND_API_KEY": "re_test_key",
            "RESEND_FROM_EMAIL": "MIASCS <otp@example.com>",
        },
    )
    @patch("app.emailer.urlopen")
    def test_verification_and_reset_codes_use_resend_api(self, mock_urlopen) -> None:
        response = MagicMock()
        response.__enter__.return_value = response
        mock_urlopen.return_value = response

        send_code("patient@example.com", "123456")
        send_password_reset_code("patient@example.com", "654321")

        self.assertEqual(mock_urlopen.call_count, 2)
        first_request = mock_urlopen.call_args_list[0].args[0]
        second_request = mock_urlopen.call_args_list[1].args[0]
        self.assertEqual(first_request.full_url, "https://api.resend.com/emails")
        self.assertEqual(first_request.get_method(), "POST")
        self.assertEqual(first_request.get_header("Authorization"), "Bearer re_test_key")

        verification = json.loads(first_request.data)
        self.assertEqual(verification["to"], ["patient@example.com"])
        self.assertEqual(verification["subject"], "Your MIASCS verification code")
        self.assertIn("123456", verification["text"])

        reset = json.loads(second_request.data)
        self.assertEqual(reset["subject"], "Your MIASCS password reset code")
        self.assertIn("654321", reset["text"])

    @patch.dict(
        os.environ,
        {
            "RESEND_API_KEY": "re_test_key",
            "RESEND_FROM_EMAIL": "MIASCS <otp@example.com>",
        },
    )
    @patch("app.emailer.urlopen")
    def test_resend_api_rejection_is_reported_without_exposing_credentials(
        self, mock_urlopen
    ) -> None:
        mock_urlopen.side_effect = HTTPError(
            "https://api.resend.com/emails",
            403,
            "Forbidden",
            {},
            BytesIO(
                b'{"name":"validation_error","message":"The sender domain is not verified."}'
            ),
        )

        with self.assertRaisesRegex(
            RuntimeError, "HTTP 403 \\(validation_error: The sender domain is not verified\\.\\)"
        ) as raised:
            send_code("patient@example.com", "123456")

        self.assertNotIn("re_test_key", str(raised.exception))

    @patch.dict(os.environ, {}, clear=True)
    def test_missing_resend_configuration_is_reported(self) -> None:
        with self.assertRaisesRegex(RuntimeError, "RESEND_API_KEY"):
            send_code("patient@example.com", "123456")
