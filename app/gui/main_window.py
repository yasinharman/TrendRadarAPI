# Ana pencere: üst şerit (çalışma modu ve kuyruk durumu), dört sekme ve durum çubuğu
# Tarama ayrı bir thread'de veritabanına yazar; pencere belirli aralıklarla veritabanını okuyarak
# ilerlemeyi gösterir (polling). Tkinter nesnelerine yalnızca ana thread dokunur.

import tkinter as tk
from tkinter import messagebox, ttk

from sqlmodel import Session

from app import __version__
from app.bootstrap import Backend
from app.db.models import JobStatus
from app.gui.breakouts_tab import BreakoutsTab
from app.gui.compare_tab import CompareTab
from app.gui.history_tab import HistoryTab
from app.gui.scans_tab import ScansTab
from app.gui.widgets import MODE_LABELS, PAD, SMALL_PAD
from app.services.job_runner import count_jobs

# Veritabanının yeniden okunma aralığı (ms)
POLL_INTERVAL_MS = 1000

# Pencere boyutları
WINDOW_SIZE = "1280x800"
MIN_WIDTH = 1050
MIN_HEIGHT = 650

# Renkler ve yazı tipleri
ACCENT_COLOR = "#1f6feb"
HEADER_BACKGROUND = "#24292f"
HEADER_FOREGROUND = "#ffffff"
LIVE_BADGE_COLOR = "#d73a49"
MOCK_BADGE_COLOR = "#6f42c1"
HINT_COLOR = "#57606a"
PROGRESS_TROUGH_COLOR = "#eaeef2"
WARNING_COLOR = "#9a6700"
TITLE_FONT = ("TkDefaultFont", 12, "bold")
HEADER_FONT = ("TkDefaultFont", 14, "bold")


