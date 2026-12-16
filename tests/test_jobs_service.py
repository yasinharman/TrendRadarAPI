# Tarama işi servis testleri: oluşturma ve doğrulama, silme, sonuç filtreleri ve CSV dışa aktarma

import csv

import pytest
from sqlmodel import Session

from app.db.models import JobStatus, KeywordStatus, QueryType, ScrapeJob
from app.services import jobs as job_service
from app.services.job_runner import process_queue


# --- Yardımcılar ---

def run_scan(engine, settings, trends_client, keywords: list[str]) -> int:
    """Arayüzdeki "Start scan" akışını uygular: job oluşturulur ve kuyruk işletilir."""
    with Session(engine) as session:
        job_id = job_service.create_job(session, keywords, "TR", "today 1-m", settings).id
    process_queue(engine, trends_client, settings)
    return job_id


# --- Oluşturma ve doğrulama ---

def test_create_job_cleans_keywords_and_normalizes_geo(session, settings):
    """Boşluklar sadeleşir, boş satırlar ve tekrarlar atılır (ilk yazılış kalır), ülke kodu büyük harf olur."""
    job = job_service.create_job(
        session, ["  Camera   Bags ", "", "camera bags", "Backpacks", "   "], " tr ", "", settings
    )

    assert [keyword.keyword for keyword in job.keywords] == ["Camera Bags", "Backpacks"]
    assert [keyword.keyword_normalized for keyword in job.keywords] == ["camera bags", "backpacks"]
    assert job.geo == "TR"
    assert job.timeframe == settings.DEFAULT_TIMEFRAME
    assert job.total_keywords == 2
    assert job.status == JobStatus.pending


@pytest.mark.parametrize(
    "keywords, geo, message",
    [
        ([], "", "at least one product"),
        (["", "   "], "", "at least one product"),
        (["Camera Bags"], "TUR", "Country code"),
        (["Camera Bags"], "T1", "Country code"),
        ([f"Product {index}" for index in range(31)], "", "at most 30 keywords"),
        (["x" * 101], "", "at most 100 characters"),
    ],
)
def test_create_job_rejects_invalid_input(session, settings, keywords, geo, message):
    """Geçersiz girdi açıklayıcı bir ValueError ile reddedilir ve veritabanına bir şey yazılmaz."""
    with pytest.raises(ValueError, match=message):
        job_service.create_job(session, keywords, geo, "today 1-m", settings)

    assert job_service.list_jobs(session, 10) == []


def test_list_jobs_newest_first_and_limited(session, settings):
    """İşler en yeniden eskiye ve sınır kadar listelenir."""
    ids = [job_service.create_job(session, [f"Product {index}"], "", "", settings).id for index in range(3)]

    assert [job.id for job in job_service.list_jobs(session, 2)] == [ids[2], ids[1]]


# --- Silme ---

def test_delete_job_removes_job(engine, settings, trends_client):
    """Bitmiş iş tüm kayıtlarıyla silinir."""
    job_id = run_scan(engine, settings, trends_client, ["Camera Bags"])

    with Session(engine) as session:
        job_service.delete_job(session, job_id)
        assert session.get(ScrapeJob, job_id) is None


def test_running_job_cannot_be_deleted(session, settings):
    """Çalışan iş silinemez."""
    job = job_service.create_job(session, ["Camera Bags"], "", "", settings)
    job.status = JobStatus.running
    session.commit()

    with pytest.raises(ValueError, match="running job cannot be deleted"):
        job_service.delete_job(session, job.id)


def test_unknown_job_is_reported(session):
    """Olmayan iş için açıklayıcı hata verilir."""
    with pytest.raises(ValueError, match="Job not found"):
        job_service.get_job(session, 999)


# --- Durum yardımcıları ---

def test_current_keyword_and_active_jobs(session, settings):
    """Çalışan işte ilk bekleyen ürün o an taranan üründür; bekleyen/çalışan iş aktif sayılır."""
    job = job_service.create_job(session, ["Camera Bags", "Backpacks"], "", "", settings)
    assert job_service.has_active_jobs(session)
    assert job_service.current_keyword(job) is None  # henüz çalışmıyor

    job.status = JobStatus.running
    job.keywords[0].status = KeywordStatus.success
    session.commit()

    assert job_service.current_keyword(job) == "Backpacks"


