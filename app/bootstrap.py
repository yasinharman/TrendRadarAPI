# Uygulamanın arka ucunun hazırlanması: ayarlar, veritabanı, trends client ve tarama kuyruğu
# Eski REST API'deki lifespan'in karşılığıdır; arayüz yalnızca buradan dönen Backend nesnesini kullanır

import logging
import threading
from dataclasses import dataclass

from sqlalchemy import Engine

from app.core.config import Settings, get_settings
from app.db.session import create_db_engine, init_db
from app.services.job_runner import process_queue, recover_interrupted_jobs, resume_pending_jobs
from app.services.trends.base import TrendsClient
from app.services.trends.live_client import LiveTrendsClient
from app.services.trends.mock_client import MockTrendsClient

logger = logging.getLogger(__name__)

# Çalışma modu adı (Settings.TRENDS_MODE ile karşılaştırılır)
LIVE_MODE = "live"


@dataclass
class Backend:
    """Arayüzün ihtiyaç duyduğu arka uç nesneleri."""

    settings: Settings
    engine: Engine
    trends_client: TrendsClient

    @property
    def is_live(self) -> bool:
        """Gerçek Google Trends ile mi çalışıldığını döner."""
        return self.settings.TRENDS_MODE == LIVE_MODE

    def start_worker(self) -> None:
        """Kuyruğu ayrı bir thread'de işletir; zaten çalışan worker varsa bu çağrı hemen döner.

        Worker yalnızca veritabanına yazar; Tkinter nesnelerine dokunmaz (Tkinter thread-safe değildir).
        daemon=True: pencere kapanınca thread süreci açık tutmaz.
        """
        worker = threading.Thread(
            target=process_queue, args=(self.engine, self.trends_client, self.settings), daemon=True
        )
        worker.start()

    def close(self) -> None:
        """Veritabanı bağlantılarını serbest bırakır."""
        self.engine.dispose()


def build_trends_client(settings: Settings) -> TrendsClient:
    """TRENDS_MODE'a göre mock veya live client oluşturur."""
    # Mock mod cookie gerektirmez
    if settings.TRENDS_MODE != LIVE_MODE:
        return MockTrendsClient(settings)
    # Mod belirlendi

    # Live modda cookie dosyası yoksa veya geçersizse uygulama açık bir mesajla başlamaz (fail-fast)
    try:
        return LiveTrendsClient(settings)
    # OSError: dosya yok, okunamıyor veya dosya yerine dizin; ValueError: içerik geçersiz
    except (OSError, ValueError) as e:
        raise RuntimeError(
            f"Could not start with TRENDS_MODE=live: {e}\n"
            "Use TRENDS_MODE=mock to run without cookies."
        ) from e


def init_backend(settings: Settings | None = None, trends_client: TrendsClient | None = None) -> Backend:
    """Ayarları okur, veritabanını hazırlar, yarım kalan işleri toparlar ve bekleyen kuyruğu sürdürür."""
    # Ayarlar ve trends client
    settings = settings or get_settings()
    trends_client = trends_client or build_trends_client(settings)
    # Trends client hazır

    # Veritabanı engine'ini oluştur ve eksik tabloları hazırla
    engine = create_db_engine(settings.DATABASE_URL)
    init_db(engine)
    # Veritabanı hazır

    # Önceki çalışmadan yarım kalan işleri toparla ve bekleyen kuyruğu sürdür
    interrupted_count = recover_interrupted_jobs(engine)
    if interrupted_count:
        logger.warning("Yarıda kesilmiş %s job failed olarak işaretlendi", interrupted_count)
    resume_pending_jobs(engine, trends_client, settings)
    # Kuyruk kurtarma tamamlandı

    return Backend(settings=settings, engine=engine, trends_client=trends_client)