class TrendRadarApp(tk.Tk):
    """TrendRadar masaüstü uygulamasının ana penceresi."""

    def __init__(self, backend: Backend):
        super().__init__()
        self.backend = backend
        # Bir önceki yoklamada aktif iş var mıydı (bitiş anını yakalamak için)
        self.was_active = False

        self.title(f"{backend.settings.APP_NAME} {__version__}")
        self.geometry(WINDOW_SIZE)
        self.minsize(MIN_WIDTH, MIN_HEIGHT)
        self._configure_styles()
        # Pencere ayarlandı

        self._build_header()
        self._build_tabs()
        self._build_status_bar()
        # Bileşenler hazır

        # Kapatma düğmesi: tarama sürüyorsa onay istenir
        self.protocol("WM_DELETE_WINDOW", self.on_close)
        self.after(POLL_INTERVAL_MS, self.poll)

    # --- Arayüz kurulumu ---

    def _configure_styles(self) -> None:
        """ttk temasını ve özel stilleri tanımlar."""
        style = ttk.Style(self)
        # "clam" tüm platformlarda bulunur ve renk özelleştirmeye izin verir
        if "clam" in style.theme_names():
            style.theme_use("clam")
        style.configure("Title.TLabel", font=TITLE_FONT)
        style.configure("Hint.TLabel", foreground=HINT_COLOR)
        style.configure("Warning.TLabel", foreground=WARNING_COLOR)
        style.configure("Accent.TButton", foreground="#ffffff", background=ACCENT_COLOR)
        style.map("Accent.TButton", background=[("active", "#388bfd")])
        style.configure("Header.TFrame", background=HEADER_BACKGROUND)
        style.configure("Header.TLabel", background=HEADER_BACKGROUND, foreground=HEADER_FOREGROUND)
        style.configure("HeaderTitle.TLabel", background=HEADER_BACKGROUND, foreground=HEADER_FOREGROUND,
                        font=HEADER_FONT)
        style.configure("Treeview", rowheight=22)
        style.configure("Horizontal.TProgressbar", background=ACCENT_COLOR, troughcolor=PROGRESS_TROUGH_COLOR)
        # Stiller tanımlandı

    def _build_header(self) -> None:
        """Üst şeridi kurar: uygulama adı, çalışma modu ve kuyruk durumu."""
        header = ttk.Frame(self, style="Header.TFrame", padding=(PAD * 2, PAD))
        header.pack(fill=tk.X)
        ttk.Label(header, text="📈 TrendRadar", style="HeaderTitle.TLabel").pack(side=tk.LEFT)

        # Çalışma modu rozeti
        mode = self.backend.settings.TRENDS_MODE
        tk.Label(
            header,
            text=f" {MODE_LABELS[mode]} ",
            bg=LIVE_BADGE_COLOR if self.backend.is_live else MOCK_BADGE_COLOR,
            fg=HEADER_FOREGROUND,
        ).pack(side=tk.LEFT, padx=PAD * 2)
        # Mod rozeti hazır

        self.queue_label = ttk.Label(header, text="", style="Header.TLabel")
        self.queue_label.pack(side=tk.RIGHT)

    def _build_tabs(self) -> None:
        """Dört ana sekmeyi oluşturur."""
        self.notebook = ttk.Notebook(self)
        self.notebook.pack(fill=tk.BOTH, expand=True, padx=PAD, pady=(PAD, 0))
        self.scans_tab = ScansTab(self.notebook, self.backend, self.set_status)
        self.breakouts_tab = BreakoutsTab(self.notebook, self.backend, self.open_job)
        self.compare_tab = CompareTab(self.notebook, self.backend)
        self.history_tab = HistoryTab(self.notebook, self.backend)
        self.notebook.add(self.scans_tab, text="  Scans  ")
        self.notebook.add(self.breakouts_tab, text="  Breakouts  ")
        self.notebook.add(self.compare_tab, text="  Compare  ")
        self.notebook.add(self.history_tab, text="  History  ")
        # Sekmeler eklendi

        # Sekme açıldığında verisini yeniler (başka sekmede biten taramalar görünsün)
        self.notebook.bind("<<NotebookTabChanged>>", self._on_tab_changed)

    def _build_status_bar(self) -> None:
        """Alt durum çubuğunu kurar."""
        self.status_var = tk.StringVar(value="Ready")
        ttk.Label(self, textvariable=self.status_var, relief=tk.SUNKEN, anchor=tk.W, padding=(PAD, 2)).pack(
            fill=tk.X, side=tk.BOTTOM, pady=(SMALL_PAD, 0)
        )

    # --- Olaylar ---

    def set_status(self, text: str) -> None:
        """Durum çubuğundaki metni değiştirir."""
        self.status_var.set(text)

    def open_job(self, job_id: int) -> None:
        """Scans sekmesine geçip verilen taramayı seçer."""
        self.notebook.select(self.scans_tab)
        self.scans_tab.select_job(job_id)

    def _on_tab_changed(self, _event: tk.Event) -> None:
        """Seçilen sekmenin verisini yeniler."""
        tab = self.nametowidget(self.notebook.select())
        if hasattr(tab, "on_show"):
            tab.on_show()

    def poll(self) -> None:
        """Kuyruk durumunu okur; aktif tarama varsa (veya az önce bittiyse) Scans sekmesini yeniler."""
        with Session(self.backend.engine) as session:
            running = count_jobs(session, JobStatus.running)
            pending = count_jobs(session, JobStatus.pending)
        active = running + pending > 0
        # Kuyruk durumu okundu

        # Üst şeritteki kuyruk durumu
        if active:
            self.queue_label.config(text=f"Queue: {running} running, {pending} waiting")
        else:
            self.queue_label.config(text="Queue idle")
        # Kuyruk durumu gösterildi

        # Ekranda hâlâ aktif görünen tarama varsa da yenilenir: tarama iki yoklama arasında başlayıp
        # bitmiş olabilir (mock modda çok hızlıdır); bitiş anı ekrana yansımalı
        if active or self.was_active or self.scans_tab.shows_active_jobs:
            self.scans_tab.refresh()
        if self.was_active and not active:
            self.set_status("All scans finished")
        self.was_active = active
        # Yenileme tamamlandı

        self.after(POLL_INTERVAL_MS, self.poll)

    def on_close(self) -> None:
        """Pencere kapatılırken çalışan tarama varsa kullanıcıdan onay alır."""
        with Session(self.backend.engine) as session:
            running = count_jobs(session, JobStatus.running)
        if running and not messagebox.askyesno(
            "Scan in progress",
            "A scan is still running. If you close the app now, it will be marked as failed "
            "and waiting scans will continue the next time you open the app.\n\nClose anyway?",
            parent=self,
        ):
            return
        # Kapatma onaylandı

        self.destroy()
        self.backend.close()
