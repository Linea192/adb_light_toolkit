"""ADByte Lite — a focused, grayscale ADB desktop utility.

Run with: python main.py
Requires: customtkinter (see requirements.txt)
"""

from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import threading
import time
import zipfile
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
import tkinter as tk

try:
    import customtkinter as ctk
except ImportError as exc:
    raise SystemExit(
        "CustomTkinter is required. Install it with: python -m pip install -r requirements.txt"
    ) from exc

from adb_service import ADBService


APP_NAME = "ADByte Lite"


def _read_app_version() -> str:
    """Read the version bundled by the source checkout or PyInstaller build."""
    bundled_dir = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    candidates = (bundled_dir / "VERSION", Path(__file__).resolve().with_name("VERSION"))
    for version_file in candidates:
        try:
            value = version_file.read_text(encoding="utf-8-sig").strip()
            if value:
                return value
        except OSError:
            continue
    return "2.0.0"


APP_VERSION = _read_app_version()

# These are the only colors used by the interface. Every value is taken from
# the supplied Light / Dark reference swatches.
PALETTES = {
    "Light": {
        "app_bg": "#FFFFFF",
        "sidebar": "#F5F5F5",
        "surface": "#FAFAFA",
        "surface_alt": "#F5F5F5",
        "surface_deep": "#E5E5E5",
        "border": "#E5E5E5",
        "text": "#262626",
        "heading": "#0A0A0A",
        "muted": "#737373",
        "faint": "#A3A3A3",
        "strong": "#171717",
        "inverse": "#FAFAFA",
        "button_hover": "#D4D4D4",
        "selection": "#D4D4D4",
        "log_bg": "#FAFAFA",
        "grid": "#E5E5E5",
        "line_primary": "#262626",
        "line_secondary": "#737373",
        "line_tertiary": "#A3A3A3",
        "nav_active_bg": "#171717",
        "nav_active_text": "#FAFAFA",
        "input_bg": "#FFFFFF",
        "disabled": "#A3A3A3",
    },
    "Dark": {
        "app_bg": "#000000",
        "sidebar": "#0A0A0A",
        "surface": "#0A0A0A",
        "surface_alt": "#171717",
        "surface_deep": "#262626",
        "border": "#262626",
        "text": "#E5E5E5",
        "heading": "#FAFAFA",
        "muted": "#A3A3A3",
        "faint": "#8A8A8A",
        "strong": "#F5F5F5",
        "inverse": "#000000",
        "button_hover": "#373737",
        "selection": "#525252",
        "log_bg": "#0A0A0A",
        "grid": "#262626",
        "line_primary": "#FAFAFA",
        "line_secondary": "#A3A3A3",
        "line_tertiary": "#525252",
        "nav_active_bg": "#F5F5F5",
        "nav_active_text": "#000000",
        "input_bg": "#171717",
        "disabled": "#525252",
    },
}

PAGES = {
    "apps": ("Applications", "Browse, install, and manage packages on your Android device."),
    "files": ("File transfer", "Move files between your computer and the connected device."),
    "commands": ("Device commands", "Run common ADB actions without typing commands manually."),
    "performance": ("Performance", "Adjust Android animation and display settings, and view the monitor preview."),
    "root": ("Root tools", "Advanced controls for devices that provide working root access."),
    "quick": ("Quick install", "Keep APK and XAPK shortcuts for packages you install often."),
}


