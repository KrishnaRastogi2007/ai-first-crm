# Centralized application configuration.

from pathlib import Path
from urllib.parse import urlsplit
from typing import Literal

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


# backend/.env ka absolute path
ENV_FILE = Path(__file__).resolve().parents[2] / ".env"


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    APP_NAME: str = Field(min_length=1)
    APP_ENV: Literal["development", "testing", "production"]
    ALLOW_PUBLIC_REGISTRATION: bool | None = None
    CORS_ALLOWED_ORIGINS: list[str] = []
    BREVO_API_KEY: SecretStr = SecretStr("")
    BREVO_WEBHOOK_SECRET: SecretStr = SecretStr("")
    MAIL_FROM: str = ""
    PASSWORD_RESET_URL: str = ""
    MAIL_WORKER_IN_API: bool = True
    API_BASE_URL: str = Field(min_length=1)

    DATABASE_URL: str = Field(min_length=1)

    ENABLE_VISIT_MAP: bool = False
    ENABLE_VISIT_ADDRESS: bool = False
    ENABLE_VISIT_ROAD_DISTANCE: bool = False
    ENABLE_VISIT_ROUTE_PLANNER: bool = False
    ENABLE_VISIT_TEAM_MAP: bool = False
    VISIT_GOOGLE_API_KEY: SecretStr = SecretStr("")
    ENABLE_GPS_CHECKIN: bool = False
    GPS_CHECKIN_REQUIRED_FOR_VISIT: bool = False

    HCP_DEFAULT_COUNTRY_CODE: str = Field(default="+91", pattern=r"^\+[1-9][0-9]{0,2}$")
    WHATSAPP_BULK_ENABLED: bool = True
    WHATSAPP_PROVIDER: Literal["wa_link", "meta_cloud"] = "wa_link"
    META_WHATSAPP_TOKEN: SecretStr = SecretStr("")
    META_PHONE_NUMBER_ID: str | None = None
    META_API_VERSION: str = Field(default="v21.0", pattern=r"^v[0-9]+\.[0-9]+$")
    META_WEBHOOK_VERIFY_TOKEN: SecretStr = SecretStr("")
    META_APP_SECRET: SecretStr = SecretStr("")
    WHATSAPP_AI_ENABLED: bool = False
    WHATSAPP_AI_MODEL: str = ""
    WHATSAPP_AI_LANGUAGE: str = Field(default="English", min_length=1, max_length=50)
    WHATSAPP_AI_TIMEOUT_SECONDS: float = Field(default=12, gt=0, le=30)
    WHATSAPP_AI_USER_RPM: int = Field(default=3, ge=1)
    WHATSAPP_AI_GLOBAL_RPM: int = Field(default=6, ge=1)
    SUMMARY_WORKER_MIN_INTERVAL_SECONDS: float = Field(default=15, gt=0)

    GROQ_API_KEY: str | None = None
    GROQ_MODEL: str = ""
    GROQ_TIMEOUT_SECONDS: int = Field(default=30, gt=0)
    GROQ_MAX_RETRIES: int = Field(default=2, ge=0)

    JWT_SECRET_KEY: str = Field(min_length=32)
    JWT_REFRESH_SECRET_KEY: str = Field(min_length=32)

    JWT_ACCESS_TOKEN_EXPIRE_MINUTES: int = Field(
        default=15,
        gt=0,
    )
    JWT_REFRESH_TOKEN_EXPIRE_DAYS: int = Field(
        default=7,
        gt=0,
    )

    INITIAL_ADMIN_EMAIL: str = ""

    @field_validator("META_API_VERSION", mode="before")
    @classmethod
    def default_meta_api_version(cls, value):
        # Optional in link mode; empty hosting environment fields use the default.
        if isinstance(value, str):
            return value.strip() or "v21.0"
        return value

    @field_validator("APP_NAME")
    @classmethod
    def strip_whitespace(cls, value: str) -> str:
        """Reject values containing only whitespace."""
        value = value.strip()
        if not value:
            raise ValueError("This setting cannot be empty.")
        return value

    model_config = SettingsConfigDict(
        env_file=ENV_FILE,
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore",
        hide_input_in_errors=True,
    )

    @model_validator(mode="after")
    def validate_crm_url(self):
        if self.JWT_SECRET_KEY == self.JWT_REFRESH_SECRET_KEY:
            raise ValueError("Access and refresh token signing keys must be different")
        url = urlsplit(self.API_BASE_URL)
        if (url.scheme not in {"http", "https"} or not url.hostname or url.username is not None
                or url.password is not None or url.query or url.fragment):
            raise ValueError("API_BASE_URL must be an HTTP(S) service URL")
        if self.APP_ENV == "production":
            if url.scheme != "https":
                raise ValueError("Production API_BASE_URL requires HTTPS")
            if not self.CORS_ALLOWED_ORIGINS:
                raise ValueError("Production requires explicit CORS_ALLOWED_ORIGINS")
            for origin in self.CORS_ALLOWED_ORIGINS:
                parsed = urlsplit(origin)
                if (parsed.scheme != "https" or not parsed.hostname or "*" in origin
                        or parsed.username is not None or parsed.path or parsed.query
                        or parsed.fragment or any(char.isspace() for char in origin)):
                    raise ValueError("Production CORS origins must be explicit HTTPS origins")
                if parsed.port is not None and parsed.port == 0:
                    raise ValueError("Invalid production CORS port")
        return self


settings = Settings()
