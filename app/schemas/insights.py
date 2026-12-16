# Geçmiş (history), breakout ve karşılaştırma (diff) sorgularının dönüş şemaları (Pydantic)

from datetime import datetime

from pydantic import BaseModel, Field


# --- History ---

class HistoryTopItem(BaseModel):
    """Bir taramadaki tek bir top arama."""

    rank: int
    query: str
    value: int


class HistoryRisingItem(BaseModel):
    """Bir taramadaki tek bir rising arama."""

    rank: int
    query: str
    value: int
    is_breakout: bool


class HistoryScan(BaseModel):
    """Bir ürünün tek bir taramadaki sonuçları."""

    job_id: int
    scanned_at: datetime
    geo: str
    timeframe: str
    top: list[HistoryTopItem]
    rising: list[HistoryRisingItem]


class HistoryRead(BaseModel):
    """Bir ürünün başarılı taramalarının en yeniden eskiye geçmişi."""

    keyword: str
    scans: list[HistoryScan]


# --- Breakouts ---

class BreakoutRead(BaseModel):
    """Bir taramada breakout sayılan rising arama."""

    seed_keyword: str
    query: str
    value: int
    job_id: int
    scanned_at: datetime


# --- Diff ---

class DiffItem(BaseModel):
    """Listeye yeni giren veya listeden çıkan arama."""

    query: str
    value: int


class DiffChange(BaseModel):
    """İki taramada da bulunan ama değeri veya sırası değişen arama."""

    query: str
    old_value: int
    new_value: int
    delta: int = Field(description="new_value - old_value")
    old_rank: int
    new_rank: int


class TypeDiff(BaseModel):
    """Tek bir tür (top veya rising) için iki tarama arasındaki fark."""

    new: list[DiffItem] = Field(description="Yalnızca yeni taramada bulunan aramalar (değer: yeni taramadaki)")
    dropped: list[DiffItem] = Field(description="Yalnızca eski taramada bulunan aramalar (değer: eski taramadaki)")
    changed: list[DiffChange] = Field(description="Her iki taramada bulunan, değeri veya sırası değişen aramalar")


class KeywordDiff(BaseModel):
    """Bir seed keyword'ün iki taraması arasındaki fark."""

    keyword: str
    top: TypeDiff
    rising: TypeDiff


class DiffResponse(BaseModel):
    """İki tarama arasında, her ikisinde de başarılı olan ortak keyword'lerin karşılaştırması."""

    from_job: int
    to_job: int
    warnings: list[str] = Field(description="Karşılaştırmayı yanıltabilecek farklar (ör. farklı geo veya timeframe)")
    keywords: list[KeywordDiff]
    only_in_from: list[str] = Field(description="Yalnızca eski taramada başarılı olan keyword'ler")
    only_in_to: list[str] = Field(description="Yalnızca yeni taramada başarılı olan keyword'ler")
