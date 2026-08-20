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
    ai_provider: str | None = None
    openai_api_key: str | None = None
    openai_model: str = "gpt-5.6-luna"
    lead_discovery_provider: str = "brave"
    search_api_key: str | None = None
    search_api_endpoint: str = "https://api.search.brave.com/res/v1/web/search"
    lead_discovery_daily_limit: int = 30
    lead_discovery_max_queries: int = 5
    lead_discovery_max_candidates: int = 30
    website_fetch_timeout: float = 10
    website_max_pages: int = 10
    website_max_response_bytes: int = 2 * 1024 * 1024
    website_max_page_chars: int = 20_000
    website_max_chars: int = 80_000
    website_max_retries: int = 2
    website_max_redirects: int = 5
    website_user_agent: str = "AI Sales Research Bot/1.0 (public company website research; no outreach)"
    outreach_provider: str = "mock"
    outreach_daily_limit: int = 10
    outreach_hourly_limit: int = 3
    outreach_company_24h_limit: int = 1
    outreach_unsubscribe_cn: str = "如不希望收到后续邮件，回复“退订”即可。"
    outreach_unsubscribe_en: str = "If you'd prefer not to hear from me again, just reply ‘unsubscribe’."
    frontend_origin: str = "http://localhost:5173"
    max_upload_mb: int = 5
    model_config = SettingsConfigDict(env_file=("../.env.runtime", "../.env", ".env.runtime", ".env"), extra="ignore")

@lru_cache
def get_settings():
    return Settings()

settings = get_settings()
