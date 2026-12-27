from functools import lru_cache
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
    database_url: str
    jwt_secret: str = Field(min_length=32)
    redis_url: str = ""
    secure_cookies: bool = False
    rate_limit: int = 120
    auth_rate_limit: int = 20


@lru_cache
def settings():
    return Settings()
