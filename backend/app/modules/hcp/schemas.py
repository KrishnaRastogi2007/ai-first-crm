from pydantic import BaseModel, ConfigDict, EmailStr, Field


class HCPCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=50)
    specialty: str = Field(min_length=1, max_length=150)
    email: EmailStr | None = Field(default=None, max_length=50)
    phone: str | None = Field(default=None, max_length=20)
    organization: str | None = Field(default=None, max_length=100)


class HCPResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    specialty: str
    email: str | None = None
    phone: str | None = None
    organization: str | None = None
    assigned_to: int | None = None


class HCPPatch(BaseModel):
    model_config = ConfigDict(
        str_strip_whitespace=True,
        extra="forbid",
        json_schema_extra={"examples": [{"specialty": "Cardiology"}]},
    )
    name: str | None = Field(default=None, min_length=1, max_length=50)
    specialty: str | None = Field(default=None, min_length=1, max_length=150)
    email: EmailStr | None = Field(default=None, max_length=50)
    phone: str | None = Field(default=None, max_length=20)
    organization: str | None = Field(default=None, max_length=100)


class PaginatedHCPResponse(BaseModel):
    items: list[HCPResponse]
    page: int
    limit: int
    total: int
    pages: int


class HCPAssignment(BaseModel):
    assigned_to: int | None = Field(gt=0)
