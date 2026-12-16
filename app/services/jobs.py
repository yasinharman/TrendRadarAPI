# Tarama işleri (job) üzerindeki işlemler: oluşturma, listeleme, detay, silme, sonuçlar ve CSV
# Eski REST API'deki router'ların iş mantığıdır; HTTP'den bağımsızdır, arayüz bu fonksiyonları doğrudan çağırır.
# Kullanıcı hatalarında ValueError fırlatılır; arayüz mesajı olduğu gibi gösterir.

import csv
import re
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import case, func
from sqlmodel import Session, select

from app.core.config import GEO_PATTERN, Settings
from app.db.models import JobKeyword, JobStatus, KeywordStatus, QueryResult, QueryType, ScrapeJob
from app.services.trends.base import normalize_keyword

# Hata mesajları (arayüzde gösterilir)
JOB_NOT_FOUND_MESSAGE = "Job not found"
RUNNING_JOB_DELETE_MESSAGE = "A running job cannot be deleted"
EMPTY_KEYWORDS_MESSAGE = "Enter at least one product name"
INVALID_GEO_MESSAGE = 'Country code must be 2 letters (e.g. "TR") or empty for worldwide'

# Sonuç sıralamasında türlerin sırası: önce top, sonra rising
TOP_SORT_ORDER = 0
RISING_SORT_ORDER = 1

# CSV dışa aktarma ayarları
CSV_COLUMNS = ["seed_keyword", "type", "rank", "query", "value", "is_breakout"]
CSV_ENCODING = "utf-8-sig"               # BOM'lu UTF-8: Excel Türkçe karakterleri doğru tanır
CSV_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")
CSV_ESCAPE_CHAR = "'"

# Taraması bitmiş ve en az bir keyword'ü başarılı olan işlerin durumları
# (CSV dışa aktarma ve karşılaştırma yalnızca bu işler için yapılabilir)
SUCCESSFUL_STATUSES = (JobStatus.completed, JobStatus.partial)

# Kuyrukta olan veya çalışan işlerin durumları (arayüz bunlar varken ilerlemeyi yeniler)
ACTIVE_STATUSES = (JobStatus.pending, JobStatus.running)


# --- Arayüze dönen veri tipleri ---

@dataclass
class KeywordSummary:
    """Bir işteki tek bir ürünün durumu ve sonuç sayıları."""

    keyword: str
    status: KeywordStatus
    top_count: int
    rising_count: int
    error_message: str | None


@dataclass
class ResultRow:
    """Sonuç tablosundaki tek satır: ilişkili arama ve ait olduğu ürün."""

    seed_keyword: str
    type: QueryType
    rank: int
    query: str
    value: int
    is_breakout: bool


@dataclass
class ResultFilters:
    """Sonuç tablosunun filtreleri; None olan filtre uygulanmaz."""

    type: QueryType | None = None
    keyword: str | None = None
    min_value: int | None = None
    breakout_only: bool = False
    search: str | None = None


# --- Girdi temizleme ve doğrulama ---

def clean_keywords(keywords: list[str]) -> list[str]:
    """Boşlukları sadeleştirir, boş satırları atar ve tekrarları temizler (ilk yazılış korunur)."""
    cleaned: list[str] = []
    seen: set[str] = set()
    for keyword in keywords:
        # Baştaki/sondaki boşlukları at, aradaki boşlukları teke indir; boş satırlar atlanır
        display = " ".join(keyword.split())
        if not display:
            continue
        # Boşluklar sadeleştirildi

        # Aynı keyword'ün farklı yazılışlarından yalnızca ilki tutulur
        normalized = normalize_keyword(display)
        if normalized in seen:
            continue
        seen.add(normalized)
        cleaned.append(display)
        # Tekrar kontrolü tamamlandı
    return cleaned


def normalize_geo(geo: str) -> str:
    """Ülke kodunu büyük harfe çevirir ve regex ile biçimini doğrular; geçersizse ValueError fırlatır."""
    geo = geo.strip().upper()
    if not re.fullmatch(GEO_PATTERN, geo):
        raise ValueError(INVALID_GEO_MESSAGE)
    return geo


def check_keyword_limits(keywords: list[str], settings: Settings) -> None:
    """Keyword sayısını ve uzunluğunu ayarlardaki sınırlarla karşılaştırır; aşılırsa ValueError fırlatır."""
    # En az bir ürün gerekir
    if not keywords:
        raise ValueError(EMPTY_KEYWORDS_MESSAGE)
    # Adet sınırı (tekrarlar temizlendikten sonraki sayıya uygulanır)
    if len(keywords) > settings.MAX_KEYWORDS_PER_JOB:
        raise ValueError(f"A scan can contain at most {settings.MAX_KEYWORDS_PER_JOB} keywords")
    # Adet kontrolü tamamlandı

    # Uzunluk sınırı
    for keyword in keywords:
        if len(keyword) > settings.MAX_KEYWORD_LENGTH:
            raise ValueError(f"A keyword can be at most {settings.MAX_KEYWORD_LENGTH} characters long")
    # Uzunluk kontrolü tamamlandı


