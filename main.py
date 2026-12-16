# TrendRadar masaüstü uygulaması — giriş noktası
# Çalıştırma: python main.py

import logging
import sys
import tkinter as tk
from tkinter import messagebox

from pydantic import ValidationError

from app.bootstrap import init_backend
from app.gui.main_window import TrendRadarApp


def show_startup_error(message: str) -> None:
    """Uygulama başlatılamadığında hatayı bir mesaj kutusunda gösterir."""
    root = tk.Tk()
    root.withdraw()
    messagebox.showerror("TrendRadar could not start", message)
    root.destroy()


def main() -> int:
    """Arka ucu hazırlar ve ana pencereyi açar; çıkış kodunu döner."""
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

    # Ayarlar geçersizse veya live modda cookie yoksa uygulama açıklayıcı bir mesajla kapanır
    try:
        backend = init_backend()
    except (RuntimeError, ValidationError) as e:
        show_startup_error(str(e))
        return 1
    # Arka uç hazır

    app = TrendRadarApp(backend)
    app.mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
