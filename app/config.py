from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Read from environment variables, or from .env on your own computer."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = ""
    app_password: str = ""
    friend_password: str = ""
    session_secret: str = ""

    @property
    def sqlalchemy_url(self) -> str:
        """Neon gives postgresql://..., SQLAlchemy needs to be told to use psycopg 3."""
        url = self.database_url.strip()
        for prefix in ("postgresql://", "postgres://"):
            if url.startswith(prefix):
                return "postgresql+psycopg://" + url.removeprefix(prefix)
        return url


settings = Settings()
