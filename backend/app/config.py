import secrets
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[1]
PROJECT_DIR = BACKEND_DIR.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=(PROJECT_DIR / ".env", BACKEND_DIR / ".env"), extra="ignore")

    database_url: str = ""
    storage_dir: Path = PROJECT_DIR / "storage"
    # Folder holding the collected dataset. It is only ever read.
    data_source_dir: Path = PROJECT_DIR.parent
    secret_key: str = ""
    cookie_secure: bool = False
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    # Required to create the first account from a non-local address.
    setup_token: str = ""
    max_upload_mb: int = 200

    llm_provider: str = "anthropic"  # anthropic | openai | none
    llm_model: str = "claude-opus-5-6"
    anthropic_api_key: str = ""
    openai_api_key: str = ""
    openai_base_url: str = "https://api.openai.com/v1"

    semantic_search: bool = False
    embedding_model: str = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"

    @property
    def db_url(self) -> str:
        url = self.database_url or f"sqlite:///{(self.storage_dir / 'hub.db').as_posix()}"
        # Hosted providers often hand out postgres:// URLs.
        for prefix in ("postgres://", "postgresql://"):
            if url.startswith(prefix):
                return "postgresql+psycopg://" + url[len(prefix):]
        return url

    @property
    def signing_key(self) -> str:
        if self.secret_key:
            return self.secret_key
        path = self.storage_dir / "secret.key"
        if not path.exists():
            self.storage_dir.mkdir(parents=True, exist_ok=True)
            path.write_text(secrets.token_hex(32), encoding="utf-8")
        return path.read_text(encoding="utf-8").strip()


@lru_cache
def get_settings() -> Settings:
    return Settings()
