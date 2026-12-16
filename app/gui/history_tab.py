# "History" sekmesi: bir ürünün önceki taramalarını listeler ve en önemli sorguların zaman içindeki
# değerini çizgi grafikte gösterir

import tkinter as tk
from tkinter import messagebox, ttk

from sqlmodel import Session

from app.bootstrap import Backend
from app.db.models import QueryType
from app.gui.charts import ChartPanel
from app.gui.countries import country_label
from app.gui.widgets import (
    ALL_LABEL,
    PAD,
    SMALL_PAD,
    TIMEFRAME_LABELS,
    TYPE_LABELS,
    Column,
    format_datetime,
    format_number,
    make_table,
)
from app.schemas.insights import HistoryRead
from app.services import jobs as job_service
from app.services.insights import get_keyword_history

# Grafikte izlenen sorgu sayısı (en son taramanın ilk N sorgusu)
CHART_QUERY_COUNT = 5

# Grafiğin x ekseninde gösterilen tarih biçimi (kısa)
CHART_DATE_FORMAT = "%d %b %H:%M"

# Grafiğin y ekseni yazıları
VALUE_AXIS_LABELS = {"top": "Search interest (0–100)", "rising": "Increase (%)"}


class HistoryTab(ttk.Frame):
    """Bir ürünün tarama geçmişinin gösterildiği sekme."""

    def __init__(self, parent: tk.Widget, backend: Backend):
        super().__init__(parent, padding=PAD)
        self.backend = backend
        self.history: HistoryRead | None = None
        self.rowconfigure(1, weight=1)
        self.columnconfigure(0, weight=1)
        self.columnconfigure(1, weight=1)

        # Form: ürün, tür ve grafik türü
        form = ttk.Frame(self)
        form.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, SMALL_PAD))
        ttk.Label(form, text="Product").grid(row=0, column=0, sticky=tk.W)
        self.keyword_var = tk.StringVar()
        self.keyword_box = ttk.Combobox(form, textvariable=self.keyword_var, width=28)
        self.keyword_box.grid(row=1, column=0, padx=(0, SMALL_PAD))
        self.keyword_box.bind("<Return>", lambda _event: self.show())
        self.keyword_box.bind("<<ComboboxSelected>>", lambda _event: self.show())
        ttk.Label(form, text="Type").grid(row=0, column=1, sticky=tk.W)
        self.type_var = tk.StringVar(value=ALL_LABEL)
        ttk.Combobox(
            form, textvariable=self.type_var, values=[ALL_LABEL, *TYPE_LABELS.values()], state="readonly", width=8
        ).grid(row=1, column=1, padx=(0, SMALL_PAD))
        ttk.Button(form, text="Show history", style="Accent.TButton", command=self.show).grid(row=1, column=2)
        # Form hazır

        # Sol: taramalar ve sonuçları (ağaç görünümü)
        columns = [
            Column("rank", "Rank", 50, tk.E),
            Column("query", "Query", 200, stretch=True),
            Column("value", "Value", 80, tk.E),
            Column("breakout", "Breakout", 75, tk.CENTER),
        ]
        frame, self.tree = make_table(self, columns, height=18)
        self.tree.configure(show="tree headings")
        self.tree.heading("#0", text="Scan", anchor=tk.W)
        self.tree.column("#0", width=300, stretch=False)
        frame.grid(row=1, column=0, sticky="nsew", padx=(0, PAD))
        # Tablo hazır

        # Sağ: grafik ve grafiğin türü
        right = ttk.Frame(self)
        right.grid(row=1, column=1, sticky="nsew")
        right.rowconfigure(1, weight=1)
        right.columnconfigure(0, weight=1)
        chart_options = ttk.Frame(right)
        chart_options.grid(row=0, column=0, sticky="ew")
        ttk.Label(chart_options, text="Chart:").pack(side=tk.LEFT)
        self.chart_type = tk.StringVar(value=QueryType.top.value)
        for query_type in QueryType:
            ttk.Radiobutton(
                chart_options, text=TYPE_LABELS[query_type.value], value=query_type.value,
                variable=self.chart_type, command=self.draw_chart,
            ).pack(side=tk.LEFT, padx=SMALL_PAD)
        self.chart = ChartPanel(right, "Scan a product at least twice to see how its queries change over time")
        self.chart.grid(row=1, column=0, sticky="nsew")
        # Grafik hazır

    def on_show(self) -> None:
        """Sekme açıldığında taranmış ürünlerin listesini yeniler."""
        with Session(self.backend.engine) as session:
            keywords = job_service.scanned_keywords(session)
        self.keyword_box.config(values=keywords)
        if not self.keyword_var.get() and keywords:
            self.keyword_var.set(keywords[0])

    def show(self) -> None:
        """Seçilen ürünün geçmişini tabloya ve grafiğe getirir."""
        keyword = self.keyword_var.get().strip()
        if not keyword:
            messagebox.showinfo("History", "Enter a product name.", parent=self)
            return
        type_label = self.type_var.get()
        query_type = next((QueryType(key) for key, label in TYPE_LABELS.items() if label == type_label), None)
        # Girdi okundu

        # Grafik her zaman iki türü de kullanabilsin diye geçmiş türsüz okunur; tablo filtreyi uygular
        with Session(self.backend.engine) as session:
            history = get_keyword_history(session, keyword, None, self.backend.settings.MAX_LIST_ROWS)
        if history is None:
            self.history = None
            self.tree.delete(*self.tree.get_children())
            self.chart.show_message(f"“{keyword}” has never been scanned successfully")
            return
        self.history = history
        # Geçmiş okundu

        self._fill_tree(query_type)
        if query_type is not None:
            self.chart_type.set(query_type.value)
        self.draw_chart()

    def _fill_tree(self, query_type: QueryType | None) -> None:
        """Her tarama için bir düğüm, altına sonuç satırları ekler (en yeni tarama üstte)."""
        self.tree.delete(*self.tree.get_children())
        for index, scan in enumerate(self.history.scans):
            title = (
                f"#{scan.job_id} · {format_datetime(scan.scanned_at)} · {country_label(scan.geo)} · "
                f"{TIMEFRAME_LABELS.get(scan.timeframe, scan.timeframe)}"
            )
            # En yeni tarama açık, diğerleri kapalı gelir
            scan_node = self.tree.insert("", tk.END, text=title, open=index == 0)
            if query_type in (None, QueryType.top):
                top_node = self.tree.insert(scan_node, tk.END, text=f"Top ({len(scan.top)})", open=True)
                for item in scan.top:
                    self.tree.insert(top_node, tk.END, values=(item.rank, item.query, format_number(item.value), ""))
            if query_type in (None, QueryType.rising):
                rising_node = self.tree.insert(scan_node, tk.END, text=f"Rising ({len(scan.rising)})", open=True)
                for item in scan.rising:
                    self.tree.insert(
                        rising_node, tk.END,
                        values=(item.rank, item.query, format_number(item.value), "★" if item.is_breakout else ""),
                        tags=("breakout",) if item.is_breakout else (),
                    )
        # Ağaç dolduruldu

    def draw_chart(self) -> None:
        """En son taramanın ilk sorgularının taramalar boyunca değerini çizgi grafikte gösterir."""
        if self.history is None:
            return
        query_type = QueryType(self.chart_type.get())
        # Grafik soldan sağa zaman sırasıyla okunur: en eski tarama solda
        scans = list(reversed(self.history.scans))
        latest = self.history.scans[0]
        latest_items = latest.top if query_type == QueryType.top else latest.rising
        tracked = [item.query for item in latest_items[:CHART_QUERY_COUNT]]
        # İzlenecek sorgular belirlendi

        # Her sorgu için tarama başına değer; o taramada yoksa None (çizgide boşluk)
        series: dict[str, list[int | None]] = {}
        for query in tracked:
            values = []
            for scan in scans:
                items = scan.top if query_type == QueryType.top else scan.rising
                by_query = {item.query.lower(): item.value for item in items}
                values.append(by_query.get(query.lower()))
            series[query] = values
        # Seriler hazır

        x_labels = [f"#{scan.job_id} {scan.scanned_at.astimezone().strftime(CHART_DATE_FORMAT)}" for scan in scans]
        self.chart.show_lines(
            x_labels,
            series,
            title=f"{TYPE_LABELS[query_type.value]} queries of {self.history.keyword} over time",
            ylabel=VALUE_AXIS_LABELS[query_type.value],
        )
