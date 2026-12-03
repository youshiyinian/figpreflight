"""Tk desktop entry point for managing a manuscript's local history."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from itertools import islice
from pathlib import Path
import subprocess
import sys
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk

from .history import HistoryError, Project
from .paper import describe_changes, preflight


def launch():
    root = tk.Tk()
    ManuscriptWindow(root)
    root.mainloop()


class ManuscriptWindow:
    def __init__(self, root):
        self.root = root
        self.project = None
        self.versions = []
        self.worker = ThreadPoolExecutor(max_workers=1)
        self.job = None
        self.buttons = []
        root.title("FigPreflight · 论文版本管理")
        root.geometry("1050x660")
        root.minsize(800, 520)
        root.protocol("WM_DELETE_WINDOW", self.close)
        shell = ttk.Frame(root, padding=12)
        shell.pack(fill="both", expand=True)
        self.add_button(shell, "打开论文文件夹", self.open).pack(anchor="w")
        self.location = tk.StringVar(value="选择一个专门存放论文、图和参考文献的文件夹。")
        ttk.Label(shell, textvariable=self.location).pack(fill="x", pady=(7, 10))
        bar = ttk.Frame(shell)
        bar.pack(fill="x", pady=(0, 8))
        for text, fn in (
            ("保存版本", self.save), ("看未保存修改", self.status),
            ("比较所选两版", self.compare), ("添加里程碑", self.tag),
            ("恢复到新目录", self.restore),
        ):
            self.add_button(bar, text, fn, needs_project=True).pack(side="left", padx=(0, 4))
        actions = ttk.Frame(shell)
        actions.pack(fill="x", pady=(0, 8))
        for title, fn in (("导出投稿 ZIP", self.export), ("检查版本中的 PDF", self.check), ("备份历史", self.backup)):
            self.add_button(actions, title, fn, needs_project=True).pack(side="left", padx=(0, 4))
        self.add_button(actions, "检查普通 PDF", self.open_pdf).pack(side="right")
        pane = ttk.Panedwindow(shell, orient="vertical")
        pane.pack(fill="both", expand=True)
        table = ttk.Frame(pane)
        pane.add(table, weight=1)
        self.tree = ttk.Treeview(table, columns=("id", "date", "message", "tags"),
                                 show="headings", selectmode="extended", height=8)
        widths = (110, 150, 400, 180)
        for col, title, width in zip(("id", "date", "message", "tags"),
                                     ("版本", "本地时间", "修改说明", "里程碑"), widths):
            self.tree.heading(col, text=title)
            self.tree.column(col, width=width, stretch=col in {"message", "tags"})
        self.tree.pack(side="left", fill="both", expand=True)
        table_scroll = ttk.Scrollbar(table, command=self.tree.yview)
        self.tree.configure(yscrollcommand=table_scroll.set)
        table_scroll.pack(side="right", fill="y")
        results = ttk.Frame(pane)
        pane.add(results, weight=2)
        self.output = tk.Text(results, wrap="none", state="disabled", height=13)
        self.output.tag_configure("added", foreground="#167747")
        self.output.tag_configure("removed", foreground="#aa2727")
        sy = ttk.Scrollbar(results, command=self.output.yview)
        sx = ttk.Scrollbar(results, command=self.output.xview, orient="horizontal")
        self.output.configure(yscrollcommand=sy.set, xscrollcommand=sx.set)
        self.output.grid(row=0, column=0, sticky="nsew")
        sy.grid(row=0, column=1, sticky="ns")
        sx.grid(row=1, column=0, sticky="ew")
        results.columnconfigure(0, weight=1)
        results.rowconfigure(0, weight=1)
        self.footer = tk.StringVar(value="只在本机保存，不上传。")
        ttk.Label(shell, textvariable=self.footer).pack(fill="x", pady=(8, 0))
        self.enable()

    def add_button(self, box, text, fn, needs_project=False):
        button = ttk.Button(box, text=text, command=fn)
        self.buttons.append((button, needs_project))
        return button

    def enable(self):
        for button, needs_project in self.buttons:
            disabled = self.job is not None or (needs_project and self.project is None)
            button.state(["disabled" if disabled else "!disabled"])

    def perform(self, work, done):
        if self.job is not None:
            return
        self.footer.set("处理中…")
        self.job = self.worker.submit(work)
        self.enable()
        self.root.after(50, self.poll, done)

    def poll(self, done):
        if not self.job.done():
            self.root.after(50, self.poll, done)
            return
        job, self.job = self.job, None
        self.enable()
        try:
            result = job.result()
        except Exception as error:
            self.footer.set("操作未完成。")
            messagebox.showerror("无法完成操作", str(error), parent=self.root)
        else:
            done(result)
            self.footer.set("操作完成。")

    def show(self, lines):
        self.output.configure(state="normal")
        self.output.delete("1.0", "end")
        for line in lines:
            tag = "added" if line.startswith("+") else "removed" if line.startswith("-") else ""
            self.output.insert("end", line + "\n", (tag,) if tag else ())
        self.output.configure(state="disabled")

    def set_history(self, rows):
        self.versions = rows
        for item in self.tree.get_children():
            self.tree.delete(item)
        for v in rows:
            date = datetime.fromisoformat(v["date"]).astimezone().strftime("%Y-%m-%d %H:%M:%S")
            self.tree.insert("", "end", iid=v["id"], values=(v["id"][:12], date, v["message"], v["tags"] or ""))
        if rows:
            self.tree.selection_set(rows[0]["id"])

    def open(self):
        folder = filedialog.askdirectory(parent=self.root, mustexist=True)
        if not folder:
            return
        try:
            project = Project.find(folder)
        except HistoryError:
            if not messagebox.askyesno("初始化论文历史", "在这个文件夹建立本地版本历史？", parent=self.root):
                return
            self.perform(lambda: self.new_project(folder), self.opened)
        else:
            self.perform(lambda: (project, project.log()), self.opened)

    @staticmethod
    def new_project(folder):
        project = Project.init(folder)
        return project, project.log()

    def opened(self, result):
        self.project, rows = result
        self.location.set(str(self.project.root))
        self.set_history(rows)
        self.show(["选中两个版本可对比。未选两个版本时，可用「看未保存修改」对比当前文件。"] if rows else
                  ["还没有版本。请点「保存版本」，为第一版写一条修改说明。"])
        self.enable()

    def save(self):
        note = simpledialog.askstring("保存版本", "这次修改了什么？", parent=self.root)
        if note:
            def work():
                version = self.project.save(note)
                return version, self.project.log()
            def done(result):
                version, rows = result
                self.set_history(rows)
                self.show([f"已保存版本 {version[:12]}。"])
            self.perform(work, done)

    def status(self):
        if not self.versions:
            self.show(["请先保存第一个版本。"])
            return
        self.changes("latest", "work")

    def compare(self):
        selected = set(self.tree.selection())
        order = [v["id"] for v in reversed(self.versions) if v["id"] in selected]
        if len(order) != 2:
            messagebox.showinfo("比较版本", "用 Ctrl 或 Shift 选中两个版本。", parent=self.root)
            return
        self.changes(*order)

    def changes(self, before, after):
        def work():
            lines = list(islice(describe_changes(self.project, before, after, True, short_labels=True), 3001))
            if len(lines) > 3000:
                return lines[:3000] + ["预览只显示前 3000 行，完整差异可用命令行查看。"]
            return lines or ["没有改动。"]
        self.perform(work, self.show)

    def selected(self):
        refs = self.tree.selection()
        if len(refs) != 1:
            messagebox.showinfo("选择版本", "请只选中一个版本。", parent=self.root)
            return None
        return refs[0]

    def tag(self):
        version = self.selected()
        if version:
            name = simpledialog.askstring("添加里程碑", "里程碑名称，例如 submission-v1", parent=self.root)
            if name:
                def work():
                    self.project.tag(name, version)
                    return self.project.log()
                self.perform(work, self.set_history)

    def restore(self):
        version = self.selected()
        if not version:
            return
        parent = filedialog.askdirectory(parent=self.root, mustexist=True, title="选择新目录的上级文件夹")
        if not parent:
            return
        base = f"{self.project.root.name}-{version[:8]}"
        name = simpledialog.askstring("恢复到新目录", "新文件夹名称（不会覆盖已有文件）：",
                                      initialvalue=base, parent=self.root)
        if name:
            if name in (".", "..") or any(c in name for c in "/\\:"):
                messagebox.showerror("无效名称", "请输入单个文件夹名称。", parent=self.root)
                return
            self.perform(lambda: self.project.restore(version, Path(parent) / name),
                         lambda path: self.show([f"版本已恢复到：{path}", "原论文目录未修改。"]))

    def check(self):
        version = self.selected()
        if version:
            self.perform(lambda: [n for n in self.project.files(version) if n.lower().endswith(".pdf")],
                         lambda names: self.choose_pdf(version, names))

    def choose_pdf(self, version, names):
        if not names:
            self.show(["这个版本没有 PDF；把导出的 PDF 放进论文目录，再保存一个新版本。"])
            return
        window = tk.Toplevel(self.root)
        window.title("检查历史版本中的 PDF")
        window.transient(self.root)
        window.grab_set()
        menu = ttk.Combobox(window, state="readonly", values=names, width=58)
        menu.current(0)
        menu.pack(padx=12, pady=(12, 4))
        row = ttk.Frame(window)
        row.pack(pady=8)
        ttk.Label(row, text="最低 PPI：").pack(side="left")
        field = ttk.Entry(row, width=9)
        field.insert(0, "300")
        field.pack(side="left")

        def submit():
            from .core import parse_threshold
            try:
                threshold = parse_threshold(field.get())
            except ValueError:
                messagebox.showerror("无效阈值", "请输入大于 0 的有限数字。", parent=window)
                return
            name = menu.get()
            window.destroy()
            self.perform(lambda: preflight(self.project, version, name, threshold),
                         lambda report: self.show_pdf(name, report))
        ttk.Button(row, text="检查", command=submit).pack(side="left", padx=6)

    def show_pdf(self, name, report):
        lines = [f"{name} · {report.pages} 页 · {len(report.images)} 处位图 · "
                 f"{len(report.warnings)} 处低于 {report.threshold:g} PPI"]
        if not report.images:
            lines.append("未检测到位图；没有检查矢量内容。")
        for img in report.warnings:
            x, y = img.ppi
            w, h = img.needed_pixels(report.threshold)
            lines.append(f"第 {img.page} 页，位图 {img.index}：{x:.1f} × {y:.1f} PPI；"
                         f"按当前版面至少需要 {w} × {h} 像素。")
        self.show(lines)

    def export(self):
        version = self.selected()
        if version:
            self.perform(lambda: self.project.files(version), lambda names: self.choose_bundle(version, names))

    def choose_bundle(self, version, names):
        if not names:
            self.show(["这个历史版本没有可以导出的文件。"])
            return
        window = tk.Toplevel(self.root)
        window.title("导出投稿 ZIP · " + version[:12])
        window.transient(self.root)
        window.grab_set()
        box = ttk.Frame(window, padding=12)
        box.pack(fill="both", expand=True)
        ttk.Label(box, text="用 Ctrl 或 Shift 选择要提交的文件。ZIP 不包含历史记录。",
                  wraplength=510).pack(anchor="w", pady=(0, 8))
        area = ttk.Frame(box)
        area.pack(fill="both", expand=True)
        items = tk.Listbox(area, selectmode="extended", exportselection=False, width=66, height=14)
        vertical = ttk.Scrollbar(area, command=items.yview)
        horizontal = ttk.Scrollbar(area, orient="horizontal", command=items.xview)
        items.configure(yscrollcommand=vertical.set, xscrollcommand=horizontal.set)
        items.grid(row=0, column=0, sticky="nsew")
        vertical.grid(row=0, column=1, sticky="ns")
        horizontal.grid(row=1, column=0, sticky="ew")
        area.columnconfigure(0, weight=1)
        area.rowconfigure(0, weight=1)
        for name in names:
            items.insert("end", name)
        row = ttk.Frame(box)
        row.pack(fill="x", pady=(8, 0))
        count = tk.StringVar(value="已选 0 项")
        ttk.Label(row, textvariable=count).pack(side="left", padx=(0, 8))

        def recount(*_):
            size = len(items.curselection())
            count.set(f"已选 {size} / {len(names)} 项")
            submit_button.state(["!disabled" if size else "disabled"])

        def mark_all():
            items.selection_set(0, "end")
            recount()

        def clear():
            items.selection_clear(0, "end")
            recount()

        def submit():
            chosen = tuple(names[i] for i in items.curselection())
            if not chosen:
                return
            path = filedialog.asksaveasfilename(
                parent=window, defaultextension=".zip", initialdir=self.project.root.parent,
                initialfile=f"{self.project.root.name}-{version[:8]}.zip",
                filetypes=[("ZIP", "*.zip")])
            if path:
                window.destroy()
                self.perform(lambda: self.project.export_zip(version, path, chosen),
                             lambda result: self.show([f"已导出 {len(chosen)} 个文件：{result}", "稿件和历史未修改。"]))

        ttk.Button(row, text="全选", command=mark_all).pack(side="left")
        ttk.Button(row, text="清空", command=clear).pack(side="left", padx=4)
        submit_button = ttk.Button(row, text="导出所选文件", command=submit)
        submit_button.pack(side="right")
        items.bind("<<ListboxSelect>>", recount)
        recount()
        items.focus_set()

    def backup(self):
        path = filedialog.asksaveasfilename(parent=self.root, defaultextension=".sqlite3",
                                            initialfile="figpreflight-history.sqlite3")
        if path:
            self.perform(lambda: self.project.backup(path), lambda result: self.show([f"历史已备份到：{result}"]))

    def open_pdf(self):
        try:
            subprocess.Popen([sys.executable, "-m", "figpreflight", "pdf-gui"])
        except OSError as error:
            messagebox.showerror("无法打开 PDF 检查", str(error), parent=self.root)

    def close(self):
        if self.job is not None:
            messagebox.showinfo("正在处理", "请等待当前操作结束后关闭。", parent=self.root)
            return
        self.worker.shutdown(wait=False, cancel_futures=True)
        self.root.destroy()