def test_summaries_and_scanned_keywords(engine, settings, trends_client):
    """Ürün özeti sonuç sayılarını ve hatayı içerir; başarısız ürün taranmış ürünler listesine girmez."""
    job_id = run_scan(engine, settings, trends_client, ["Camera Bags", "fail bags"])

    with Session(engine) as session:
        job = job_service.get_job(session, job_id)
        summaries = job_service.keyword_summaries(session, job)
        keywords = job_service.scanned_keywords(session)
        comparable = job_service.successful_jobs(session, 10)

    assert job.status == JobStatus.partial
    assert summaries[0].status == KeywordStatus.success and summaries[0].top_count > 0
    assert summaries[1].status == KeywordStatus.failed and summaries[1].error_message
    assert keywords == ["Camera Bags"]
    assert [job.id for job in comparable] == [job_id]


# --- Sonuçlar ---

def test_results_order_and_filters(engine, settings, trends_client):
    """Sonuçlar ürün sırası, önce top, sonra rank ile sıralanır; filtreler birlikte uygulanır."""
    job_id = run_scan(engine, settings, trends_client, ["Camera Bags", "Backpacks"])

    with Session(engine) as session:
        all_rows = job_service.query_results(session, job_id, job_service.ResultFilters())
        rising = job_service.query_results(session, job_id, job_service.ResultFilters(type=QueryType.rising))
        backpacks = job_service.query_results(session, job_id, job_service.ResultFilters(keyword="BACKPACKS"))
        breakouts = job_service.query_results(session, job_id, job_service.ResultFilters(breakout_only=True))
        searched = job_service.query_results(session, job_id, job_service.ResultFilters(search="CAMERA"))
        high = job_service.query_results(session, job_id, job_service.ResultFilters(min_value=50))

    order = [(row.seed_keyword, row.type != QueryType.top, row.rank) for row in all_rows]
    assert order == sorted(order, key=lambda item: (["Camera Bags", "Backpacks"].index(item[0]), item[1], item[2]))
    assert rising and all(row.type == QueryType.rising for row in rising)
    assert backpacks and all(row.seed_keyword == "Backpacks" for row in backpacks)
    assert all(row.is_breakout for row in breakouts)
    assert searched and all("camera" in row.query.lower() for row in searched)
    assert high and all(row.value >= 50 for row in high)


# --- CSV ---

def test_export_csv_writes_bom_header_and_rows(engine, settings, trends_client, tmp_path):
    """CSV dosyası BOM'lu UTF-8'dir, başlık satırıyla başlar ve tüm sonuçları içerir."""
    job_id = run_scan(engine, settings, trends_client, ["Camera Bags"])
    path = tmp_path / "out.csv"

    with Session(engine) as session:
        count = job_service.export_csv(session, job_id, path)
        rows = job_service.query_results(session, job_id, job_service.ResultFilters())

    assert path.read_bytes().startswith(b"\xef\xbb\xbf")
    with open(path, encoding="utf-8-sig", newline="") as file:
        lines = list(csv.reader(file))
    assert lines[0] == job_service.CSV_COLUMNS
    assert len(lines) - 1 == count == len(rows)
    assert lines[1][:2] == ["Camera Bags", "top"]


def test_export_csv_requires_finished_job(session, settings, tmp_path):
    """Bitmemiş işin dosyası yazılmaz."""
    job = job_service.create_job(session, ["Camera Bags"], "", "", settings)

    with pytest.raises(ValueError, match="only be exported"):
        job_service.export_csv(session, job.id, tmp_path / "out.csv")
    assert not (tmp_path / "out.csv").exists()


@pytest.mark.parametrize(
    "text, expected",
    [("=SUM(A1)", "'=SUM(A1)"), ("+90", "'+90"), ("-x", "'-x"), ("@a", "'@a"), ("camera bag", "camera bag")],
)
def test_csv_safe_neutralizes_formulas(text, expected):
    """Excel'in formül sanabileceği hücrelerin başına tek tırnak eklenir."""
    assert job_service.csv_safe(text) == expected


def test_check_comparable_rejects_same_job(session):
    """Aynı tarama kendisiyle karşılaştırılamaz."""
    with pytest.raises(ValueError, match="two different scans"):
        job_service.check_comparable(session, 1, 1)
