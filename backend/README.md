# Backend email setup

MIASCS sends registration verification and password-reset codes through the
Resend email API over HTTPS.

Configure these environment variables in Render:

- `RESEND_API_KEY`: Resend API key. Keep it secret.
- `RESEND_FROM_EMAIL`: sender address on a domain verified in Resend, such as
  `MIASCS <no-reply@your-verified-domain.example>`.

Verify the sender domain in Resend before testing delivery. Do not commit API
keys or other credentials to the repository.