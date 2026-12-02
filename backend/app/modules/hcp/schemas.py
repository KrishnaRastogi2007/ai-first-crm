from typing import Annotated
from unicodedata import category

from pydantic import AfterValidator, BaseModel, ConfigDict, EmailStr, Field


def require_gmail_address(value: str) -> str:
    if value.rsplit("@", 1)[-1].lower() != "gmail.com":
        raise ValueError("Enter an email address ending in @gmail.com")
    return value


HCPEmail = Annotated[EmailStr, AfterValidator(require_gmail_address), Field(max_length=50)]
HCPPhone = Annotated[str, Field(pattern=r"^\+?[0-9]{7,15}$", examples=["+919876543210"])]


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


class HCPReplace(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    name: HCPName
    specialty: HCPSpecialty
    email: HCPEmail | None = None
    phone: HCPPhone | None = None
    organization: HCPOrganization | None = None


class HCPCreate(HCPReplace):
    email: HCPEmail


class HCPResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    specialty: str
    email: str | None = None
    phone: str | None = None
    organization: str | None = None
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
    email: HCPEmail | None = None
    phone: HCPPhone | None = None
    organization: HCPOrganization | None = None


class PaginatedHCPResponse(BaseModel):
    items: list[HCPResponse]
    page: int
    limit: int
    total: int
    pages: int


class HCPAssignment(BaseModel):
    assigned_to: int | None = Field(gt=0)