# --- Job işlemleri ---

def create_job(session: Session, keywords: list[str], geo: str, timeframe: str, settings: Settings) -> ScrapeJob:
    """Girdiyi doğrular, job ve keyword kayıtlarını oluşturur; job kuyrukta `pending` olarak bekler.

    Taramayı başlatmak çağıranın işidir (job_runner.process_queue arka planda çalıştırılır).
    """
    # Girdiyi temizle ve sınırları kontrol et
    keywords = clean_keywords(keywords)
    check_keyword_limits(keywords, settings)
    geo = normalize_geo(geo)
    # Girdi doğrulandı

    # Job'ı ve keyword'lerini girilen sırayla kaydet
    job = ScrapeJob(
        geo=geo,
        timeframe=timeframe or settings.DEFAULT_TIMEFRAME,
        total_keywords=len(keywords),
        keywords=[
            JobKeyword(keyword=keyword, keyword_normalized=normalize_keyword(keyword), position=position)
            for position, keyword in enumerate(keywords)
        ],
    )
    session.add(job)
    session.commit()
    session.refresh(job)
    # Job kaydedildi
    return job


def list_jobs(session: Session, limit: int) -> list[ScrapeJob]:
    """İşleri en yeniden eskiye sıralı döner."""
    return list(session.exec(select(ScrapeJob).order_by(ScrapeJob.id.desc()).limit(limit)).all())


def get_job(session: Session, job_id: int) -> ScrapeJob:
    """Job'ı getirir; yoksa ValueError fırlatır."""
    job = session.get(ScrapeJob, job_id)
    if job is None:
        raise ValueError(JOB_NOT_FOUND_MESSAGE)
    return job


def delete_job(session: Session, job_id: int) -> None:
    """Çalışmayan bir job'ı tüm bağlı kayıtlarıyla siler; çalışan job silinemez."""
    job = get_job(session, job_id)

    # Çalışan job silinirse worker'ın yazdığı kayıtlar sahipsiz kalır
    if job.status == JobStatus.running:
        raise ValueError(RUNNING_JOB_DELETE_MESSAGE)
    # Durum kontrolü tamamlandı

    session.delete(job)
    session.commit()


def has_active_jobs(session: Session) -> bool:
    """Kuyrukta bekleyen veya çalışan job olup olmadığını döner."""
    return session.exec(select(ScrapeJob.id).where(ScrapeJob.status.in_(ACTIVE_STATUSES))).first() is not None


def current_keyword(job: ScrapeJob) -> str | None:
    """Çalışan job'da o an taranan ürünü döner (henüz işlenmemiş ilk keyword); yoksa None."""
    if job.status != JobStatus.running:
        return None
    for job_keyword in job.keywords:
        if job_keyword.status == KeywordStatus.pending:
            return job_keyword.keyword
    return None


def keyword_summaries(session: Session, job: ScrapeJob) -> list[KeywordSummary]:
    """Job'ın her keyword'ü için durumu ve top/rising sonuç sayılarını döner."""
    # Sayımlar tek sorguyla getirilir
    rows = session.exec(
        select(QueryResult.job_keyword_id, QueryResult.type, func.count())
        .join(JobKeyword)
        .where(JobKeyword.job_id == job.id)
        .group_by(QueryResult.job_keyword_id, QueryResult.type)
    ).all()
    counts = {(keyword_id, query_type): count for keyword_id, query_type, count in rows}
    # Sayımlar hazır

    return [
        KeywordSummary(
            keyword=job_keyword.keyword,
            status=job_keyword.status,
            top_count=counts.get((job_keyword.id, QueryType.top), 0),
            rising_count=counts.get((job_keyword.id, QueryType.rising), 0),
            error_message=job_keyword.error_message,
        )
        for job_keyword in job.keywords
    ]


def successful_jobs(session: Session, limit: int) -> list[ScrapeJob]:
    """Karşılaştırılabilir (completed veya partial) işleri en yeniden eskiye döner."""
    return list(
        session.exec(
            select(ScrapeJob)
            .where(ScrapeJob.status.in_(SUCCESSFUL_STATUSES))
            .order_by(ScrapeJob.id.desc())
            .limit(limit)
        ).all()
    )


def scanned_keywords(session: Session) -> list[str]:
    """En az bir kez başarıyla taranmış ürünlerin (en son yazılışlarıyla) alfabetik listesini döner."""
    rows = session.exec(
        select(JobKeyword.keyword_normalized, JobKeyword.keyword)
        .where(JobKeyword.status == KeywordStatus.success)
        .order_by(JobKeyword.id)
    ).all()
    # Aynı ürünün farklı yazılışlarından en son kullanılan tutulur
    latest = {normalized: keyword for normalized, keyword in rows}
    return sorted(latest.values(), key=str.lower)


