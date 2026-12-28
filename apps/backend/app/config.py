from typing import Literal
from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import Field, SecretStr
from decimal import Decimal


class Settings(BaseSettings):
    model_config = SettingsConfigDict(extra="ignore")
    database_url: str
    redis_url: str
    tz: str = "Europe/Moscow"
    editor_access_token: SecretStr | None = None
    local_test_editor_token: SecretStr | None = None
    publisher_access_token: SecretStr | None = None
    openai_api_key: SecretStr | None = None
    threads_ai_provider: Literal["openai", "kie"] = "openai"
    kie_api_key: SecretStr | None = None
    postmypost_api_token: SecretStr | None = None
    postmypost_project_id: int | None = None
    threads_ai_model: str = ""
    openai_enabled: bool = False
    openai_model: str = ""
    openai_daily_budget_usd: Decimal = Field(default=Decimal(0), ge=0)
    openai_input_usd_per_million: Decimal = Field(default=Decimal(0), ge=0)
    openai_output_usd_per_million: Decimal = Field(default=Decimal(0), ge=0)
    openai_max_input_bytes: int = Field(default=12000, ge=100, le=24000)
    openai_max_output_tokens: int = Field(default=1500, ge=100, le=4000)
    openai_max_attempts: int = Field(default=1, ge=1, le=2)


settings = Settings()
