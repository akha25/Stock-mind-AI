from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_name: str = "StockMind AI"
    environment: str = Field("development", description="development | test | production")
    log_level: str = "INFO"
    cors_origins: str = "http://localhost:3000"
    site_url: str = "http://localhost:3000"

    # Database. Backend role must be able to SET ROLE authenticated / service_role
    # (on Supabase: the `postgres` user via the session pooler).
    database_url: str = "postgresql+psycopg://stockmind_api:local-api@127.0.0.1:54322/stockmind"
    db_pool_size: int = 10

    # Supabase Auth
    supabase_url: str = ""                      # https://<ref>.supabase.co
    supabase_auth_url: str = ""                 # override; defaults to {supabase_url}/auth/v1
    supabase_anon_key: str = ""
    supabase_jwt_secret: str = ""               # legacy HS256 secret; if empty, JWKS is used
    jwt_audience: str = "authenticated"
    auth_cookie_secure: bool = False
    auth_cookie_domain: str | None = None

    # Redis
    redis_url: str = "redis://127.0.0.1:6379/0"

    # Market data providers (order = fallback priority)
    provider_priority_in: str = "twelvedata,alphavantage,finnhub"
    provider_priority_us: str = "twelvedata,finnhub,alphavantage"
    twelvedata_api_key: str = ""
    alphavantage_api_key: str = ""
    finnhub_api_key: str = ""
    twelvedata_rpm: int = 8
    alphavantage_rpm: int = 5
    finnhub_rpm: int = 60
    quote_cache_seconds: int = 20
    bars_cache_seconds: int = 300

    # AI assistant (optional). Without a key the assistant answers from grounded
    # data with rule-based interpretation only.
    anthropic_api_key: str = ""
    anthropic_model: str = "claude-sonnet-4-5"

    # Email notifications (alerts). Auth emails are sent by Supabase Auth itself.
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = "StockMind AI <alerts@stockmind.ai>"
    smtp_starttls: bool = True

    # Rate limiting
    rate_limit_per_minute: int = 120
    rate_limit_auth_per_minute: int = 10
    trust_forwarded_for: bool = False   # set true only behind a trusted proxy (Vercel/Next, load balancer)

    # ML
    model_dir: str = "ml/artifacts"
    paper_initial_cash: float = 1_000_000.00

    @property
    def auth_base(self) -> str:
        return self.supabase_auth_url or f"{self.supabase_url.rstrip('/')}/auth/v1"


@lru_cache
def get_settings() -> Settings:
    return Settings()
