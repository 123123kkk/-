from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import queue
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import messagebox, ttk

from run_all_tasks import TASKS, TaskSpec, get_connected_devices, get_installed_packages


ROOT = Path(__file__).resolve().parent


@dataclass
class TaskRow:
    task: TaskSpec
    var: tk.BooleanVar
    checkbox: ttk.Checkbutton
    status_var: tk.StringVar


class TaskSelectorApp:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title("\u5168\u5e73\u53f0\u4efb\u52a1\u9009\u62e9\u5668")
        self.root.geometry("980x720")
        self.root.minsize(860, 620)

        self.log_queue: queue.Queue[str] = queue.Queue()
        self.worker: threading.Thread | None = None
        self.connected_device: str | None = None
        self.installed_packages: set[str] = set()
        self.rows: list[TaskRow] = []

        self.device_var = tk.StringVar(value="\u6b63\u5728\u68c0\u67e5\u8bbe\u5907...")
        self.summary_var = tk.StringVar(value="\u8bf7\u9009\u62e9\u8981\u8fd0\u884c\u7684\u4efb\u52a1\u3002")

        self._build_ui()
        self.refresh_device_status()
        self._poll_log_queue()

    def _build_ui(self) -> None:
        self.root.columnconfigure(0, weight=1)
        self.root.rowconfigure(1, weight=1)

        top_bar = ttk.Frame(self.root, padding=12)
        top_bar.grid(row=0, column=0, sticky="ew")
        top_bar.columnconfigure(1, weight=1)

        ttk.Label(top_bar, text="\u8bbe\u5907\u72b6\u6001:").grid(row=0, column=0, sticky="w")
        ttk.Label(top_bar, textvariable=self.device_var).grid(row=0, column=1, sticky="w", padx=(8, 12))
        ttk.Button(top_bar, text="\u5237\u65b0\u8bbe\u5907", command=self.refresh_device_status).grid(row=0, column=2, sticky="e")

        content = ttk.Panedwindow(self.root, orient=tk.HORIZONTAL)
        content.grid(row=1, column=0, sticky="nsew", padx=12, pady=(0, 12))

        left_panel = ttk.Frame(content, padding=12)
        left_panel.columnconfigure(0, weight=1)
        content.add(left_panel, weight=1)

        ttk.Label(left_panel, text="\u4efb\u52a1\u5217\u8868").grid(row=0, column=0, sticky="w")

        task_frame = ttk.Frame(left_panel)
        task_frame.grid(row=1, column=0, sticky="nsew", pady=(10, 10))
        left_panel.rowconfigure(1, weight=1)
        task_frame.columnconfigure(0, weight=1)

        for index, task in enumerate(TASKS):
            row_frame = ttk.Frame(task_frame)
            row_frame.grid(row=index, column=0, sticky="ew", pady=4)
            row_frame.columnconfigure(1, weight=1)

            var = tk.BooleanVar(value=True)
            status_var = tk.StringVar(value="")
            checkbox = ttk.Checkbutton(
                row_frame,
                text=task.script_name,
                variable=var,
                command=self._update_task_statuses,
            )
            checkbox.grid(row=0, column=0, sticky="w")
            ttk.Label(row_frame, textvariable=status_var, foreground="#666666").grid(row=0, column=1, sticky="e")

            self.rows.append(TaskRow(task=task, var=var, checkbox=checkbox, status_var=status_var))

        button_bar = ttk.Frame(left_panel)
        button_bar.grid(row=2, column=0, sticky="ew")
        button_bar.columnconfigure(3, weight=1)
        ttk.Button(button_bar, text="\u5168\u9009", command=self.select_all).grid(row=0, column=0, padx=(0, 8))
        ttk.Button(button_bar, text="\u6e05\u7a7a", command=self.clear_all).grid(row=0, column=1, padx=(0, 8))
        ttk.Button(button_bar, text="\u4ec5\u5df2\u5b89\u88c5", command=self.select_installed_only).grid(row=0, column=2)

        right_panel = ttk.Frame(content, padding=12)
        right_panel.columnconfigure(0, weight=1)
        right_panel.rowconfigure(1, weight=1)
        content.add(right_panel, weight=2)

        ttk.Label(right_panel, text="\u8fd0\u884c\u65e5\u5fd7").grid(row=0, column=0, sticky="w")
        self.log_text = tk.Text(right_panel, wrap="word", font=("Consolas", 10))
        self.log_text.grid(row=1, column=0, sticky="nsew", pady=(10, 0))
        self.log_text.configure(state="disabled")

        bottom_bar = ttk.Frame(self.root, padding=(12, 0, 12, 12))
        bottom_bar.grid(row=2, column=0, sticky="ew")
        bottom_bar.columnconfigure(0, weight=1)

        ttk.Label(bottom_bar, textvariable=self.summary_var).grid(row=0, column=0, sticky="w")
        self.run_button = ttk.Button(bottom_bar, text="\u5f00\u59cb\u8fd0\u884c\u6240\u9009\u4efb\u52a1", command=self.start_selected_tasks)
        self.run_button.grid(row=0, column=1, padx=(12, 8))
        ttk.Button(bottom_bar, text="\u9000\u51fa", command=self.root.destroy).grid(row=0, column=2)

    def append_log(self, message: str) -> None:
        self.log_queue.put(message.rstrip("\n"))

    def _stream_reader(self, stream, prefix: str = "") -> None:
        try:
            for line in iter(stream.readline, ""):
                if not line:
                    break
                self.append_log(prefix + line.rstrip("\n"))
        finally:
            try:
                stream.close()
            except Exception:
                pass

    def _poll_log_queue(self) -> None:
        while True:
            try:
                line = self.log_queue.get_nowait()
            except queue.Empty:
                break

            self.log_text.configure(state="normal")
            self.log_text.insert("end", line + "\n")
            self.log_text.see("end")
            self.log_text.configure(state="disabled")

        self.root.after(100, self._poll_log_queue)

    def refresh_device_status(self) -> None:
        devices = get_connected_devices()
        if devices:
            self.connected_device = devices[0]
            self.installed_packages = get_installed_packages(self.connected_device)
            self.device_var.set(f"\u5df2\u8fde\u63a5: {self.connected_device}")
            self.append_log(f"\u68c0\u6d4b\u5230\u8bbe\u5907: {self.connected_device}")
        else:
            self.connected_device = None
            self.installed_packages = set()
            self.device_var.set("\u672a\u8fde\u63a5\u8bbe\u5907")
            self.append_log("\u672a\u68c0\u6d4b\u5230\u5df2\u8fde\u63a5\u8bbe\u5907\uff0c\u4efb\u52a1\u4ecd\u53ef\u9009\u62e9\uff0c\u5b9e\u9645\u6267\u884c\u65f6\u7531\u811a\u672c\u81ea\u884c\u5224\u65ad\u3002")

        self._update_task_statuses()

    def _update_task_statuses(self) -> None:
        selected_count = 0
        for row in self.rows:
            task = row.task
            if row.var.get():
                selected_count += 1

            if self.installed_packages and task.required_app:
                if task.required_app in self.installed_packages:
                    row.status_var.set(f"\u5df2\u5b89\u88c5 {task.app_label}")
                else:
                    row.status_var.set(f"\u672a\u5b89\u88c5 {task.app_label}\uff0c\u8fd0\u884c\u65f6\u4f1a\u8df3\u8fc7")
            elif task.app_label:
                row.status_var.set(f"\u9700\u8981 {task.app_label}")
            else:
                row.status_var.set("")

        self.summary_var.set(f"\u5f53\u524d\u5df2\u9009\u62e9 {selected_count} \u4e2a\u4efb\u52a1\u3002")

    def select_all(self) -> None:
        for row in self.rows:
            row.var.set(True)
        self._update_task_statuses()

    def clear_all(self) -> None:
        for row in self.rows:
            row.var.set(False)
        self._update_task_statuses()

    def select_installed_only(self) -> None:
        if not self.installed_packages:
            messagebox.showinfo("\u63d0\u793a", "\u5f53\u524d\u8fd8\u6ca1\u6709\u68c0\u6d4b\u5230\u5df2\u8fde\u63a5\u8bbe\u5907\uff0c\u5148\u8fde\u4e0a\u624b\u673a\u518d\u7528\u8fd9\u4e2a\u6309\u94ae\u4f1a\u66f4\u51c6\u786e\u3002")
            return

        for row in self.rows:
            task = row.task
            row.var.set(not task.required_app or task.required_app in self.installed_packages)
        self._update_task_statuses()

    def start_selected_tasks(self) -> None:
        if self.worker and self.worker.is_alive():
            messagebox.showinfo("\u6b63\u5728\u8fd0\u884c", "\u5f53\u524d\u8fd8\u6709\u4efb\u52a1\u5728\u6267\u884c\uff0c\u8bf7\u7b49\u8fd9\u4e00\u8f6e\u7ed3\u675f\u3002")
            return

        selected_tasks = [row.task for row in self.rows if row.var.get()]
        if not selected_tasks:
            messagebox.showwarning("\u672a\u9009\u62e9\u4efb\u52a1", "\u8bf7\u5148\u52fe\u9009\u81f3\u5c11\u4e00\u4e2a\u4efb\u52a1\u3002")
            return

        self.run_button.configure(state="disabled")
        self.append_log("")
        self.append_log("==== \u5f00\u59cb\u8fd0\u884c\u6240\u9009\u4efb\u52a1 ====")

        self.worker = threading.Thread(target=self._run_tasks_worker, args=(selected_tasks,), daemon=True)
        self.worker.start()

    def _run_tasks_worker(self, selected_tasks: list[TaskSpec]) -> None:
        failed = False
        skipped = 0
        succeeded = 0

        for task in selected_tasks:
            script_path = ROOT / task.script_name
            self.append_log("")
            self.append_log(f"==== \u5f00\u59cb\u6267\u884c: {task.script_name} ====")

            if not script_path.exists():
                failed = True
                self.append_log(f"[\u7f3a\u5931] \u6587\u4ef6\u4e0d\u5b58\u5728: {script_path}")
                continue

            if self.installed_packages and task.required_app and task.required_app not in self.installed_packages:
                skipped += 1
                self.append_log(f"[\u8df3\u8fc7] \u672a\u5b89\u88c5 {task.app_label}: {task.script_name}")
                continue

            process = subprocess.Popen(
                [sys.executable, str(script_path)],
                cwd=ROOT,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                bufsize=1,
                universal_newlines=True,
                encoding="utf-8",
                errors="replace",
            )

            stdout_thread = threading.Thread(target=self._stream_reader, args=(process.stdout, ""), daemon=True)
            stderr_thread = threading.Thread(target=self._stream_reader, args=(process.stderr, "[stderr] "), daemon=True)
            stdout_thread.start()
            stderr_thread.start()
            return_code = process.wait()
            stdout_thread.join(timeout=2)
            stderr_thread.join(timeout=2)

            if return_code == 0:
                succeeded += 1
                self.append_log(f"==== \u6267\u884c\u5b8c\u6210: {task.script_name} ====")
            else:
                failed = True
                self.append_log(f"==== \u6267\u884c\u5931\u8d25: {task.script_name}, exit={return_code} ====")

        self.append_log("")
        fail_status = "\u6709" if failed else "\u65e0"
        self.append_log(f"==== \u8fd0\u884c\u7ed3\u675f: \u6210\u529f {succeeded}\uff0c\u8df3\u8fc7 {skipped}\uff0c\u5931\u8d25 {fail_status} ====")
        self.root.after(0, self._on_run_finished, failed, succeeded, skipped)

    def _on_run_finished(self, failed: bool, succeeded: int, skipped: int) -> None:
        self.run_button.configure(state="normal")
        self._update_task_statuses()
        if failed:
            messagebox.showwarning(
                "\u4efb\u52a1\u5b8c\u6210",
                f"\u672c\u8f6e\u8fd0\u884c\u7ed3\u675f\u3002\u6210\u529f {succeeded} \u4e2a\uff0c\u8df3\u8fc7 {skipped} \u4e2a\uff0c\u5b58\u5728\u5931\u8d25\u4efb\u52a1\u3002",
            )
        else:
            messagebox.showinfo(
                "\u4efb\u52a1\u5b8c\u6210",
                f"\u672c\u8f6e\u8fd0\u884c\u7ed3\u675f\u3002\u6210\u529f {succeeded} \u4e2a\uff0c\u8df3\u8fc7 {skipped} \u4e2a\uff0c\u6ca1\u6709\u5931\u8d25\u4efb\u52a1\u3002",
            )


def main() -> int:
    root = tk.Tk()
    style = ttk.Style(root)
    try:
        style.theme_use("vista")
    except tk.TclError:
        pass

    TaskSelectorApp(root)
    root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