class ADBManager(ctk.CTk):
    """Main desktop application. ADB execution is delegated to ADBService."""

    def __init__(self) -> None:
        super().__init__()
        self.root = self  # Retained as a compatibility alias for the old app.
        self._ui_thread = threading.current_thread()
        self._closing = False
        self._monitor_after_id: str | None = None
        self._theme_widgets: list[tuple[object, str, str]] = []
        self._nav_buttons: dict[str, ctk.CTkButton] = {}
        self._pages: dict[str, ctk.CTkScrollableFrame] = {}
        self._active_page = "apps"
        self.current_theme = "Dark"
        self._load_config()

        self.adb_service = ADBService(self.saved_adb_path)
        self.monitoring = True
        self.last_net_stats: dict[str, object] = {}
        self.shortcuts: list[dict[str, str]] = []
        self.apps_rows: list[tuple[str, str, str]] = []

        self.connection_status = tk.StringVar(value="Disconnected")
        self.root_status = tk.StringVar(value="Root: Checking…")

        self.title(f"{APP_NAME} v{APP_VERSION}  ·  Android Debug Bridge")
        self.geometry("1220x850")
        self.minsize(1050, 720)
        self.protocol("WM_DELETE_WINDOW", self.on_closing)

        self._build_shell()
        self._build_pages()
        self.apply_theme()
        self.show_page("apps")
        self.load_shortcuts()

        self.check_connection()
        self.monitor_performance()

    # ------------------------------------------------------------------
    # Configuration and theme
    # ------------------------------------------------------------------
    @property
    def palette(self) -> dict[str, str]:
        return PALETTES[self.current_theme]

    @property
    def config_dir(self) -> Path:
        return Path.home() / ".adbyte_lite"

    @property
    def config_file(self) -> Path:
        return self.config_dir / "config.json"

    @property
    def shortcuts_file(self) -> Path:
        # Keep the original file path so existing ADByte / ADB Manager
        # shortcut lists continue to load without manual migration.
        return Path.home() / ".adb_manager_pro" / "shortcuts.json"

    def _load_config(self) -> None:
        self.saved_adb_path: str | None = None
        config_path = Path.home() / ".adbyte_lite" / "config.json"
        try:
            if config_path.is_file():
                with config_path.open("r", encoding="utf-8") as handle:
                    data = json.load(handle)
                if isinstance(data, dict):
                    theme = data.get("theme")
                    if theme in PALETTES:
                        self.current_theme = theme
                    adb_path = data.get("adb_path")
                    if isinstance(adb_path, str) and adb_path.strip():
                        self.saved_adb_path = adb_path.strip()
        except (OSError, json.JSONDecodeError, TypeError) as exc:
            print(f"Could not load settings: {exc}")

    def _save_config(self) -> None:
        try:
            self.config_dir.mkdir(parents=True, exist_ok=True)
            data = {
                "theme": self.current_theme,
                "adb_path": str(self.adb_service.adb_path) if self.adb_service.adb_path else "",
            }
            temp_file = self.config_file.with_suffix(".tmp")
            with temp_file.open("w", encoding="utf-8") as handle:
                json.dump(data, handle, indent=2)
            temp_file.replace(self.config_file)
        except OSError as exc:
            self.log(f"Settings could not be saved: {exc}")

    def change_theme(self) -> None:
        self.current_theme = "Light" if self.current_theme == "Dark" else "Dark"
        self.apply_theme()
        self._save_config()

    def apply_theme(self) -> None:
        """Apply the selected grayscale swatches to every registered widget."""
        p = self.palette
        self.configure(fg_color=p["app_bg"])
        for widget, kind, role in list(self._theme_widgets):
            try:
                if not widget.winfo_exists():
                    continue
                if kind == "frame":
                    widget.configure(
                        fg_color="transparent" if role == "transparent" else p[role],
                        border_color=p["border"],
                    )
                elif kind == "label":
                    widget.configure(text_color=p[role])
                elif kind == "button":
                    if role == "primary":
                        widget.configure(fg_color=p["strong"], hover_color=p["button_hover"],
                                         text_color=p["inverse"], border_color=p["strong"])
                    elif role == "nav":
                        active = getattr(widget, "_adbyte_active", False)
                        widget.configure(
                            fg_color=p["nav_active_bg"] if active else "transparent",
                            hover_color=p["surface_deep"],
                            text_color=p["nav_active_text"] if active else p["muted"],
                            border_color="transparent",
                        )
                    elif role == "ghost":
                        widget.configure(fg_color="transparent", hover_color=p["surface_alt"],
                                         text_color=p["muted"], border_color="transparent")
                    else:
                        widget.configure(fg_color=p["surface_alt"], hover_color=p["button_hover"],
                                         text_color=p["text"], border_color=p["border"])
                elif kind == "entry":
                    widget.configure(fg_color=p["input_bg"], text_color=p["text"],
                                     placeholder_text_color=p["muted"], border_color=p["border"])
                elif kind == "textbox":
                    widget.configure(fg_color=p["log_bg"], text_color=p["text"],
                                     border_color=p["border"])
                elif kind == "option":
                    widget.configure(fg_color=p["input_bg"], button_color=p["surface_deep"],
                                     button_hover_color=p["button_hover"], text_color=p["text"],
                                     dropdown_fg_color=p["surface"], dropdown_text_color=p["text"],
                                     dropdown_hover_color=p["surface_deep"])
                elif kind == "switch":
                    widget.configure(text_color=p["text"], fg_color=p["surface_deep"],
                                     progress_color=p["strong"], button_color=p["strong"],
                                     button_hover_color=p["muted"], border_color=p["border"])
                elif kind == "slider":
                    widget.configure(fg_color=p["surface_deep"], progress_color=p["strong"],
                                     button_color=p["strong"], button_hover_color=p["muted"])
                elif kind == "scroll":
                    widget.configure(fg_color=p["app_bg"], scrollbar_fg_color=p["surface_alt"],
                                     scrollbar_button_color=p["surface_deep"],
                                     scrollbar_button_hover_color=p["muted"])
                elif kind == "canvas":
                    widget.configure(bg=p["surface"], highlightbackground=p["border"])
                elif kind == "tkframe":
                    widget.configure(bg=p["surface"])
            except (tk.TclError, AttributeError):
                continue

        self._style_treeview()
        if hasattr(self, "theme_button"):
            self.theme_button.configure(text=f"Switch to {'Light' if self.current_theme == 'Dark' else 'Dark'}")
        if hasattr(self, "adb_path_label"):
            self._refresh_adb_path_label()
        self._update_nav_states()
        if hasattr(self, "canvas"):
            self.draw_performance_graph()

    def _register(self, widget: object, kind: str, role: str) -> object:
        self._theme_widgets.append((widget, kind, role))
        return widget

    # Widget factories keep styling consistent and make theme changes central.
    def _frame(self, parent, role: str = "surface", *, corner: int = 14,
               border: int = 1, **kwargs) -> ctk.CTkFrame:
        color = "transparent" if role == "transparent" else self.palette[role]
        widget = ctk.CTkFrame(parent, fg_color=color, corner_radius=corner,
                              border_width=border, border_color=self.palette["border"], **kwargs)
        return self._register(widget, "frame", role)  # type: ignore[return-value]

    def _label(self, parent, text: str = "", role: str = "text", *, size: int = 12,
               weight: str = "normal", **kwargs) -> ctk.CTkLabel:
        widget = ctk.CTkLabel(parent, text=text, text_color=self.palette[role],
                              font=ctk.CTkFont(family="Segoe UI", size=size, weight=weight), **kwargs)
        return self._register(widget, "label", role)  # type: ignore[return-value]

    def _button(self, parent, text: str, command=None, role: str = "secondary", *,
                width: int | None = None, height: int = 36, **kwargs) -> ctk.CTkButton:
        p = self.palette
        if role == "primary":
            fg, hover, text_color = p["strong"], p["button_hover"], p["inverse"]
        elif role == "ghost" or role == "nav":
            fg, hover, text_color = "transparent", p["surface_alt"], p["muted"]
        else:
            fg, hover, text_color = p["surface_alt"], p["button_hover"], p["text"]
        widget = ctk.CTkButton(
            parent, text=text, command=command, width=width if width is not None else 140, height=height,
            corner_radius=10, border_width=1 if role == "secondary" else 0,
            border_color=p["border"], fg_color=fg, hover_color=hover,
            text_color=text_color, font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            **kwargs,
        )
        widget._adbyte_active = False
        return self._register(widget, "button", role)  # type: ignore[return-value]

    def _entry(self, parent, *, placeholder: str = "", width: int = 240,
               textvariable=None, **kwargs) -> ctk.CTkEntry:
        widget = ctk.CTkEntry(
            parent, width=width, height=36, corner_radius=9, border_width=1,
            fg_color=self.palette["input_bg"], border_color=self.palette["border"],
            text_color=self.palette["text"], placeholder_text_color=self.palette["muted"],
            placeholder_text=placeholder, textvariable=textvariable, **kwargs,
        )
        return self._register(widget, "entry", "entry")  # type: ignore[return-value]

    def _option(self, parent, values: list[str], variable: tk.StringVar,
                *, width: int = 170) -> ctk.CTkOptionMenu:
        p = self.palette
        widget = ctk.CTkOptionMenu(
            parent, values=values, variable=variable, width=width, height=36,
            corner_radius=9, fg_color=p["input_bg"], button_color=p["surface_deep"],
            button_hover_color=p["button_hover"], text_color=p["text"],
            dropdown_fg_color=p["surface"], dropdown_text_color=p["text"],
            dropdown_hover_color=p["surface_deep"], font=ctk.CTkFont(family="Segoe UI", size=12),
        )
        return self._register(widget, "option", "option")  # type: ignore[return-value]

    def _switch(self, parent, text: str, variable: tk.Variable, command=None) -> ctk.CTkSwitch:
        p = self.palette
        widget = ctk.CTkSwitch(
            parent, text=text, variable=variable, command=command,
            text_color=p["text"], progress_color=p["strong"], fg_color=p["surface_deep"],
            button_color=p["strong"], button_hover_color=p["muted"],
            font=ctk.CTkFont(family="Segoe UI", size=12),
        )
        return self._register(widget, "switch", "switch")  # type: ignore[return-value]

    def _slider(self, parent, *, from_: float, to: float, variable: tk.Variable,
                command=None, width: int = 260) -> ctk.CTkSlider:
        p = self.palette
        widget = ctk.CTkSlider(
            parent, from_=from_, to=to, variable=variable, command=command,
            width=width, progress_color=p["strong"], fg_color=p["surface_deep"],
            button_color=p["strong"], button_hover_color=p["muted"],
        )
        return self._register(widget, "slider", "slider")  # type: ignore[return-value]

    def _textbox(self, parent, *, height: int = 120) -> ctk.CTkTextbox:
        p = self.palette
        widget = ctk.CTkTextbox(
            parent, height=height, corner_radius=12, border_width=1,
            border_color=p["border"], fg_color=p["log_bg"], text_color=p["text"],
            font=ctk.CTkFont(family="Consolas", size=10), wrap="word",
        )
        return self._register(widget, "textbox", "textbox")  # type: ignore[return-value]

    def _scrollable(self, parent, *, corner: int = 14) -> ctk.CTkScrollableFrame:
        p = self.palette
        widget = ctk.CTkScrollableFrame(
            parent, fg_color=p["app_bg"], corner_radius=corner,
            scrollbar_fg_color=p["surface_alt"],
            scrollbar_button_color=p["surface_deep"],
            scrollbar_button_hover_color=p["muted"],
        )
        return self._register(widget, "scroll", "scroll")  # type: ignore[return-value]

    def _style_treeview(self) -> None:
        if not hasattr(self, "tree"):
            return
        p = self.palette
        style = ttk.Style(self)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        style.configure(
            "ADByte.Treeview", background=p["surface"], foreground=p["text"],
            fieldbackground=p["surface"], borderwidth=0, rowheight=34,
            font=("Segoe UI", 10), relief="flat",
        )
        style.map(
            "ADByte.Treeview",
            background=[("selected", p["selection"])],
            foreground=[("selected", p["heading"])],
        )
        style.configure(
            "ADByte.Treeview.Heading", background=p["surface_alt"],
            foreground=p["muted"], borderwidth=0, relief="flat",
            font=("Segoe UI", 9, "bold"), padding=(10, 9),
        )
        style.map("ADByte.Treeview.Heading", background=[("active", p["surface_deep"])])
        style.configure("ADByte.Vertical.TScrollbar", background=p["surface_alt"],
                        troughcolor=p["surface"], bordercolor=p["surface"])

    # ------------------------------------------------------------------
    # Application shell and navigation
    # ------------------------------------------------------------------
    def _build_shell(self) -> None:
        self.grid_rowconfigure(0, weight=1)
        self.grid_columnconfigure(1, weight=1)

        self.sidebar = self._frame(self, "sidebar", corner=0, border=0, width=232)
        self.sidebar.grid(row=0, column=0, sticky="nsew")
        self.sidebar.grid_propagate(False)
        self.sidebar.grid_columnconfigure(0, weight=1)

        brand = self._frame(self.sidebar, "transparent", corner=0, border=0)
        brand.pack(fill="x", padx=22, pady=(26, 28))
        self._label(brand, "ADByte", "heading", size=25, weight="bold").pack(anchor="w")
        self._label(brand, "L I T E   /   A D B   T O O L K I T", "muted", size=9).pack(anchor="w", pady=(3, 0))

        self._label(self.sidebar, "WORKSPACE", "faint", size=9, weight="bold").pack(anchor="w", padx=24, pady=(0, 10))
        nav_items = [
            ("apps", "Applications", "01"),
            ("files", "File transfer", "02"),
            ("commands", "Device commands", "03"),
            ("performance", "Performance", "04"),
            ("root", "Root tools", "05"),
            ("quick", "Quick install", "06"),
        ]
        nav_box = self._frame(self.sidebar, "transparent", corner=0, border=0)
        nav_box.pack(fill="x", padx=12)
        for key, title, number in nav_items:
            btn = self._button(
                nav_box, f"{number}    {title}",
                command=lambda page=key: self.show_page(page), role="nav", height=42,
                anchor="w",
            )
            btn.pack(fill="x", pady=3)
            self._nav_buttons[key] = btn

        spacer = ctk.CTkFrame(self.sidebar, fg_color="transparent", height=12)
        spacer.pack(fill="both", expand=True)

        adb_card = self._frame(self.sidebar, "surface", corner=14)
        adb_card.pack(fill="x", padx=14, pady=(8, 16))
        self._label(adb_card, "ADB BRIDGE", "faint", size=9, weight="bold").pack(anchor="w", padx=14, pady=(13, 5))
        self.adb_path_label = self._label(adb_card, "Searching for adb…", "muted", size=10,
                                          justify="left", wraplength=175)
        self.adb_path_label.pack(anchor="w", fill="x", padx=14)
        self._button(adb_card, "Choose adb executable", self.select_adb_path,
                     role="secondary", height=32).pack(fill="x", padx=12, pady=12)
        self._button(self.sidebar, "About ADByte Lite", self.show_about, role="ghost", height=34).pack(
            fill="x", padx=14, pady=(0, 14)
        )

        self.main_area = self._frame(self, "app_bg", corner=0, border=0)
        self.main_area.grid(row=0, column=1, sticky="nsew")
        self.main_area.grid_rowconfigure(2, weight=1)
        self.main_area.grid_columnconfigure(0, weight=1)

        top = self._frame(self.main_area, "transparent", corner=0, border=0)
        top.grid(row=0, column=0, sticky="ew", padx=28, pady=(24, 10))
        top.grid_columnconfigure(0, weight=1)
        title_stack = self._frame(top, "transparent", corner=0, border=0)
        title_stack.grid(row=0, column=0, sticky="w")
        self.page_title = self._label(title_stack, "Applications", "heading", size=25, weight="bold")
        self.page_title.pack(anchor="w")
        self.page_subtitle = self._label(title_stack, PAGES["apps"][1], "muted", size=11)
        self.page_subtitle.pack(anchor="w", pady=(3, 0))

        actions = self._frame(top, "transparent", corner=0, border=0)
        actions.grid(row=0, column=1, sticky="e")
        self.theme_button = self._button(actions, "Switch to Light", self.change_theme, role="ghost", height=34)
        self.theme_button.pack(side="left", padx=(0, 7))
        self._button(actions, "Recheck device", self.check_connection, role="secondary", height=34).pack(side="left")

        status = self._frame(self.main_area, "surface", corner=13)
        status.grid(row=1, column=0, sticky="ew", padx=28, pady=(0, 12))
        status.grid_columnconfigure(1, weight=1)
        self._label(status, "DEVICE", "faint", size=9, weight="bold").grid(row=0, column=0, padx=(14, 8), pady=11)
        self.status_label = self._label(status, textvariable=self.connection_status, role="heading", size=11, weight="bold")
        self.status_label.grid(row=0, column=1, sticky="w", pady=11)
        self._label(status, "ROOT", "faint", size=9, weight="bold").grid(row=0, column=2, padx=(15, 8), pady=11)
        self.root_label = self._label(status, textvariable=self.root_status, role="muted", size=10)
        self.root_label.grid(row=0, column=3, padx=(0, 14), pady=11)

        self.page_area = self._frame(self.main_area, "app_bg", corner=0, border=0)
        self.page_area.grid(row=2, column=0, sticky="nsew", padx=28, pady=(0, 8))
        self.page_area.grid_rowconfigure(0, weight=1)
        self.page_area.grid_columnconfigure(0, weight=1)

        self._build_log_panel()

    def _build_log_panel(self) -> None:
        self.log_panel = self._frame(self.main_area, "surface", corner=14)
        self.log_panel.grid(row=3, column=0, sticky="ew", padx=28, pady=(0, 18))
        self.log_panel.grid_columnconfigure(0, weight=1)
        header = self._frame(self.log_panel, "transparent", corner=0, border=0)
        header.pack(fill="x", padx=14, pady=(9, 5))
        self._label(header, "ACTIVITY LOG", "faint", size=9, weight="bold").pack(side="left")
        self._button(header, "Clear", self.clear_log, role="ghost", width=54, height=26).pack(side="right")
        self.log_area = self._textbox(self.log_panel, height=112)
        self.log_area.pack(fill="both", expand=True, padx=10, pady=(0, 10))
        self.log_area.configure(state="disabled")

    def _build_pages(self) -> None:
        for key in PAGES:
            page = self._scrollable(self.page_area)
            self._pages[key] = page

        self.setup_apps_tab(self._pages["apps"])
        self.setup_file_tab(self._pages["files"])
        self.setup_cmd_tab(self._pages["commands"])
        self.setup_perf_tab(self._pages["performance"])
        self.setup_root_tab(self._pages["root"])
        self.setup_quick_tab(self._pages["quick"])

    def show_page(self, page: str) -> None:
        if page not in self._pages:
            return
        for frame in self._pages.values():
            frame.pack_forget()
        self._pages[page].pack(fill="both", expand=True)
        self._active_page = page
        self.page_title.configure(text=PAGES[page][0])
        self.page_subtitle.configure(text=PAGES[page][1])
        self._update_nav_states()

    def _update_nav_states(self) -> None:
        p = self.palette
        for key, button in self._nav_buttons.items():
            active = key == self._active_page
            button._adbyte_active = active
            try:
                button.configure(
                    fg_color=p["nav_active_bg"] if active else "transparent",
                    hover_color=p["surface_deep"],
                    text_color=p["nav_active_text"] if active else p["muted"],
                )
            except tk.TclError:
                pass

    def _refresh_adb_path_label(self) -> None:
        path = self.adb_service.adb_path
        text = str(path) if path else "ADB not configured"
        self.adb_path_label.configure(text=text)

    def select_adb_path(self) -> None:
        path = filedialog.askopenfilename(
            parent=self,
            title="Select Android Debug Bridge",
            filetypes=[("ADB executable", "adb.exe"), ("All files", "*.*")],
        )
        if not path:
            return
        try:
            self.adb_service.set_adb_path(path)
            self._refresh_adb_path_label()
            self._save_config()
            self.log(f"ADB executable set to: {path}")
            self.check_connection()
        except (OSError, ValueError) as exc:
            messagebox.showerror("Invalid ADB path", str(exc), parent=self)

    # ------------------------------------------------------------------
    # Shared UI helpers
    # ------------------------------------------------------------------
    def _card(self, parent, title: str, description: str = ""):
        card = self._frame(parent, "surface", corner=15, border=1)
        head = self._frame(card, "transparent", corner=0, border=0)
        head.pack(fill="x", padx=18, pady=(16, 6))
        self._label(head, title, "heading", size=14, weight="bold").pack(anchor="w")
        if description:
            self._label(head, description, "muted", size=10, justify="left", wraplength=760).pack(anchor="w", pady=(3, 0))
        body = self._frame(card, "transparent", corner=0, border=0)
        body.pack(fill="both", expand=True, padx=18, pady=(8, 17))
        return card, body

    def _field(self, parent, label: str, default: str = "", *, placeholder: str = "") -> ctk.CTkEntry:
        wrapper = self._frame(parent, "transparent", corner=0, border=0)
        wrapper.pack(fill="x", pady=6)
        self._label(wrapper, label, "muted", size=10, weight="bold").pack(anchor="w", pady=(0, 5))
        entry = self._entry(wrapper, placeholder=placeholder, width=400)
        entry.pack(fill="x")
        if default:
            entry.insert(0, default)
        return entry

    def _action_row(self, parent, *buttons) -> None:
        row = self._frame(parent, "transparent", corner=0, border=0)
        row.pack(fill="x", pady=(10, 0))
        for button in buttons:
            button.pack(side="left", padx=(0, 8))

    # ------------------------------------------------------------------
    # Applications page
    # ------------------------------------------------------------------
    def setup_apps_tab(self, parent) -> None:
        toolbar = self._frame(parent, "surface", corner=14)
        toolbar.pack(fill="x", padx=2, pady=(2, 12))
        toolbar.grid_columnconfigure(0, weight=1)
        self.app_search = self._entry(toolbar, placeholder="Filter by app or package name…", width=300)
        self.app_search.grid(row=0, column=0, sticky="ew", padx=14, pady=12)
        self.app_search.bind("<KeyRelease>", lambda _event: self.filter_apps())
        self.app_count_label = self._label(toolbar, "No app list loaded", "muted", size=10)
        self.app_count_label.grid(row=0, column=1, padx=14, pady=12)
        self._button(toolbar, "Refresh list", self.refresh_apps_list, role="secondary", height=34).grid(row=0, column=2, padx=(0, 12), pady=10)

        table_card = self._frame(parent, "surface", corner=15)
        table_card.pack(fill="both", expand=True, padx=2, pady=(0, 12))
        table_wrap = tk.Frame(table_card, bg=self.palette["surface"], bd=0, highlightthickness=0)
        self._register(table_wrap, "tkframe", "tkframe")
        table_wrap.pack(fill="both", expand=True, padx=12, pady=12)

        columns = ("app_name", "package_name", "status")
        self.tree = ttk.Treeview(table_wrap, columns=columns, show="headings",
                                 selectmode="browse", style="ADByte.Treeview")
        self.tree.heading("app_name", text="APPLICATION")
        self.tree.heading("package_name", text="PACKAGE NAME")
        self.tree.heading("status", text="STATE")
        self.tree.column("app_name", width=260, anchor="w")
        self.tree.column("package_name", width=420, anchor="w")
        self.tree.column("status", width=110, anchor="center")
        scrollbar = ttk.Scrollbar(table_wrap, orient="vertical", command=self.tree.yview,
                                  style="ADByte.Vertical.TScrollbar")
        self.tree.configure(yscrollcommand=scrollbar.set)
        self.tree.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")
        self.tree.insert("", "end", values=("Connect a device and refresh", "", "—"))

        actions = self._frame(parent, "transparent", corner=0, border=0)
        actions.pack(fill="x", padx=2, pady=(0, 5))
        self.install_btn = self._button(actions, "Install APK", self.install_app, role="primary")
        self.xapk_btn = self._button(actions, "Install XAPK", self.install_xapk)
        self.uninstall_btn = self._button(actions, "Uninstall", self.uninstall_app)
        self.disable_btn = self._button(actions, "Disable", self.disable_app)
        self.enable_btn = self._button(actions, "Enable", self.enable_app)
        self.cache_btn = self._button(actions, "Clear app data", self.clear_app_cache)
        for index, button in enumerate((self.install_btn, self.xapk_btn, self.uninstall_btn,
                                        self.disable_btn, self.enable_btn, self.cache_btn)):
            button.pack(side="left", padx=(0, 7), pady=3)

    def filter_apps(self) -> None:
        if not hasattr(self, "tree"):
            return
        term = self.app_search.get().strip().casefold()
        for item in self.tree.get_children():
            self.tree.delete(item)
        visible = [row for row in self.apps_rows if not term or term in row[0].casefold() or term in row[1].casefold()]
        for row in visible:
            self.tree.insert("", "end", values=row)
        self.app_count_label.configure(text=f"{len(visible)} of {len(self.apps_rows)} apps")

    # ------------------------------------------------------------------
    # File transfer page
    # ------------------------------------------------------------------
    def setup_file_tab(self, parent) -> None:
        parent.grid_columnconfigure(0, weight=1)
        parent.grid_columnconfigure(1, weight=1)

        pull_card, pull_body = self._card(parent, "Pull from device", "Copy a file or folder from Android storage to this computer.")
        pull_card.grid(row=0, column=0, sticky="nsew", padx=(2, 7), pady=2)
        self.pull_src = self._field(pull_body, "DEVICE SOURCE PATH", "/sdcard/Download/")
        self.pull_dest = self._field(pull_body, "COMPUTER DESTINATION", str(Path.home() / "Downloads"))
        self.pull_browse_btn = self._button(pull_body, "Browse folder", self.browse_dest)
        self.pull_btn = self._button(pull_body, "Pull file", self.pull_file, role="primary")
        self.pull_browse_btn.pack(side="left", padx=(0, 8), pady=(9, 0))
        self.pull_btn.pack(side="left", pady=(9, 0))

        push_card, push_body = self._card(parent, "Push to device", "Send a local file to a folder on the connected Android device.")
        push_card.grid(row=0, column=1, sticky="nsew", padx=(7, 2), pady=2)
        self.push_src = self._field(push_body, "COMPUTER SOURCE FILE")
        self.push_dest = self._field(push_body, "DEVICE DESTINATION PATH", "/sdcard/Download/")
        self.push_browse_btn = self._button(push_body, "Browse file", self.browse_src)
        self.push_btn = self._button(push_body, "Push file", self.push_file, role="primary")
        self.push_browse_btn.pack(side="left", padx=(0, 8), pady=(9, 0))
        self.push_btn.pack(side="left", pady=(9, 0))

    # ------------------------------------------------------------------
    # Device commands page
    # ------------------------------------------------------------------
    def setup_cmd_tab(self, parent) -> None:
        actions = [
            ("Reboot", "Restart Android normally.", ["reboot"]),
            ("Bootloader", "Restart into the bootloader interface.", ["reboot", "bootloader"]),
            ("Recovery", "Restart into recovery mode.", ["reboot", "recovery"]),
            ("Screenshot", "Save a screenshot to /sdcard/screenshot.png.", ["shell", "screencap", "-p", "/sdcard/screenshot.png"]),
            ("Device properties", "Print Android system properties.", ["shell", "getprop"]),
            ("List devices", "Show ADB-connected devices and their states.", ["devices", "-l"]),
        ]
        self.cmd_buttons = []
        for index, (title, description, command) in enumerate(actions):
            row, col = divmod(index, 3)
            card = self._frame(parent, "surface", corner=14)
            card.grid(row=row, column=col, sticky="nsew", padx=5, pady=5)
            parent.grid_columnconfigure(col, weight=1)
            self._label(card, title, "heading", size=14, weight="bold").pack(anchor="w", padx=15, pady=(15, 4))
            self._label(card, description, "muted", size=10, justify="left", wraplength=210).pack(anchor="w", padx=15, pady=(0, 12))
            button = self._button(card, f"Run  /  {title}",
                                  command=lambda c=command: self.run_threaded(lambda: self.run_adb_command(c)),
                                  role="secondary")
            button.pack(fill="x", padx=14, pady=(0, 14))
            self.cmd_buttons.append(button)

    # ------------------------------------------------------------------
    # Performance page
    # ------------------------------------------------------------------
    def setup_perf_tab(self, parent) -> None:
        optim_card, optim_body = self._card(parent, "Performance settings", "These controls write Android system settings through ADB.")
        optim_card.pack(fill="x", padx=2, pady=(2, 12))

        anim_row = self._frame(optim_body, "transparent", corner=0, border=0)
        anim_row.pack(fill="x", pady=5)
        self._label(anim_row, "Animation scale", "text", size=11, weight="bold").pack(side="left")
        self.anim_scale = tk.DoubleVar(value=1.0)
        self.anim_value_label = self._label(anim_row, "1.0x", "muted", size=10)
        self.anim_value_label.pack(side="right", padx=(10, 0))
        self.anim_slider = self._slider(optim_body, from_=0.0, to=1.0, variable=self.anim_scale,
                                        command=lambda value: self.anim_value_label.configure(text=f"{float(value):.1f}x"), width=420)
        self.anim_slider.pack(anchor="w", fill="x", pady=(2, 10))
        self._action_row(
            optim_body,
            self._button(optim_body, "Apply scale", self.apply_anim_scale, role="primary"),
            self._button(optim_body, "Disable animations", self.disable_animations),
        )

        settings_row = self._frame(optim_body, "transparent", corner=0, border=0)
        settings_row.pack(fill="x", pady=(14, 3))
        self.fps_mode = tk.StringVar(value="Normal")
        self._label(settings_row, "Refresh-rate preset", "text", size=11, weight="bold").pack(side="left")
        self.fps_combo = self._option(settings_row, ["Normal", "90Hz Mode", "120Hz Mode", "Ultra Smooth"], self.fps_mode, width=170)
        self.fps_combo.pack(side="left", padx=(15, 8))
        self.apply_fps_btn = self._button(settings_row, "Apply preset", self.apply_fps_mode)
        self.apply_fps_btn.pack(side="left")

        gpu_row = self._frame(optim_body, "transparent", corner=0, border=0)
        gpu_row.pack(fill="x", pady=(13, 0))
        self.gpu_rendering = tk.BooleanVar(value=False)
        self.gpu_check = self._switch(gpu_row, "Force GPU rendering", self.gpu_rendering,
                                      command=self.toggle_gpu_rendering)
        self.gpu_check.pack(anchor="w")

        monitor_card, monitor_body = self._card(
            parent, "Performance monitor", "The original script generates simulated CPU, RAM, FPS, and network values; these are not live device telemetry."
        )
        monitor_card.pack(fill="both", expand=True, padx=2, pady=(0, 6))
        stats = self._frame(monitor_body, "transparent", corner=0, border=0)
        stats.pack(fill="x", pady=(0, 10))
        self.cpu_usage = tk.StringVar(value="CPU  0%")
        self.ram_usage = tk.StringVar(value="RAM  0%")
        self.fps_value = tk.StringVar(value="FPS  N/A")
        self.net_speed = tk.StringVar(value="NET  0 KB/s")
        self.cpu_label = self._metric_card(stats, "CPU", self.cpu_usage)
        self.ram_label = self._metric_card(stats, "RAM", self.ram_usage)
        self.fps_label = self._metric_card(stats, "FPS", self.fps_value)
        self.net_label = self._metric_card(stats, "NETWORK", self.net_speed)

        self.canvas = tk.Canvas(monitor_body, height=172, highlightthickness=1, bd=0,
                                highlightbackground=self.palette["border"], bg=self.palette["surface"])
        self.canvas.pack(fill="both", expand=True, pady=(0, 8))
        self._register(self.canvas, "canvas", "canvas")
        self.cpu_data = [0.0] * 60
        self.ram_data = [0.0] * 60
        self.fps_data = [0.0] * 60
        monitor_footer = self._frame(monitor_body, "transparent", corner=0, border=0)
        monitor_footer.pack(fill="x")
        self._label(monitor_footer, "SIMULATED DATA  ·  1 SECOND REFRESH", "faint", size=9, weight="bold").pack(side="left")
        self.monitor_btn = self._button(monitor_footer, "Stop monitoring", self.toggle_monitoring, role="secondary", height=31)
        self.monitor_btn.pack(side="right")

    def _metric_card(self, parent, title: str, variable: tk.StringVar):
        card = self._frame(parent, "surface_alt", corner=11, border=0)
        card.pack(side="left", fill="x", expand=True, padx=(0, 7))
        self._label(card, title, "muted", size=9, weight="bold").pack(anchor="w", padx=12, pady=(9, 0))
        self._label(card, textvariable=variable, role="heading", size=15, weight="bold").pack(anchor="w", padx=12, pady=(3, 10))
        return card

    # ------------------------------------------------------------------
    # Root tools page
    # ------------------------------------------------------------------
    def setup_root_tab(self, parent) -> None:
        note = self._frame(parent, "surface_alt", corner=13, border=0)
        note.pack(fill="x", padx=2, pady=(2, 12))
        self._label(note, "ROOT ACCESS REQUIRED", "heading", size=10, weight="bold").pack(anchor="w", padx=15, pady=(12, 3))
        self._label(note, "Commands in this section can change kernel and memory settings. Availability depends on the device kernel and root implementation.",
                    "muted", size=10, justify="left", wraplength=900).pack(anchor="w", padx=15, pady=(0, 12))

        setedit_card, setedit_body = self._card(parent, "SetEdit permission", "Grant WRITE_SECURE_SETTINGS to the SetEdit package.")
        setedit_card.pack(fill="x", padx=2, pady=(0, 12))
        self.grant_setedit_btn = self._button(setedit_body, "Grant WRITE_SECURE_SETTINGS", self.grant_setedit_permission, role="primary")
        self.grant_setedit_btn.pack(anchor="w")

        zram_card, zram_body = self._card(parent, "Virtual RAM · zRAM", "Configure zRAM size and the Linux swappiness value.")
        zram_card.pack(fill="x", padx=2, pady=(0, 12))
        self.zram_size = tk.StringVar(value="1024")
        zram_row = self._frame(zram_body, "transparent", corner=0, border=0)
        zram_row.pack(fill="x", pady=5)
        self._label(zram_row, "zRAM size (MB)", "text", size=11, weight="bold").pack(side="left")
        self.zram_entry = self._entry(zram_row, width=120, textvariable=self.zram_size)
        self.zram_entry.pack(side="left", padx=14)
        self.set_zram_btn = self._button(zram_row, "Set zRAM size", self.set_zram_size)
        self.set_zram_btn.pack(side="left")

        swap_row = self._frame(zram_body, "transparent", corner=0, border=0)
        swap_row.pack(fill="x", pady=(13, 2))
        self._label(swap_row, "Swappiness", "text", size=11, weight="bold").pack(side="left")
        self.swappiness = tk.DoubleVar(value=60)
        self.swappiness_value = self._label(swap_row, "60", "muted", size=10)
        self.swappiness_value.pack(side="right", padx=(10, 0))
        self.swap_slider = self._slider(zram_body, from_=0, to=100, variable=self.swappiness,
                                        command=lambda value: self.swappiness_value.configure(text=str(int(float(value)))), width=400)
        self.swap_slider.pack(fill="x", pady=(4, 8))
        self.set_swap_btn = self._button(zram_body, "Apply swappiness", self.set_swappiness)
        self.set_swap_btn.pack(anchor="w")

        advanced_card, advanced_body = self._card(parent, "Advanced root controls", "These settings are device- and kernel-specific. Unsupported paths may return an ADB error.")
        advanced_card.pack(fill="x", padx=2, pady=(0, 8))
        self.kernel_tweaks = tk.BooleanVar(value=False)
        self.kernel_check = self._switch(advanced_body, "Apply kernel performance tweaks", self.kernel_tweaks,
                                         command=self.toggle_kernel_tweaks)
        self.kernel_check.pack(anchor="w", pady=(0, 15))

        governor_row = self._frame(advanced_body, "transparent", corner=0, border=0)
        governor_row.pack(fill="x", pady=5)
        self._label(governor_row, "CPU governor", "text", size=11, weight="bold").pack(side="left")
        self.cpu_governor = tk.StringVar(value="performance")
        self.gov_combo = self._option(governor_row,
                                      ["performance", "ondemand", "powersave", "schedutil", "interactive"],
                                      self.cpu_governor, width=180)
        self.gov_combo.pack(side="left", padx=15)
        self.set_gov_btn = self._button(governor_row, "Set governor", self.set_cpu_governor)
        self.set_gov_btn.pack(side="left")

        thermal_row = self._frame(advanced_body, "transparent", corner=0, border=0)
        thermal_row.pack(fill="x", pady=(12, 3))
        self._label(thermal_row, "Thermal profile", "text", size=11, weight="bold").pack(side="left")
        self.thermal_profile = tk.StringVar(value="Default")
        self.thermal_combo = self._option(thermal_row,
                                         ["Default", "Aggressive", "Balanced", "Conservative"],
                                         self.thermal_profile, width=180)
        self.thermal_combo.pack(side="left", padx=15)
        self.set_thermal_btn = self._button(thermal_row, "Apply profile", self.set_thermal_profile)
        self.set_thermal_btn.pack(side="left")

    # ------------------------------------------------------------------
    # Quick-install page and saved shortcuts
    # ------------------------------------------------------------------
    def setup_quick_tab(self, parent) -> None:
        heading = self._frame(parent, "surface", corner=14)
        heading.pack(fill="x", padx=2, pady=(2, 10))
        heading.grid_columnconfigure(0, weight=1)
        self._label(heading, "Your install library", "heading", size=14, weight="bold").grid(row=0, column=0, sticky="w", padx=16, pady=(13, 2))
        self._label(heading, "Pin APK and XAPK files here for one-click installation.", "muted", size=10).grid(row=1, column=0, sticky="w", padx=16, pady=(0, 13))
        self._button(heading, "+ Add package", self.add_shortcut, role="primary", height=34).grid(row=0, column=1, rowspan=2, padx=14, pady=12)

        self.shortcuts_scrollable_frame = self._scrollable(parent)
        self.shortcuts_scrollable_frame.pack(fill="both", expand=True, padx=2, pady=(0, 5))

    def _on_mousewheel(self, event) -> None:
        # Kept for compatibility with code paths from the original Tk version.
        try:
            self.shortcuts_scrollable_frame._parent_canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")
        except (AttributeError, tk.TclError):
            pass

    def add_shortcut(self) -> None:
        file_path = filedialog.askopenfilename(
            parent=self,
            title="Select APK or XAPK",
            filetypes=[("Android packages", "*.apk *.xapk"), ("APK files", "*.apk"), ("XAPK files", "*.xapk")],
        )
        if not file_path:
            return

        app_name = os.path.basename(file_path)
        if file_path.lower().endswith(".apk"):
            try:
                with zipfile.ZipFile(file_path, "r") as archive:
                    with archive.open("AndroidManifest.xml") as manifest:
                        content = manifest.read()
                    if b"application" in content and b'label="' in content:
                        start = content.find(b'label="') + 7
                        end = content.find(b'"', start)
                        if start > 6 and end > start:
                            app_name = content[start:end].decode("utf-8", errors="ignore")
            except (OSError, KeyError, zipfile.BadZipFile):
                pass

        shortcut = {
            "name": app_name,
            "path": file_path,
            "type": "APK" if file_path.lower().endswith(".apk") else "XAPK",
        }
        self.shortcuts.append(shortcut)
        self.save_shortcuts()
        self.refresh_shortcuts_ui()
        self.log(f"Added shortcut for {app_name}")

    def refresh_shortcuts_ui(self) -> None:
        for widget in self.shortcuts_scrollable_frame.winfo_children():
            descendants = {widget}
            pending = [widget]
            while pending:
                current = pending.pop()
                try:
                    children = current.winfo_children()
                except (AttributeError, tk.TclError):
                    children = []
                for child in children:
                    if child not in descendants:
                        descendants.add(child)
                        pending.append(child)
            self._theme_widgets = [entry for entry in self._theme_widgets if entry[0] not in descendants]
            widget.destroy()
        if not self.shortcuts:
            empty = self._frame(self.shortcuts_scrollable_frame, "surface", corner=14)
            empty.pack(fill="x", padx=4, pady=20)
            self._label(empty, "No saved packages yet", "heading", size=14, weight="bold").pack(padx=18, pady=(20, 4))
            self._label(empty, "Choose Add package to create your first install shortcut.", "muted", size=10).pack(padx=18, pady=(0, 20))
            return
        for index, shortcut in enumerate(self.shortcuts):
            self.create_shortcut_card(shortcut, index)

    def create_shortcut_card(self, shortcut: dict[str, str], index: int) -> None:
        card = self._frame(self.shortcuts_scrollable_frame, "surface", corner=14)
        card.pack(fill="x", padx=3, pady=6)
        content = self._frame(card, "transparent", corner=0, border=0)
        content.pack(fill="x", padx=14, pady=13)

        type_tile = self._frame(content, "surface_alt", corner=11, border=0, width=48, height=48)
        type_tile.pack(side="left", padx=(0, 13))
        type_tile.pack_propagate(False)
        self._label(type_tile, shortcut["type"], "heading", size=10, weight="bold").place(relx=0.5, rely=0.5, anchor="center")

        info = self._frame(content, "transparent", corner=0, border=0)
        info.pack(side="left", fill="x", expand=True)
        self._label(info, shortcut["name"], "heading", size=12, weight="bold").pack(anchor="w")
        self._label(info, shortcut["path"], "muted", size=9, justify="left", wraplength=650).pack(anchor="w", pady=(3, 0))

        actions = self._frame(content, "transparent", corner=0, border=0)
        actions.pack(side="right", padx=(10, 0))
        self._button(actions, "Install", command=lambda item=shortcut: self.install_shortcut(item), role="primary", width=82, height=32).pack(side="left", padx=3)
        self._button(actions, "Remove", command=lambda idx=index: self.remove_shortcut(idx), role="ghost", width=68, height=32).pack(side="left", padx=3)

    def install_shortcut(self, shortcut: dict[str, str]) -> None:
        self.log(f"Installing {shortcut['name']} from shortcut…")
        if shortcut.get("type") == "APK":
            self.run_threaded(lambda: self.run_adb_command(["install", shortcut["path"]]))
        else:
            self.run_threaded(lambda: self._install_xapk_thread(shortcut["path"]))

    def remove_shortcut(self, index: int) -> None:
        if 0 <= index < len(self.shortcuts):
            removed = self.shortcuts.pop(index)
            self.save_shortcuts()
            self.refresh_shortcuts_ui()
            self.log(f"Removed shortcut for {removed['name']}")

    def save_shortcuts(self) -> None:
        try:
            self.shortcuts_file.parent.mkdir(parents=True, exist_ok=True)
            data = [
                {"name": item["name"], "path": item["path"], "type": item["type"]}
                for item in self.shortcuts
            ]
            temp_file = self.shortcuts_file.with_suffix(".tmp")
            with temp_file.open("w", encoding="utf-8") as handle:
                json.dump(data, handle, indent=2)
            temp_file.replace(self.shortcuts_file)
        except (OSError, KeyError, TypeError) as exc:
            self.log(f"Error saving shortcuts: {exc}")

    def load_shortcuts(self) -> None:
        try:
            if self.shortcuts_file.is_file():
                with self.shortcuts_file.open("r", encoding="utf-8") as handle:
                    data = json.load(handle)
                if not isinstance(data, list):
                    raise ValueError("Shortcut file must contain a list.")
                loaded = []
                for item in data:
                    if not isinstance(item, dict):
                        continue
                    name, path, package_type = item.get("name"), item.get("path"), item.get("type")
                    if isinstance(name, str) and isinstance(path, str) and package_type in {"APK", "XAPK"}:
                        loaded.append({"name": name, "path": path, "type": package_type})
                self.shortcuts = loaded
            self.refresh_shortcuts_ui()
        except (OSError, json.JSONDecodeError, ValueError, TypeError) as exc:
            self.log(f"Error loading shortcuts: {exc}")
            self.shortcuts = []
            self.refresh_shortcuts_ui()

    # ------------------------------------------------------------------
    # ADB execution, background tasks, log, and connection status
    # ------------------------------------------------------------------
    def run_adb_command(self, command, wait: bool = True, root: bool = False) -> str:
        del wait  # Original call signature retained; commands are collected synchronously per worker.
        display_command = " ".join(command) if isinstance(command, (list, tuple)) else str(command)
        self.log(f"Executing: adb {display_command}{'  [root]' if root else ''}")
        output = self.adb_service.run(command, root=root)
        if output:
            self.log(f"Result:\n{output}")
        return output

    def run_threaded(self, func):
        def worker() -> None:
            try:
                func()
            except Exception as exc:  # Prevent worker exceptions from killing the app.
                self.log(f"Background task failed: {exc}")
        thread = threading.Thread(target=worker, daemon=True, name="ADByte-ADB-task")
        thread.start()
        return thread

    def log(self, message: str) -> None:
        if threading.current_thread() is not self._ui_thread:
            if not self._closing:
                try:
                    self.after(0, self.log, message)
                except tk.TclError:
                    pass
            return
        if self._closing or not hasattr(self, "log_area"):
            return
        timestamp = datetime.now().strftime("%H:%M:%S")
        try:
            self.log_area.configure(state="normal")
            self.log_area.insert("end", f"[{timestamp}] {message}\n")
            self.log_area.see("end")
            self.log_area.configure(state="disabled")
        except tk.TclError:
            pass

    def clear_log(self) -> None:
        self.log_area.configure(state="normal")
        self.log_area.delete("1.0", "end")
        self.log_area.configure(state="disabled")
        self.log("Log cleared")

    def update_status_color(self) -> None:
        # Status styling is intentionally monochrome in both themes.
        return

    def check_connection(self) -> None:
        self.connection_status.set("Checking…")
        self.run_threaded(self._check_connection)

    def _check_connection(self) -> None:
        try:
            states = self.adb_service.device_states()
            connected = [serial for serial, state in states.items() if state == "device"]
            unauthorized = [serial for serial, state in states.items() if state == "unauthorized"]
            offline = [serial for serial, state in states.items() if state == "offline"]
            permission_issue = [serial for serial, state in states.items() if state == "no"]
            if connected:
                status = f"Connected · {len(connected)} device{'s' if len(connected) != 1 else ''}"
                root_output = self.run_adb_command(["shell", "su", "-c", "id"])
                root_text = "Root: Granted" if "uid=0" in root_output else "Root: Not available"
            elif unauthorized:
                status = "Unauthorized · allow USB debugging"
                root_text = "Root: Not checked"
            elif offline:
                status = "Device offline"
                root_text = "Root: Not checked"
            elif permission_issue:
                status = "ADB device permissions issue"
                root_text = "Root: Not checked"
            elif self.adb_service.adb_path is None:
                status = "ADB not configured"
                root_text = "Root: Not checked"
            else:
                status = "Disconnected · check USB debugging"
                root_text = "Root: Not checked"
            self.after(0, self._set_connection_labels, status, root_text)
        except Exception as exc:
            self.log(f"Connection check failed: {exc}")
            self.after(0, self._set_connection_labels, "Connection error", "Root: Check failed")

    def _set_connection_labels(self, status: str, root_status: str) -> None:
        self.connection_status.set(status)
        self.root_status.set(root_status)

    def check_root_status(self) -> None:
        def check() -> None:
            output = self.run_adb_command(["shell", "su", "-c", "id"])
            value = "Root: Granted" if "uid=0" in output else "Root: Not available"
            self.after(0, self.root_status.set, value)
        self.run_threaded(check)

    # ------------------------------------------------------------------
    # Installed-app operations
    # ------------------------------------------------------------------
    def refresh_apps_list(self) -> None:
        if not hasattr(self, "tree"):
            return
        for item in self.tree.get_children():
            self.tree.delete(item)
        self.tree.insert("", "end", values=("Loading installed packages…", "", ""))
        self.app_count_label.configure(text="Loading…")
        self.run_threaded(self._refresh_apps_list)

    def _refresh_apps_list(self) -> None:
        try:
            packages, disabled, output = self.adb_service.installed_packages()
            if not packages and (not output or output.startswith("Error:")):
                self.log(f"Failed to load apps: {output or 'No response from ADB.'}")
                self.after(0, self._show_app_message, "Failed to load apps", "Error")
                return
            if not packages:
                self.log("No apps found on device")
                self.after(0, self._show_app_message, "No apps found", "—")
                return

            rows = [("Fetching name…", package, "Disabled" if package in disabled else "Enabled")
                    for package in packages]
            self.after(0, self._populate_apps, rows)
            for package in packages:
                self.run_threaded(lambda package_name=package: self.update_app_name(package_name))
            self.log(f"Loaded {len(packages)} apps")
        except Exception as exc:
            self.log(f"Error loading apps: {exc}")
            self.after(0, self._show_app_message, "Error loading apps", "Error")

    def _show_app_message(self, message: str, status: str) -> None:
        self.apps_rows = [(message, "", status)]
        self.filter_apps()

    def _populate_apps(self, rows: list[tuple[str, str, str]]) -> None:
        self.apps_rows = rows
        self.filter_apps()

    def update_app_name(self, package: str) -> None:
        try:
            app_name = self.adb_service.application_label(package)
            self.after(0, self._update_app_row_name, package, app_name)
        except Exception as exc:
            self.log(f"Error updating app name for {package}: {exc}")

    def _update_app_row_name(self, package: str, app_name: str) -> None:
        updated = []
        for name, package_name, status in self.apps_rows:
            updated.append((app_name if package_name == package else name, package_name, status))
        self.apps_rows = updated
        self.filter_apps()

    def get_selected_package(self) -> str | None:
        selection = self.tree.selection()
        if not selection:
            messagebox.showwarning("No selection", "Select an application first.", parent=self)
            return None
        values = self.tree.item(selection[0], "values")
        if not values or len(values) < 2 or not values[1]:
            messagebox.showwarning("No package", "The selected row does not contain a package name.", parent=self)
            return None
        return str(values[1])

    def install_app(self) -> None:
        apk_path = filedialog.askopenfilename(parent=self, title="Select APK", filetypes=[("APK files", "*.apk")])
        if apk_path:
            self.run_threaded(lambda: self.run_adb_command(["install", apk_path]))

    def install_xapk(self) -> None:
        xapk_path = filedialog.askopenfilename(parent=self, title="Select XAPK", filetypes=[("XAPK files", "*.xapk")])
        if xapk_path:
            self.run_threaded(lambda: self._install_xapk_thread(xapk_path))

    def _install_xapk_thread(self, xapk_path: str) -> None:
        temp_dir = tempfile.mkdtemp(prefix="adbyte_xapk_")
        try:
            self.log(f"Processing XAPK: {xapk_path}")
            self.adb_service.safe_extract_zip(xapk_path, temp_dir)
            self.log(f"Extracted XAPK to temporary directory: {temp_dir}")

            apk_files: list[str] = []
            for root, _dirs, files in os.walk(temp_dir):
                for filename in files:
                    if filename.lower().endswith(".apk"):
                        apk_files.append(os.path.join(root, filename))
            if not apk_files:
                self.log("Error: No APK files found in XAPK package")
                return

            # Retain the original install ordering: largest APK first.
            apk_files.sort(key=lambda path: os.path.getsize(path), reverse=True)
            self.log(f"Found APK files: {', '.join(apk_files)}")
            result = self.run_adb_command(["install-multiple", *apk_files])
            if "Success" in result:
                self.log("XAPK installation successful")
            else:
                self.log(f"XAPK installation failed: {result}")
        except (OSError, zipfile.BadZipFile, ValueError) as exc:
            self.log(f"Error installing XAPK: {exc}")
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)
            self.log("Cleaned up temporary XAPK files")
            if not self._closing:
                self.after(0, self.refresh_apps_list)

    def uninstall_app(self) -> None:
        package = self.get_selected_package()
        if package and messagebox.askyesno("Confirm uninstall", f"Uninstall {package} for Android user 0?", parent=self):
            self.run_threaded(lambda: self._package_action(["uninstall", "--user", "0", package], refresh=True))

    def disable_app(self) -> None:
        package = self.get_selected_package()
        if package:
            self.run_threaded(lambda: self._package_action(["shell", "pm", "disable-user", "--user", "0", package], refresh=True))

    def enable_app(self) -> None:
        package = self.get_selected_package()
        if package:
            self.run_threaded(lambda: self._package_action(["shell", "pm", "enable", package], refresh=True))

    def clear_app_cache(self) -> None:
        package = self.get_selected_package()
        if package and messagebox.askyesno(
            "Confirm clear app data",
            f"Run `pm clear` for {package}? Android removes the app's local data as well as its cache.",
            parent=self,
        ):
            self.run_threaded(lambda: self._package_action(["shell", "pm", "clear", package], refresh=False))

    def _package_action(self, command: list[str], *, refresh: bool) -> None:
        self.run_adb_command(command)
        if refresh and not self._closing:
            self.after(0, self.refresh_apps_list)

    # ------------------------------------------------------------------
    # File transfer operations
    # ------------------------------------------------------------------
    def browse_dest(self) -> None:
        directory = filedialog.askdirectory(parent=self, title="Choose computer destination")
        if directory:
            self.pull_dest.delete(0, "end")
            self.pull_dest.insert(0, directory)

    def browse_src(self) -> None:
        file_path = filedialog.askopenfilename(parent=self, title="Choose a file to push")
        if file_path:
            self.push_src.delete(0, "end")
            self.push_src.insert(0, file_path)

    def pull_file(self) -> None:
        src = self.pull_src.get().strip()
        dest = self.pull_dest.get().strip() or str(Path.home() / "Downloads")
        if not src:
            messagebox.showwarning("Missing source", "Enter a device source path.", parent=self)
            return
        try:
            # Preserve the source app's extension-based folder/file handling.
            dest_dir = os.path.dirname(dest) if "." in os.path.basename(dest) else dest
            if dest_dir and not os.path.exists(dest_dir):
                os.makedirs(dest_dir, exist_ok=True)
                self.log(f"Created directory: {dest_dir}")
        except OSError as exc:
            messagebox.showerror("Destination error", str(exc), parent=self)
            return
        self.log(f"Pulling {src} to {dest}")
        self.run_threaded(lambda: self.run_adb_command(["pull", src, dest]))

    def push_file(self) -> None:
        src = self.push_src.get().strip()
        dest = self.push_dest.get().strip()
        if not src or not os.path.exists(src):
            self.log(f"Error: Source file does not exist: {src}")
            messagebox.showwarning("Source file missing", "Choose an existing file on this computer.", parent=self)
            return
        if not dest:
            messagebox.showwarning("Missing destination", "Enter a destination path on the device.", parent=self)
            return
        self.log(f"Pushing {src} to {dest}")
        self.run_threaded(lambda: self.run_adb_command(["push", src, dest]))

    # ------------------------------------------------------------------
    # Performance actions and simulated monitor
    # ------------------------------------------------------------------
    def apply_anim_scale(self) -> None:
        scale = float(self.anim_scale.get())
        def apply() -> None:
            for setting in ("window_animation_scale", "transition_animation_scale", "animator_duration_scale"):
                self.run_adb_command(["shell", "settings", "put", "global", setting, str(scale)])
            self.log(f"Animation scales set to {scale}x")
        self.run_threaded(apply)

    def disable_animations(self) -> None:
        self.anim_scale.set(0.0)
        self.anim_value_label.configure(text="0.0x")
        self.apply_anim_scale()

    def apply_fps_mode(self) -> None:
        mode = self.fps_mode.get()
        commands: list[list[str]] = []
        if mode == "Normal":
            self.log("FPS mode set to Normal")
            return
        if mode == "90Hz Mode":
            commands = [["shell", "settings", "put", "system", "peak_refresh_rate", "90"]]
        elif mode == "120Hz Mode":
            commands = [["shell", "settings", "put", "system", "peak_refresh_rate", "120"]]
        elif mode == "Ultra Smooth":
            commands = [
                ["shell", "settings", "put", "system", "min_refresh_rate", "120"],
                ["shell", "settings", "put", "system", "peak_refresh_rate", "120"],
            ]
        def apply() -> None:
            for command in commands:
                self.run_adb_command(command)
            self.log(f"FPS mode set to {mode}" if mode != "Ultra Smooth" else "Ultra Smooth mode enabled (120Hz locked)")
        self.run_threaded(apply)

    def toggle_gpu_rendering(self) -> None:
        value = "skiagl" if self.gpu_rendering.get() else "opengl"
        message = "Forced GPU rendering enabled" if self.gpu_rendering.get() else "GPU rendering set to default"
        self.run_threaded(lambda: self.run_adb_command(["shell", "settings", "put", "global", "debug.hwui.renderer", value]))
        self.log(message)

    def toggle_monitoring(self) -> None:
        self.monitoring = not self.monitoring
        if self.monitoring:
            self.log("Performance monitoring started")
            self.monitor_btn.configure(text="Stop monitoring")
        else:
            self.log("Performance monitoring stopped")
            self.monitor_btn.configure(text="Start monitoring")

    def monitor_performance(self) -> None:
        if self._closing:
            return
        if self.monitoring:
            try:
                # This intentionally preserves the source app's simulated values.
                cpu = 20 + (time.time() * 10) % 40
                ram = 40 + (time.time() * 5) % 30
                fps = 60 + int(time.time() * 10) % 60
                net = 100 + int(time.time() * 20) % 900
                self.cpu_usage.set(f"CPU  {int(cpu)}%")
                self.ram_usage.set(f"RAM  {int(ram)}%")
                self.fps_value.set(f"FPS  {fps}")
                self.net_speed.set(f"NET  {net} KB/s")
                for data, value in ((self.cpu_data, cpu), (self.ram_data, ram), (self.fps_data, fps)):
                    data.pop(0)
                    data.append(value)
                self.draw_performance_graph()
            except Exception as exc:
                self.log(f"Monitoring error: {exc}")
        self._monitor_after_id = self.after(1000, self.monitor_performance)

    def draw_performance_graph(self) -> None:
        try:
            if not hasattr(self, "canvas") or not self.canvas.winfo_exists():
                return
            self.canvas.delete("all")
            width = self.canvas.winfo_width()
            height = self.canvas.winfo_height()
            if width < 10 or height < 10:
                return
            p = self.palette
            for index in range(1, 5):
                y = height - (index * height / 5)
                self.canvas.create_line(0, y, width, y, fill=p["grid"], dash=(2, 4))
            self.draw_data_line(self.cpu_data, p["line_primary"], width, height)
            self.draw_data_line(self.ram_data, p["line_secondary"], width, height)
            self.draw_data_line([value / 1.2 for value in self.fps_data], p["line_tertiary"], width, height)
            self.canvas.create_text(12, 12, anchor="nw", text="CPU", fill=p["line_primary"], font=("Segoe UI", 9, "bold"))
            self.canvas.create_text(58, 12, anchor="nw", text="RAM", fill=p["line_secondary"], font=("Segoe UI", 9, "bold"))
            self.canvas.create_text(108, 12, anchor="nw", text="FPS", fill=p["line_tertiary"], font=("Segoe UI", 9, "bold"))
        except tk.TclError:
            pass

    def draw_data_line(self, data: list[float], color: str, width: int, height: int) -> None:
        points: list[float] = []
        for index, value in enumerate(data):
            x = index * (width / max(1, len(data) - 1))
            y = height - (value * height / 100)
            points.extend([x, y])
        if len(points) > 2:
            self.canvas.create_line(points, fill=color, smooth=True, width=2)

    # ------------------------------------------------------------------
    # Root commands
    # ------------------------------------------------------------------
    def grant_setedit_permission(self) -> None:
        self.run_threaded(lambda: self.run_adb_command([
            "shell", "pm", "grant", "io.github.muntashirakon.setedit",
            "android.permission.WRITE_SECURE_SETTINGS",
        ]))
        self.log("Requested WRITE_SECURE_SETTINGS for SetEdit")

    def set_zram_size(self) -> None:
        try:
            size = int(self.zram_size.get().strip())
            if size <= 0:
                raise ValueError
        except (ValueError, AttributeError):
            messagebox.showwarning("Invalid zRAM size", "Enter a positive whole number of megabytes.", parent=self)
            return
        command = ["shell", "su", "-c", f"echo {size}M > /sys/block/zram0/disksize && mkswap /dev/block/zram0 && swapon /dev/block/zram0"]
        self.run_threaded(lambda: self.run_adb_command(command, root=True))
        self.log(f"Requested zRAM size: {size} MB")

    def set_swappiness(self) -> None:
        value = int(float(self.swappiness.get()))
        value = max(0, min(100, value))
        command = ["shell", "su", "-c", f"echo {value} > /proc/sys/vm/swappiness"]
        self.run_threaded(lambda: self.run_adb_command(command, root=True))
        self.log(f"Requested swappiness: {value}")

    def toggle_kernel_tweaks(self) -> None:
        if not self.kernel_tweaks.get():
            self.log("Kernel tweaks disabled; no reset commands are applied by the source app.")
            return
        tweaks = [
            "echo 1 > /proc/sys/vm/oom_kill_allocating_task",
            "echo 0 > /proc/sys/vm/page-cluster",
            "echo 10 > /proc/sys/vm/dirty_ratio",
            "echo 5 > /proc/sys/vm/dirty_background_ratio",
            "echo 500 > /proc/sys/vm/dirty_expire_centisecs",
            "echo 100 > /proc/sys/vm/dirty_writeback_centisecs",
        ]
        def apply() -> None:
            for tweak in tweaks:
                self.run_adb_command(["shell", "su", "-c", tweak], root=True)
            self.log("Applied kernel performance tweaks")
        self.run_threaded(apply)

    def set_cpu_governor(self) -> None:
        governor = self.cpu_governor.get()
        allowed = {"performance", "ondemand", "powersave", "schedutil", "interactive"}
        if governor not in allowed:
            messagebox.showwarning("Invalid governor", "Choose a listed CPU governor.", parent=self)
            return
        command = ["shell", "su", "-c", f"echo {governor} > /sys/devices/system/cpu/cpu0/cpufreq/scaling_governor"]
        self.run_threaded(lambda: self.run_adb_command(command, root=True))
        self.log(f"Requested CPU governor: {governor}")

    def set_thermal_profile(self) -> None:
        profile = self.thermal_profile.get().lower()
        allowed = {"default", "aggressive", "balanced", "conservative"}
        if profile not in allowed:
            messagebox.showwarning("Invalid profile", "Choose a listed thermal profile.", parent=self)
            return
        command = ["shell", "su", "-c", f"echo {profile} > /sys/class/thermal/thermal_message/sconfig"]
        self.run_threaded(lambda: self.run_adb_command(command, root=True))
        self.log(f"Requested thermal profile: {profile}")

    # ------------------------------------------------------------------
    # About and shutdown
    # ------------------------------------------------------------------
    def show_about(self) -> None:
        about_text = (
            f"{APP_NAME}\nVersion {APP_VERSION}\n\n"
            "A lightweight Android Debug Bridge desktop utility.\n\n"
            "Features\n"
            "• App management (install, uninstall, disable, enable)\n"
            "• APK and XAPK installation\n"
            "• File pull / push\n"
            "• Device commands and diagnostics\n"
            "• Animation, refresh-rate, and GPU settings\n"
            "• Root tools (zRAM, swappiness, kernel settings)\n"
            "• Saved install shortcuts\n\n"
            "The performance chart uses simulated values in this source version."
        )
        messagebox.showinfo(f"About {APP_NAME}", about_text, parent=self)

    def on_closing(self) -> None:
        if self._closing:
            return
        self._closing = True
        try:
            if self._monitor_after_id:
                self.after_cancel(self._monitor_after_id)
        except tk.TclError:
            pass
        self.save_shortcuts()
        self._save_config()
        self.destroy()


def main() -> int:
    try:
        app = ADBManager()
        app.mainloop()
        return 0
    except Exception as exc:
        message = f"Failed to start {APP_NAME}:\n{exc}"
        print(message, file=sys.stderr)
        try:
            messagebox.showerror("Startup error", message)
        except tk.TclError:
            pass
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
