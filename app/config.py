from __future__ import annotations

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    admin_password: str = Field(default="change-me")
    jwt_secret: str = Field(default="dev-jwt-secret-change-me")
    jwt_algorithm: str = "HS256"
    jwt_ttl_minutes: int = 60 * 24 * 7

    app_master_key: str = Field(default="")
    database_url: str = "sqlite+aiosqlite:///./data/outline.db"
    outline_api_url: str = Field(default="")
    frontend_dist: str = "./frontend/dist"


@lru_cache
def get_settings() -> Settings:
    return Settings()
