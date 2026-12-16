# "Compare" sekmesi: iki taramayı seçip listeye giren, çıkan ve değişen aramaları gösterir
# Sonuç ağaç görünümündedir: ürün → tür (top/rising) → değişiklikler

import tkinter as tk
from tkinter import messagebox, ttk

from sqlmodel import Session

from app.bootstrap import Backend
from app.db.models import QueryType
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
from app.schemas.insights import TypeDiff
from app.services import jobs as job_service
from app.services.insights import build_diff

# Değişiklik türlerinin ekrandaki adları
NEW_LABEL = "New"
DROPPED_LABEL = "Dropped"
CHANGED_LABEL = "Changed"

# Değişim oklarının işaretleri
UP_ARROW = "▲"
DOWN_ARROW = "▼"


def job_option(job) -> str:
    """Açılır listede bir taramayı tanıtan metin."""
    keywords = ", ".join(keyword.keyword for keyword in job.keywords)
    return (
        f"#{job.id} · {country_label(job.geo)} · {TIMEFRAME_LABELS.get(job.timeframe, job.timeframe)} · "
        f"{format_datetime(job.created_at)} · {keywords}"
    )


def signed(value: int) -> str:
    """Farkı işaretli ve yönü belli olacak şekilde yazar (ör. ▲ +12)."""
    if value > 0:
        return f"{UP_ARROW} +{format_number(value)}"
    if value < 0:
        return f"{DOWN_ARROW} {format_number(value)}"
    return "0"


