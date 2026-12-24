from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    database_url: str = "postgresql+psycopg://recipe_user:recipe_pass@localhost:5433/recipe_manager"
    cors_origins: str = "http://localhost:4200"
    secret_key: str = "dev-only-secret-change-me"
    access_token_expire_minutes: int = 60 * 24 * 30
    redis_url: str = "redis://localhost:6380/0"
    cloudinary_cloud_name: str = ""
    cloudinary_api_key: str = ""
    cloudinary_api_secret: str = ""
    # Video and photo recipe import (app/ai_draft.py). Without a key those imports
    # answer 503 and the plain link import keeps working. Never commit a real key.
    gemini_api_key: str = ""
    ai_model: str = "gemini-3.8-flash"  # an admin can override it per import kind in the app
    ai_effort: str = "low"
    # Video/photo imports each account may run per day (0 = no limit). Counted per API process.
    ai_daily_limit: int = 20
    # Backup provider (app/ai_backup.py), tried only after Gemini stays busy. Free key from
    # console.mistral.ai. Empty = no backup.
    mistral_api_key: str = ""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8-sig")

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


settings = Settings()
