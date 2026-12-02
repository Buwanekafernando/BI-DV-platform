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

    @field_validator("DATABASE_URL")
    @classmethod
    def database_url_must_be_configured(cls, value: str) -> str:
        if not value.strip() or any(
            placeholder in value.upper()
            for placeholder in ("USER:PASSWORD", "@SERVER/", "/DATABASE?")
        ):
            raise ValueError("DATABASE_URL must point to the existing SQL Server database")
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

settings = Settings()

# Ensure directories exist
os.makedirs(settings.UPLOAD_DIR, exist_ok=True)
os.makedirs(settings.REPORT_DIR, exist_ok=True)
