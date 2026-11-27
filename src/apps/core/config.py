from pydantic import AliasChoices, Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):

    APP_NAME: str = "Autonomous Research Assistant"
    APP_ENV: str = "development"
    DEBUG: bool = True
    API_V1_PREFIX: str = "/api/v1"

    DATABASE_URL: str
    DATABASE_SSL: bool | None = None

    SUPABASE_URL: str
    SUPABASE_KEY: str = Field(
        validation_alias=AliasChoices(
            "SUPABASE_KEY",
            "SUPABASE_SERVICE_ROLE_KEY",
            "SUPABASE_PUBLISHABLE_KEY",
        )
    )

    JWT_SECRET_KEY: str
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 30
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7

    OTP_EXPIRE_MINUTES: int = 10
    OTP_MAX_ATTEMPTS: int = 5
    OTP_SECRET_KEY: str

    SENDGRID_API_KEY: str | None = Field(
        default=None,
        validation_alias=AliasChoices("SENDGRID_API_KEY", "EMAIL_SG_SENDGRID_API_KEY"),
    )
    SENDGRID_FROM_EMAIL: str | None = Field(
        default=None,
        validation_alias=AliasChoices("SENDGRID_FROM_EMAIL", "EMAIL_FROM"),
    )

    # Gemini is optional until a planner request is made. SecretStr prevents
    # accidental disclosure in settings representations and validation errors.
    GEMINI_API_KEY: SecretStr | None = None
    GEMINI_MODEL: str = "gemini/gemini-2.5-flash"
    GEMINI_TIMEOUT: float = Field(default=30.0, gt=0, le=300)
    GEMINI_MAX_RETRIES: int = Field(default=2, ge=0, le=5)

    # CORS
    CORS_ORIGINS: str = "*"
    CORS_ALLOW_CREDENTIALS: bool = False

    # Rate limiting
    RATE_LIMIT_ENABLED: bool = True
    RATE_LIMIT_REQUESTS: int = 100
    RATE_LIMIT_WINDOW: int = 60

    # Auth rate limiting
    AUTH_RATE_LIMIT_REQUESTS: int = 10
    AUTH_RATE_LIMIT_WINDOW: int = 60

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore"
    )

    @field_validator("DEBUG", mode="before")
    @classmethod
    def parse_debug(cls, value):
        if isinstance(value, str):
            normalized = value.strip().lower()
            if normalized in {"1", "true", "yes", "on", "debug", "dev", "development"}:
                return True
            if normalized in {"0", "false", "no", "off", "release", "prod", "production"}:
                return False
        return value

    @field_validator("JWT_SECRET_KEY", mode="before")
    @classmethod
    def validate_jwt_secret(cls, value):
        if isinstance(value, str) and len(value) < 32:
            raise ValueError("JWT_SECRET_KEY must be at least 32 characters")
        return value

    @model_validator(mode="after")
    def require_explicit_production_cors(self):
        if self.APP_ENV.lower() in {"production", "prod"}:
            origins = [origin.strip() for origin in self.CORS_ORIGINS.split(",")]
            if "*" in origins:
                raise ValueError("CORS_ORIGINS must list trusted origins in production")
        return self


settings = Settings()
