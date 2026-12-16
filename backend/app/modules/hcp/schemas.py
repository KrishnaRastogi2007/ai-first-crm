import re
from typing import Annotated
from unicodedata import category

from pydantic import AfterValidator, BaseModel, BeforeValidator, ConfigDict, EmailStr, Field


from app.core.config import settings


def require_gmail_address(value: str) -> str:
    username, domain = value.lower().rsplit("@", 1)
    if domain != "gmail.com":
        raise ValueError("Enter an email address ending in @gmail.com")
    if username.startswith("gmail.com"):
        raise ValueError("Check the Gmail username. It starts with gmail.com")
    return value


def normalize_hcp_phone(value: str) -> str:
    error = "Enter a valid local phone number or an international number with its country code"
    if not isinstance(value, str) or len(value) > 32:
        raise ValueError(error)
    phone = re.sub(r"[\s()-]", "", value)
    if phone.startswith("00"):
        phone = "+" + phone[2:]
    elif re.fullmatch(r"[0-9]+", phone):
        national = phone.removeprefix("0")
        code = settings.HCP_DEFAULT_COUNTRY_CODE
        if not re.fullmatch(r"[1-9][0-9]{5,13}", national) or (code == "+91" and len(national) != 10):
            raise ValueError(error)
        phone = code + national
    if not re.fullmatch(r"\+[1-9][0-9]{6,14}", phone):
        raise ValueError(error)
    return phone


HCPEmail = Annotated[EmailStr, AfterValidator(require_gmail_address), Field(max_length=50)]
HCPPhone = Annotated[str, BeforeValidator(normalize_hcp_phone), Field(examples=["+919876543210"])]


def validate_label(value: str, field: str, punctuation: str, allow_digits: bool = False) -> str:
    if not any(char.isalpha() for char in value) or not all(
        char.isalpha() or category(char).startswith("M") or char in punctuation
        or (allow_digits and char.isdecimal())
        for char in value
    ):
        raise ValueError(f"Enter a valid {field}")
    return value


def validate_name(value: str) -> str:
    return validate_label(value, "HCP name", " .,'’-")


def validate_specialty(value: str) -> str:
    return validate_label(value, "specialty", " .,'’-/&()", allow_digits=True)


def validate_organization(value: str) -> str:
    return validate_label(value, "organization name", " .,'’-/&()+", allow_digits=True)


HCPName = Annotated[str, Field(min_length=1, max_length=50), AfterValidator(validate_name)]
HCPSpecialty = Annotated[str, Field(min_length=1, max_length=150), AfterValidator(validate_specialty)]
HCPOrganization = Annotated[str, Field(min_length=1, max_length=100), AfterValidator(validate_organization)]
SpecializationIDs = Annotated[list[Annotated[int, Field(gt=0)]], Field(max_length=100)]


class SpecializationCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    name: HCPSpecialty


class SpecializationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str


class HCPReplace(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    name: HCPName
    specialty: HCPSpecialty | None = None
    specialization_ids: SpecializationIDs = Field(default_factory=list)
    email: HCPEmail | None = None
    phone: HCPPhone | None = None
    organization: HCPOrganization | None = None
    registration_number: str | None = Field(None, max_length=100)
    registration_source: str | None = Field(None, max_length=200)


class HCPCreate(HCPReplace):
    email: HCPEmail


class HCPResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    specialty: str | None = None
    specializations: list[SpecializationResponse] = Field(default_factory=list)
    email: str | None = None
    phone: str | None = None
    organization: str | None = None
    registration_number: str | None = None
    registration_source: str | None = None
    assigned_to: int | None = None
    assigned_to_name: str | None = None


class HCPPatch(BaseModel):
    model_config = ConfigDict(
        str_strip_whitespace=True,
        extra="forbid",
        json_schema_extra={"examples": [{"specialty": "Cardiology"}]},
    )
    name: HCPName | None = None
    specialty: HCPSpecialty | None = None
    specialization_ids: SpecializationIDs = Field(default_factory=list)
    email: HCPEmail | None = None
    phone: HCPPhone | None = None
    organization: HCPOrganization | None = None
    registration_number: str | None = Field(None, max_length=100)
    registration_source: str | None = Field(None, max_length=200)


class PaginatedHCPResponse(BaseModel):
    items: list[HCPResponse]
    page: int
    limit: int
    total: int
    pages: int


class HCPAssignment(BaseModel):
    assigned_to: int | None = Field(gt=0)
