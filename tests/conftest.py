# Testlerin paylaştığı fixture'lar
# Testler asla gerçek Google'a istek atmaz ve diskteki veritabanına dokunmaz

from collections.abc import Iterator

import pytest
from sqlalchemy import Engine
from sqlmodel import Session

from app.core.config import Settings
from app.db.session import create_db_engine, init_db
from app.services.trends.mock_client import MockTrendsClient


@pytest.fixture
def settings() -> Settings:
    """Mock mod, bellek içi SQLite ve beklemesiz ayarlar; geliştiricinin `.env` dosyası okunmaz."""
    return Settings(_env_file=None, TRENDS_MODE="mock", DATABASE_URL="sqlite://", MOCK_DELAY_SECONDS=0)


@pytest.fixture
def trends_client(settings: Settings) -> MockTrendsClient:
    """Aynı keyword için her zaman aynı sonucu veren mock client."""
    return MockTrendsClient(settings, stable=True)


@pytest.fixture
def engine(settings: Settings) -> Iterator[Engine]:
    """Tabloları hazır, bellek içi veritabanı engine'i."""
    db_engine = create_db_engine(settings.DATABASE_URL)
    init_db(db_engine)
    yield db_engine
    db_engine.dispose()


@pytest.fixture
def session(engine: Engine) -> Iterator[Session]:
    """Test veritabanına bağlı oturum."""
    with Session(engine) as db_session:
        yield db_session
