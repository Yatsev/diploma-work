"""Налаштування з файлу .env або змінних середовища."""

from psycopg.conninfo import make_conninfo
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    postgres_host: str = "127.0.0.1"
    postgres_port: int = 5432
    postgres_db: str = "tenders"
    postgres_user: str = "tenders"
    postgres_password: str

    prozorro_api_url: str = "https://public-api.prozorro.gov.ua/api/2.5"
    prozorro_concurrency: int = Field(default=8, ge=1, le=50)
    prozorro_max_rps: float = Field(default=10, gt=0)

    @property
    def dsn(self) -> str:
        return make_conninfo(
            host=self.postgres_host,
            port=self.postgres_port,
            dbname=self.postgres_db,
            user=self.postgres_user,
            password=self.postgres_password,
        )