class CompareTab(ttk.Frame):
    """İki taramanın karşılaştırıldığı sekme."""

    def __init__(self, parent: tk.Widget, backend: Backend):
        super().__init__(parent, padding=PAD)
        self.backend = backend
        self.job_ids: dict[str, int] = {}
        self.rowconfigure(3, weight=1)
        self.columnconfigure(0, weight=1)

        ttk.Label(
            self,
            text="Only products that succeeded in both scans are compared. Queries are matched case-insensitively.",
            style="Hint.TLabel",
        ).grid(row=0, column=0, sticky=tk.W, pady=(0, SMALL_PAD))

        # Seçimler: eski tarama, yeni tarama, ürün ve tür
        form = ttk.Frame(self)
        form.grid(row=1, column=0, sticky="ew", pady=(0, SMALL_PAD))
        form.columnconfigure(1, weight=1)
        self.from_var = tk.StringVar()
        self.to_var = tk.StringVar()
        self.keyword_var = tk.StringVar()
        self.type_var = tk.StringVar(value=ALL_LABEL)

        ttk.Label(form, text="Older scan").grid(row=0, column=0, sticky=tk.W, padx=(0, SMALL_PAD))
        self.from_box = ttk.Combobox(form, textvariable=self.from_var, state="readonly")
        self.from_box.grid(row=0, column=1, columnspan=4, sticky="ew", pady=(0, SMALL_PAD))
        ttk.Label(form, text="Newer scan").grid(row=1, column=0, sticky=tk.W, padx=(0, SMALL_PAD))
        self.to_box = ttk.Combobox(form, textvariable=self.to_var, state="readonly")
        self.to_box.grid(row=1, column=1, columnspan=4, sticky="ew", pady=(0, SMALL_PAD))

        ttk.Label(form, text="Product (optional)").grid(row=2, column=0, sticky=tk.W, padx=(0, SMALL_PAD))
        ttk.Entry(form, textvariable=self.keyword_var, width=24).grid(row=2, column=1, sticky=tk.W)
        ttk.Label(form, text="Type").grid(row=2, column=2, sticky=tk.E, padx=SMALL_PAD)
        ttk.Combobox(
            form, textvariable=self.type_var, values=[ALL_LABEL, *TYPE_LABELS.values()], state="readonly", width=8
        ).grid(row=2, column=3, sticky=tk.W)
        ttk.Button(form, text="Compare", style="Accent.TButton", command=self.compare).grid(
            row=2, column=4, sticky=tk.E
        )
        # Form hazır

        # Uyarılar ve özet
        self.message_label = ttk.Label(self, text="", style="Warning.TLabel", wraplength=900)
        self.message_label.grid(row=2, column=0, sticky=tk.W)

        # Ağaç görünümlü sonuç tablosu (ilk kolon ağaç kolonudur)
        columns = [
            Column("query", "Query", 280, stretch=True),
            Column("old", "Old value", 90, tk.E),
            Column("new", "New value", 90, tk.E),
            Column("delta", "Change", 100, tk.E),
            Column("rank", "Rank", 90, tk.CENTER),
        ]
        frame, self.tree = make_table(self, columns, height=18)
        self.tree.configure(show="tree headings")
        self.tree.heading("#0", text="Product / type / change", anchor=tk.W)
        self.tree.column("#0", width=300, stretch=False)
        frame.grid(row=3, column=0, sticky="nsew", pady=(SMALL_PAD, 0))
        # Tablo hazır

    def on_show(self) -> None:
        """Sekme açıldığında karşılaştırılabilir tarama listesini yeniler."""
        with Session(self.backend.engine) as session:
            jobs = job_service.successful_jobs(session, self.backend.settings.MAX_LIST_ROWS)
            options = [job_option(job) for job in jobs]
            self.job_ids = {option: job.id for option, job in zip(options, jobs)}
        # Seçenekler hazır

        self.from_box.config(values=options)
        self.to_box.config(values=options)
        # Varsayılan: en yeni iki tarama (eskisi solda)
        if self.to_var.get() not in self.job_ids:
            self.to_var.set(options[0] if options else "")
        if self.from_var.get() not in self.job_ids:
            self.from_var.set(options[1] if len(options) > 1 else "")
        if len(options) < 2:
            self.message_label.config(text="At least two completed scans are needed to compare.")

    def compare(self) -> None:
        """Seçilen iki taramayı karşılaştırıp ağaca doldurur."""
        from_id = self.job_ids.get(self.from_var.get())
        to_id = self.job_ids.get(self.to_var.get())
        if from_id is None or to_id is None:
            messagebox.showinfo("Compare", "Select two scans first.", parent=self)
            return
        type_label = self.type_var.get()
        query_type = next((QueryType(key) for key, label in TYPE_LABELS.items() if label == type_label), None)
        keyword = self.keyword_var.get().strip() or None
        # Seçimler okundu

        try:
            with Session(self.backend.engine) as session:
                old_job, new_job = job_service.check_comparable(session, from_id, to_id)
                diff = build_diff(old_job, new_job, keyword, query_type)
        except ValueError as e:
            messagebox.showerror("Cannot compare", str(e), parent=self)
            return
        # Karşılaştırma yapıldı

        # Uyarılar ve yalnızca bir taramada olan ürünler
        messages = [f"Warning: {warning}" for warning in diff.warnings]
        if diff.only_in_from:
            messages.append(f"Only in older scan: {', '.join(diff.only_in_from)}")
        if diff.only_in_to:
            messages.append(f"Only in newer scan: {', '.join(diff.only_in_to)}")
        if not diff.keywords:
            messages.append("The two scans have no successful product in common.")
        self.message_label.config(text="\n".join(messages))
        # Mesajlar gösterildi

        self.tree.delete(*self.tree.get_children())
        for keyword_diff in diff.keywords:
            product = self.tree.insert("", tk.END, text=keyword_diff.keyword, open=True)
            for current_type, type_diff in ((QueryType.top, keyword_diff.top), (QueryType.rising, keyword_diff.rising)):
                if query_type not in (None, current_type):
                    continue
                self._insert_type(product, TYPE_LABELS[current_type.value], type_diff)
        # Ağaç dolduruldu

    def _insert_type(self, parent: str, type_label: str, type_diff: TypeDiff) -> None:
        """Bir ürünün tek bir türdeki (top/rising) değişikliklerini ağaca ekler."""
        summary = (
            f"{type_label}: {len(type_diff.new)} new, {len(type_diff.dropped)} dropped, "
            f"{len(type_diff.changed)} changed"
        )
        node = self.tree.insert(parent, tk.END, text=summary, open=True)
        # Tür düğümü eklendi

        for item in type_diff.new:
            self.tree.insert(node, tk.END, text=NEW_LABEL, values=(item.query, "", format_number(item.value), "", ""),
                             tags=("new",))
        for item in type_diff.dropped:
            self.tree.insert(node, tk.END, text=DROPPED_LABEL,
                             values=(item.query, format_number(item.value), "", "", ""), tags=("dropped",))
        for change in type_diff.changed:
            self.tree.insert(
                node,
                tk.END,
                text=CHANGED_LABEL,
                values=(change.query, format_number(change.old_value), format_number(change.new_value),
                        signed(change.delta), f"{change.old_rank} → {change.new_rank}"),
            )
        # Değişiklikler eklendi
