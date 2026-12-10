"""Request/response models. JSON keys are camelCase to match the React client."""

from datetime import datetime
from typing import Annotated, Literal

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    StringConstraints,
    field_validator,
)
from .security import password_strength_error


def to_camel(value: str) -> str:
    head, *tail = value.split("_")
    return head + "".join(part.capitalize() for part in tail)


def _normalise_email(value: str) -> str:
    return value.strip().lower()


def _check_iso_date(value: str) -> str:
    try:
        datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as error:
        raise ValueError("Date must be an ISO-8601 date") from error
    return value


Email = Annotated[EmailStr, AfterValidator(_normalise_email)]
Username = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, to_lower=True, pattern=r"^[A-Za-z0-9._-]{3,30}$"
    ),
]
PersonName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
Phone = Annotated[str, StringConstraints(strip_whitespace=True, max_length=30)]
SlotTime = Annotated[str, StringConstraints(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")]
IsoDate = Annotated[str, AfterValidator(_check_iso_date)]


class ApiModel(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)


Role = Literal["patient"]
AppointmentStatus = Literal["pending", "confirmed", "completed", "cancelled"]
AdminRole = Literal["administrator"]


class LoginRequest(ApiModel):
    identifier: str
    password: str


class RegisterRequest(ApiModel):
    name: PersonName
    email: Email
    username: Username
    password: str = Field(min_length=12, max_length=72)
    phone: Phone = ""

    @field_validator("password")
    @classmethod
    def _fits_bcrypt(cls, value: str) -> str:
        error = password_strength_error(value)
        if error:
            raise ValueError(error)
        return value

class VerifyEmailRequest(ApiModel):
    email: Email
    code: Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^\d{6}$")]


class ForgotPasswordRequest(ApiModel):
    email: Email


class ResetPasswordRequest(ApiModel):
    email: Email
    code: Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^\d{6}$")]
    new_password: str = Field(min_length=12, max_length=72)

    @field_validator("new_password")
    @classmethod
    def _fits_bcrypt(cls, value: str) -> str:
        error = password_strength_error(value)
        if error:
            raise ValueError(error)
        return value


class ResendCodeRequest(ApiModel):
    email: Email


class PatientOut(ApiModel):
    id: str
    patient_code: str
    name: str
    username: str = ""
    email: str
    phone: str = ""


class LoginResponse(ApiModel):
    token: str
    patient: PatientOut
    role: Role


class AdminLoginRequest(ApiModel):
    identifier: str
    password: str


class AdminUserOut(ApiModel):
    id: str
    name: str = ""
    email: str
    username: str = ""
    role: AdminRole = "administrator"


class AdminLoginResponse(ApiModel):
    token: str
    admin: AdminUserOut
    role: AdminRole = "administrator"


class ProfileUpdate(ApiModel):
    name: PersonName | None = None
    phone: Phone | None = None
    email: Email | None = None


class DoctorOut(ApiModel):
    id: str
    name: str
    department: str


class DepartmentOut(ApiModel):
    id: str
    name: str
    doctors: list[DoctorOut] = Field(default_factory=list)


class AppointmentOut(ApiModel):
    id: str
    doctor_name: str
    department: str
    date: str
    time: str
    status: AppointmentStatus
    queue_number: int | None = None
    admin_message: str | None = None


class AppointmentCreate(ApiModel):
    doctor_id: str
    date: IsoDate
    time: SlotTime


class AppointmentUpdate(ApiModel):
    date: IsoDate
    time: SlotTime


class AdminPatientOut(ApiModel):
    id: str
    patient_code: str = ""
    name: str = ""
    username: str = ""
    email: str = ""
    email_verified: bool = True
    phone: str = ""
    is_active: bool = True
    created_at: str = ""


class AdminPatientStatusUpdate(ApiModel):
    is_active: bool


class AdminDoctorCreate(ApiModel):
    name: PersonName
    department: PersonName


class AdminDoctorOut(ApiModel):
    id: str
    name: str
    department: str
    department_id: str


class AdminAppointmentOut(ApiModel):
    id: str
    patient_id: str
    patient_name: str
    patient_code: str = ""
    doctor_name: str
    department: str
    date: str
    time: str
    status: AppointmentStatus
    queue_number: int | None = None
    admin_message: str | None = None


class AdminAppointmentMessageUpdate(ApiModel):
    message: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)
    ]


class AdminAppointmentMessageOut(ApiModel):
    id: str
    message: str
    sent_at: str


class AdminAppointmentStatusUpdate(ApiModel):
    status: Literal["confirmed", "completed", "cancelled"]


class AdminQueueOut(ApiModel):
    id: str
    department: str
    now_serving: int = 0
    last_issued: int = 0
    avg_service_minutes: int = 7
    is_live: bool = True
    estimated_at: str | None = None 

class AdminDashboardOut(ApiModel):
    total_patients: int
    todays_appointments: int
    completed_today: int
    pending_certificates: int
    today_date: str


class AdminCertificateOut(ApiModel):
    id: str
    patient_id: str
    patient_name: str = "Unknown patient"
    patient_code: str = ""
    certificate_type: str
    requested_at: str = ""
    status: Literal["pending", "approved", "rejected", "completed"]
    claim_date: str | None = None
    completed_at: str | None = None


class AdminCertificateStatusUpdate(ApiModel):
    status: Literal["approved", "rejected", "completed"]
    claim_date: str | None = None


CertificateType = Literal["Medical Certificate", "Fit-to-work", "Medical Abstract"]
CertificateStatus = Literal["pending", "approved", "rejected", "completed"]


class CertificateRequestCreate(ApiModel):
    certificate_type: CertificateType


class PatientCertificateOut(ApiModel):
    id: str
    certificate_type: str
    requested_at: str
    status: CertificateStatus
    claim_date: str | None = None
    completed_at: str | None = None


class AdminAnnouncementCreate(ApiModel):
    category: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)
    ]
    title: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)
    ]
    body: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)
    ]
    pinned: bool = False


class QueueOut(ApiModel):
    department: str
    now_serving: int
    your_number: int
    patients_ahead: int
    estimated_wait_mins: int
    is_live: bool
    has_ticket: bool = False


class AnnouncementOut(ApiModel):
    id: str
    category: str
    title: str
    body: str
    published_at: str
    pinned: bool = False


class NurseOut(ApiModel):
    name: str
    title: str
    available: bool = True
    shift: str
    hours: str
    photo_url: str | None = None

class AdminAppointmentArchive(BaseModel):
    archived: bool = True

class AppointmentArchive(BaseModel):
    archived: bool = True