from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    app_name: str = "AI Sales System"
    app_env: str = "development"
    database_url: str = "sqlite:///./ai_sales.db"
    redis_url: str = "redis://localhost:6380/0"
    jwt_secret: str
    access_token_expire_minutes: int = 480
    admin_email: str = "admin@example.com"
    admin_password: str
    admin_workspace: str = "AI销售演示空间"
    llm_provider: str = "mock"
    openai_api_key: str | None = None
    openai_model: str = "gpt-5.6-luna"
    frontend_origin: str = "http://localhost:5173"
    max_upload_mb: int = 5
    model_config = SettingsConfigDict(env_file=("../.env.runtime", "../.env", ".env.runtime", ".env"), extra="ignore")

@lru_cache
def get_settings():
    return Settings()

settings = get_settings()
