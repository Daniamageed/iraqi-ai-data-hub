import json

import pytest
from fastapi.testclient import TestClient

from app import config, db, models, security  # noqa: F401
from app.services import search

PASSWORD = "test-only-password-123"
HEADERS = {"x-requested-with": "hub"}


@pytest.fixture
def env(tmp_path, monkeypatch):
    source = tmp_path / "source"
    source.mkdir()
    for key, value in {"DATABASE_URL": "", "STORAGE_DIR": str(tmp_path / "storage"), "DATA_SOURCE_DIR": str(source),
                       "ANTHROPIC_API_KEY": "", "OPENAI_API_KEY": "", "LLM_PROVIDER": "anthropic",
                       "SEMANTIC_SEARCH": "false", "SECRET_KEY": "test-secret", "SETUP_TOKEN": ""}.items():
        monkeypatch.setenv(key, value)
    config.get_settings.cache_clear()
    db.get_engine.cache_clear()
    search.set_encoder(None)
    db.Base.metadata.create_all(db.get_engine())
    yield source
    db.get_engine().dispose()
    config.get_settings.cache_clear()
    db.get_engine.cache_clear()


@pytest.fixture
def client(env):
    from app.main import app

    with TestClient(app, headers=HEADERS) as test_client:
        assert test_client.post("/api/auth/setup", json={"username": "tester", "password": PASSWORD}).status_code == 200
        yield test_client


def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
