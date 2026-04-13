"""Application configuration from environment."""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_name: str = "distributed-storage-sre"
    environment: str = "development"

    database_url: str = (
        "postgresql://storage:storage@localhost:5432/storage"
    )
    database_pool_size: int = 5
    database_max_overflow: int = 10

    redis_url: str = "redis://localhost:6379/0"
    redis_queue_key: str = "storage:jobs"

    # Simulated replica lag is derived from queue depth + random jitter (demo only).
    lag_jitter_ms_max: int = 50


@lru_cache
def get_settings() -> Settings:
    return Settings()
