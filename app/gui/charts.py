# Tkinter penceresine gömülü Matplotlib grafikleri
# Her panel tek bir Figure ve tek bir canvas tutar; yeni veri geldiğinde aynı canvas yeniden çizilir

import tkinter as tk
from dataclasses import dataclass
from tkinter import ttk

import matplotlib

# Tkinter ile uyumlu arka uç; pyplot kullanılmaz (pencere dışında ayrı figür açmaz)
matplotlib.use("TkAgg")

from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg  # noqa: E402
from matplotlib.figure import Figure  # noqa: E402

# Grafik renkleri
BAR_COLOR = "#4c78a8"
BREAKOUT_COLOR = "#e45756"
GRID_COLOR = "#dddddd"
MESSAGE_COLOR = "#777777"

# Figür boyutu (inç) ve çözünürlük
FIGURE_SIZE = (5.5, 3.6)
FIGURE_DPI = 100

# Çubuk grafikte gösterilen en fazla sorgu ve etiketlerin en fazla uzunluğu
MAX_BARS = 12
MAX_LABEL_LENGTH = 32
ELLIPSIS = "…"

# Yazı boyutları
TITLE_SIZE = 10
LABEL_SIZE = 8


@dataclass
class Bar:
    """Çubuk grafikteki tek çubuk."""

    label: str
    value: int
    highlight: bool = False


def shorten(text: str) -> str:
    """Uzun sorgu metinlerini eksen etiketine sığacak şekilde kısaltır."""
    if len(text) <= MAX_LABEL_LENGTH:
        return text
    return text[: MAX_LABEL_LENGTH - 1] + ELLIPSIS


class ChartPanel(ttk.Frame):
    """İçinde tek bir Matplotlib grafiği bulunan çerçeve."""

    def __init__(self, parent: tk.Widget, empty_message: str):
        super().__init__(parent)
        self.empty_message = empty_message

        # Figür ve Tkinter canvas'ı bir kez oluşturulur
        self.figure = Figure(figsize=FIGURE_SIZE, dpi=FIGURE_DPI)
        self.canvas = FigureCanvasTkAgg(self.figure, master=self)
        self.canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True)
        # Canvas yerleştirildi

        self.show_message(empty_message)

    def show_message(self, message: str) -> None:
        """Grafik yerine ortada bir bilgi metni gösterir."""
        self.figure.clear()
        axes = self.figure.add_subplot()
        axes.axis("off")
        axes.text(0.5, 0.5, message, ha="center", va="center", color=MESSAGE_COLOR, wrap=True)
        self.canvas.draw_idle()

    def show_bars(self, bars: list[Bar], title: str, xlabel: str, log_scale: bool = False) -> None:
        """Yatay çubuk grafiği çizer; vurgulanan çubuklar (breakout) farklı renktedir.

        log_scale: değerler arasında çok büyük fark varsa (ör. %200 ile %60.000) küçük çubuklar da görünsün diye
        x ekseni logaritmik çizilir. Logaritma yalnızca pozitif değerlerde tanımlı olduğundan sıfır varsa uygulanmaz.
        """
        if not bars:
            self.show_message(self.empty_message)
            return
        # En yüksek değerler üstte görünsün diye ters sırada çizilir
        bars = bars[:MAX_BARS][::-1]
        # Veri hazır

        self.figure.clear()
        axes = self.figure.add_subplot()
        positions = range(len(bars))
        axes.barh(
            positions,
            [bar.value for bar in bars],
            color=[BREAKOUT_COLOR if bar.highlight else BAR_COLOR for bar in bars],
        )
        axes.set_yticks(list(positions), [shorten(bar.label) for bar in bars], fontsize=LABEL_SIZE)
        axes.tick_params(axis="x", labelsize=LABEL_SIZE)
        axes.set_title(title, fontsize=TITLE_SIZE)
        if log_scale and all(bar.value > 0 for bar in bars):
            axes.set_xscale("log")
            xlabel += " — log scale"
        axes.set_xlabel(xlabel, fontsize=LABEL_SIZE)
        axes.grid(axis="x", color=GRID_COLOR)
        axes.set_axisbelow(True)
        # Grafik çizildi

        self.figure.tight_layout()
        self.canvas.draw_idle()

    def show_lines(self, x_labels: list[str], series: dict[str, list[int | None]], title: str, ylabel: str) -> None:
        """Her seri için bir çizgi çizer; None değerler (o taramada yok) boşluk olarak kalır."""
        if not series or not x_labels:
            self.show_message(self.empty_message)
            return

        self.figure.clear()
        axes = self.figure.add_subplot()
        positions = list(range(len(x_labels)))
        for name, values in series.items():
            # None değerler Matplotlib'de çizgide boşluk bırakır
            points = [float("nan") if value is None else value for value in values]
            axes.plot(positions, points, marker="o", label=shorten(name))
        # Seriler çizildi

        axes.set_xticks(positions, x_labels, fontsize=LABEL_SIZE, rotation=20, ha="right")
        axes.tick_params(axis="y", labelsize=LABEL_SIZE)
        axes.set_title(title, fontsize=TITLE_SIZE)
        axes.set_ylabel(ylabel, fontsize=LABEL_SIZE)
        axes.grid(color=GRID_COLOR)
        axes.legend(fontsize=LABEL_SIZE - 1, loc="best")
        # Eksenler ve açıklama hazır

        self.figure.tight_layout()
        self.canvas.draw_idle()