# --- Sonuçlar ---

def query_results(session: Session, job_id: int, filters: ResultFilters) -> list[ResultRow]:
    """Bir job'ın sonuçlarını filtreleyip sıralı döner.

    Sıralama: girilen keyword sırası, önce top sonra rising, sonra Google'ın sırası.
    """
    # Her sonuç satırı, ait olduğu seed keyword'ün yazılışıyla birlikte seçilir
    query = (
        select(JobKeyword.keyword, QueryResult)
        .join(JobKeyword, QueryResult.job_keyword_id == JobKeyword.id)
        .where(JobKeyword.job_id == job_id)
    )
    # Temel sorgu hazır

    # Verilen filtreleri uygula
    if filters.type is not None:
        query = query.where(QueryResult.type == filters.type)
    if filters.keyword:
        query = query.where(JobKeyword.keyword_normalized == normalize_keyword(filters.keyword))
    if filters.min_value is not None:
        query = query.where(QueryResult.value >= filters.min_value)
    if filters.breakout_only:
        query = query.where(QueryResult.is_breakout.is_(True))
    if filters.search:
        # autoescape: aranan metindeki % ve _ karakterleri joker sayılmaz
        query = query.where(func.lower(QueryResult.query).contains(filters.search.lower(), autoescape=True))
    # Filtreler uygulandı

    # type kolonu metin olarak sıralanırsa "rising" öne geçer; bu yüzden açık sıra verilir
    type_order = case((QueryResult.type == QueryType.top, TOP_SORT_ORDER), else_=RISING_SORT_ORDER)
    query = query.order_by(JobKeyword.position, type_order, QueryResult.rank)
    # Sıralama eklendi

    return [
        ResultRow(
            seed_keyword=seed_keyword,
            type=result.type,
            rank=result.rank,
            query=result.query,
            value=result.value,
            is_breakout=result.is_breakout,
        )
        for seed_keyword, result in session.exec(query).all()
    ]


# --- CSV dışa aktarma (dosya I/O) ---

def csv_safe(text: str) -> str:
    """Excel'in formül olarak çalıştırabileceği hücreleri etkisizleştirir (CSV injection önlemi).

    Sorgu metinleri dışarıdan (Google'dan ve kullanıcıdan) gelir; "=", "+", "-" veya "@" ile
    başlayan bir hücrenin başına tek tırnak konur, böylece Excel onu düz metin olarak gösterir.
    """
    if text.startswith(CSV_FORMULA_PREFIXES):
        return CSV_ESCAPE_CHAR + text
    return text


def export_csv(session: Session, job_id: int, path: str | Path) -> int:
    """Tamamlanmış bir job'ın tüm sonuçlarını CSV dosyasına yazar; yazılan satır sayısını döner."""
    job = get_job(session, job_id)

    # Yarım veya başarısız taramanın dosyası yanıltıcı olur; yalnızca bitmiş işler dışa aktarılır
    if job.status not in SUCCESSFUL_STATUSES:
        raise ValueError(f"Job is '{job.status.value}'; CSV can only be exported for completed or partial jobs")
    # Durum kontrolü tamamlandı

    rows = query_results(session, job.id, ResultFilters())

    # newline="" csv modülünün satır sonlarını kendisinin yönetmesi için gerekir
    with open(path, "w", encoding=CSV_ENCODING, newline="") as file:
        writer = csv.writer(file)
        writer.writerow(CSV_COLUMNS)
        for row in rows:
            writer.writerow(
                [
                    csv_safe(row.seed_keyword),
                    row.type.value,
                    row.rank,
                    csv_safe(row.query),
                    row.value,
                    str(row.is_breakout).lower(),
                ]
            )
    # Dosya yazıldı
    return len(rows)


# --- Karşılaştırma için doğrulama ---

def check_comparable(session: Session, from_job_id: int, to_job_id: int) -> tuple[ScrapeJob, ScrapeJob]:
    """Karşılaştırılacak iki job'ı getirir ve uygun olduklarını doğrular; değilse ValueError fırlatır."""
    if from_job_id == to_job_id:
        raise ValueError("Choose two different scans to compare")
    # Aynı job kontrolü tamamlandı

    old_job = get_job(session, from_job_id)
    new_job = get_job(session, to_job_id)
    for job in (old_job, new_job):
        if job.status not in SUCCESSFUL_STATUSES:
            raise ValueError(f"Job {job.id} is '{job.status.value}'; only completed or partial jobs can be compared")
    # Durum kontrolü tamamlandı
    return old_job, new_job
