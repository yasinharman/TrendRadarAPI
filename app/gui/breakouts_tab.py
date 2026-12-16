# "Breakouts" sekmesi: tüm taramalardaki breakout aramaları ürüne ve tarihe göre süzer
# Breakout: yükselişi BREAKOUT_THRESHOLD (varsayılan %5000) ve üzerinde olan rising arama

import tkinter as tk
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from tkinter import ttk

from sqlmodel import Session

from app.bootstrap import Backend
from app.gui.widgets import (
    ALL_LABEL,
    PAD,
    SMALL_PAD,
    Column,
    fill_table,
    format_datetime,
    format_number,
    make_table,
)
from app.services import jobs as job_service
from app.services.insights import list_breakouts

# Tarih filtresi seçenekleri: etiket → geriye doğru süre (None = tüm zamanlar)
SINCE_OPTIONS = {
    "Any time": None,
    "Last 24 hours": timedelta(days=1),
    "Last 7 days": timedelta(days=7),
    "Last 30 days": timedelta(days=30),
}


class BreakoutsTab(ttk.Frame):
    """Breakout aramaların listelendiği sekme."""

    def __init__(self, parent: tk.Widget, backend: Backend, open_job: Callable[[int], None]):
        super().__init__(parent, padding=PAD)
        self.backend = backend
        self.open_job = open_job
        self.rowconfigure(2, weight=1)
        self.columnconfigure(0, weight=1)

        # Açıklama
        ttk.Label(
            self,
            text=(
                f"Rising queries whose increase is at least {format_number(backend.settings.BREAKOUT_THRESHOLD)}% "
                "across all scans, highest first. Double-click a row to open its scan."
            ),
            style="Hint.TLabel",
        ).grid(row=0, column=0, sticky=tk.W, pady=(0, SMALL_PAD))
        # Açıklama hazır

        # Filtreler
        filters = ttk.Frame(self)
        filters.grid(row=1, column=0, sticky="ew", pady=(0, SMALL_PAD))
        ttk.Label(filters, text="Product").grid(row=0, column=0, sticky=tk.W)
        self.keyword_var = tk.StringVar(value=ALL_LABEL)
        self.keyword_box = ttk.Combobox(filters, textvariable=self.keyword_var, width=24)
        self.keyword_box.grid(row=1, column=0, padx=(0, SMALL_PAD))
        ttk.Label(filters, text="Scanned").grid(row=0, column=1, sticky=tk.W)
        self.since_var = tk.StringVar(value=next(iter(SINCE_OPTIONS)))
        ttk.Combobox(
            filters, textvariable=self.since_var, values=list(SINCE_OPTIONS), state="readonly", width=14
        ).grid(row=1, column=1, padx=(0, SMALL_PAD))
        ttk.Button(filters, text="Filter", style="Accent.TButton", command=self.load).grid(row=1, column=2)
        ttk.Button(filters, text="Clear", command=self.clear).grid(row=1, column=3, padx=(SMALL_PAD, 0))
        # Filtreler hazır

        # Tablo
        columns = [
            Column("value", "Increase (%)", 110, tk.E),
            Column("query", "Query", 320, stretch=True),
            Column("keyword", "Product", 180),
            Column("job", "Scan", 60, tk.E),
            Column("scanned", "Scanned at", 140),
        ]
        frame, self.tree = make_table(self, columns, height=18)
        frame.grid(row=2, column=0, sticky="nsew")
        self.tree.bind("<Double-1>", self._on_double_click)
        self.count_label = ttk.Label(self, text="")
        self.count_label.grid(row=3, column=0, sticky=tk.W, pady=(SMALL_PAD, 0))
        # Tablo hazır

    def on_show(self) -> None:
        """Sekme açıldığında ürün listesini ve tabloyu yeniler."""
        with Session(self.backend.engine) as session:
            self.keyword_box.config(values=[ALL_LABEL, *job_service.scanned_keywords(session)])
        self.load()

    def load(self) -> None:
        """Filtrelere uyan breakout'ları tabloya doldurur."""
        keyword = self.keyword_var.get().strip()
        delta = SINCE_OPTIONS[self.since_var.get()]
        since = datetime.now(timezone.utc) - delta if delta else None
        limit = self.backend.settings.MAX_LIST_ROWS
        # Filtreler okundu

        with Session(self.backend.engine) as session:
            items, total = list_breakouts(
                session, None if keyword in ("", ALL_LABEL) else keyword, None, since, limit, 0
            )
        # Breakout'lar okundu

        rows = [
            (format_number(item.value), item.query, item.seed_keyword, item.job_id, format_datetime(item.scanned_at))
            for item in items
        ]
        fill_table(self.tree, rows)
        shown = f"showing first {len(items)}" if total > len(items) else ""
        self.count_label.config(text=f"{total} breakouts {shown}".strip())

    def clear(self) -> None:
        """Filtreleri sıfırlar ve listeyi yeniler."""
        self.keyword_var.set(ALL_LABEL)
        self.since_var.set(next(iter(SINCE_OPTIONS)))
        self.load()

    def _on_double_click(self, _event: tk.Event) -> None:
        """Çift tıklanan satırın taramasını Scans sekmesinde açar."""
        selection = self.tree.selection()
        if selection:
            self.open_job(int(self.tree.item(selection[0], "values")[3]))
