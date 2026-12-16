# "Scans" sekmesi: yeni tarama başlatma, tarama listesi ve seçilen taramanın detayı
# Detay paneli: ilerleme göstergesi, ürün özeti, filtrelenebilir sonuç tablosu, CSV dışa aktarma ve grafik

import tkinter as tk
from collections.abc import Callable
from datetime import datetime, timezone
from tkinter import filedialog, messagebox, ttk

from sqlmodel import Session

from app.bootstrap import Backend
from app.core.config import Timeframe
from app.db.models import JobStatus, QueryType
from app.gui.charts import Bar, ChartPanel
from app.gui.countries import code_from_option, country_label, country_options
from app.gui.widgets import (
    ALL_LABEL,
    EMPTY_CELL,
    JOB_STATUS_LABELS,
    KEYWORD_STATUS_LABELS,
    PAD,
    SCANNING_LABEL,
    SMALL_PAD,
    TIMEFRAME_LABELS,
    TYPE_LABELS,
    Column,
    fill_table,
    format_datetime,
    format_elapsed,
    format_number,
    make_table,
)
from app.services import jobs as job_service
from app.services.job_runner import get_queue_positions

# Live modda bir ürün bu kadar saniyeden uzun sürerse gecikmenin nedeni açıklanır
SLOW_KEYWORD_SECONDS = 45

# İlerleme göstergesinde duruma göre gösterilen açıklamalar
ACTIVITY_HINTS = {
    "pending": "Scans run one at a time; this one starts automatically when its turn comes.",
    "mock": "Generating sample data.",
    "live": "Scanning Google Trends; each product takes about 10–25 seconds.",
    "slow": (
        "This product is taking longer than expected. Google has most likely applied a rate limit; "
        "the app waits and retries automatically."
    ),
}

# Ürün kutusunda örnek metin
PRODUCTS_PLACEHOLDER = "Camera Bags\nBackpacks"

# Grafik sekmesinin eksen yazıları
VALUE_AXIS_LABELS = {"top": "Search interest (0–100)", "rising": "Increase (%)"}


