from pathlib import Path
from typing import Literal, Self

from pydantic import Field, ValidationInfo, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.utils.media import validate_media_base

BASE_DIR = Path(__file__).resolve().parent.parent.parent  #Trỏ về thư mục backend


class Settings(BaseSettings):
  APP_NAME: str = "Owla English API"
  API_V1_PREFIX: str = "/api/v1"
  ENV: str = "production"
  MEDIA_BASE_URL: str = "http://10.0.2.2:8000/static/"

  @field_validator("MEDIA_BASE_URL")
  @classmethod
  def media_base(cls, value: str, info: ValidationInfo) -> str:
    return validate_media_base(value, environment=info.data.get("ENV", "production"))

  DATABASE_URL: str

  # One request holds at most one connection, so the request limit must stay below
  # DB_POOL_SIZE + DB_MAX_OVERFLOW. Otherwise requests wait for the pool until it times out.
  DB_POOL_SIZE: int = Field(default=5, ge=1)
  DB_MAX_OVERFLOW: int = Field(default=10, ge=0)
  MAX_CONCURRENT_REQUESTS: int = Field(default=12, ge=1)
  # Each Argon2 run needs about 64 MB of RAM.
  MAX_CONCURRENT_PASSWORD_HASHES: int = Field(default=2, ge=1)

  # Attempts in any 60 seconds, counted per process (contract 7.2).
  LOGIN_ATTEMPTS_PER_MINUTE: int = Field(default=10, ge=1)  # per IP address and account
  AUTH_ATTEMPTS_PER_MINUTE_PER_IP: int = Field(default=60, ge=1)  # login and register together

  @model_validator(mode="after")
  def request_limit_below_pool(self) -> Self:
    connections = self.DB_POOL_SIZE + self.DB_MAX_OVERFLOW
    if self.MAX_CONCURRENT_REQUESTS >= connections:
      raise ValueError(
          f"MAX_CONCURRENT_REQUESTS ({self.MAX_CONCURRENT_REQUESTS}) must be less than "
          f"DB_POOL_SIZE + DB_MAX_OVERFLOW ({connections})"
      )
    return self

  JWT_SECRET_KEY: str
  JWT_ALGORITHM: str = "HS256"
  ACCESS_TOKEN_EXPIRE_MINUTES: int = 10080

  # Flashcard scheduler (contract 9.4.7). Any other value stops the app at startup.
  SRS_ALGORITHM: Literal["fsrs", "sm2"] = "fsrs"

  FCM_CREDENTIALS_PATH: str = ""

  PASSWORD_RESET_PEPPER: str = ""
  OTP_TTL_SECONDS: int = 600
  OTP_MAX_ATTEMPTS: int = 5
  OTP_RESEND_COOLDOWN_SECONDS: int = 60
  OTP_MAX_REQUESTS_PER_HOUR: int = 5
  RESET_TOKEN_TTL_SECONDS: int = 600
  EMAIL_BACKEND: str = "console"
  SMTP_HOST: str = ""
  SMTP_PORT: int | None = None
  SMTP_USERNAME: str = ""
  SMTP_PASSWORD: str = ""
  SMTP_FROM: str = ""
  SMTP_USE_TLS: bool = True

  model_config = SettingsConfigDict(
      env_file=str(BASE_DIR / ".env"),  # Trỏ file .env
      env_file_encoding="utf-8",
      extra="ignore",
      hide_input_in_errors=True,  # a startup error must not print secrets from .env
  )


settings = Settings()  # type: ignore[call-arg]
