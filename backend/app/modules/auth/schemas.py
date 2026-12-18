import re
from datetime import datetime
from enum import Enum
from typing import Annotated

from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    EmailStr,
    Field,
    field_validator,
    model_validator,
)


class UserRole(str, Enum):
    ADMIN = "admin"
    SALES_MANAGER = "sales_manager"
    FIELD_REPRESENTATIVE = "field_representative"
    COMPLIANCE_OFFICER = "compliance_officer"

def validate_password_rules(password: str) -> str:
    if not any(char.isupper() for char in password):
        raise ValueError("Password Must Contain At Least One UpperCase Letter")

    if not any(char.islower() for char in password):
        raise ValueError("Password Must Contain At Least One LowerCase Letter")

    if not any(char.isdigit() for char in password):
        raise ValueError("Password Must Contain At Least One Number")

    if not any(not char.isalnum() for char in password):
        raise ValueError("Password Must Contain At Least One Special Character")

    return password



def normalize_user_phone(value: str) -> str:
    if not isinstance(value, str) or len(value) > 32:
        raise ValueError("Enter a phone number with a country code, such as +91 98765 43210")
    phone = re.sub(r"[ ()-]", "", value.strip())
    if re.fullmatch(r"[0-9]{10}", phone):
        phone = "+91" + phone
    if not re.fullmatch(r"\+[1-9][0-9]{6,14}", phone):
        raise ValueError("Enter a 10-digit Indian number or include + and the country code")
    return phone


UserPhone = Annotated[str, BeforeValidator(normalize_user_phone)]


class UserPhoneUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    phone: UserPhone


class UserCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    email: EmailStr
    password: str = Field(min_length=12, max_length=80)
    phone: UserPhone

    @field_validator("name", mode="before")
    @classmethod
    def strip_name(cls, value: str) -> str:
        return value.strip() if isinstance(value, str) else value

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        email = value.lower()
        username, domain = email.rsplit("@", 1)
        if domain != "gmail.com":
            raise ValueError("Enter a Gmail address ending in @gmail.com")
        if username.startswith("gmail.com"):
            raise ValueError("Check the Gmail username. It starts with gmail.com")
        if (not 6 <= len(username) <= 30
                or not re.fullmatch(r"[a-z0-9]+(?:\.[a-z0-9]+)*", username)
                or username.replace(".", "") in {"abuse", "postmaster"}):
            raise ValueError("Use a Gmail username with 6 to 30 letters, digits, or single dots between them")
        return email

    @field_validator("password")
    @classmethod
    def validate_password(cls, password: str) -> str:
        return validate_password_rules(password)



class UserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    email: EmailStr
    role: str
    created_at: datetime
    updated_at: datetime
    phone: str | None
    is_active: bool
    is_protected_admin: bool = False


class LoginRequest(BaseModel):
    email: EmailStr
    password: str

class PaginatedUserResponse(BaseModel):
    items: list[UserResponse]
    page: int
    limit: int
    total: int
    pages: int


class UserSearch(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=100)
    email: str | None = Field(None, min_length=1, max_length=150)
    phone: str | None = Field(
        None, max_length=40, pattern=r"^[+0-9 ().-]*[0-9][+0-9 ().-]*$",
    )
    user_id: int | None = Field(None, ge=1, le=2147483647)
    role: UserRole | None = None
    is_active: bool | None = None

class UserRoleUpdate(BaseModel):
    role:UserRole


class UserUpdate(BaseModel):
    name: str | None = None
    phone: str | None = None


class RefreshTokenRequest(BaseModel):
    refresh_token: str


class UserSessionResponse(BaseModel):
    id: int
    device_name: str | None
    ip_address: str | None
    created_at: datetime
    last_used_at: datetime | None
    expires_at: datetime
    is_current: bool


class ChangePasswordRequest(BaseModel):
    current_password:str =Field(min_length=1)
    new_password :str = Field(min_length=12,max_length=80)
    confirm_password:str =Field(min_length=1)

    @field_validator("new_password")
    @classmethod
    def validate_new_password(cls,password: str) ->str:
        return validate_password_rules(password)

    @model_validator(mode = "after")
    def password_match(self):
        if self.new_password != self.confirm_password:
            raise ValueError("New Password And Confirm Password Do Not Match")

        if self.current_password == self.new_password:
            raise ValueError("New Password Must Be Different From Current Password")
        return self

class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str


class ForgotPassword(BaseModel):
    email: EmailStr


class ResetToken(BaseModel):
    token: str = Field(min_length=40, max_length=128)


class ResetPassword(ResetToken):
    new_password: str = Field(min_length=12, max_length=80)
    validate_password = field_validator("new_password")(validate_password_rules)
