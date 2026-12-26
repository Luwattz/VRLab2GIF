"""Chinese desktop interface for the Virtual Reality Lab GIF converter."""

from __future__ import annotations

import math
import os
from pathlib import Path
import queue
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from typing import Any

from PIL import Image, ImageTk
from tkinterdnd2 import COPY, DND_FILES, REFUSE_DROP, TkinterDnD

from . import COPYRIGHT, __version__
from .design_tokens import Breakpoint, Grid, Radius, Size, Space
from .core import AngleFilters, ConversionCancelled, create_gifs
from .native import (NATIVE_EXTENSIONS, VRLabRegistrationError, check_native_registration,
                     create_native_gifs, validate_native_source)
from .ppt import PptOptions, export_gifs_to_pptx
from .ppt_dialog import PptExportDialog, PptExportRequest, suggested_ppt_path
from .appearance import AppleAppearance, RoundedCard, ScrollArea, SegmentedPages, enable_dpi_awareness, window_work_area
from .theme_switch import ThemeSwitch


class GifCreatorApp:
    """Keep all Tk operations on the main thread; workers publish queue events."""

    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title(f"VRLab2GIF v{__version__} · 视角合成器")

        self.input_file_var = tk.StringVar()
        self.output_dir_var = tk.StringVar()
        self.delay_var = tk.StringVar(value="300")
        self.font_size_var = tk.StringVar(value="24")
        self.h_min_var = tk.StringVar()
        self.h_max_var = tk.StringVar()
        self.v_min_var = tk.StringVar()
        self.v_max_var = tk.StringVar()
        self.status_var = tk.StringVar(value="就绪，选择或拖入视角文件 / PNG 文件夹。")
        self.progress_var = tk.DoubleVar(value=0)

        self.log_queue: queue.Queue[tuple[str, Any]] = queue.Queue()
        self._worker: threading.Thread | None = None
        self._cancel_event = threading.Event()
        self._processing = False
        self._close_requested = False
        self._pending_outcome: tuple[str, Any] | None = None
        self._poll_id: str | None = None
        self._editable_widgets: list[ttk.Widget] = []
        self.page_var = tk.StringVar(value="settings")
        self.filter_tab_var = tk.StringVar(value="角度筛选")
        self._compact = False
        self._short = False
        self._roomy = False
        self._parameters_stacked: bool | None = None
        self._last_auto_output = ""
        self.filter_summary_var = tk.StringVar(value="不限角度")
        self.dark_mode_var = tk.BooleanVar(value=True)
        self.theme_label_var = tk.StringVar(value="Dark")
        self._status_tone = "secondary"
        self._filter_summary_invalid = False
        self._drop_hover = False
        self._completed_gifs: tuple[Path, ...] = ()
        self._completed_source: Path | None = None
        self._job_source: Path | None = None
        self._active_job = "gif"
        self._ppt_options: PptOptions | None = None
        self._ppt_open_after = False
        self._ppt_request: PptExportRequest | None = None
        self._reveal_dir: Path | None = None
        self._registration_issue: VRLabRegistrationError | None = None

        self._configure_style()
        self._configure_icon()
        p = self.appearance.px
        self.work_area = window_work_area(root)
        left, top, desktop_width, desktop_height = self.work_area
        width = min(p(Size.default[0]), round(desktop_width * Size.desktop_fraction[0]))
        height = min(p(Size.default[1]), round(desktop_height * Size.desktop_fraction[1]))
        x, y = left + (desktop_width - width) // 2, top + (desktop_height - height) // 2
        self.root.geometry(f"{width}x{height}{x:+d}{y:+d}")
        self.root.minsize(min(p(Size.minimum[0]), desktop_width), min(p(Size.minimum[1]), desktop_height))
        self.create_widgets()
        self.root.bind("<Configure>", self._reflow_window, add="+")
        self.appearance.subscribe(self._refresh_colors)
        self.appearance.subscribe(self._refresh_header)
        from .theme_scene import ThemeScene
        self.appearance.transition.scene = ThemeScene(self.appearance, self.main_frame, self.heading,
                                                       self.pages_frame, self._refresh_header,
                                                       (self.theme_switch, self.navigation))
        self.input_file_var.trace_add("write", self._sync_default_output)
        self.output_dir_var.trace_add("write", self._clear_reveal_directory)
        self._configure_drop_targets()
        for variable in (self.h_min_var, self.h_max_var, self.v_min_var, self.v_max_var):
            variable.trace_add("write", self._update_filter_summary)
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)
        self.root.bind("<Control-Return>", self._start_shortcut)
        self.root.bind("<Escape>", self._cancel_shortcut)
        self.root.bind("<Control-Tab>", lambda event: self._cycle_page(1))
        self.root.bind("<Control-Shift-Tab>", lambda event: self._cycle_page(-1))
        self._poll_id = self.root.after(100, self.check_log_queue)

    def _configure_style(self) -> None:
        self.appearance = AppleAppearance(self.root)

    def set_theme(self, mode: str, *, animate=False) -> None:
        self.appearance.set_mode(mode, animate=animate)
        if self.dark_mode_var.get() != (mode == "dark"):
            self.dark_mode_var.set(mode == "dark")
        self.theme_label_var.set("Dark" if mode == "dark" else "Light")
        if not animate:
            self.theme_switch._retarget(float(mode == "light"), animate=False)

    def toggle_theme(self, *, animate=True) -> None:
        self.set_theme("dark" if self.dark_mode_var.get() else "light", animate=animate)

    def _set_status_tone(self, tone: str) -> None:
        self._status_tone = tone
        self.status_label.configure(foreground=getattr(self.appearance.colors, tone))

    def _refresh_colors(self) -> None:
        c = self.appearance.colors
        self.log_text.configure(
            background=c.surface, foreground=c.secondary,
            selectbackground=c.selection, selectforeground=c.on_primary, insertbackground=c.text,
        )
        self.log_text.tag_configure("success", foreground=c.success)
        self.log_text.tag_configure("error", foreground=c.error)
        self._set_status_tone(self._status_tone)
        self.filter_summary_label.configure(foreground=c.error if self._filter_summary_invalid else c.secondary)
        self.registration_label.configure(foreground=c.error)
        self._paint_drop_area()

    def _refresh_header(self) -> None:
        c = self.appearance.colors
        self.root.configure(background=c.background)
        for frame in (self.main_frame, self.heading, self.title_line):
            frame.configure(background=c.background)
        self.title_label.configure(background=c.background, foreground=c.text)
        self.version_label.configure(background=c.background, foreground=c.secondary)
        if self.icon_label is not None:
            self.icon_label.configure(background=c.background)
        self.theme_switch._refresh()
        self.navigation._recolor()
        self.appearance._native_titlebar()

    def _configure_icon(self) -> None:
        resource_root = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
        icon_path = resource_root / "assets" / "vrlab2gif-logo.png"
        self.header_icon: ImageTk.PhotoImage | None = None
        self._window_icons: list[ImageTk.PhotoImage] = []
        if not icon_path.is_file():
            return
        with Image.open(icon_path) as icon:
            for size in (16, 32, 48, 64, 128, 256):
                self._window_icons.append(ImageTk.PhotoImage(
                    icon.resize((size, size), Image.Resampling.LANCZOS), master=self.root,
                ))
            size = self.appearance.px(Size.logo)
            self.header_icon = ImageTk.PhotoImage(
                icon.resize((size, size), Image.Resampling.LANCZOS), master=self.root,
            )
        self.root.iconphoto(True, *self._window_icons)

    def _track(self, widget: ttk.Widget) -> ttk.Widget:
        self._editable_widgets.append(widget)
        return widget

    def create_widgets(self) -> None:
        p = self.appearance.px
        c = self.appearance.colors
        main = self.main_frame = tk.Frame(self.root, background=c.background, borderwidth=0)
        main.pack(fill=tk.BOTH, expand=True)
        main.columnconfigure(0, weight=1)
        main.rowconfigure(1, weight=1)

        heading = self.heading = tk.Frame(main, background=c.background, borderwidth=0)
        heading.grid(row=0, column=0, sticky="ew", pady=(0, p(Space.sm)))
        text_column = 1 if self.header_icon is not None else 0
        heading.columnconfigure(text_column, weight=1)
        self.icon_label = None
        if self.header_icon is not None:
            self.icon_label = ttk.Label(heading, image=self.header_icon, style="Window.TLabel")
            self.icon_label.grid(row=0, column=0, padx=(0, p(Space.compact)))
        title_line = self.title_line = tk.Frame(heading, background=c.background, borderwidth=0)
        title_line.grid(row=0, column=text_column, sticky="w")
        self.title_label = ttk.Label(title_line, text="视角合成器", style="Title.TLabel")
        self.title_label.grid(row=0, column=0, sticky="w")
        self.version_label = ttk.Label(title_line, text=f"v{__version__}", style="Subtitle.TLabel")
        self.version_label.grid(row=0, column=1, sticky="sw", padx=(p(Space.compact), 0), pady=(0, p(3)))
        self.navigation = SegmentedPages(
            heading, self.appearance, self.page_var,
            [("settings", "生成设置"), ("filters", self.filter_tab_var), ("logs", "运行日志")],
            self.select_page,
        )
        self.navigation.grid(row=1, column=0, columnspan=text_column + 2,
                             sticky="ew", pady=(p(Space.compact), 0))
        self.page_buttons = self.navigation.buttons
        self.theme_switch = ThemeSwitch(heading, self.appearance, self.dark_mode_var, self.toggle_theme)
        self.theme_switch.grid(row=0, column=text_column + 1, sticky="e", padx=(p(Space.sm), 0))

        pages = self.pages_frame = ttk.Frame(main, style="Window.TFrame")
        pages.grid(row=1, column=0, sticky="nsew")
        self.page_areas = {name: ScrollArea(pages, self.appearance) for name in self.page_buttons}
        for area in self.page_areas.values():
            area.content.columnconfigure(0, weight=1)
        page = self.page_areas["settings"].content
        page.columnconfigure(0, weight=1)

        self.settings_card = RoundedCard(page, self.appearance, padding=Grid.form)
        self.settings_card.grid(row=0, column=0, sticky="ew")
        settings = self.settings_card.content
        settings.columnconfigure(1, weight=1)
        self.drop_surface = tk.Canvas(settings, height=1, width=1,
                                      highlightthickness=0, background=c.surface)
        self.drop_surface.grid(row=0, column=0, columnspan=3, sticky="ew")
        self._drop_border = self.drop_surface.create_polygon(0, 0, 0, 0, smooth=True)
        self._drop_title = self.drop_surface.create_text(0, 0, anchor="w", font=self.appearance.hint_font)
        self._input_label = self.drop_surface.create_text(0, 0, anchor="w", text="输入来源", font="TkDefaultFont")
        self._output_label = self.drop_surface.create_text(0, 0, anchor="w", text="输出 GIF", font="TkDefaultFont")
        self.input_entry = self._track(ttk.Entry(self.drop_surface, textvariable=self.input_file_var, style="Apple.TEntry", width=1))
        self._drop_entry_window = self.drop_surface.create_window(0, 0, window=self.input_entry, anchor="w")
        self.input_browse_button = self._track(ttk.Button(self.drop_surface, text="视角文件…", command=self.ask_input_file, style="Secondary.TButton", takefocus=True))
        self._drop_button_window = self.drop_surface.create_window(0, 0, window=self.input_browse_button, anchor="e")
        self.input_folder_button = self._track(ttk.Button(self.drop_surface, text="PNG 文件夹…", command=self.ask_input_dir, style="Secondary.TButton", takefocus=True))
        self._drop_folder_window = self.drop_surface.create_window(0, 0, window=self.input_folder_button, anchor="e")
        self.output_entry = self._track(ttk.Entry(self.drop_surface, textvariable=self.output_dir_var, style="Apple.TEntry", width=1))
        self._drop_output_window = self.drop_surface.create_window(0, 0, window=self.output_entry, anchor="w")
        self.output_browse_button = self._track(ttk.Button(self.drop_surface, text="更改输出位置…", command=self.ask_output_dir, style="Secondary.TButton", takefocus=True))
        self._drop_output_button_window = self.drop_surface.create_window(0, 0, window=self.output_browse_button, anchor="e")
        self.drop_surface.bind("<Configure>", self._layout_drop_area)
        self.source_hint = self._hint(settings, "PNG 文件夹可直接转换；视角文件需要本机 Ansys VRLab 及授权。",
                                      row=1, columnspan=3, padx=p(Space.md), pady=(0, p(Space.tight)))
        self.registration_notice = ttk.Frame(settings)
        self.registration_notice.columnconfigure(0, weight=1)
        self.registration_label = self._hint(self.registration_notice, "未检测到可用的 VRLab COM 注册。",
                                             row=0, padx=(0, p(Space.tight)))
        self.registration_label.configure(foreground=c.error)
        self.registration_help_button = self._track(ttk.Button(
            self.registration_notice, text="注册指引…", command=self.show_registration_guide,
            style="Inline.TButton", takefocus=True))
        self.registration_help_button.grid(row=0, column=1, padx=(0, p(Space.tight)))
        self.registration_png_button = self._track(ttk.Button(
            self.registration_notice, text="改用 PNG…", command=self.ask_input_dir,
            style="Inline.TButton", takefocus=True))
        self.registration_png_button.grid(row=0, column=2)

        self.parameters_frame = ttk.Frame(settings)
        self.parameters_frame.grid(row=2, column=0, columnspan=3, sticky="ew", padx=p(Space.md))
        self.parameters_frame.columnconfigure(0, weight=Grid.half, uniform="parameters")
        self.parameters_frame.columnconfigure(1, weight=Grid.half, uniform="parameters")
        self.delay_group = ttk.Frame(self.parameters_frame)
        self.font_group = ttk.Frame(self.parameters_frame)
        ttk.Label(self.delay_group, text="每帧延时").grid(row=0, column=0, sticky="w", padx=(0, p(Grid.gutter)))
        self.delay_entry = self._track(ttk.Entry(self.delay_group, textvariable=self.delay_var, width=Size.field_chars, justify="right", style="Apple.TEntry"))
        self.delay_entry.grid(row=0, column=1, sticky="ew")
        ttk.Label(self.delay_group, text="ms", style="Hint.TLabel").grid(row=0, column=2, padx=(p(Space.tight), 0))
        ttk.Label(self.font_group, text="文字大小").grid(row=0, column=0, sticky="w", padx=(0, p(Grid.gutter)))
        self.font_size_entry = self._track(ttk.Entry(self.font_group, textvariable=self.font_size_var, width=Size.field_chars, justify="right", style="Apple.TEntry"))
        self.font_size_entry.grid(row=0, column=1, sticky="ew")
        ttk.Label(self.font_group, text="px", style="Hint.TLabel").grid(row=0, column=2, padx=(p(Space.tight), 0))
        self.parameters_frame.bind("<Configure>", self._reflow_parameters)

        self.filters_card = RoundedCard(self.page_areas["filters"].content, self.appearance, padding=Grid.card)
        self.filters_card.grid(row=0, column=0, sticky="ew")
        filter_content = self.filters_card.content
        filter_content.columnconfigure(0, weight=1)
        filter_heading = ttk.Frame(filter_content)
        filter_heading.grid(row=0, column=0, sticky="ew", pady=(0, p(Space.sm)))
        filter_heading.columnconfigure(1, weight=1)
        ttk.Label(filter_heading, text="角度筛选", style="Section.TLabel").grid(row=0, column=0, sticky="w")
        self.filter_summary_label = ttk.Label(filter_heading, textvariable=self.filter_summary_var, style="Hint.TLabel")
        self.filter_summary_label.grid(row=0, column=1, sticky="e", padx=p(Space.tight))

        self.filters_frame = ttk.Frame(filter_content)
        self.filters_frame.grid(row=1, column=0, sticky="ew")
        self.filters_frame.columnconfigure(1, weight=1)
        self.filters_frame.columnconfigure(3, weight=1)
        ttk.Label(self.filters_frame, text="最小值", style="Hint.TLabel").grid(row=0, column=1, sticky="w", pady=(0, p(Space.xs)))
        ttk.Label(self.filters_frame, text="最大值", style="Hint.TLabel").grid(row=0, column=3, sticky="w", pady=(0, p(Space.xs)))
        for row, label, minimum, maximum in (
            (1, "水平 H", self.h_min_var, self.h_max_var),
            (2, "垂直 V", self.v_min_var, self.v_max_var),
        ):
            ttk.Label(self.filters_frame, text=label).grid(row=row, column=0, sticky="w", padx=(0, p(Space.md)), pady=(0, p(Space.tight)))
            self._track(ttk.Entry(self.filters_frame, textvariable=minimum, style="Apple.TEntry", width=1)).grid(row=row, column=1, sticky="ew", pady=(0, p(Space.tight)))
            ttk.Label(self.filters_frame, text="至", style="Hint.TLabel").grid(row=row, column=2, padx=p(Space.sm), pady=(0, p(Space.tight)))
            self._track(ttk.Entry(self.filters_frame, textvariable=maximum, style="Apple.TEntry", width=1)).grid(row=row, column=3, sticky="ew", pady=(0, p(Space.tight)))
            ttk.Label(self.filters_frame, text="°", style="Hint.TLabel").grid(row=row, column=4, padx=(p(Space.tight), 0), pady=(0, p(Space.tight)))
        filter_footer = ttk.Frame(self.filters_frame)
        filter_footer.grid(row=3, column=0, columnspan=5, sticky="ew")
        filter_footer.columnconfigure(0, weight=1)
        ttk.Label(filter_footer, text="留空不限制，范围包含边界值。", style="Hint.TLabel").grid(row=0, column=0, sticky="w")
        self.filter_reset_button = self._track(ttk.Button(filter_footer, text="清除筛选", command=self.clear_filters, style="Disclosure.TButton", takefocus=True))
        self.filter_reset_button.grid(row=0, column=1, sticky="e")

        log_page = self.page_areas["logs"].content
        log_page.rowconfigure(0, weight=1)
        self.logs_card = RoundedCard(log_page, self.appearance, padding=Grid.card)
        self.logs_card.grid(row=0, column=0, sticky="nsew")
        logs = self.logs_card.content
        logs.columnconfigure(0, weight=1)
        logs.rowconfigure(1, weight=1)
        ttk.Label(logs, text="运行日志", style="Section.TLabel").grid(row=0, column=0, sticky="w", pady=(0, p(Space.tight)))
        line_inset = p(Size.log_inset)
        self._log_line = int(self.root.tk.call("font", "metrics", "TkTextFont", "-linespace")) + 2 * line_inset
        self.log_text = tk.Text(
            logs, state="disabled", wrap="word", height=1, width=1, relief="flat", borderwidth=0,
            highlightthickness=0, background=c.surface, foreground=c.secondary,
            selectbackground=c.selection, selectforeground=c.on_primary, insertbackground=c.text, font="TkTextFont",
            padx=0, pady=0, spacing1=line_inset, spacing2=2*line_inset, spacing3=line_inset,
        )
        self.log_text.grid(row=1, column=0, sticky="nsew")
        self.log_text.bind("<Configure>", self._fit_log_lines)
        self.log_scrollbar = ttk.Scrollbar(logs, orient="vertical", command=self.log_text.yview,
                                           style="Apple.Vertical.TScrollbar")
        self.log_scrollbar.grid(row=1, column=1, sticky="ns", padx=(p(Space.tight), 0))
        self.log_text.configure(yscrollcommand=self._sync_log_scrollbar)
        self.log_text.tag_configure("success", foreground=c.success)
        self.log_text.tag_configure("error", foreground=c.error)
        self.log_message("准备就绪。选择或拖入视角文件 / PNG 文件夹。")

        self.actions_card = RoundedCard(main, self.appearance, padding=Grid.card)
        self.actions_card.grid(row=2, column=0, sticky="ew", pady=(p(Space.compact), 0))
        actions = self.actions_card.content
        actions.columnconfigure(0, weight=1)
        self.status_label = self._hint(actions, "", row=0)
        self.status_label.configure(textvariable=self.status_var)
        self.progress_bar = ttk.Progressbar(actions, variable=self.progress_var, maximum=1, mode="determinate", style="Apple.Horizontal.TProgressbar")
        self.progress_bar.grid(row=1, column=0, sticky="ew", pady=(p(Space.tight), p(Space.sm)))
        controls = self.controls = ttk.Frame(actions)
        controls.grid(row=2, column=0, sticky="ew")
        controls.columnconfigure(2, weight=1)
        self.open_output_button = self._track(ttk.Button(controls, text="打开输出", command=self.open_output_dir, style="Secondary.TButton", takefocus=True))
        self.open_output_button.grid(row=0, column=0)
        self.ppt_button = self._track(ttk.Button(controls, text="导出 PPT…", command=self.ask_export_ppt,
                                                style="Secondary.TButton", state="disabled", takefocus=True))
        self.ppt_button.grid(row=0, column=1, padx=(p(Space.tight), 0))
        self.cancel_button = ttk.Button(controls, text="取消", command=self.cancel_processing, state="disabled", style="Secondary.TButton", takefocus=True)
        self.cancel_button.grid(row=0, column=3, padx=(p(Space.xs), p(Space.tight)))
        self.cancel_button.grid_remove()
        self.start_button = self._track(ttk.Button(controls, text="开始生成 GIF", command=self.start_processing, style="Primary.TButton", takefocus=True))
        self.start_button.grid(row=0, column=4)
        ttk.Label(main, text=COPYRIGHT, style="Footer.TLabel").grid(row=3, column=0, sticky="e", pady=(p(Space.xs), 0))
        self.select_page("settings")

    def _fit_log_lines(self, event: tk.Event) -> None:
        # The live log follows its tail. Leave the fractional last line in
        # the bottom margin instead of clipping the first line through its text.
        height = self.log_text.master.grid_bbox(0, 1)[3]
        if height >= self._log_line and event.height % self._log_line:
            self.log_text.grid_configure(pady=(0, height % self._log_line))

    def _sync_log_scrollbar(self, first: str, last: str) -> None:
        self.log_scrollbar.set(first, last)
        scrolling = float(first) > 0 or float(last) < 1
        managed = bool(self.log_scrollbar.winfo_manager())
        if scrolling and not managed:
            self.log_scrollbar.grid()
        elif not scrolling and managed:
            self.log_scrollbar.grid_remove()

    @staticmethod
    def _hint(parent: tk.Misc, text: str, **grid_options: Any) -> ttk.Label:
        label = ttk.Label(parent, text=text, style="Hint.TLabel", wraplength=200, anchor="w")
        label.grid(column=0, sticky="ew", **grid_options)
        # Adapt prose to the allocated width instead of widening the window.
        label.bind("<Configure>", lambda event: label.configure(wraplength=max(1, event.width - 4)))
        return label

    def _reflow_window(self, event: tk.Event) -> None:
        p = self.appearance.px
        if event.widget is self.root:
            tier = int(event.width >= p(Breakpoint.medium)) + int(event.width >= p(Breakpoint.expanded))
            margin = max(p(Grid.margins[tier]), (event.width - p(Grid.max_width) + 1) // 2)
            compact, short = tier == 0, event.height < p(Breakpoint.short)
            roomy_at = p(Breakpoint.roomy_compact if compact else Breakpoint.roomy)
            # Keep navigation stationary across pages, even as the log expands.
            top = p(Space.md) + max(0, event.height - roomy_at) // 3
            self.main_frame.pack_configure(padx=margin, pady=(top, p(Space.sm)))
            if (compact, short) != (self._compact, self._short):
                self._compact, self._short = compact, short
                self._layout_controls()
                self._update_filter_summary()
            roomy = event.height >= roomy_at
            if roomy != self._roomy:
                self._roomy = roomy
                for card in (self.actions_card, self.settings_card, self.filters_card, self.logs_card):
                    pad = Grid.form if card is self.settings_card else Grid.card
                    inset = p(pad + (Space.sm if roomy else 0))
                    card.content.pack_configure(padx=inset, pady=inset)
                self.heading.grid_configure(pady=(0, p(Space.lg if roomy else Space.sm)))
                self.actions_card.grid_configure(pady=(p(Space.lg if roomy else Space.compact), 0))
        elif event.widget is self.heading:
            required = (self.title_label.winfo_reqwidth() + self.version_label.winfo_reqwidth()
                        + self.theme_switch.width + p(Space.sm) + p(Space.compact))
            if self.icon_label is not None:
                required += self.icon_label.winfo_reqwidth() + p(Space.compact)
            if event.width < required:
                self.version_label.grid_remove()
            else:
                self.version_label.grid()

    def _layout_controls(self) -> None:
        p = self.appearance.px
        self.start_button.configure(text="生成 GIF" if self._compact and self._short else "开始生成 GIF")
        if self._compact and not self._short:
            self.controls.columnconfigure(2, weight=0)
            for col in (0, 1):
                self.controls.columnconfigure(col, weight=Grid.half, uniform="actions")
            self.open_output_button.grid(row=0, column=0, sticky="ew")
            self.ppt_button.grid(row=0, column=1, sticky="ew")
            self.cancel_button.grid(row=1, column=0, sticky="ew", padx=0, pady=(p(Space.xs), 0))
            self.start_button.grid(row=1, column=int(self._processing),
                                   columnspan=1 if self._processing else 2, sticky="ew",
                                   padx=(p(Space.tight) if self._processing else 0, 0), pady=(p(Space.xs), 0))
        else:
            self.controls.columnconfigure(2, weight=1)
            for col in (0, 1):
                self.controls.columnconfigure(col, weight=0, uniform="")
            self.cancel_button.grid(row=0, column=3, padx=(p(Space.xs), p(Space.tight)), pady=0)
            self.start_button.grid(row=0, column=4, columnspan=1, padx=0, pady=0)
        if not self._processing:
            self.cancel_button.grid_remove()

    def _reflow_parameters(self, event: tk.Event) -> None:
        stacked = event.width < self.appearance.px(Breakpoint.parameters)
        if stacked == self._parameters_stacked:
            return
        self._parameters_stacked = stacked
        self.delay_group.grid(row=0, column=0, columnspan=2 if stacked else 1, sticky="ew", padx=(0, 0 if stacked else self.appearance.px(Grid.gutter)))
        self.font_group.grid(row=1 if stacked else 0, column=0 if stacked else 1, columnspan=2 if stacked else 1, sticky="ew", pady=(self.appearance.px(Space.sm) if stacked else 0, 0))

    @property
    def scroll_area(self) -> ScrollArea:
        return self.page_areas[self.page_var.get()]

    def select_page(self, name: str) -> None:
        if name not in self.page_areas:
            raise ValueError(f"Unknown page: {name}")
        self.appearance.transition.finish()
        focused = self.root.focus_get()
        hidden_focus = focused is not None and any(
            key != name and (str(focused) == str(area) or str(focused).startswith(str(area) + "."))
            for key, area in self.page_areas.items()
        )
        # Only the visible page contributes a size request. Pack also maps
        # the replacement when the parent stays at the same clamped height.
        for key, area in self.page_areas.items():
            if key != name:
                area.pack_forget()
        self.page_areas[name].pack(fill="both", expand=True)
        self.page_var.set(name)
        # Keep actions beside short forms. Give the log all available space.
        self.main_frame.rowconfigure(4, weight=0 if name == "logs" else Grid.spare_weight)
        if hidden_focus:
            self.page_buttons[name].focus_set()

    def _cycle_page(self, step: int) -> str:
        names = tuple(self.page_areas)
        self.navigation.select(names[(names.index(self.page_var.get()) + step) % len(names)], animate=False)
        self.page_buttons[self.page_var.get()].focus_set()
        return "break"

    def clear_filters(self) -> None:
        if self._processing:
            return
        for variable in (self.h_min_var, self.h_max_var, self.v_min_var, self.v_max_var):
            variable.set("")

    def _update_filter_summary(self, *args: str) -> None:
        values = [variable.get().strip() for variable in (self.h_min_var, self.h_max_var, self.v_min_var, self.v_max_var)]
        tab = "筛选" if self._compact else "角度筛选"
        try:
            parsed = [self._parse_angle(value, "角度") for value in values]
            AngleFilters(*parsed)
        except ValueError:
            self._filter_summary_invalid = True
            self.filter_summary_var.set("范围需检查")
            self.filter_tab_var.set(f"{tab} · 检查")
            self.filter_summary_label.configure(foreground=self.appearance.colors.error)
        else:
            self._filter_summary_invalid = False
            h_active, v_active = any(values[:2]), any(values[2:])
            self.filter_tab_var.set(f"{tab} · 已设" if h_active or v_active else "角度筛选")
            self.filter_summary_var.set(
                "不限角度" if not (h_active or v_active)
                else f"H {'已限制' if h_active else '不限'} · V {'已限制' if v_active else '不限'}"
            )
            self.filter_summary_label.configure(foreground=self.appearance.colors.secondary)

    def _sync_default_output(self, *args: str) -> None:
        input_text = self.input_file_var.get().strip()
        if input_text:
            source = Path(input_text).expanduser()
            if source.is_dir():
                default = str(source.parent / ((source.name or "PNG") + "_GIF"))
            else:
                default = str(source.parent / (source.stem + "_GIF")) if source.suffix.lower() in NATIVE_EXTENSIONS else ""
        else:
            default = ""
        current = self.output_dir_var.get().strip()
        if not current or current == self._last_auto_output:
            self.output_dir_var.set(default)
        self._last_auto_output = default

    def _start_shortcut(self, event: tk.Event) -> str:
        self.start_processing()
        return "break"

    def _cancel_shortcut(self, event: tk.Event) -> str | None:
        if self._processing:
            self.cancel_processing()
            return "break"
        return None

    def ask_input_file(self) -> None:
        if self._processing or self._close_requested:
            return
        selected = filedialog.askopenfilename(
            parent=self.root, title="选择 VRLab 观察视角文件（需要本机 Ansys）",
            filetypes=[("VRLab 观察视角文件", "*.OptisVR *.optisvr *.speos360")],
        )
        if selected:
            self.select_input_file(selected)

    def ask_input_dir(self) -> None:
        if self._processing or self._close_requested:
            return
        selected = filedialog.askdirectory(parent=self.root, title="选择已导出 PNG 图片的文件夹", mustexist=True)
        if selected:
            self._select_input_source(Path(selected).expanduser())

    def select_input_file(self, filename: str) -> bool:
        return self._select_input_source(Path(filename).expanduser())

    def _select_input_source(self, source: Path) -> bool:
        if self._processing or self._close_requested:
            return False
        try:
            folder = source.is_dir()
            if not folder:
                validate_native_source(source)
        except (ValueError, OSError) as exc:
            # File errors may include an entire long path. Keep the actions
            # reachable and preserve the full diagnostic in the log.
            message = str(exc)
            if len(message) > 48:
                message = "输入文件不存在，请查看运行日志。" if message.startswith("输入文件不存在") else "无法使用此输入，请查看运行日志。"
            self.status_var.set(message)
            self._set_status_tone("error")
            self.log_message(f"选择失败：{exc}")
            return False
        self.input_file_var.set(os.path.normpath(str(source)))
        self.select_page("settings")
        self.input_entry.xview_moveto(1)
        self.output_entry.xview_moveto(1)
        name = source.name if len(source.name) <= 24 else source.name[:12] + "…" + source.name[-10:]
        self.status_var.set(f"已选择 {name}，点击开始生成 GIF。")
        self._set_status_tone("accent")
        self.log_message(f"输入{'文件夹' if folder else '文件'}：{source}")
        self.log_message(f"输出文件夹：{self.output_dir_var.get()}")
        self._check_registration_for_input(folder)
        return True

    def _set_registration_issue(self, issue: VRLabRegistrationError | None) -> None:
        previous = self._registration_issue
        self._registration_issue = issue
        if issue is None:
            self.registration_notice.grid_remove()
            self.source_hint.grid()
            return
        self.source_hint.grid_remove()
        self.registration_notice.grid(row=1, column=0, columnspan=3, sticky="ew",
                                      padx=self.appearance.px(Space.md), pady=0)
        self.status_var.set("VRLab COM 注册不可用：查看注册指引，或改用 PNG 文件夹。")
        self._set_status_tone("error")
        if str(previous) != str(issue):
            self.log_message(f"VRLab 注册检查失败：{issue}")
        if self.page_var.get() == "settings" and self.root.winfo_viewable():
            self.scroll_area.reveal(self.registration_notice)

    def _check_registration_for_input(self, png_folder: bool, *, show_dialog: bool = False) -> bool:
        if png_folder or sys.platform != "win32":
            self._set_registration_issue(None)
            return True
        try:
            check_native_registration()
        except VRLabRegistrationError as exc:
            self._set_registration_issue(exc)
            if show_dialog:
                self.select_page("settings")
                self.show_registration_guide()
            return False
        self._set_registration_issue(None)
        return True

    def show_registration_guide(self) -> None:
        if not self._close_requested:
            messagebox.showwarning("VRLab 自动化注册指引",
                                   str(self._registration_issue or VRLabRegistrationError()), parent=self.root)

    def _layout_drop_area(self, event: tk.Event) -> None:
        p = self.appearance.px
        w, h, r = event.width - 1, event.height - 1, p(Radius.button)
        self.drop_surface.coords(self._drop_border, 1, r, 1, 1, r, 1, w-r, 1,
                                 w, 1, w, r, w, h-r, w, h, w-r, h, r, h, 1, h, 1, h-r)
        # Reserve the same inset at rest and while dragging: the highlight
        # must surround the form without touching its labels or buttons.
        padding = p(Space.md)
        self._paint_drop_area()
        self.drop_surface.itemconfigure(self._drop_title, width=max(1, w-2*padding))
        title_bounds = self.drop_surface.bbox(self._drop_title)
        title_height = title_bounds[3]-title_bounds[1]
        inset = p(Space.md if self._roomy else Space.sm)
        self.drop_surface.coords(self._drop_title, padding, inset+title_height/2)
        row_height = max(widget.winfo_reqheight() for widget in
                         (self.input_entry, self.input_browse_button, self.input_folder_button,
                          self.output_entry, self.output_browse_button))
        gap = p(Space.sm if self._compact or self._roomy else Space.tight)
        input_y = inset + title_height + gap + row_height/2
        label_width = max(self.drop_surface.bbox(label)[2]-self.drop_surface.bbox(label)[0]
                          for label in (self._input_label, self._output_label))
        path_left = padding + label_width + p(Grid.gutter)
        right = w - padding
        folder_width = self.input_folder_button.winfo_reqwidth()
        button_width = self.input_browse_button.winfo_reqwidth() + gap + folder_width
        stacked = self._compact or right - path_left < button_width + gap + p(Size.min_path)
        if stacked:
            button_width = max(1, right - padding)
            folder_width = max(1, (button_width - gap) // 2)
        path_width = max(1, right - path_left - (0 if stacked else button_width + gap))
        step = row_height + gap
        offset = step if stacked else 0
        output_y = input_y + step + offset + (p(Space.sm) if stacked else 0)
        needed_height = math.ceil(output_y + offset + row_height/2 + inset)
        if int(self.drop_surface.cget("height")) != needed_height:
            self.drop_surface.configure(height=needed_height)
        self.drop_surface.coords(self._input_label, padding, input_y)
        self.drop_surface.coords(self._output_label, padding, output_y)
        self.drop_surface.coords(self._drop_folder_window, right, input_y + offset)
        self.drop_surface.coords(self._drop_button_window, right-gap-folder_width, input_y + offset)
        self.drop_surface.itemconfigure(self._drop_folder_window, width=folder_width)
        self.drop_surface.itemconfigure(self._drop_button_window, width=max(1, button_width-gap-folder_width))
        for window, center in ((self._drop_entry_window, input_y), (self._drop_output_window, output_y)):
            self.drop_surface.coords(window, path_left, center)
            self.drop_surface.itemconfigure(window, width=path_width)
        self.drop_surface.coords(self._drop_output_button_window, right, output_y + offset)
        self.drop_surface.itemconfigure(self._drop_output_button_window, width=button_width)

    def _paint_drop_area(self) -> None:
        c = self.appearance.colors
        active = self._drop_hover and not self._processing
        self.drop_surface.configure(background=c.surface)
        # The native controls' rounded skins are composited over c.surface.
        # Keep the drop target on that same surface, including while dragging,
        # so their rectangular widget bounds never appear at the corners.
        self.drop_surface.itemconfigure(self._drop_border, fill=c.surface,
                                        outline=c.accent if active else c.surface,
                                        width=self.appearance.px(2 if active else 1))
        text = "正在生成，请稍候…" if self._processing else "松开以选择文件或文件夹" if active else "＋ 拖入视角文件 / PNG 文件夹"
        self.drop_surface.itemconfigure(self._drop_title, text=text,
                                        fill=c.disabled_text if self._processing else c.accent if active else c.secondary)
        for label in (self._input_label, self._output_label):
            self.drop_surface.itemconfigure(label, fill=c.text)

    def _configure_drop_targets(self) -> None:
        for widget in (self.root, self.drop_surface, self.input_entry):
            widget.drop_target_register(DND_FILES)
            widget.dnd_bind("<<DropEnter>>", self._on_drag_enter)
            widget.dnd_bind("<<DropPosition>>", self._on_drag_enter)
            widget.dnd_bind("<<DropLeave>>", self._on_drag_leave)
            widget.dnd_bind("<<Drop>>", self._on_file_drop)

    def _on_drag_enter(self, event: Any) -> str:
        acceptable = not (self._processing or self._close_requested)
        data = getattr(event, "data", "")
        if data and data != "%D":
            try:
                paths = self.root.tk.splitlist(data)
                acceptable = acceptable and len(paths) == 1 and bool(paths[0].strip())
                if acceptable:
                    source = Path(paths[0]).expanduser()
                    acceptable = source.is_dir() or (source.is_file() and source.suffix.lower() in NATIVE_EXTENSIONS)
            except (tk.TclError, OSError):
                acceptable = False
        self._drop_hover = acceptable
        self._paint_drop_area()
        return COPY if acceptable else REFUSE_DROP

    def _on_drag_leave(self, event: Any) -> None:
        self._drop_hover = False
        self._paint_drop_area()

    def _on_file_drop(self, event: Any) -> str:
        self._on_drag_leave(event)
        if self._processing or self._close_requested:
            return REFUSE_DROP
        try:
            paths = self.root.tk.splitlist(event.data)
            if len(paths) != 1 or not paths[0].strip():
                raise ValueError("请一次拖入一个视角文件或 PNG 文件夹。")
        except (tk.TclError, ValueError) as exc:
            self.status_var.set(str(exc) if isinstance(exc, ValueError) else "无法识别拖入的文件路径，请重新拖入。")
            self._set_status_tone("error")
            return REFUSE_DROP
        return COPY if self.select_input_file(paths[0]) else REFUSE_DROP

    def ask_output_dir(self) -> None:
        if self._processing:
            return
        selected = filedialog.askdirectory(parent=self.root, title="选择 GIF 输出文件夹", mustexist=False)
        if selected:
            self.output_dir_var.set(os.path.normpath(selected))
            self.output_entry.xview_moveto(1)
            self.log_message(f"输出文件夹：{self.output_dir_var.get()}")

    def open_output_dir(self) -> None:
        output_text = str(self._reveal_dir) if self._reveal_dir is not None else self.output_dir_var.get().strip()
        if not output_text:
            messagebox.showwarning("提示", "请先选择输出文件夹。", parent=self.root)
            return
        output_dir = Path(output_text).expanduser()
        if not output_dir.is_dir():
            messagebox.showerror("无法打开", f"输出文件夹不存在：\n{output_dir}\n\n生成 GIF 时会自动创建。", parent=self.root)
            return
        try:
            absolute_path = str(output_dir.resolve())
            if sys.platform == "win32":
                os.startfile(absolute_path)
            elif sys.platform == "darwin":
                subprocess.Popen(["open", absolute_path])
            else:
                subprocess.Popen(["xdg-open", absolute_path])
        except OSError as exc:
            messagebox.showerror("打开失败", f"无法打开文件夹：{exc}", parent=self.root)

    def _clear_reveal_directory(self, *args) -> None:
        self._reveal_dir = None

    def ask_export_ppt(self) -> None:
        if self._processing or self._close_requested:
            return
        if not self._completed_gifs:
            messagebox.showwarning("导出 PPT", "请先成功生成 GIF，再导出 PowerPoint。", parent=self.root)
            return
        stem = self._completed_source.stem if self._completed_source is not None else "VRLab2GIF"
        default_path = suggested_ppt_path(self._completed_gifs[-1].parent, stem)
        dialog = PptExportDialog(self.root, self.appearance, self._completed_gifs, default_path,
                                 self._ppt_options, self._ppt_open_after)
        dialog.grab_set()
        self.root.wait_window(dialog)
        if dialog.result is not None:
            self.start_ppt_export(dialog.result)

    def start_ppt_export(self, request: PptExportRequest) -> None:
        if self._processing or self._close_requested:
            return
        self._active_job = "ppt"
        self._ppt_request = request
        self._ppt_options = request.options
        self._ppt_open_after = request.open_after
        self._cancel_event = threading.Event()
        self._pending_outcome = None
        self.progress_var.set(0)
        self.progress_bar.configure(maximum=1)
        self.status_var.set("正在导出 PPT…")
        self._set_status_tone("accent")
        self.log_message("--- 导出 PowerPoint ---")
        self.log_message(f"PPT 保存位置：{request.output_path}")
        self._set_processing(True)
        self._worker = threading.Thread(target=self._run_ppt_worker, args=(request,),
                                        name="VRLab2GIF-ppt-export", daemon=False)
        try:
            self._worker.start()
        except RuntimeError as exc:
            self._worker = None
            self._set_processing(False)
            self.status_var.set("PPT 导出启动失败。")
            self._set_status_tone("error")
            self.log_message(f"PPT 导出启动失败：{exc}")
            messagebox.showerror("PPT 导出失败", str(exc), parent=self.root)

    def _run_ppt_worker(self, request: PptExportRequest) -> None:
        try:
            result = export_gifs_to_pptx(
                request.paths, request.output_path, request.options,
                log=lambda message: self.log_queue.put(("log", message)),
                progress=lambda done, total, label: self.log_queue.put(("progress", (done, total, label))),
                cancel_event=self._cancel_event,
            )
        except ConversionCancelled as exc:
            self.log_queue.put(("cancelled", exc))
        except Exception as exc:
            self.log_queue.put(("error", exc))
        else:
            self.log_queue.put(("ppt_done", result))

    def log_message(self, message: str, clear: bool = False) -> None:
        self.log_text.configure(state="normal")
        if clear:
            self.log_text.delete("1.0", tk.END)
        tags = ("error",) if any(word in message for word in ("错误", "失败")) else ("success",) if "[成功]" in message else ()
        self.log_text.insert(tk.END, message + "\n", tags)
        self.log_text.see(tk.END)
        self.log_text.configure(state="disabled")

    @staticmethod
    def _parse_integer(value: str, label: str, minimum: int, maximum: int) -> int:
        try:
            parsed = int(value.strip())
        except ValueError as exc:
            raise ValueError(f"{label}必须是整数。") from exc
        if not minimum <= parsed <= maximum:
            raise ValueError(f"{label}必须在 {minimum}–{maximum} 之间。")
        return parsed

    @staticmethod
    def _parse_angle(value: str, label: str) -> float | None:
        if not value.strip():
            return None
        try:
            parsed = float(value.strip())
        except ValueError as exc:
            raise ValueError(f"{label}必须是有效数字。") from exc
        if not math.isfinite(parsed):
            raise ValueError(f"{label}必须是有限数字，不能使用 NaN 或无穷大。")
        return parsed

    def start_processing(self) -> None:
        if self._processing or self._close_requested:
            return
        try:
            input_text = self.input_file_var.get().strip()
            output_text = self.output_dir_var.get().strip()
            if not input_text:
                raise ValueError("请选择或拖入视角文件 / PNG 文件夹。")
            if not output_text:
                self._sync_default_output()
                output_text = self.output_dir_var.get().strip()
            input_file = Path(input_text).expanduser()
            output_dir = Path(output_text).expanduser()
            png_folder = input_file.is_dir()
            if not png_folder:
                validate_native_source(input_file)
            if not output_text:
                raise ValueError("请选择 GIF 输出文件夹。")
            if output_dir.exists() and not output_dir.is_dir():
                raise ValueError(f"输出路径已经存在，但不是文件夹：\n{output_dir}")
            delay_ms = self._parse_integer(self.delay_var.get(), "每帧延时", 10, 655350)
            font_size = self._parse_integer(self.font_size_var.get(), "字体大小", 1, 512)
            filters = AngleFilters(
                h_min=self._parse_angle(self.h_min_var.get(), "水平角度下限"),
                h_max=self._parse_angle(self.h_max_var.get(), "水平角度上限"),
                v_min=self._parse_angle(self.v_min_var.get(), "垂直角度下限"),
                v_max=self._parse_angle(self.v_max_var.get(), "垂直角度上限"),
            )
        except (ValueError, OSError) as exc:
            messagebox.showerror("输入错误", str(exc), parent=self.root)
            return

        if not self._check_registration_for_input(png_folder, show_dialog=True):
            return

        self.log_message("--- 开始生成 GIF ---", clear=True)
        self._completed_gifs = ()
        self._active_job = "gif"
        self._job_source = input_file
        self.log_message(f"输入{'文件夹' if png_folder else '文件'}：{input_file}")
        self.log_message(f"输出文件夹：{output_dir}")
        self.progress_var.set(0)
        self.progress_bar.configure(maximum=1)
        self.status_var.set("正在读取 PNG 图片…" if png_folder else "正在启动 Ansys VRLab…")
        self._set_status_tone("accent")
        self._cancel_event = threading.Event()
        self._pending_outcome = None
        self._set_processing(True)
        self._worker = threading.Thread(
            target=self._run_worker,
            args=(input_file, output_dir, delay_ms, font_size, filters, png_folder),
            name="VRLab2GIF-converter",
            daemon=False,
        )
        try:
            self._worker.start()
        except RuntimeError as exc:
            self._worker = None
            self._set_processing(False)
            self.status_var.set("启动失败。")
            self._set_status_tone("error")
            self.log_message(f"无法启动处理线程：{exc}")
            messagebox.showerror("启动失败", str(exc), parent=self.root)

    def _run_worker(self, input_file: Path, output_dir: Path, delay_ms: int, font_size: int,
                    filters: AngleFilters, png_folder: bool = False) -> None:
        # This function and its callbacks must never access Tk widgets or variables.
        try:
            convert = create_gifs if png_folder else create_native_gifs
            result = convert(
                input_file,
                output_dir,
                delay_ms=delay_ms,
                font_size=font_size,
                filters=filters,
                log=lambda message: self.log_queue.put(("log", message)),
                progress=lambda done, total, label: self.log_queue.put(("progress", (done, total, label))),
                cancel_event=self._cancel_event,
            )
        except ConversionCancelled as exc:
            self.log_queue.put(("cancelled", exc))
        except Exception as exc:
            self.log_queue.put(("error", exc))
        else:
            self.log_queue.put(("done", result))

    def _set_processing(self, processing: bool) -> None:
        self._processing = processing
        self._drop_hover = False
        self._paint_drop_area()
        for widget in self._editable_widgets:
            widget.configure(state="disabled" if processing else "normal")
        self.ppt_button.configure(state="normal" if not processing and self._completed_gifs else "disabled")
        self.cancel_button.configure(state="normal" if processing else "disabled")
        self._layout_controls()

    def cancel_processing(self) -> None:
        if not self._processing or self._cancel_event.is_set():
            return
        self._cancel_event.set()
        self.cancel_button.configure(state="disabled")
        self.status_var.set("正在取消，等待当前操作安全结束…")
        self._set_status_tone("secondary")
        self.log_message("已请求取消，等待当前操作安全结束；未完成的文件不会保留。")

    def check_log_queue(self) -> None:
        self._poll_id = None
        # Bound each pass so a large batch of log messages cannot freeze the UI.
        for _ in range(400):
            try:
                kind, payload = self.log_queue.get_nowait()
            except queue.Empty:
                break
            if kind == "log":
                self.log_message(str(payload))
            elif kind == "progress":
                done, total, label = payload
                self.progress_bar.configure(maximum=max(total, 1))
                self.progress_var.set(done)
                if not self._cancel_event.is_set():
                    self.status_var.set(f"{label}（{done}/{total}）")
            elif kind in ("done", "ppt_done", "cancelled", "error"):
                self._pending_outcome = (kind, payload)

        if self._worker is not None and not self._worker.is_alive():
            # A terminal event can arrive just before the worker actually exits.
            # Never destroy the window or enable a second job until it has exited.
            if self._pending_outcome is not None:
                self._worker.join()
                self._worker = None
                outcome = self._pending_outcome
                self._pending_outcome = None
                self._finish_processing(*outcome)
                if self._close_requested:
                    self._destroy()
                    return
        if self._close_requested and self._worker is None:
            self._destroy()
            return
        self._poll_id = self.root.after(100, self.check_log_queue)

    def _finish_processing(self, kind: str, payload: Any) -> None:
        self._set_processing(False)
        if kind == "done":
            self._completed_gifs = payload.output_paths
            self._completed_source = self._job_source
            self._reveal_dir = payload.output_paths[-1].parent
            self.ppt_button.configure(state="normal")
            count = len(payload.output_paths)
            self.progress_var.set(self.progress_bar.cget("maximum"))
            summary = f"生成完成：{payload.matched_count} 张图片，{count} 个 GIF。"
            self.status_var.set(summary)
            self._set_status_tone("success")
            self.log_message(summary)
        elif kind == "ppt_done":
            self._reveal_dir = payload.output_path.parent
            self.progress_var.set(self.progress_bar.cget("maximum"))
            summary = f"PPT 导出完成：{payload.slide_count} 页。"
            self.status_var.set(summary)
            self._set_status_tone("success")
            self.log_message(summary)
            if self._ppt_request is not None and self._ppt_request.open_after and not self._close_requested:
                try:
                    os.startfile(str(payload.output_path.resolve()))
                except OSError as exc:
                    self.log_message(f"PPT 已保存，自动打开失败：{exc}")
                    self.status_var.set("PPT 已保存，自动打开失败；点击“打开输出”查看。")
        elif kind == "cancelled":
            count = len(payload.output_paths)
            summary = "PPT 导出已取消，原有文件保留。" if self._active_job == "ppt" else f"已取消，保留已生成的 {count} 个 GIF。"
            self.status_var.set(summary)
            self._set_status_tone("secondary")
            self.log_message(summary)
        else:
            self.status_var.set("生成失败，请查看日志。")
            self._set_status_tone("error")
            self.log_message(f"生成失败 [{type(payload).__name__}]：{payload}")
            if not self._close_requested:
                if isinstance(payload, VRLabRegistrationError):
                    self._set_registration_issue(payload)
                    self.select_page("settings")
                    self.show_registration_guide()
                    return
                self.select_page("logs")
                self.scroll_area.reveal(self.logs_card)
                messagebox.showerror("生成失败", f"{payload}\n\n请查看运行日志；已生成的 GIF 保留在输出文件夹中。", parent=self.root)
                self.log_text.focus_set()

    def on_close(self) -> None:
        if self._close_requested:
            return
        self._close_requested = True
        if self._worker is not None:
            self.cancel_processing()
            self.status_var.set("正在取消并关闭，等待当前操作安全结束…")
            self.root.title(f"正在关闭 · VRLab2GIF v{__version__}")
        else:
            self._destroy()

    def _destroy(self) -> None:
        if self._poll_id is not None:
            self.root.after_cancel(self._poll_id)
            self._poll_id = None
        self.root.destroy()


def main(*, smoke_test: bool = False) -> int:
    enable_dpi_awareness()
    root = TkinterDnD.Tk()
    if smoke_test:
        root.withdraw()
    app = GifCreatorApp(root)
    if smoke_test:
        import tempfile
        try:
            root.update_idletasks()
            # Exercise the same OLE-to-Tk callback bridge in the packaged EXE.
            # This only selects a local fixture; it never launches Ansys.
            if sys.platform == "win32":
                with tempfile.TemporaryDirectory(prefix=".vrlab2gif-drop-check-", dir=Path.cwd()) as temporary:
                    source = Path(temporary) / "中文 空格 {视角}.OptisVR"
                    source.write_bytes(b"drop self-test")
                    target = str(app.drop_surface)
                    root.tk.call("tkdnd::olednd::HandleDragEnter", target,
                                 ("CF_HDROP",), ("copy",), (), 0, 0, (0,), (str(source),))
                    action = root.tk.call("tkdnd::olednd::HandleDrop", target, (), 0, 0,
                                          "CF_HDROP", (str(source),))
                    if action != COPY or Path(app.input_file_var.get()) != source or app._processing:
                        raise RuntimeError("文件拖放自检失败。")
                    png_folder = Path(temporary) / "PNG 导出 {视角}.v1"
                    png_folder.mkdir()
                    for index, color in enumerate(("red", "blue")):
                        with Image.new("RGB", (96, 64), color) as image:
                            image.save(png_folder / f"test_Image_{index}°_0°.png")
                    root.tk.call("tkdnd::olednd::HandleDragEnter", target,
                                 ("CF_HDROP",), ("copy",), (), 0, 0, (0,), (str(png_folder),))
                    action = root.tk.call("tkdnd::olednd::HandleDrop", target, (), 0, 0,
                                          "CF_HDROP", (str(png_folder),))
                    if action != COPY or Path(app.input_file_var.get()) != png_folder or app._processing:
                        raise RuntimeError("PNG 文件夹拖放自检失败。")
                    gifs = create_gifs(png_folder, Path(app.output_dir_var.get()))
                    gif_path = gifs.output_paths[-1]
                    with Image.open(gif_path) as image:
                        if image.n_frames != 2 or len(list(png_folder.glob("*.png"))) != 2:
                            raise RuntimeError("PNG 文件夹转换自检失败。")
                    ppt = export_gifs_to_pptx((gif_path,), Path(temporary) / "report.pptx")
                    from zipfile import ZipFile
                    with ZipFile(ppt.output_path) as archive:
                        if ppt.slide_count != 1 or archive.read("ppt/media/image1.gif") != gif_path.read_bytes():
                            raise RuntimeError("PPT 导出自检失败。")
        finally:
            app.on_close()
        print("VRLab2GIF GUI, native/PNG-folder input, GIF conversion and PPT export smoke test passed.")
        return 0
    root.mainloop()
    return 0
