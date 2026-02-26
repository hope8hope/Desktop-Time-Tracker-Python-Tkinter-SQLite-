from __future__ import annotations

import csv
import sqlite3
import tkinter as tk
from datetime import date, datetime, time, timedelta
from pathlib import Path
from tkinter import font as tkfont
from tkinter import filedialog, messagebox, ttk

from database import DATETIME_FMT, TimeTrackerDB

DATE_HINT = "YYYY-MM-DD"
DATETIME_HINT = "YYYY-MM-DD HH:MM:SS"


def format_seconds(seconds: int) -> str:
    seconds = max(0, int(seconds))
    hours, remainder = divmod(seconds, 3600)
    minutes, secs = divmod(remainder, 60)
    return f"{hours:02d}:{minutes:02d}:{secs:02d}"


class TimeTrackerApp(tk.Tk):
    def __init__(self, db_path: Path) -> None:
        super().__init__()
        self.title("Desktop Time Tracker")
        self.geometry("1150x760")
        self.minsize(980, 680)

        self.db = TimeTrackerDB(db_path)
        self.project_name_to_id: dict[str, int] = {}

        self.active_start: datetime | None = None
        self.active_project_id: int | None = None
        self.active_project_name: str | None = None
        self.active_description: str = ""
        self._tick_counter = 0

        self.selected_project_var = tk.StringVar()
        self.session_desc_var = tk.StringVar()
        self.new_project_var = tk.StringVar()

        self.manual_project_var = tk.StringVar()
        self.manual_desc_var = tk.StringVar()
        now = datetime.now().replace(microsecond=0)
        self.manual_start_var = tk.StringVar(value=(now - timedelta(hours=1)).strftime(DATETIME_FMT))
        self.manual_end_var = tk.StringVar(value=now.strftime(DATETIME_FMT))

        self.filter_from_var = tk.StringVar()
        self.filter_to_var = tk.StringVar()
        self.search_var = tk.StringVar()

        self.sort_column = "start_time"
        self.sort_descending = True
        self.placeholder_fg = "#6b7280"
        self.default_entry_fg = "#111827"

        self.timer_var = tk.StringVar(value="00:00:00")
        self.status_var = tk.StringVar(value="No active session")
        self.today_total_var = tk.StringVar(value="Today: 00:00:00")
        self.week_total_var = tk.StringVar(value="This week: 00:00:00")
        self.month_total_var = tk.StringVar(value="This month: 00:00:00")

        self.style = ttk.Style(self)
        self._configure_styles()

        self._build_layout()
        self._setup_filter_placeholders()
        self._bind_shortcuts()
        self.refresh_projects()
        self._restore_active_session()
        self.refresh_entries()
        self.refresh_stats()
        self._update_timer()

        self.protocol("WM_DELETE_WINDOW", self.on_close)

    def _build_layout(self) -> None:
        self.columnconfigure(0, weight=1)
        self.rowconfigure(0, weight=1)

        root = ttk.Frame(self, padding=12)
        root.grid(row=0, column=0, sticky="nsew")
        root.columnconfigure(0, weight=1)
        root.rowconfigure(4, weight=1)

        session_frame = ttk.LabelFrame(root, text="Active Session", padding=10)
        session_frame.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        session_frame.columnconfigure(1, weight=1)

        ttk.Label(session_frame, text="Project").grid(row=0, column=0, sticky="w")
        self.project_combo = ttk.Combobox(
            session_frame,
            textvariable=self.selected_project_var,
            state="readonly",
            width=28,
        )
        self.project_combo.grid(row=0, column=1, sticky="ew", padx=(8, 12))

        ttk.Label(session_frame, text="Description").grid(row=0, column=2, sticky="w")
        self.session_desc_entry = ttk.Entry(
            session_frame, textvariable=self.session_desc_var, width=36
        )
        self.session_desc_entry.grid(row=0, column=3, sticky="ew", padx=(8, 12))

        self.start_btn = ttk.Button(session_frame, text="Start", command=self.start_session)
        self.start_btn.grid(row=0, column=4, padx=(0, 6))

        self.stop_btn = ttk.Button(session_frame, text="Stop", command=self.stop_session)
        self.stop_btn.grid(row=0, column=5)

        timer_row = ttk.Frame(session_frame)
        timer_row.grid(row=1, column=0, columnspan=6, sticky="ew", pady=(12, 0))
        timer_row.columnconfigure(0, weight=1)
        self.timer_label = ttk.Label(
            timer_row,
            textvariable=self.timer_var,
            font=("Segoe UI", 26, "bold"),
            style="TimerInactive.TLabel",
        )
        self.timer_label.grid(row=0, column=0, sticky="w")
        self.status_label = ttk.Label(
            timer_row, textvariable=self.status_var, style="StatusInactive.TLabel"
        )
        self.status_label.grid(
            row=0, column=1, sticky="e"
        )

        project_frame = ttk.LabelFrame(root, text="Projects", padding=10)
        project_frame.grid(row=1, column=0, sticky="ew", pady=(0, 10))
        project_frame.columnconfigure(1, weight=1)

        ttk.Label(project_frame, text="New project").grid(row=0, column=0, sticky="w")
        ttk.Entry(project_frame, textvariable=self.new_project_var).grid(
            row=0, column=1, sticky="ew", padx=(8, 8)
        )
        ttk.Button(project_frame, text="Add", command=self.add_project).grid(row=0, column=2)
        ttk.Button(project_frame, text="Delete selected", command=self.delete_project).grid(
            row=0, column=3, padx=(8, 0)
        )

        manual_frame = ttk.LabelFrame(root, text="Manual Entry", padding=10)
        manual_frame.grid(row=2, column=0, sticky="ew", pady=(0, 10))
        manual_frame.columnconfigure(1, weight=1)
        manual_frame.columnconfigure(3, weight=1)

        ttk.Label(manual_frame, text="Project").grid(row=0, column=0, sticky="w")
        self.manual_project_combo = ttk.Combobox(
            manual_frame,
            textvariable=self.manual_project_var,
            state="readonly",
            width=24,
        )
        self.manual_project_combo.grid(row=0, column=1, sticky="ew", padx=(8, 12))

        ttk.Label(manual_frame, text="Description").grid(row=0, column=2, sticky="w")
        ttk.Entry(manual_frame, textvariable=self.manual_desc_var).grid(
            row=0, column=3, sticky="ew", padx=(8, 12)
        )

        ttk.Label(manual_frame, text=f"Start ({DATETIME_HINT})").grid(
            row=1, column=0, sticky="w", pady=(8, 0)
        )
        ttk.Entry(manual_frame, textvariable=self.manual_start_var).grid(
            row=1, column=1, sticky="ew", padx=(8, 12), pady=(8, 0)
        )

        ttk.Label(manual_frame, text=f"End ({DATETIME_HINT})").grid(
            row=1, column=2, sticky="w", pady=(8, 0)
        )
        ttk.Entry(manual_frame, textvariable=self.manual_end_var).grid(
            row=1, column=3, sticky="ew", padx=(8, 12), pady=(8, 0)
        )
        ttk.Button(manual_frame, text="Save entry", command=self.add_manual_entry).grid(
            row=1, column=4, pady=(8, 0)
        )
        ttk.Label(manual_frame, text=f"Hint: {DATETIME_HINT}", style="Hint.TLabel").grid(
            row=2, column=1, sticky="w", padx=(8, 12), pady=(4, 0)
        )
        ttk.Label(manual_frame, text=f"Hint: {DATETIME_HINT}", style="Hint.TLabel").grid(
            row=2, column=3, sticky="w", padx=(8, 12), pady=(4, 0)
        )

        filter_frame = ttk.LabelFrame(root, text="Filters & Actions", padding=10)
        filter_frame.grid(row=3, column=0, sticky="ew", pady=(0, 10))
        filter_frame.columnconfigure(1, weight=1)
        filter_frame.columnconfigure(4, weight=1)

        ttk.Label(filter_frame, text=f"From ({DATE_HINT})").grid(row=0, column=0, sticky="w")
        self.filter_from_entry = tk.Entry(
            filter_frame,
            textvariable=self.filter_from_var,
            width=14,
            relief="solid",
            borderwidth=1,
            highlightthickness=0,
        )
        self.filter_from_entry.grid(row=0, column=1, sticky="w", padx=(8, 12))

        ttk.Label(filter_frame, text=f"To ({DATE_HINT})").grid(row=0, column=2, sticky="w")
        self.filter_to_entry = tk.Entry(
            filter_frame,
            textvariable=self.filter_to_var,
            width=14,
            relief="solid",
            borderwidth=1,
            highlightthickness=0,
        )
        self.filter_to_entry.grid(row=0, column=3, sticky="w", padx=(8, 12))

        actions_frame = ttk.Frame(filter_frame)
        actions_frame.grid(row=0, column=4, sticky="e")
        ttk.Button(actions_frame, text="Apply", command=self.refresh_entries).grid(
            row=0, column=0, padx=(0, 6)
        )
        ttk.Button(actions_frame, text="Reset", command=self.reset_filters).grid(
            row=0, column=1, padx=(0, 6)
        )
        ttk.Button(actions_frame, text="Edit entry", command=self.open_edit_entry_dialog).grid(
            row=0, column=2, padx=(0, 6)
        )
        ttk.Button(actions_frame, text="Delete entry", command=self.delete_selected_entry).grid(
            row=0, column=3, padx=(0, 6)
        )
        ttk.Button(actions_frame, text="Export CSV", command=self.export_csv).grid(
            row=0, column=4
        )

        ttk.Label(filter_frame, text="Search (project/description)").grid(
            row=1, column=0, sticky="w", pady=(8, 0)
        )
        self.search_entry = ttk.Entry(filter_frame, textvariable=self.search_var)
        self.search_entry.grid(row=1, column=1, columnspan=3, sticky="ew", padx=(8, 12), pady=(8, 0))
        self.search_entry.bind("<KeyRelease>", lambda _event: self.refresh_entries(show_errors=False))
        ttk.Button(filter_frame, text="Clear search", command=self.clear_search).grid(
            row=1, column=4, sticky="w", pady=(8, 0)
        )
        ttk.Label(filter_frame, text=f"Date hint: {DATE_HINT}", style="Hint.TLabel").grid(
            row=2, column=0, columnspan=4, sticky="w", pady=(4, 0)
        )

        table_frame = ttk.Frame(root)
        table_frame.grid(row=4, column=0, sticky="nsew")
        table_frame.columnconfigure(0, weight=1)
        table_frame.rowconfigure(0, weight=1)

        columns = ("start_time", "end_time", "project", "description", "duration")
        self.tree = ttk.Treeview(table_frame, columns=columns, show="headings")
        self.tree.heading("start_time", command=lambda: self.on_sort_column("start_time"))
        self.tree.heading("end_time", command=lambda: self.on_sort_column("end_time"))
        self.tree.heading("project", command=lambda: self.on_sort_column("project"))
        self.tree.heading("description", command=lambda: self.on_sort_column("description"))
        self.tree.heading("duration", command=lambda: self.on_sort_column("duration"))
        self._update_table_headings()

        self.tree.column("start_time", width=165, anchor="w")
        self.tree.column("end_time", width=165, anchor="w")
        self.tree.column("project", width=170, anchor="w")
        self.tree.column("description", width=420, anchor="w")
        self.tree.column("duration", width=120, anchor="center")
        self.tree.tag_configure("row_even", background="#ffffff")
        self.tree.tag_configure("row_odd", background="#f5f8fc")

        scrollbar = ttk.Scrollbar(table_frame, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scrollbar.set)

        self.tree.grid(row=0, column=0, sticky="nsew")
        scrollbar.grid(row=0, column=1, sticky="ns")
        self.tree.bind("<Double-1>", lambda _event: self.open_edit_entry_dialog(silent_if_none=True))

        stats_frame = ttk.Frame(root)
        stats_frame.grid(row=5, column=0, sticky="ew", pady=(10, 0))
        stats_frame.columnconfigure(0, weight=1)
        stats_frame.columnconfigure(1, weight=1)
        stats_frame.columnconfigure(2, weight=1)

        ttk.Label(stats_frame, textvariable=self.today_total_var, anchor="w").grid(
            row=0, column=0, sticky="w"
        )
        ttk.Label(stats_frame, textvariable=self.week_total_var, anchor="center").grid(
            row=0, column=1
        )
        ttk.Label(stats_frame, textvariable=self.month_total_var, anchor="e").grid(
            row=0, column=2, sticky="e"
        )

    def _configure_styles(self) -> None:
        self.style.configure("TimerInactive.TLabel", foreground="#374151")
        self.style.configure("TimerActive.TLabel", foreground="#0f766e")
        self.style.configure("StatusInactive.TLabel", foreground="#6b7280")
        self.style.configure("StatusActive.TLabel", foreground="#b45309")
        self.style.configure("Hint.TLabel", foreground="#6b7280")

    def _set_timer_visual_state(self, is_active: bool) -> None:
        timer_style = "TimerActive.TLabel" if is_active else "TimerInactive.TLabel"
        status_style = "StatusActive.TLabel" if is_active else "StatusInactive.TLabel"
        self.timer_label.configure(style=timer_style)
        self.status_label.configure(style=status_style)

    def _bind_shortcuts(self) -> None:
        self.bind("<Control-f>", self._on_shortcut_focus_search)
        self.bind("<Delete>", self._on_shortcut_delete_entry)
        self.bind("<Control-s>", self._on_shortcut_save_manual)

    def _on_shortcut_focus_search(self, _event: tk.Event) -> str:
        self.search_entry.focus_set()
        self.search_entry.selection_range(0, tk.END)
        return "break"

    def _on_shortcut_delete_entry(self, _event: tk.Event):
        if self.focus_get() is self.tree and self.tree.selection():
            self.delete_selected_entry()
            return "break"
        return None

    def _on_shortcut_save_manual(self, _event: tk.Event) -> str:
        self.add_manual_entry()
        return "break"

    def _set_placeholder(self, entry: tk.Entry, var: tk.StringVar, text: str) -> None:
        if not var.get().strip():
            var.set(text)
            entry.configure(fg=self.placeholder_fg)

    def _clear_placeholder(self, entry: tk.Entry, var: tk.StringVar, text: str) -> None:
        if var.get().strip() == text:
            var.set("")
        entry.configure(fg=self.default_entry_fg)

    def _setup_filter_placeholders(self) -> None:
        self.default_entry_fg = str(self.filter_from_entry.cget("fg"))
        self._set_placeholder(self.filter_from_entry, self.filter_from_var, DATE_HINT)
        self._set_placeholder(self.filter_to_entry, self.filter_to_var, DATE_HINT)
        self.filter_from_entry.bind(
            "<FocusIn>",
            lambda _event: self._clear_placeholder(
                self.filter_from_entry, self.filter_from_var, DATE_HINT
            ),
        )
        self.filter_from_entry.bind(
            "<FocusOut>",
            lambda _event: self._set_placeholder(
                self.filter_from_entry, self.filter_from_var, DATE_HINT
            ),
        )
        self.filter_to_entry.bind(
            "<FocusIn>",
            lambda _event: self._clear_placeholder(
                self.filter_to_entry, self.filter_to_var, DATE_HINT
            ),
        )
        self.filter_to_entry.bind(
            "<FocusOut>",
            lambda _event: self._set_placeholder(
                self.filter_to_entry, self.filter_to_var, DATE_HINT
            ),
        )

    def _get_project_id(self, name: str) -> int | None:
        return self.project_name_to_id.get(name)

    def refresh_projects(self) -> None:
        previous_selected = self.selected_project_var.get()
        previous_manual = self.manual_project_var.get()

        projects = self.db.list_projects()
        names = [row["name"] for row in projects]
        self.project_name_to_id = {row["name"]: int(row["id"]) for row in projects}

        self.project_combo["values"] = names
        self.manual_project_combo["values"] = names

        if names:
            self.selected_project_var.set(previous_selected if previous_selected in names else names[0])
            self.manual_project_var.set(previous_manual if previous_manual in names else self.selected_project_var.get())
        else:
            self.selected_project_var.set("")
            self.manual_project_var.set("")

    def add_project(self) -> None:
        name = self.new_project_var.get().strip()
        if not name:
            messagebox.showwarning("Validation", "Project name cannot be empty.")
            return
        try:
            self.db.add_project(name)
        except sqlite3.IntegrityError:
            messagebox.showerror("Error", "Project with this name already exists.")
            return
        except ValueError as exc:
            messagebox.showerror("Error", str(exc))
            return
        self.new_project_var.set("")
        self.refresh_projects()

    def delete_project(self) -> None:
        project_name = self.selected_project_var.get()
        project_id = self._get_project_id(project_name)
        if project_id is None:
            return
        if self.active_project_id == project_id:
            messagebox.showwarning("Validation", "Stop active session before deleting this project.")
            return
        if not messagebox.askyesno("Confirm", f'Delete project "{project_name}"?'):
            return
        try:
            self.db.delete_project(project_id)
        except ValueError as exc:
            messagebox.showerror("Cannot delete project", str(exc))
            return
        self.refresh_projects()

    def start_session(self) -> None:
        if self.active_start is not None:
            messagebox.showwarning("Validation", "A session is already active.")
            return

        project_name = self.selected_project_var.get()
        project_id = self._get_project_id(project_name)
        if project_id is None:
            messagebox.showwarning("Validation", "Please select a project.")
            return

        start_dt = datetime.now().replace(microsecond=0)
        description = self.session_desc_var.get().strip()
        self.db.set_active_session(project_id, description, start_dt)

        self.active_start = start_dt
        self.active_project_id = project_id
        self.active_project_name = project_name
        self.active_description = description
        self.status_var.set(f"Tracking: {project_name} (since {start_dt:%H:%M})")

        self.start_btn.configure(state="disabled")
        self.stop_btn.configure(state="normal")
        self._set_timer_visual_state(is_active=True)

    def stop_session(self) -> None:
        if self.active_start is None or self.active_project_id is None:
            messagebox.showinfo("Info", "No active session.")
            return

        end_dt = datetime.now().replace(microsecond=0)
        if end_dt <= self.active_start:
            end_dt = self.active_start + timedelta(seconds=1)

        try:
            self.db.create_entry(
                self.active_project_id,
                self.active_description,
                self.active_start,
                end_dt,
            )
            self.db.clear_active_session()
        except Exception as exc:  # broad guard to avoid losing active state in UI
            messagebox.showerror("Error", f"Failed to save entry: {exc}")
            return

        self.active_start = None
        self.active_project_id = None
        self.active_project_name = None
        self.active_description = ""
        self.session_desc_var.set("")
        self.timer_var.set("00:00:00")
        self.status_var.set("No active session")
        self.start_btn.configure(state="normal")
        self.stop_btn.configure(state="disabled")
        self._set_timer_visual_state(is_active=False)

        self.refresh_entries()
        self.refresh_stats()

    def _restore_active_session(self) -> None:
        row = self.db.get_active_session()
        if not row:
            self.start_btn.configure(state="normal")
            self.stop_btn.configure(state="disabled")
            self._set_timer_visual_state(is_active=False)
            return

        try:
            start_dt = datetime.strptime(row["start_time"], DATETIME_FMT)
        except ValueError:
            self.db.clear_active_session()
            self.start_btn.configure(state="normal")
            self.stop_btn.configure(state="disabled")
            self._set_timer_visual_state(is_active=False)
            return

        self.active_start = start_dt
        self.active_project_id = int(row["project_id"])
        self.active_project_name = str(row["project_name"])
        self.active_description = str(row["description"] or "")

        self.selected_project_var.set(self.active_project_name)
        self.manual_project_var.set(self.active_project_name)
        self.session_desc_var.set(self.active_description)
        self.status_var.set(f"Tracking: {self.active_project_name} (since {start_dt:%H:%M})")
        self.start_btn.configure(state="disabled")
        self.stop_btn.configure(state="normal")
        self._set_timer_visual_state(is_active=True)

    def add_manual_entry(self) -> None:
        project_name = self.manual_project_var.get() or self.selected_project_var.get()
        project_id = self._get_project_id(project_name)
        if project_id is None:
            messagebox.showwarning("Validation", "Please select a project.")
            return

        start_raw = self.manual_start_var.get().strip()
        end_raw = self.manual_end_var.get().strip()
        description = self.manual_desc_var.get().strip()

        try:
            start_dt = datetime.strptime(start_raw, DATETIME_FMT)
            end_dt = datetime.strptime(end_raw, DATETIME_FMT)
        except ValueError:
            messagebox.showerror(
                "Invalid date format",
                f"Use format: {DATETIME_HINT}",
            )
            return

        try:
            self.db.create_entry(project_id, description, start_dt, end_dt)
        except ValueError as exc:
            messagebox.showerror("Validation", str(exc))
            return
        except Exception as exc:
            messagebox.showerror("Error", f"Failed to save entry: {exc}")
            return

        self.manual_desc_var.set("")
        now = datetime.now().replace(microsecond=0)
        self.manual_end_var.set(now.strftime(DATETIME_FMT))
        self.manual_start_var.set((now - timedelta(hours=1)).strftime(DATETIME_FMT))
        self.refresh_entries()
        self.refresh_stats()

    def _parse_filter_dates(self) -> tuple[date | None, date | None]:
        from_text = self.filter_from_var.get().strip()
        to_text = self.filter_to_var.get().strip()
        if from_text == DATE_HINT:
            from_text = ""
        if to_text == DATE_HINT:
            to_text = ""

        from_date: date | None = None
        to_date: date | None = None
        if from_text:
            from_date = datetime.strptime(from_text, "%Y-%m-%d").date()
        if to_text:
            to_date = datetime.strptime(to_text, "%Y-%m-%d").date()
        if from_date and to_date and from_date > to_date:
            raise ValueError("From-date cannot be later than to-date.")
        return from_date, to_date

    def _sort_key_for_row(self, row: sqlite3.Row):
        if self.sort_column == "start_time":
            return str(row["start_time"])
        if self.sort_column == "end_time":
            return str(row["end_time"])
        if self.sort_column == "project":
            return str(row["project_name"]).lower()
        if self.sort_column == "description":
            return str(row["description"] or "").lower()
        if self.sort_column == "duration":
            return int(row["duration_seconds"])
        return str(row["start_time"])

    def _apply_search_and_sort(self, rows: list[sqlite3.Row]) -> list[sqlite3.Row]:
        query = self.search_var.get().strip().lower()
        if query:
            rows = [
                row
                for row in rows
                if query in str(row["project_name"]).lower()
                or query in str(row["description"] or "").lower()
            ]
        return sorted(rows, key=self._sort_key_for_row, reverse=self.sort_descending)

    def _update_table_headings(self) -> None:
        labels = {
            "start_time": "Start",
            "end_time": "End",
            "project": "Project",
            "description": "Description",
            "duration": "Duration",
        }
        arrow = "v" if self.sort_descending else "^"
        for column, label in labels.items():
            text = f"{label} {arrow}" if column == self.sort_column else label
            self.tree.heading(column, text=text, command=lambda c=column: self.on_sort_column(c))

    def on_sort_column(self, column: str) -> None:
        if column == self.sort_column:
            self.sort_descending = not self.sort_descending
        else:
            self.sort_column = column
            if column in {"start_time", "end_time", "duration"}:
                self.sort_descending = True
            else:
                self.sort_descending = False
        self._update_table_headings()
        self.refresh_entries()

    def _autosize_tree_columns(self, rows: list[sqlite3.Row]) -> None:
        font = tkfont.nametofont("TkDefaultFont")
        labels = {
            "start_time": "Start",
            "end_time": "End",
            "project": "Project",
            "description": "Description",
            "duration": "Duration",
        }
        min_widths = {
            "start_time": 150,
            "end_time": 150,
            "project": 140,
            "description": 260,
            "duration": 95,
        }
        max_widths = {
            "start_time": 210,
            "end_time": 210,
            "project": 260,
            "description": 560,
            "duration": 140,
        }
        widths = {column: font.measure(label) + 24 for column, label in labels.items()}
        for row in rows:
            values = {
                "start_time": str(row["start_time"]),
                "end_time": str(row["end_time"]),
                "project": str(row["project_name"]),
                "description": str(row["description"] or ""),
                "duration": format_seconds(int(row["duration_seconds"])),
            }
            for column, value in values.items():
                candidate = font.measure(value[:90]) + 24
                if candidate > widths[column]:
                    widths[column] = candidate

        for column, value in widths.items():
            bounded = max(min_widths[column], min(value, max_widths[column]))
            self.tree.column(column, width=bounded)

    def refresh_entries(self, show_errors: bool = True) -> None:
        try:
            from_date, to_date = self._parse_filter_dates()
        except ValueError as exc:
            if show_errors:
                messagebox.showerror("Invalid filter", str(exc))
            return

        selected = self.tree.selection()
        selected_id = selected[0] if selected else None

        rows = self.db.list_entries(from_date, to_date)
        rows = self._apply_search_and_sort(rows)
        self._autosize_tree_columns(rows)
        self.tree.delete(*self.tree.get_children())
        for index, row in enumerate(rows):
            row_tag = "row_even" if index % 2 == 0 else "row_odd"
            self.tree.insert(
                "",
                "end",
                iid=str(row["id"]),
                values=(
                    row["start_time"],
                    row["end_time"],
                    row["project_name"],
                    row["description"],
                    format_seconds(int(row["duration_seconds"])),
                ),
                tags=(row_tag,),
            )
        if selected_id and self.tree.exists(selected_id):
            self.tree.selection_set(selected_id)
            self.tree.focus(selected_id)

    def reset_filters(self) -> None:
        self.filter_from_var.set("")
        self.filter_to_var.set("")
        self.search_var.set("")
        self._set_placeholder(self.filter_from_entry, self.filter_from_var, DATE_HINT)
        self._set_placeholder(self.filter_to_entry, self.filter_to_var, DATE_HINT)
        self.refresh_entries()

    def clear_search(self) -> None:
        self.search_var.set("")
        self.refresh_entries()

    def delete_selected_entry(self) -> None:
        selected = self.tree.selection()
        if not selected:
            messagebox.showinfo("Info", "Select an entry first.")
            return
        entry_id = int(selected[0])
        if not messagebox.askyesno("Confirm", "Delete selected entry?"):
            return
        try:
            self.db.delete_entry(entry_id)
        except ValueError as exc:
            messagebox.showerror("Error", str(exc))
            return
        self.refresh_entries()
        self.refresh_stats()

    def open_edit_entry_dialog(self, silent_if_none: bool = False) -> None:
        selected = self.tree.selection()
        if not selected:
            if not silent_if_none:
                messagebox.showinfo("Info", "Select an entry first.")
            return

        entry_iid = selected[0]
        entry_id = int(entry_iid)
        values = self.tree.item(entry_iid, "values")
        if len(values) < 5:
            messagebox.showerror("Error", "Selected row is invalid.")
            return

        start_text = str(values[0])
        end_text = str(values[1])
        project_text = str(values[2])
        description_text = str(values[3])

        dialog = tk.Toplevel(self)
        dialog.title("Edit Entry")
        dialog.transient(self)
        dialog.grab_set()
        dialog.resizable(False, False)

        container = ttk.Frame(dialog, padding=12)
        container.grid(row=0, column=0, sticky="nsew")
        container.columnconfigure(1, weight=1)

        project_var = tk.StringVar(value=project_text)
        desc_var = tk.StringVar(value=description_text)
        start_var = tk.StringVar(value=start_text)
        end_var = tk.StringVar(value=end_text)

        ttk.Label(container, text="Project").grid(row=0, column=0, sticky="w")
        project_combo = ttk.Combobox(
            container,
            textvariable=project_var,
            values=list(self.project_combo["values"]),
            state="readonly",
            width=30,
        )
        project_combo.grid(row=0, column=1, sticky="ew", padx=(8, 0))

        ttk.Label(container, text="Description").grid(row=1, column=0, sticky="w", pady=(8, 0))
        ttk.Entry(container, textvariable=desc_var, width=40).grid(
            row=1, column=1, sticky="ew", padx=(8, 0), pady=(8, 0)
        )

        ttk.Label(container, text=f"Start ({DATETIME_HINT})").grid(
            row=2, column=0, sticky="w", pady=(8, 0)
        )
        ttk.Entry(container, textvariable=start_var, width=26).grid(
            row=2, column=1, sticky="ew", padx=(8, 0), pady=(8, 0)
        )

        ttk.Label(container, text=f"End ({DATETIME_HINT})").grid(
            row=3, column=0, sticky="w", pady=(8, 0)
        )
        ttk.Entry(container, textvariable=end_var, width=26).grid(
            row=3, column=1, sticky="ew", padx=(8, 0), pady=(8, 0)
        )

        buttons = ttk.Frame(container)
        buttons.grid(row=4, column=0, columnspan=2, sticky="e", pady=(12, 0))

        def save_edit() -> None:
            project_id = self._get_project_id(project_var.get())
            if project_id is None:
                messagebox.showerror("Validation", "Select a valid project.", parent=dialog)
                return

            try:
                start_dt = datetime.strptime(start_var.get().strip(), DATETIME_FMT)
                end_dt = datetime.strptime(end_var.get().strip(), DATETIME_FMT)
            except ValueError:
                messagebox.showerror(
                    "Invalid date format",
                    f"Use format: {DATETIME_HINT}",
                    parent=dialog,
                )
                return

            try:
                self.db.update_entry(
                    entry_id=entry_id,
                    project_id=project_id,
                    description=desc_var.get().strip(),
                    start_dt=start_dt,
                    end_dt=end_dt,
                )
            except ValueError as exc:
                messagebox.showerror("Validation", str(exc), parent=dialog)
                return
            except Exception as exc:
                messagebox.showerror("Error", f"Failed to update entry: {exc}", parent=dialog)
                return

            dialog.destroy()
            self.refresh_entries()
            self.refresh_stats()
            if self.tree.exists(str(entry_id)):
                self.tree.selection_set(str(entry_id))
                self.tree.focus(str(entry_id))

        ttk.Button(buttons, text="Cancel", command=dialog.destroy).grid(row=0, column=0, padx=(0, 6))
        ttk.Button(buttons, text="Save", command=save_edit).grid(row=0, column=1)

        def on_save_shortcut(_event: tk.Event) -> str:
            save_edit()
            return "break"

        def on_cancel_shortcut(_event: tk.Event) -> str:
            dialog.destroy()
            return "break"

        dialog.bind("<Control-s>", on_save_shortcut)
        dialog.bind("<Escape>", on_cancel_shortcut)

        dialog.update_idletasks()
        width = dialog.winfo_width()
        height = dialog.winfo_height()
        x = self.winfo_rootx() + (self.winfo_width() - width) // 2
        y = self.winfo_rooty() + (self.winfo_height() - height) // 2
        dialog.geometry(f"+{x}+{y}")
        dialog.focus_set()
        dialog.wait_window()

    def export_csv(self) -> None:
        try:
            from_date, to_date = self._parse_filter_dates()
        except ValueError as exc:
            messagebox.showerror("Invalid filter", str(exc))
            return

        rows = self.db.list_entries(from_date, to_date)
        rows = self._apply_search_and_sort(rows)
        if not rows:
            messagebox.showinfo("Info", "No entries to export.")
            return

        path = filedialog.asksaveasfilename(
            title="Export CSV",
            defaultextension=".csv",
            filetypes=[("CSV", "*.csv"), ("All files", "*.*")],
            initialfile="time_entries.csv",
        )
        if not path:
            return

        with open(path, "w", encoding="utf-8-sig", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(["id", "project", "description", "start_time", "end_time", "duration_seconds"])
            for row in rows:
                writer.writerow(
                    [
                        row["id"],
                        row["project_name"],
                        row["description"],
                        row["start_time"],
                        row["end_time"],
                        row["duration_seconds"],
                    ]
                )

        messagebox.showinfo("Done", f"Exported to:\n{path}")

    def _active_overlap_seconds(self, period_start: datetime, period_end: datetime) -> int:
        if self.active_start is None:
            return 0
        now = datetime.now().replace(microsecond=0)
        overlap_start = max(self.active_start, period_start)
        overlap_end = min(now, period_end)
        if overlap_end <= overlap_start:
            return 0
        return int((overlap_end - overlap_start).total_seconds())

    def refresh_stats(self) -> None:
        now = datetime.now().replace(microsecond=0)
        today_start = datetime.combine(date.today(), time.min)
        tomorrow_start = today_start + timedelta(days=1)

        week_start = today_start - timedelta(days=today_start.weekday())
        week_end = week_start + timedelta(days=7)

        month_start = today_start.replace(day=1)
        if month_start.month == 12:
            month_end = month_start.replace(year=month_start.year + 1, month=1, day=1)
        else:
            month_end = month_start.replace(month=month_start.month + 1, day=1)

        today_total = self.db.total_seconds_between(today_start, tomorrow_start)
        week_total = self.db.total_seconds_between(week_start, week_end)
        month_total = self.db.total_seconds_between(month_start, month_end)

        today_total += self._active_overlap_seconds(today_start, tomorrow_start)
        week_total += self._active_overlap_seconds(week_start, week_end)
        month_total += self._active_overlap_seconds(month_start, month_end)

        self.today_total_var.set(f"Today: {format_seconds(today_total)}")
        self.week_total_var.set(f"This week: {format_seconds(week_total)}")
        self.month_total_var.set(f"This month: {format_seconds(month_total)}")

    def _update_timer(self) -> None:
        if self.active_start is not None:
            elapsed = int((datetime.now().replace(microsecond=0) - self.active_start).total_seconds())
            self.timer_var.set(format_seconds(elapsed))
            if self.active_project_name:
                self.status_var.set(
                    f"Tracking: {self.active_project_name} (since {self.active_start:%H:%M})"
                )
        else:
            self.timer_var.set("00:00:00")

        self._tick_counter += 1
        if self._tick_counter % 10 == 0:
            self.refresh_stats()

        self.after(1000, self._update_timer)

    def on_close(self) -> None:
        if self.active_start is not None:
            decision = messagebox.askyesnocancel(
                "Active timer",
                "An active timer is running.\n\n"
                "Yes: stop and save before exit.\n"
                "No: exit and keep timer state.\n"
                "Cancel: stay in the app.",
            )
            if decision is None:
                return
            if decision is True:
                self.stop_session()
                if self.active_start is not None:
                    return

        self.db.close()
        self.destroy()
