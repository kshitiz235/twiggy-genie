"""Settings, read from environment variables or a local .env file."""
from pathlib import Path

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=PROJECT_DIR / ".env", extra="ignore")

    database_url: str = f"sqlite:///{PROJECT_DIR / 'twiggy.db'}"
    jwt_secret: str = Field(min_length=32)  # no default, so a deployment cannot forget to set it

    # Genie's AI model: any provider with an OpenAI-compatible API (Gemini, Groq, OpenRouter, Ollama).
    llm_api_key: str = Field(default="", validation_alias=AliasChoices("LLM_API_KEY", "GEMINI_API_KEY"))
    llm_base_url: str = "https://generativelanguage.googleapis.com/v1beta/openai"
    llm_model: str = "gemini-flash-lite-latest,gemini-3.1-flash-lite"  # tried in order
    llm_reasoning_effort: str | None = None  # some models accept "none" or "low" to answer faster

    data_dir: Path = PROJECT_DIR / "data"


settings = Settings()
