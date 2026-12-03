from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from PIL import ImageTk
from pypdfium2 import PdfiumError

from .core import inspect_pdf, parse_threshold, render_preview


def launch():
    try:
        from tkinterdnd2 import DND_FILES, TkinterDnD
    except ImportError:
        DND_FILES = None

    root = TkinterDnD.Tk() if DND_FILES else tk.Tk()
    Window(root, DND_FILES)
    root.mainloop()


class Window:
    def __init__(self, root, drop_type=None):
        self.root = root
        self.path = None
        self.future = None
        self.worker = ThreadPoolExecutor(max_workers=1)
        self.report = None
        self.photo = None
        self.rows = {}
        self.threshold = tk.StringVar(root, "300")
        self.filename = tk.StringVar(root, "未选择 PDF")
        self.status = tk.StringVar(root, "等待检查")
        self.detail = tk.StringVar(root)
        self.show_all = tk.BooleanVar(root)

        root.title("FigPreflight · 投稿图件检查")
        root.geometry("950x530")
        root.minsize(790, 420)
        root.protocol("WM_DELETE_WINDOW", self.close)

        body = ttk.Frame(root, padding=16)
        body.pack(fill="both", expand=True)
        body.columnconfigure(0, weight=3)
        body.columnconfigure(1, weight=2)
        body.rowconfigure(2, weight=1)

        toolbar = ttk.Frame(body)
        toolbar.grid(row=0, column=0, columnspan=2, sticky="ew")
        self.open_button = ttk.Button(toolbar, text="打开 PDF…", command=self.open_pdf)
        self.open_button.pack(side="left")
        ttk.Label(toolbar, text="最低 PPI").pack(side="left", padx=(16, 6))
        field = ttk.Entry(toolbar, textvariable=self.threshold, width=7)
        field.pack(side="left")
        field.bind("<Return>", lambda _event: self.scan())
        self.scan_button = ttk.Button(toolbar, text="检查", command=self.scan, state="disabled")
        self.scan_button.pack(side="left", padx=(8, 14))
        ttk.Checkbutton(
            toolbar, text="显示全部位图", variable=self.show_all, command=self.populate
        ).pack(side="left")

        ttk.Label(body, textvariable=self.filename).grid(
            row=1, column=0, columnspan=2, sticky="ew", pady=(12, 8)
        )
        table = ttk.Frame(body)
        table.grid(row=2, column=0, sticky="nsew")
        table.columnconfigure(0, weight=1)
        table.rowconfigure(0, weight=1)
        self.tree = ttk.Treeview(table, columns=("page", "index", "ppi", "pixels", "status"), show="headings")
        for key, title, width in (
            ("page", "页", 42), ("index", "图", 42),
            ("ppi", "横 × 纵 PPI", 116), ("pixels", "像素尺寸", 110), ("status", "状态", 70),
        ):
            self.tree.heading(key, text=title)
            self.tree.column(key, width=width, minwidth=width, anchor="center", stretch=key in ("ppi", "pixels"))
        self.tree.grid(row=0, column=0, sticky="nsew")
        scroll = ttk.Scrollbar(table, orient="vertical", command=self.tree.yview)
        scroll.grid(row=0, column=1, sticky="ns")
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.bind("<<TreeviewSelect>>", self.select_preview)
        self.tree.tag_configure("low", foreground="#9a3519")

        preview = ttk.Frame(body, padding=(16, 0, 0, 0))
        preview.grid(row=2, column=1, sticky="nsew")
        ttk.Label(preview, text="页面局部预览").pack(anchor="w")
        self.preview = ttk.Label(preview, anchor="center")
        self.preview.pack(fill="both", expand=True)
        ttk.Label(preview, textvariable=self.detail, wraplength=265, justify="left").pack(
            anchor="w", pady=(4, 0)
        )
        ttk.Label(body, textvariable=self.status).grid(
            row=3, column=0, columnspan=2, sticky="ew", pady=(10, 0)
        )

        if drop_type:
            for target in (root, self.tree, self.preview):
                target.drop_target_register(drop_type)
                target.dnd_bind("<<Drop>>", self.drop_pdf)

    def open_pdf(self):
        filename = filedialog.askopenfilename(parent=self.root, filetypes=[("PDF", "*.pdf")])
        if filename:
            self.load(Path(filename))

    def drop_pdf(self, event):
        paths = self.root.tk.splitlist(event.data)
        if len(paths) == 1:
            self.load(Path(paths[0]))
        else:
            messagebox.showinfo("FigPreflight", "请一次拖入一份 PDF。", parent=self.root)

    def load(self, path):
        if self.future is not None:
            return
        if path.suffix.lower() != ".pdf" or not path.is_file():
            messagebox.showerror("FigPreflight", "请选择一个 PDF 文件。", parent=self.root)
            return
        self.path = path
        self.filename.set(path.name)
        self.report = None
        self.populate()
        self.scan_button.state(["!disabled"])
        self.scan()

    def scan(self):
        if self.path is None or self.future is not None:
            return
        try:
            threshold = parse_threshold(self.threshold.get())
        except ValueError:
            self.status.set("请输入大于 0 的有限 PPI 阈值。")
            return

        self.report = None
        self.populate()
        self.status.set("正在检查…")
        self.open_button.state(["disabled"])
        self.scan_button.state(["disabled"])
        self.future = self.worker.submit(inspect_pdf, self.path, threshold)
        self.root.after(60, self.finish_scan)

    def finish_scan(self):
        if not self.future.done():
            self.root.after(60, self.finish_scan)
            return
        try:
            self.report = self.future.result()
        except (OSError, PdfiumError, ValueError) as error:
            self.status.set("检查失败")
            messagebox.showerror("无法检查 PDF", str(error), parent=self.root)
        finally:
            self.future = None
            self.open_button.state(["!disabled"])
            self.scan_button.state(["!disabled"])
        if self.report:
            self.populate()
            report = self.report
            self.status.set(
                f"{report.pages} 页 · {len(report.images)} 处位图 · "
                f"{len(report.warnings)} 处低于 {report.threshold:g} PPI"
                if report.images else f"{report.pages} 页 · 未检测到位图；未检查矢量内容"
            )

    def populate(self):
        self.tree.delete(*self.tree.get_children())
        self.rows.clear()
        self.photo = None
        self.preview.configure(image="")
        self.detail.set("")
        if self.report is None:
            return
        items = self.report.images if self.show_all.get() else self.report.warnings
        for item in items:
            x, y = item.ppi
            low = min(x, y) < self.report.threshold
            width, height = item.pixels
            key = self.tree.insert(
                "", "end", tags=("low",) if low else (),
                values=(item.page, item.index, f"{x:.1f} × {y:.1f}", f"{width} × {height}",
                        "低于阈值" if low else "达到阈值"),
            )
            self.rows[key] = item
        if self.rows:
            first = next(iter(self.rows))
            self.tree.selection_set(first)
            self.tree.focus(first)

    def select_preview(self, _event=None):
        selected = self.tree.selection()
        if not selected or selected[0] not in self.rows:
            return
        image = self.rows[selected[0]]
        w, h = image.needed_pixels(self.report.threshold)
        self.detail.set(f"按当前版面达到阈值，至少需要 {w} × {h} 像素。")
        try:
            crop = render_preview(self.path, image, (min(320, max(245, self.preview.winfo_width())), 265))
        except (OSError, PdfiumError, ValueError):
            self.photo = None
            self.preview.configure(image="")
            self.detail.set(f"{self.detail.get()}\n无法生成局部预览。")
            return
        self.photo = ImageTk.PhotoImage(crop, master=self.root)
        self.preview.configure(image=self.photo)

    def close(self):
        self.worker.shutdown(wait=False, cancel_futures=True)
        self.root.destroy()
