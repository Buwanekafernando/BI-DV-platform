import os
from pathlib import Path
from typing import List

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


BACKEND_DIR = Path(__file__).resolve().parent

class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=BACKEND_DIR / ".env",
        case_sensitive=True,
        extra="ignore",
    )

    PROJECT_NAME: str = "BI Analytics Platform"
    API_V1_STR: str = "/api/v1"
    
    # Database
    DATABASE_URL: str
    
    # Security
    SECRET_KEY: str
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 120
    
    # CORS
    CORS_ORIGINS: List[str] = [
        "http://localhost:3000",
        "http://localhost:5173",  # Vite default
        "http://127.0.0.1:5173"
    ]
    
    # File Storage
    UPLOAD_DIR: str = "uploads"
    REPORT_DIR: str = "reports"
    MAX_UPLOAD_SIZE: int = 50 * 1024 * 1024  # 50 MB

    # Profiling inference thresholds and in-memory bounds.
    PROFILE_NUMERIC_PARSE_THRESHOLD: float = 0.90
    PROFILE_DATE_PARSE_THRESHOLD: float = 0.80
    PROFILE_HIGH_CARDINALITY_MIN_UNIQUE: int = 50
    PROFILE_HIGH_CARDINALITY_RATIO: float = 0.50
    PROFILE_IDENTIFIER_MIN_VALUES: int = 20
    PROFILE_IDENTIFIER_UNIQUENESS_RATIO: float = 0.98
    PROFILE_CORRELATION_MAX_COLUMNS: int = 30
    PROFILE_CORRELATION_SAMPLE_ROWS: int = 50_000
    PROFILE_MAX_ROWS: int = 500_000
    PROFILE_MAX_COLUMNS: int = 500
    PROFILE_MAX_CELLS: int = 10_000_000

    @field_validator("DATABASE_URL")
    @classmethod
    def database_url_must_be_configured(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized.startswith("postgresql+psycopg://") or any(
            placeholder in normalized.upper()
            for placeholder in ("USERNAME:PASSWORD", "USER:PASSWORD", "@SERVER/", "/DATABASE")
        ):
            raise ValueError(
                "DATABASE_URL must be a configured PostgreSQL URL using the psycopg driver"
            )
        return value

    @field_validator("SECRET_KEY")
    @classmethod
    def secret_key_must_be_secure(cls, value: str) -> str:
        if len(value) < 32 or "replace_with" in value.lower() or value.lower() in {
            "your_secret_key_here",
            "your_super_secret_key_change_this_in_production",
        }:
            raise ValueError("SECRET_KEY must be a unique value with at least 32 characters")
        return value

    @field_validator(
        "PROFILE_NUMERIC_PARSE_THRESHOLD",
        "PROFILE_DATE_PARSE_THRESHOLD",
        "PROFILE_HIGH_CARDINALITY_RATIO",
        "PROFILE_IDENTIFIER_UNIQUENESS_RATIO",
    )
    @classmethod
    def profiling_ratios_must_be_probabilities(cls, value: float) -> float:
        if not 0 < value <= 1:
            raise ValueError("Profiling ratio thresholds must be greater than 0 and no greater than 1")
        return value

    @field_validator(
        "PROFILE_HIGH_CARDINALITY_MIN_UNIQUE",
        "PROFILE_IDENTIFIER_MIN_VALUES",
        "PROFILE_CORRELATION_MAX_COLUMNS",
        "PROFILE_CORRELATION_SAMPLE_ROWS",
        "PROFILE_MAX_ROWS",
        "PROFILE_MAX_COLUMNS",
        "PROFILE_MAX_CELLS",
    )
    @classmethod
    def profiling_limits_must_be_positive(cls, value: int) -> int:
        if value < 1:
            raise ValueError("Profiling limits must be positive integers")
        return value

settings = Settings()

# Ensure directories exist
os.makedirs(settings.UPLOAD_DIR, exist_ok=True)
os.makedirs(settings.REPORT_DIR, exist_ok=True)