class ScansTab(ttk.Frame):
    """Taramaların başlatıldığı ve izlendiği sekme."""

    def __init__(self, parent: tk.Widget, backend: Backend, set_status: Callable[[str], None]):
        super().__init__(parent, padding=PAD)
        self.backend = backend
        self.set_status = set_status

        # Seçili tarama ve detayın en son çizildiği hal (gereksiz yeniden çizimi önlemek için)
        self.selected_job_id: int | None = None
        self.detail_key: tuple | None = None
        # Listede bekleyen/çalışan olarak gösterilen tarama var mı (ekran eski kalmasın diye yenileme gerekir)
        self.shows_active_jobs = False
        self.job_keywords: list[str] = []
        # Durum değişkenleri hazır

        self.columnconfigure(1, weight=1)
        self.rowconfigure(0, weight=1)
        left = ttk.Frame(self)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, PAD))
        left.rowconfigure(1, weight=1)
        self._build_new_scan(left)
        self._build_job_list(left)
        self._build_detail(self)
        # Bileşenler yerleştirildi

        self.refresh()

    # --- Arayüz kurulumu ---

    def _build_new_scan(self, parent: ttk.Frame) -> None:
        """Yeni tarama formunu kurar."""
        box = ttk.LabelFrame(parent, text="New scan", padding=PAD)
        box.grid(row=0, column=0, sticky="ew")
        box.columnconfigure(0, weight=1)
        box.columnconfigure(1, weight=1)

        # Ürün adları: her satıra bir ürün
        ttk.Label(box, text="Products (one per line)").grid(row=0, column=0, columnspan=2, sticky=tk.W)
        self.products_text = tk.Text(box, height=6, width=36, wrap=tk.NONE, undo=True)
        self.products_text.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(0, SMALL_PAD))
        self.products_text.insert("1.0", PRODUCTS_PLACEHOLDER)
        # Ürün kutusu hazır

        # Ülke: listeden seçilir veya 2 harfli kod yazılır
        ttk.Label(box, text="Country").grid(row=2, column=0, sticky=tk.W)
        self.geo_var = tk.StringVar(value=country_label(self.backend.settings.DEFAULT_GEO))
        options = country_options()
        default_geo = self.backend.settings.DEFAULT_GEO
        if default_geo:
            self.geo_var.set(next((option for option in options if option.startswith(default_geo)), default_geo))
        ttk.Combobox(box, textvariable=self.geo_var, values=options, height=15).grid(
            row=3, column=0, sticky="ew", padx=(0, SMALL_PAD)
        )
        # Ülke seçimi hazır

        # Zaman aralığı
        ttk.Label(box, text="Timeframe").grid(row=2, column=1, sticky=tk.W)
        self.timeframe_var = tk.StringVar(value=TIMEFRAME_LABELS[self.backend.settings.DEFAULT_TIMEFRAME])
        ttk.Combobox(
            box, textvariable=self.timeframe_var, values=list(TIMEFRAME_LABELS.values()), state="readonly"
        ).grid(row=3, column=1, sticky="ew")
        # Zaman aralığı hazır

        ttk.Button(box, text="Start scan", style="Accent.TButton", command=self.start_scan).grid(
            row=4, column=0, columnspan=2, sticky="ew", pady=(PAD, 0)
        )

        # Mock modda hata senaryolarını denemenin yolu
        if not self.backend.is_live:
            ttk.Label(
                box,
                text='Tip: a product containing "fail" or "empty" simulates a failed scan.',
                style="Hint.TLabel",
                wraplength=300,
            ).grid(row=5, column=0, columnspan=2, sticky=tk.W, pady=(SMALL_PAD, 0))
        # Form hazır

    def _build_job_list(self, parent: ttk.Frame) -> None:
        """Tarama listesini ve düğmelerini kurar."""
        box = ttk.LabelFrame(parent, text="Scans", padding=PAD)
        box.grid(row=1, column=0, sticky="nsew", pady=(PAD, 0))
        box.rowconfigure(0, weight=1)
        box.columnconfigure(0, weight=1)

        columns = [
            Column("id", "#", 40, tk.E),
            Column("status", "Status", 85),
            Column("progress", "Progress", 75, tk.CENTER),
            Column("geo", "Country", 85),
            Column("created", "Created", 125),
        ]
        frame, self.jobs_tree = make_table(box, columns, height=12)
        frame.grid(row=0, column=0, columnspan=2, sticky="nsew")
        self.jobs_tree.bind("<<TreeviewSelect>>", self._on_job_selected)
        # Tablo hazır

        ttk.Button(box, text="Refresh", command=self.refresh).grid(row=1, column=0, sticky=tk.W, pady=(SMALL_PAD, 0))
        ttk.Button(box, text="Delete", command=self.delete_selected).grid(
            row=1, column=1, sticky=tk.E, pady=(SMALL_PAD, 0)
        )
        # Düğmeler hazır

    def _build_detail(self, parent: ttk.Frame) -> None:
        """Seçili taramanın detay panelini kurar."""
        box = ttk.LabelFrame(parent, text="Scan details", padding=PAD)
        box.grid(row=0, column=1, sticky="nsew")
        box.columnconfigure(0, weight=1)
        box.rowconfigure(3, weight=1)

        # Başlık ve durum satırı
        self.detail_title = ttk.Label(box, text="Select a scan from the list", style="Title.TLabel")
        self.detail_title.grid(row=0, column=0, sticky=tk.W)
        self.detail_info = ttk.Label(box, text="")
        self.detail_info.grid(row=1, column=0, sticky=tk.W, pady=(SMALL_PAD, 0))
        # Başlık hazır

        # İlerleme göstergesi: çubuk ve o an yapılan işin açıklaması
        activity = ttk.Frame(box)
        activity.grid(row=2, column=0, sticky="ew", pady=SMALL_PAD)
        activity.columnconfigure(0, weight=1)
        self.progress = ttk.Progressbar(activity, mode="determinate", maximum=1)
        self.progress.grid(row=0, column=0, sticky="ew")
        self.activity_label = ttk.Label(activity, text="", style="Hint.TLabel", wraplength=640)
        self.activity_label.grid(row=1, column=0, sticky=tk.W)
        # İlerleme göstergesi hazır

        # Alt sekmeler: ürünler, sonuçlar, grafik
        notebook = ttk.Notebook(box)
        notebook.grid(row=3, column=0, sticky="nsew")
        notebook.add(self._build_products(notebook), text="Products")
        notebook.add(self._build_results(notebook), text="Results")
        notebook.add(self._build_chart(notebook), text="Chart")
        # Alt sekmeler hazır

    def _build_products(self, parent: ttk.Notebook) -> ttk.Frame:
        """Ürün bazında özet tablosunu kurar."""
        page = ttk.Frame(parent, padding=SMALL_PAD)
        page.rowconfigure(0, weight=1)
        page.columnconfigure(0, weight=1)
        columns = [
            Column("keyword", "Product", 170),
            Column("status", "Status", 80),
            Column("top", "Top", 50, tk.E),
            Column("rising", "Rising", 55, tk.E),
            Column("error", "Error", 300, stretch=True),
        ]
        frame, self.products_tree = make_table(page, columns)
        frame.grid(row=0, column=0, sticky="nsew")
        return page

    def _build_results(self, parent: ttk.Notebook) -> ttk.Frame:
        """Sonuç filtrelerini, tabloyu ve CSV düğmesini kurar."""
        page = ttk.Frame(parent, padding=SMALL_PAD)
        page.rowconfigure(1, weight=1)
        page.columnconfigure(0, weight=1)

        # Filtre satırı
        filters = ttk.Frame(page)
        filters.grid(row=0, column=0, sticky="ew", pady=(0, SMALL_PAD))
        self.filter_type = tk.StringVar(value=ALL_LABEL)
        self.filter_keyword = tk.StringVar(value=ALL_LABEL)
        self.filter_min = tk.StringVar()
        self.filter_search = tk.StringVar()
        self.filter_breakout = tk.BooleanVar(value=False)

        ttk.Label(filters, text="Type").grid(row=0, column=0, sticky=tk.W)
        ttk.Combobox(
            filters, textvariable=self.filter_type, values=[ALL_LABEL, *TYPE_LABELS.values()],
            state="readonly", width=8,
        ).grid(row=1, column=0, padx=(0, SMALL_PAD))
        ttk.Label(filters, text="Product").grid(row=0, column=1, sticky=tk.W)
        self.filter_keyword_box = ttk.Combobox(
            filters, textvariable=self.filter_keyword, values=[ALL_LABEL], state="readonly", width=16
        )
        self.filter_keyword_box.grid(row=1, column=1, padx=(0, SMALL_PAD))
        ttk.Label(filters, text="Min value").grid(row=0, column=2, sticky=tk.W)
        ttk.Spinbox(filters, textvariable=self.filter_min, from_=0, to=1_000_000, increment=100, width=9).grid(
            row=1, column=2, padx=(0, SMALL_PAD)
        )
        ttk.Label(filters, text="Search").grid(row=0, column=3, sticky=tk.W)
        search_entry = ttk.Entry(filters, textvariable=self.filter_search, width=16)
        search_entry.grid(row=1, column=3, padx=(0, SMALL_PAD))
        search_entry.bind("<Return>", lambda _event: self.load_results())
        ttk.Checkbutton(filters, text="Breakouts only", variable=self.filter_breakout).grid(
            row=1, column=4, padx=(0, SMALL_PAD)
        )
        ttk.Button(filters, text="Filter", command=self.load_results).grid(row=1, column=5)
        ttk.Button(filters, text="Clear", command=self.clear_filters).grid(row=1, column=6, padx=(SMALL_PAD, 0))
        # Filtreler hazır

        # Sonuç tablosu
        columns = [
            Column("keyword", "Product", 140),
            Column("type", "Type", 60),
            Column("rank", "Rank", 45, tk.E),
            Column("query", "Query", 260, stretch=True),
            Column("value", "Value", 80, tk.E),
            Column("breakout", "Breakout", 70, tk.CENTER),
        ]
        frame, self.results_tree = make_table(page, columns)
        frame.grid(row=1, column=0, sticky="nsew")
        # Tablo hazır

        # Alt satır: sonuç sayısı ve CSV dışa aktarma
        bottom = ttk.Frame(page)
        bottom.grid(row=2, column=0, sticky="ew", pady=(SMALL_PAD, 0))
        self.results_count = ttk.Label(bottom, text="")
        self.results_count.pack(side=tk.LEFT)
        ttk.Button(bottom, text="Export CSV…", command=self.export_csv).pack(side=tk.RIGHT)
        # Alt satır hazır
        return page

    def _build_chart(self, parent: ttk.Notebook) -> ttk.Frame:
        """Seçili ürünün sorgularını gösteren çubuk grafik sayfasını kurar."""
        page = ttk.Frame(parent, padding=SMALL_PAD)
        page.rowconfigure(1, weight=1)
        page.columnconfigure(0, weight=1)

        # Grafik seçenekleri: ürün ve tür
        options = ttk.Frame(page)
        options.grid(row=0, column=0, sticky="ew", pady=(0, SMALL_PAD))
        ttk.Label(options, text="Product").pack(side=tk.LEFT)
        self.chart_keyword = tk.StringVar()
        self.chart_keyword_box = ttk.Combobox(options, textvariable=self.chart_keyword, state="readonly", width=20)
        self.chart_keyword_box.pack(side=tk.LEFT, padx=SMALL_PAD)
        self.chart_keyword_box.bind("<<ComboboxSelected>>", lambda _event: self.draw_chart())
        self.chart_type = tk.StringVar(value=QueryType.top.value)
        for query_type in QueryType:
            ttk.Radiobutton(
                options, text=TYPE_LABELS[query_type.value], value=query_type.value,
                variable=self.chart_type, command=self.draw_chart,
            ).pack(side=tk.LEFT, padx=SMALL_PAD)
        ttk.Label(options, text="Red bars are breakouts", style="Hint.TLabel").pack(side=tk.RIGHT)
        # Seçenekler hazır

        self.chart = ChartPanel(page, "Select a finished scan to see its chart")
        self.chart.grid(row=1, column=0, sticky="nsew")
        return page

    # --- Yenileme ---

    def refresh(self) -> None:
        """Tarama listesini ve seçili taramanın detayını veritabanından yeniden okur."""
        with Session(self.backend.engine) as session:
            job_list = job_service.list_jobs(session, self.backend.settings.MAX_LIST_ROWS)
            positions = get_queue_positions(session)
            rows = []
            tags = []
            for job in job_list:
                # Bekleyen işte kuyruk sırası da gösterilir
                status_text = JOB_STATUS_LABELS[job.status.value]
                if job.id in positions:
                    status_text += f" (#{positions[job.id] + 1})"
                rows.append(
                    (job.id, status_text, f"{job.processed_keywords}/{job.total_keywords}",
                     country_label(job.geo), format_datetime(job.created_at))
                )
                tags.append((job.status.value,) if job.status.value in ("failed", "running") else ())
            # Satırlar hazır
            self.shows_active_jobs = any(job.status in job_service.ACTIVE_STATUSES for job in job_list)
        fill_table(self.jobs_tree, rows, tags, iids=[str(row[0]) for row in rows])

        # Silinmiş bir tarama seçili kalmasın
        if self.selected_job_id is not None and not self.jobs_tree.exists(str(self.selected_job_id)):
            self._clear_detail()
        self.refresh_detail()

    def _on_job_selected(self, _event: tk.Event) -> None:
        """Listeden tarama seçildiğinde detayını gösterir."""
        selection = self.jobs_tree.selection()
        if not selection:
            return
        job_id = int(selection[0])
        if job_id == self.selected_job_id:
            return
        self.selected_job_id = job_id
        self.detail_key = None
        self.clear_filters(reload=False)
        self.refresh_detail()

    def select_job(self, job_id: int) -> None:
        """Verilen taramayı listede seçer ve görünür yapar."""
        self.refresh()
        iid = str(job_id)
        if self.jobs_tree.exists(iid):
            self.jobs_tree.selection_set(iid)
            self.jobs_tree.see(iid)

    def refresh_detail(self) -> None:
        """Seçili taramanın başlığını, ilerlemesini ve (değiştiyse) tablolarını günceller."""
        if self.selected_job_id is None:
            return
        with Session(self.backend.engine) as session:
            try:
                job = job_service.get_job(session, self.selected_job_id)
            except ValueError:
                self._clear_detail()
                return
            # Tarama bulundu

            # Başlık ve bilgi satırı
            self.detail_title.config(
                text=f"Scan #{job.id} · {country_label(job.geo)} · {TIMEFRAME_LABELS.get(job.timeframe, job.timeframe)}"
            )
            info = [f"Status: {JOB_STATUS_LABELS[job.status.value]}",
                    f"Progress: {job.processed_keywords}/{job.total_keywords}",
                    f"Started: {format_datetime(job.started_at)}",
                    f"Finished: {format_datetime(job.finished_at)}"]
            if job.error_message:
                info.append(f"Error: {job.error_message}")
            self.detail_info.config(text="   ".join(info))
            # Bilgi satırı güncellendi

            self._update_activity(job)

            # Tablolar yalnızca ilerleme değiştiğinde yeniden çizilir (kaydırma konumu korunur)
            key = (job.id, job.status, job.processed_keywords)
            if key == self.detail_key:
                return
            self.detail_key = key
            summaries = job_service.keyword_summaries(session, job)
            current = job_service.current_keyword(job)
        # Veriler okundu

        self._fill_products(summaries, current)
        self.job_keywords = [summary.keyword for summary in summaries]
        self.filter_keyword_box.config(values=[ALL_LABEL, *self.job_keywords])
        self.chart_keyword_box.config(values=self.job_keywords)
        if self.chart_keyword.get() not in self.job_keywords:
            self.chart_keyword.set(self.job_keywords[0] if self.job_keywords else "")
        self.load_results()
        self.draw_chart()
        # Detay güncellendi

    def _update_activity(self, job) -> None:
        """İlerleme çubuğunu ve o an yapılan işin açıklamasını günceller."""
        self.progress.config(maximum=max(job.total_keywords, 1), value=job.processed_keywords)

        if job.status == JobStatus.pending:
            self.activity_label.config(text=ACTIVITY_HINTS["pending"])
            return
        if job.status != JobStatus.running:
            self.activity_label.config(text="")
            return
        # Yalnızca çalışan taramada süre gösterilir

        # Şu anki ürünün süresi: son işlenen ürünün bitişinden (yoksa taramanın başından) bu yana
        processed_times = [keyword.processed_at for keyword in job.keywords if keyword.processed_at]
        since = max(processed_times) if processed_times else job.started_at
        elapsed = (datetime.now(timezone.utc) - since).total_seconds() if since else 0
        current = job_service.current_keyword(job) or EMPTY_CELL
        # Süre hesaplandı

        if self.backend.is_live and elapsed > SLOW_KEYWORD_SECONDS:
            hint = ACTIVITY_HINTS["slow"]
        else:
            hint = ACTIVITY_HINTS["live" if self.backend.is_live else "mock"]
        self.activity_label.config(text=f"{SCANNING_LABEL}: {current} ({format_elapsed(elapsed)}). {hint}")

    def _fill_products(self, summaries: list[job_service.KeywordSummary], current: str | None) -> None:
        """Ürün özet tablosunu doldurur."""
        rows = []
        tags = []
        for summary in summaries:
            # O an taranan ürün "Scanning" olarak gösterilir
            status_text = KEYWORD_STATUS_LABELS[summary.status.value]
            if summary.keyword == current:
                status_text = SCANNING_LABEL
            rows.append((summary.keyword, status_text, summary.top_count, summary.rising_count,
                         summary.error_message or ""))
            tags.append(("failed",) if summary.status.value == "failed" else ())
        fill_table(self.products_tree, rows, tags)

    def _clear_detail(self) -> None:
        """Detay panelini boşaltır."""
        self.selected_job_id = None
        self.detail_key = None
        self.job_keywords = []
        self.detail_title.config(text="Select a scan from the list")
        self.detail_info.config(text="")
        self.activity_label.config(text="")
        self.progress.config(value=0)
        for tree in (self.products_tree, self.results_tree):
            fill_table(tree, [])
        self.results_count.config(text="")
        self.chart.show_message(self.chart.empty_message)

    # --- Sonuçlar ---

    def _current_filters(self) -> job_service.ResultFilters:
        """Filtre bileşenlerinin değerlerinden filtre nesnesi oluşturur."""
        type_label = self.filter_type.get()
        query_type = next((QueryType(key) for key, label in TYPE_LABELS.items() if label == type_label), None)
        keyword = self.filter_keyword.get()
        min_text = self.filter_min.get().strip()
        # Sayı olmayan alt sınır yok sayılır
        min_value = int(min_text) if min_text.isdigit() else None
        return job_service.ResultFilters(
            type=query_type,
            keyword=None if keyword == ALL_LABEL else keyword,
            min_value=min_value,
            breakout_only=self.filter_breakout.get(),
            search=self.filter_search.get().strip() or None,
        )

    def load_results(self) -> None:
        """Seçili taramanın sonuçlarını filtrelere göre tabloya doldurur."""
        if self.selected_job_id is None:
            return
        with Session(self.backend.engine) as session:
            rows = job_service.query_results(session, self.selected_job_id, self._current_filters())
        # Sonuçlar okundu

        table_rows = [
            (row.seed_keyword, TYPE_LABELS[row.type.value], row.rank, row.query, format_number(row.value),
             "★" if row.is_breakout else "")
            for row in rows
        ]
        tags = [("breakout",) if row.is_breakout else () for row in rows]
        fill_table(self.results_tree, table_rows, tags)
        self.results_count.config(text=f"{len(rows)} results")

    def clear_filters(self, reload: bool = True) -> None:
        """Tüm filtreleri sıfırlar."""
        self.filter_type.set(ALL_LABEL)
        self.filter_keyword.set(ALL_LABEL)
        self.filter_min.set("")
        self.filter_search.set("")
        self.filter_breakout.set(False)
        if reload:
            self.load_results()

    def draw_chart(self) -> None:
        """Seçili ürünün top veya rising sorgularını çubuk grafikte gösterir."""
        keyword = self.chart_keyword.get()
        if self.selected_job_id is None or not keyword:
            self.chart.show_message(self.chart.empty_message)
            return
        query_type = QueryType(self.chart_type.get())
        with Session(self.backend.engine) as session:
            rows = job_service.query_results(
                session, self.selected_job_id, job_service.ResultFilters(type=query_type, keyword=keyword)
            )
        # Veri okundu

        if not rows:
            self.chart.show_message(f"No {TYPE_LABELS[query_type.value].lower()} queries for {keyword}")
            return
        bars = [Bar(row.query, row.value, row.is_breakout) for row in rows]
        self.chart.show_bars(
            bars,
            title=f"{TYPE_LABELS[query_type.value]} queries — {keyword}",
            xlabel=VALUE_AXIS_LABELS[query_type.value],
            # Rising değerleri %100 ile %100.000 arasında değişebildiği için logaritmik ölçek kullanılır
            log_scale=query_type == QueryType.rising,
        )

    # --- Eylemler ---

    def start_scan(self) -> None:
        """Formdaki ürünler için yeni tarama oluşturur ve kuyruğu başlatır."""
        keywords = self.products_text.get("1.0", tk.END).splitlines()
        geo = code_from_option(self.geo_var.get())
        timeframe_label = self.timeframe_var.get()
        timeframe: Timeframe = next(key for key, label in TIMEFRAME_LABELS.items() if label == timeframe_label)
        # Form okundu

        try:
            with Session(self.backend.engine) as session:
                job = job_service.create_job(session, keywords, geo, timeframe, self.backend.settings)
                job_id, count = job.id, job.total_keywords
        except ValueError as e:
            messagebox.showerror("Cannot start scan", str(e), parent=self)
            return
        # Tarama kuyruğa alındı

        # Worker ayrı thread'de çalışır; arayüz ilerlemeyi veritabanından okur
        self.backend.start_worker()
        self.set_status(f"Scan #{job_id} queued with {count} product(s)")
        self.select_job(job_id)

    def delete_selected(self) -> None:
        """Seçili taramayı onay alarak siler."""
        if self.selected_job_id is None:
            messagebox.showinfo("Delete scan", "Select a scan first.", parent=self)
            return
        job_id = self.selected_job_id
        if not messagebox.askyesno("Delete scan", f"Delete scan #{job_id} and all its results?", parent=self):
            return
        # Onay alındı

        try:
            with Session(self.backend.engine) as session:
                job_service.delete_job(session, job_id)
        except ValueError as e:
            messagebox.showerror("Cannot delete scan", str(e), parent=self)
            return
        self.set_status(f"Scan #{job_id} deleted")
        self._clear_detail()
        self.refresh()

    def export_csv(self) -> None:
        """Seçili taramanın sonuçlarını kullanıcının seçtiği CSV dosyasına yazar."""
        if self.selected_job_id is None:
            messagebox.showinfo("Export CSV", "Select a scan first.", parent=self)
            return
        path = filedialog.asksaveasfilename(
            parent=self,
            title="Export results",
            defaultextension=".csv",
            initialfile=f"trendradar_job_{self.selected_job_id}.csv",
            filetypes=[("CSV files", "*.csv"), ("All files", "*.*")],
        )
        if not path:
            return
        # Dosya yolu seçildi

        try:
            with Session(self.backend.engine) as session:
                count = job_service.export_csv(session, self.selected_job_id, path)
        except (ValueError, OSError) as e:
            messagebox.showerror("Export failed", str(e), parent=self)
            return
        self.set_status(f"{count} rows exported to {path}")
