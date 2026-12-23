import os
import sys
import threading
import queue
import subprocess
from pathlib import Path
from email.utils import parseaddr
import tkinter as tk
from tkinter import messagebox, ttk


PROJECT_ROOT = Path(__file__).resolve().parent


def _project_python(project_root=PROJECT_ROOT, current_executable=None):
    current_executable = Path(current_executable or sys.executable)
    for environment in (".venv", "venv"):
        candidate = project_root / environment / "Scripts" / "python.exe"
        if candidate.is_file():
            return str(candidate)

    if current_executable.name.lower() == "pythonw.exe":
        console_python = current_executable.with_name("python.exe")
        if console_python.is_file():
            return str(console_python)
    return str(current_executable)


def _parse_targets(text):
    usernames = []
    emails = []
    for line in text.splitlines():
        target = line.strip()
        if not target:
            continue
        if "@" in target and parseaddr(target)[1] == target:
            emails.append(target)
        else:
            usernames.append(target)
    return usernames, emails


def _build_command(
    usernames,
    emails=(),
    *,
    options=(),
    project_root=PROJECT_ROOT,
    python_executable=None,
):
    executable = python_executable or _project_python(project_root)
    command = [executable, "-u", str(project_root / "blackbird.py")]
    if usernames:
        command.extend((f"--username={usernames[0]}", *usernames[1:]))
    if emails:
        command.extend((f"--email={emails[0]}", *emails[1:]))
    command.extend(options)
    return command


def _build_environment():
    environment = os.environ.copy()
    environment["BLACKBIRD_LOG_PATH"] = os.devnull
    environment["PYTHONUTF8"] = "1"
    environment["PYTHONIOENCODING"] = "utf-8"
    environment["PYTHONUNBUFFERED"] = "1"
    return environment


