# Sekmelerin ortak kullandığı arayüz yardımcıları: tablo (Treeview), etiket metinleri ve biçimlendirme

import tkinter as tk
from dataclasses import dataclass
from datetime import datetime
from tkinter import ttk

# Veritabanı değerlerinin ekranda görünen karşılıkları
JOB_STATUS_LABELS = {
    "pending": "Pending",
    "running": "Running",
    "completed": "Completed",
    "partial": "Partial",
    "failed": "Failed",
}
KEYWORD_STATUS_LABELS = {"pending": "Pending", "success": "Success", "failed": "Failed"}
SCANNING_LABEL = "Scanning"
TYPE_LABELS = {"top": "Top", "rising": "Rising"}
TIMEFRAME_LABELS = {
    "now 7-d": "Past 7 days",
    "today 1-m": "Past month",
    "today 3-m": "Past 3 months",
    "today 12-m": "Past 12 months",
    "today 5-y": "Past 5 years",
}
MODE_LABELS = {"mock": "Mock mode (sample data)", "live": "Live mode (Google Trends)"}

# Tür filtresinde "hepsi" seçeneği
ALL_LABEL = "All"

# Tarih biçimi (yerel saat)
DATETIME_FORMAT = "%d %b %Y %H:%M"

# Boş hücrede gösterilen işaret
EMPTY_CELL = "—"

# Satır renkleri (Treeview tag'leri)
ROW_COLORS = {
    "failed": "#fde2e1",
    "breakout": "#fff1c2",
    "running": "#e1effd",
    "new": "#e3f6e5",
    "dropped": "#fde2e1",
}

# Sayfa kenar boşlukları
PAD = 8
SMALL_PAD = 4


@dataclass
class Column:
    """Tablo kolonu tanımı."""

    key: str
    heading: str
    width: int
    anchor: str = tk.W
    stretch: bool = False


def make_table(parent: tk.Widget, columns: list[Column], height: int = 8) -> tuple[ttk.Frame, ttk.Treeview]:
    """Dikey kaydırma çubuklu bir tablo oluşturur; (yerleştirilecek çerçeve, tablo) döner."""
    frame = ttk.Frame(parent)
    tree = ttk.Treeview(frame, columns=[column.key for column in columns], show="headings", height=height)
    # Tablo oluşturuldu

    # Kolon başlıkları ve genişlikleri
    for column in columns:
        tree.heading(column.key, text=column.heading, anchor=column.anchor)
        tree.column(column.key, width=column.width, minwidth=40, anchor=column.anchor, stretch=column.stretch)
    # Kolonlar tanımlandı

    # Satır renkleri
    for tag, color in ROW_COLORS.items():
        tree.tag_configure(tag, background=color)
    # Renkler tanımlandı

    # Kaydırma çubuğu
    scrollbar = ttk.Scrollbar(frame, orient=tk.VERTICAL, command=tree.yview)
    tree.configure(yscrollcommand=scrollbar.set)
    tree.grid(row=0, column=0, sticky="nsew")
    scrollbar.grid(row=0, column=1, sticky="ns")
    frame.rowconfigure(0, weight=1)
    frame.columnconfigure(0, weight=1)
    # Yerleşim tamamlandı
    return frame, tree


def fill_table(tree: ttk.Treeview, rows: list[tuple], tags: list[tuple[str, ...]] | None = None,
               iids: list[str] | None = None) -> None:
    """Tablonun tüm satırlarını verilen satırlarla değiştirir; seçim mümkünse korunur."""
    selected = tree.selection()
    tree.delete(*tree.get_children())
    for index, row in enumerate(rows):
        tree.insert(
            "",
            tk.END,
            iid=iids[index] if iids else None,
            values=row,
            tags=tags[index] if tags else (),
        )
    # Satırlar eklendi

    # Yenilemeden önce seçili olan satır hâlâ varsa seçili kalır
    still_there = [iid for iid in selected if tree.exists(iid)]
    if still_there:
        tree.selection_set(still_there)
    # Seçim korundu


def format_datetime(value: datetime | None) -> str:
    """UTC zaman damgasını yerel saate çevirip okunur biçimde döner."""
    if value is None:
        return EMPTY_CELL
    return value.astimezone().strftime(DATETIME_FORMAT)


def format_number(value: int) -> str:
    """Sayıyı binlik ayraçlı yazar (ör. 12,500)."""
    return f"{value:,}"


def format_elapsed(seconds: float) -> str:
    """Geçen süreyi "1 min 05 s" biçiminde yazar."""
    minutes, secs = divmod(int(seconds), 60)
    if minutes:
        return f"{minutes} min {secs:02d} s"
    return f"{secs} s"


def labeled(parent: tk.Widget, text: str, widget_factory, row: int, column: int, **grid_options) -> tk.Widget:
    """Bir etiketi ve altındaki girdi bileşenini aynı kolona yerleştirir; bileşeni döner."""
    ttk.Label(parent, text=text).grid(row=row, column=column, sticky=tk.W, padx=SMALL_PAD)
    widget = widget_factory(parent)
    widget.grid(row=row + 1, column=column, sticky=tk.EW, padx=SMALL_PAD, pady=(0, SMALL_PAD), **grid_options)
    return widget
