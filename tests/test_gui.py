# Arayüz smoke testi: gerçek pencere açılır, bir tarama başlatılır ve tüm sekmeler veriyle çalıştırılır
# Ekran (DISPLAY) yoksa test atlanır

import time
import tkinter as tk

import pytest

from app.bootstrap import init_backend
from app.core.config import Settings

# Taramanın bitmesi için beklenen en uzun süre (saniye)
SCAN_TIMEOUT = 10


@pytest.fixture
def app(tmp_path, monkeypatch):
    """Geçici veritabanıyla ana pencereyi açar; mesaj kutuları testin akışını durdurmasın diye kaydedilir."""
    try:
        probe = tk.Tk()
        probe.destroy()
    except tk.TclError:
        pytest.skip("Ekran yok; arayüz testi atlandı")
    # Ekran var

    from app.gui import main_window
    from app.gui.main_window import TrendRadarApp

    messages = []
    monkeypatch.setattr(main_window.messagebox, "showerror", lambda *args, **kwargs: messages.append(args))
    monkeypatch.setattr(main_window.messagebox, "showinfo", lambda *args, **kwargs: messages.append(args))
    monkeypatch.setattr(main_window.messagebox, "askyesno", lambda *args, **kwargs: True)

    settings = Settings(_env_file=None, DATABASE_URL=f"sqlite:///{tmp_path / 'gui.db'}", MOCK_DELAY_SECONDS=0)
    window = TrendRadarApp(init_backend(settings))
    window.messages = messages
    yield window
    if window.winfo_exists():
        window.on_close()


def pump(window, seconds: float) -> None:
    """Olay döngüsünü verilen süre boyunca işletir (polling ve yeniden çizimler çalışsın)."""
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        window.update()
        time.sleep(0.01)


def test_full_flow(app):
    """Tarama başlatılır, biter; sonuçlar, grafik, CSV olmayan tüm sekmeler hatasız dolar."""
    scans = app.scans_tab
    pump(app, 0.2)

    # İki tarama: aynı ürün iki kez taransın ki karşılaştırma ve geçmiş anlamlı olsun
    for job_id, products in enumerate(("Camera Bags\nfail bags", "Camera Bags"), start=1):
        scans.products_text.delete("1.0", tk.END)
        scans.products_text.insert("1.0", products)
        scans.start_scan()
        # Yeni tarama seçilip detay paneli bitmiş durumu gösterene kadar bekle (polling her saniye yeniler)
        deadline = time.monotonic() + SCAN_TIMEOUT
        while time.monotonic() < deadline and not (
            scans.selected_job_id == job_id
            and any(label in scans.detail_info.cget("text") for label in ("Status: Completed", "Status: Partial"))
        ):
            pump(app, 0.1)
    # Taramalar bitti

    assert len(scans.jobs_tree.get_children()) == 2
    assert "Completed" in scans.detail_info.cget("text")
    assert scans.results_count.cget("text").endswith("results")

    # Diğer sekmeler
    app.notebook.select(app.breakouts_tab)
    pump(app, 0.2)
    app.notebook.select(app.compare_tab)
    pump(app, 0.2)
    app.compare_tab.compare()
    assert app.compare_tab.tree.get_children()
    app.notebook.select(app.history_tab)
    pump(app, 0.2)
    app.history_tab.keyword_var.set("camera bags")
    app.history_tab.show()
    assert len(app.history_tab.tree.get_children()) == 2

    assert app.messages == []