class BlackbirdGui:
    def __init__(self, root):
        self.root = root
        self.output_queue = queue.Queue()
        self.process = None
        self.stop_requested = threading.Event()
        self.running = False
        self.output_line_count = 0

        root.title("Blackbird - Username search")
        root.geometry("980x820")
        root.minsize(800, 700)
        self._apply_dark_theme()

        frame = ttk.Frame(root, padding=20)
        frame.grid(row=0, column=0, sticky="nsew")
        root.columnconfigure(0, weight=1)
        root.rowconfigure(0, weight=1)
        frame.columnconfigure(0, weight=1)
        frame.rowconfigure(4, weight=1)

        header = ttk.Frame(frame, style="HeaderCard.TFrame", padding=(16, 13))
        header.grid(row=0, column=0, sticky="ew", pady=(0, 16))
        header.columnconfigure(0, weight=1)
        ttk.Label(header, text="BLACKBIRD", style="Brand.TLabel").grid(
            row=0, column=0, sticky="w"
        )
        ttk.Label(
            header,
            text="AUTHORIZED ACCOUNT LOOKUP  /  LOCAL DESKTOP",
            style="Subtitle.TLabel",
        ).grid(row=1, column=0, sticky="w", pady=(2, 0))
        ttk.Label(header, text="BB  /  01", style="BrandMark.TLabel").grid(
            row=0, column=1, rowspan=2, sticky="e", padx=(12, 0)
        )

        targets_card = ttk.LabelFrame(frame, text="  01  /  ЦЕЛИ ПОИСКА  ", padding=12)
        targets_card.grid(row=1, column=0, sticky="ew", pady=(0, 10))
        targets_card.columnconfigure(0, weight=1)
        ttk.Label(
            targets_card,
            text="Введите username или email — можно смешивать, по одному значению на строку.",
            style="Hint.TLabel",
        ).grid(row=0, column=0, sticky="w", pady=(0, 8))

        query_frame = ttk.Frame(targets_card, style="InputCard.TFrame", padding=1)
        query_frame.grid(row=1, column=0, sticky="ew")
        query_frame.columnconfigure(0, weight=1)
        self.targets = tk.Text(
            query_frame,
            height=3,
            wrap="word",
            background="#101719",
            foreground="#57FFAA",
            insertbackground="#57FFAA",
            selectbackground="#14734D",
            selectforeground="#FFFFFF",
            highlightthickness=0,
            relief="flat",
            padx=9,
            pady=8,
            font=("Consolas", 11),
        )
        target_scrollbar = ttk.Scrollbar(
            query_frame, orient="vertical", command=self.targets.yview
        )
        self.targets.configure(yscrollcommand=target_scrollbar.set)
        self.targets.grid(row=0, column=0, sticky="ew")
        target_scrollbar.grid(row=0, column=1, sticky="ns")
        self.targets.bind("<Control-Return>", self._run_from_key)

        self.confirmed = tk.BooleanVar(value=False)
        ttk.Checkbutton(
            targets_card,
            text="Я владелец каждого указанного аккаунта или имею разрешение владельцев",
            variable=self.confirmed,
            command=self._update_run_button,
        ).grid(row=2, column=0, sticky="w", pady=(9, 0))

        options_card = ttk.LabelFrame(
            frame, text="  02  /  НАСТРОЙКИ  ", padding=10
        )
        options_card.grid(row=2, column=0, sticky="ew", pady=(0, 10))
        options_card.columnconfigure(0, weight=1)

        self.verbose = tk.BooleanVar(value=False)
        self.no_nsfw = tk.BooleanVar(value=False)
        self.export_csv = tk.BooleanVar(value=False)
        self.export_pdf = tk.BooleanVar(value=False)
        self.export_json = tk.BooleanVar(value=False)
        self.dump = tk.BooleanVar(value=False)
        self.ai = tk.BooleanVar(value=False)
        self.permutation = tk.StringVar(value="none")
        self.permutation_display = tk.StringVar(value="Нет")
        self.proxy_text = tk.StringVar()
        self.timeout = tk.StringVar(value="30")
        self._build_options_tabs(options_card)

        output_header = ttk.Frame(frame)
        output_header.grid(row=3, column=0, sticky="ew", pady=(2, 7))
        output_header.columnconfigure(1, weight=1)
        ttk.Label(output_header, text="03  /  LIVE OUTPUT", style="Section.TLabel").grid(
            row=0, column=0, sticky="w"
        )
        self.output_summary = ttk.Label(
            output_header,
            text="Результаты поиска появятся здесь",
            style="Hint.TLabel",
        )
        self.output_summary.grid(
            row=0, column=1, sticky="e"
        )
        self.clear_output_button = ttk.Button(
            output_header,
            text="Очистить",
            style="Subtle.TButton",
            command=self._clear_output,
        )
        self.clear_output_button.grid(row=0, column=2, sticky="e", padx=(12, 0))
        output_frame = ttk.Frame(frame)
        output_frame.grid(row=4, column=0, sticky="nsew")
        output_frame.columnconfigure(0, weight=1)
        output_frame.rowconfigure(0, weight=1)
        self.output = tk.Text(
            output_frame,
            height=14,
            wrap="word",
            state="disabled",
            background="#06090A",
            foreground="#A9F5C8",
            insertbackground="#57FFAA",
            selectbackground="#14734D",
            selectforeground="#FFFFFF",
            highlightthickness=0,
            relief="flat",
            padx=11,
            pady=10,
            font=("Consolas", 10),
        )
        output_frame.configure(style="InputCard.TFrame", padding=1)
        scrollbar = ttk.Scrollbar(
            output_frame, orient="vertical", command=self.output.yview
        )
        self.output.configure(yscrollcommand=scrollbar.set)
        self.output.grid(row=0, column=0, sticky="nsew")
        scrollbar.grid(row=0, column=1, sticky="ns")

        controls = ttk.Frame(frame)
        controls.grid(row=5, column=0, sticky="ew", pady=(10, 0))
        controls.columnconfigure(2, weight=1)
        self.run_button = ttk.Button(
            controls,
            text="▶   Запустить поиск",
            style="Accent.TButton",
            command=self._start_search,
            state="disabled",
        )
        self.run_button.grid(row=0, column=0, sticky="w")
        self.ai_setup_button = ttk.Button(
            controls,
            text="Настроить AI",
            style="TButton",
            command=self._start_ai_setup,
        )
        self.ai_setup_button.grid(row=0, column=1, sticky="w", padx=(8, 0))
        self.status = tk.StringVar(
            value="Введите username/email и подтвердите разрешение."
        )
        self.status_label = ttk.Label(
            controls, textvariable=self.status, style="Muted.TLabel"
        )
        self.status_label.grid(
            row=0, column=2, sticky="e", padx=(12, 0)
        )

        self.targets.bind(
            "<KeyRelease>", lambda _event: self.root.after_idle(self._update_run_button)
        )
        for event_name in ("<<Paste>>", "<<Cut>>"):
            self.targets.bind(
                event_name,
                lambda _event: self.root.after_idle(self._update_run_button),
            )
        self.root.protocol("WM_DELETE_WINDOW", self._close)
        self.targets.focus_set()
        self.root.after(100, self._read_output)

    def _clear_output(self):
        self.output.configure(state="normal")
        self.output.delete("1.0", "end")
        self.output.configure(state="disabled")
        self.output_line_count = 0
        self.output_summary.configure(text="Результаты поиска появятся здесь")

    def _build_options_tabs(self, parent):
        notebook = ttk.Notebook(parent, style="Options.TNotebook")
        notebook.grid(row=0, column=0, sticky="ew")

        search_tab = ttk.Frame(notebook, padding=(12, 10))
        export_tab = ttk.Frame(notebook, padding=(12, 10))
        ai_tab = ttk.Frame(notebook, padding=(12, 10))
        notebook.add(search_tab, text="  ПОИСК  ")
        notebook.add(export_tab, text="  ЭКСПОРТ  ")
        notebook.add(ai_tab, text="  AI  ")

        for column in range(3):
            search_tab.columnconfigure(column, weight=1)
        ttk.Checkbutton(search_tab, text="Подробный вывод", variable=self.verbose).grid(
            row=0, column=0, sticky="w", pady=3
        )
        ttk.Checkbutton(search_tab, text="Исключить NSFW", variable=self.no_nsfw).grid(
            row=0, column=1, sticky="w", pady=3
        )
        ttk.Label(search_tab, text="Перестановки username").grid(
            row=1, column=0, sticky="w", pady=(8, 3)
        )
        permutation_box = ttk.Combobox(
            search_tab,
            textvariable=self.permutation_display,
            values=("Нет", "Строгая", "Все"),
            state="readonly",
            width=15,
        )
        permutation_box.grid(row=1, column=1, sticky="w", pady=(8, 3))
        self.permutation_display.trace_add(
            "write",
            lambda *_: self.permutation.set(
                {"Нет": "none", "Строгая": "strict", "Все": "all"}.get(
                    self.permutation_display.get(), "none"
                )
            ),
        )
        ttk.Label(search_tab, text="Прокси").grid(
            row=2, column=0, sticky="w", pady=(7, 3)
        )
        ttk.Entry(search_tab, textvariable=self.proxy_text).grid(
            row=2, column=1, columnspan=2, sticky="ew", pady=(7, 3)
        )
        ttk.Label(search_tab, text="Тайм-аут, сек.").grid(
            row=3, column=0, sticky="w", pady=(3, 0)
        )
        ttk.Spinbox(
            search_tab, from_=1, to=600, textvariable=self.timeout, width=8
        ).grid(row=3, column=1, sticky="w", pady=(3, 0))

        export_tab.columnconfigure(0, weight=1)
        export_tab.columnconfigure(1, weight=1)
        ttk.Label(
            export_tab,
            text="Сохранять найденные результаты в выбранных форматах.",
            style="Hint.TLabel",
        ).grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 8))
        for index, (label, variable) in enumerate(
            (
                ("CSV", self.export_csv),
                ("PDF", self.export_pdf),
                ("JSON", self.export_json),
                ("HTML-дампы", self.dump),
            )
        ):
            ttk.Checkbutton(export_tab, text=label, variable=variable).grid(
                row=1 + index // 2,
                column=index % 2,
                sticky="w",
                pady=4,
            )

        ai_tab.columnconfigure(0, weight=1)
        ttk.Checkbutton(
            ai_tab, text="Включить AI-анализ", variable=self.ai
        ).grid(row=0, column=0, sticky="w", pady=(0, 6))
        ttk.Label(
            ai_tab,
            text="AI получает названия найденных сайтов. Для анализа нужен API-ключ; "
            "его можно настроить кнопкой ниже.",
            style="Hint.TLabel",
            wraplength=640,
            justify="left",
        ).grid(row=1, column=0, sticky="w")

    def _apply_dark_theme(self):
        self.root.configure(background="#080B0D")
        style = ttk.Style(self.root)
        style.theme_use("clam")
        style.configure(
            ".",
            background="#080B0D",
            foreground="#B8F5D0",
            font=("Segoe UI", 10),
        )
        style.configure("TFrame", background="#080B0D")
        style.configure(
            "HeaderCard.TFrame",
            background="#101719",
            bordercolor="#1D3B30",
            relief="solid",
            borderwidth=1,
        )
        style.configure(
            "InputCard.TFrame",
            background="#00A86B",
            bordercolor="#00A86B",
            relief="solid",
            borderwidth=1,
        )
        style.configure(
            "TLabel", background="#080B0D", foreground="#B8F5D0"
        )
        style.configure(
            "Brand.TLabel",
            background="#101719",
            foreground="#00E88F",
            font=("Segoe UI", 20, "bold"),
        )
        style.configure(
            "Subtitle.TLabel",
            background="#101719",
            foreground="#789187",
            font=("Segoe UI", 8, "bold"),
        )
        style.configure(
            "BrandMark.TLabel",
            background="#153326",
            foreground="#57FFAA",
            font=("Consolas", 11, "bold"),
            padding=(10, 7),
        )
        style.configure(
            "Hint.TLabel",
            background="#080B0D",
            foreground="#84988F",
            font=("Segoe UI", 9),
        )
        style.configure(
            "Section.TLabel",
            background="#080B0D",
            foreground="#57FFAA",
            font=("Segoe UI", 9, "bold"),
        )
        style.configure(
            "Muted.TLabel",
            background="#080B0D",
            foreground="#84988F",
            font=("Segoe UI", 9),
        )
        style.configure(
            "Success.TLabel",
            background="#080B0D",
            foreground="#57FFAA",
            font=("Segoe UI", 9, "bold"),
        )
        style.configure(
            "Error.TLabel",
            background="#080B0D",
            foreground="#FF7777",
            font=("Segoe UI", 9, "bold"),
        )
        style.configure(
            "TLabelframe",
            background="#080B0D",
            foreground="#B8F5D0",
            bordercolor="#263B35",
        )
        style.configure(
            "TLabelframe.Label",
            background="#080B0D",
            foreground="#00E88F",
        )
        style.configure(
            "Header.TLabel",
            background="#080B0D",
            foreground="#00E88F",
            font=("Segoe UI", 12, "bold"),
        )
        style.configure(
            "TCheckbutton", background="#080B0D", foreground="#B8F5D0"
        )
        style.map(
            "TCheckbutton",
            background=[("active", "#080B0D")],
            foreground=[("active", "#57FFAA")],
            indicatorcolor=[("selected", "#00E88F"), ("!selected", "#475551")],
        )
        style.configure(
            "TEntry",
            fieldbackground="#101719",
            foreground="#57FFAA",
            insertcolor="#57FFAA",
            bordercolor="#263B35",
        )
        style.configure(
            "TCombobox",
            fieldbackground="#101719",
            foreground="#57FFAA",
            background="#123D2D",
            arrowcolor="#57FFAA",
        )
        style.map(
            "TCombobox",
            fieldbackground=[("readonly", "#101719")],
            foreground=[("readonly", "#57FFAA")],
        )
        style.configure(
            "TSpinbox",
            fieldbackground="#101719",
            foreground="#57FFAA",
            arrowcolor="#57FFAA",
        )
        style.configure(
            "TScrollbar",
            background="#1E6548",
            troughcolor="#101719",
            arrowcolor="#57FFAA",
            bordercolor="#080B0D",
        )
        style.configure(
            "TButton",
            background="#123D2D",
            foreground="#57FFAA",
            bordercolor="#1E6548",
            padding=(14, 7),
            font=("Segoe UI", 10, "bold"),
        )
        style.map(
            "TButton",
            background=[
                ("disabled", "#1A2220"),
                ("active", "#1B5A3C"),
                ("!disabled", "#123D2D"),
            ],
            foreground=[("disabled", "#718079"), ("!disabled", "#57FFAA")],
        )
        style.configure(
            "Accent.TButton",
            background="#00A86B",
            foreground="#06110B",
            bordercolor="#28D58E",
            padding=(18, 9),
            font=("Segoe UI", 10, "bold"),
        )
        style.map(
            "Accent.TButton",
            background=[
                ("disabled", "#1A2220"),
                ("active", "#28D58E"),
                ("!disabled", "#00A86B"),
            ],
            foreground=[
                ("disabled", "#718079"),
                ("!disabled", "#06110B"),
            ],
        )
        style.configure(
            "Subtle.TButton",
            background="#101719",
            foreground="#91B5A4",
            bordercolor="#263B35",
            padding=(9, 4),
            font=("Segoe UI", 8),
        )
        style.map(
            "Subtle.TButton",
            background=[("active", "#1A2923"), ("!disabled", "#101719")],
            foreground=[("active", "#57FFAA"), ("!disabled", "#91B5A4")],
        )
        style.configure(
            "Options.TNotebook",
            background="#080B0D",
            bordercolor="#263B35",
            tabmargins=(0, 0, 0, 0),
        )
        style.configure(
            "Options.TNotebook.Tab",
            background="#101719",
            foreground="#8FA99B",
            padding=(16, 8),
            font=("Segoe UI", 9, "bold"),
        )
        style.map(
            "Options.TNotebook.Tab",
            background=[("selected", "#153326"), ("active", "#17231D")],
            foreground=[("selected", "#57FFAA"), ("active", "#B8F5D0")],
        )
        style.configure(
            "Vertical.TScrollbar",
            background="#1E6548",
            troughcolor="#101719",
            arrowcolor="#57FFAA",
            bordercolor="#080B0D",
        )

    def _update_run_button(self, *_):
        enabled = bool(self.targets.get("1.0", "end-1c").strip())
        enabled = enabled and self.confirmed.get()
        self.run_button.configure(
            state="normal" if enabled and not self.running else "disabled"
        )
        self.ai_setup_button.configure(
            state="disabled" if self.running else "normal"
        )

    def _run_from_key(self, _event):
        self._start_search()
        return "break"

    def _append_output(self, text):
        self.output.configure(state="normal")
        self.output.insert("end", text)
        self.output.see("end")
        self.output.configure(state="disabled")
        self.output_line_count += text.count("\n") or 1
        self.output_summary.configure(
            text=f"Получено строк: {self.output_line_count}",
            style="Section.TLabel",
        )

    def _start_search(self):
        if not self.confirmed.get() or self.running:
            return

        usernames, emails = _parse_targets(self.targets.get("1.0", "end-1c"))
        if not usernames and not emails:
            self.status.set("Добавьте username или email, по одному на строку.")
            return

        try:
            timeout = int(self.timeout.get())
        except ValueError:
            self.status.set("Тайм-аут должен быть числом от 1 до 600.")
            return
        if not 1 <= timeout <= 600:
            self.status.set("Тайм-аут должен быть числом от 1 до 600.")
            return

        options = [f"--timeout={timeout}"]
        for flag, variable in (
            ("--verbose", self.verbose),
            ("--no-nsfw", self.no_nsfw),
            ("--csv", self.export_csv),
            ("--pdf", self.export_pdf),
            ("--json", self.export_json),
            ("--dump", self.dump),
            ("--ai", self.ai),
        ):
            if variable.get():
                options.append(flag)
        if usernames and self.permutation.get() == "strict":
            options.append("--permute")
        elif usernames and self.permutation.get() == "all":
            options.append("--permuteall")
        if self.proxy_text.get().strip():
            options.append(f"--proxy={self.proxy_text.get().strip()}")

        if self.ai.get() and not messagebox.askyesno(
            "AI-анализ",
            "Для AI-анализа названия найденных сайтов будут отправлены Blackbird AI. Продолжить?",
        ):
            return

        total = len(usernames) + len(emails)
        self._append_output(f"\nЗапуск поиска для {total} записей.\n")
        self.running = True
        self.stop_requested.clear()
        self.status.set("Поиск выполняется...")
        self.status_label.configure(style="Muted.TLabel")
        self._update_run_button()
        threading.Thread(
            target=self._run_cli,
            args=(usernames, emails, options, self.ai.get(), False),
            daemon=True,
        ).start()

    def _start_ai_setup(self):
        if self.running:
            return
        if not messagebox.askyesno(
            "Настройка AI",
            "Для управления API-ключом сервис зафиксирует ваш IP-адрес для защиты от злоупотреблений. Продолжить?",
        ):
            return
        self._append_output("\nНастройка AI API-ключа...\n")
        self.running = True
        self.stop_requested.clear()
        self.status.set("Настройка AI...")
        self.status_label.configure(style="Muted.TLabel")
        self._update_run_button()
        threading.Thread(
            target=self._run_cli,
            args=([], [], ["--setup-ai"], False, True),
            daemon=True,
        ).start()

    def _run_cli(self, usernames, emails, options, ai_enabled, setup_ai):
        try:
            if self.stop_requested.is_set():
                return
            process = subprocess.Popen(
                _build_command(
                    usernames,
                    emails,
                    options=options,
                ),
                cwd=str(PROJECT_ROOT),
                env=_build_environment(),
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                stdin=(
                    subprocess.PIPE
                    if ai_enabled or setup_ai
                    else subprocess.DEVNULL
                ),
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            self.process = process
            if (ai_enabled or setup_ai) and process.stdin is not None:
                try:
                    process.stdin.write("y\n")
                    process.stdin.close()
                except BrokenPipeError:
                    pass
            if self.stop_requested.is_set():
                process.terminate()
            received_output = False
            if process.stdout is not None:
                with process.stdout:
                    for line in process.stdout:
                        received_output = True
                        self.output_queue.put(("output", line))
            return_code = process.wait()
            if not received_output:
                message = (
                    "CLI завершился без текстового вывода."
                    if return_code == 0
                    else f"CLI завершился с кодом {return_code} и не вернул текст."
                )
                self.output_queue.put(
                    (
                        "output",
                        f"{message} Проверьте список сайтов и параметры запуска.\n",
                    )
                )
            self.output_queue.put(("finished", return_code))
        except (OSError, ValueError, subprocess.SubprocessError) as error:
            self.output_queue.put(("error", str(error)))

    def _read_output(self):
        try:
            while True:
                kind, value = self.output_queue.get_nowait()
                if kind == "output":
                    self._append_output(value)
                elif kind == "finished":
                    self.running = False
                    self.process = None
                    if value == 0:
                        self.status.set("Поиск завершён.")
                        self.status_label.configure(style="Success.TLabel")
                    else:
                        self.status.set(f"Ошибка поиска (код {value}).")
                        self.status_label.configure(style="Error.TLabel")
                    self._update_run_button()
                elif kind == "error":
                    self.running = False
                    self.process = None
                    self._append_output(f"Не удалось запустить Blackbird: {value}\n")
                    self.status.set("Не удалось запустить поиск.")
                    self.status_label.configure(style="Error.TLabel")
                    self._update_run_button()
        except queue.Empty:
            pass
        self.root.after(100, self._read_output)

    def _close(self):
        if self.running and not messagebox.askyesno(
            "Search in progress", "Stop the search and close the window?"
        ):
            return
        self.stop_requested.set()
        if self.process is not None and self.process.poll() is None:
            self.process.terminate()
        self.root.destroy()


def main():
    root = tk.Tk()
    BlackbirdGui(root)
    root.mainloop()


if __name__ == "__main__":
    main()
