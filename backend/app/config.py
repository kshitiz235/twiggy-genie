"""Settings, read from environment variables or a local .env file."""
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=PROJECT_DIR / ".env", extra="ignore")

    database_url: str = f"sqlite:///{PROJECT_DIR / 'twiggy.db'}"
    jwt_secret: str = Field(min_length=32)  # no default, so a deployment cannot forget to set it
    data_dir: Path = PROJECT_DIR / "data"


settings = Settings()
