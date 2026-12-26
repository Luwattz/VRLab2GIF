"""Shared UI metrics in logical pixels (fonts in points) and semantic colors."""
from __future__ import annotations

from dataclasses import dataclass


class Type:
    windows = ("Microsoft YaHei UI", "Segoe UI", "Noto Sans CJK SC")
    mac = (".AppleSystemUIFont", "PingFang SC", "Helvetica Neue")
    title, section, body, hint, footer = 17, 11, 10, 9, 8
    emphasis = "bold"


class Space:
    micro, xs, tight, sm, compact, md, lg, xl, xxl = 2, 4, 6, 8, 10, 12, 16, 20, 24


class Breakpoint:
    medium = 600
    expanded = 840
    short = 440
    roomy = 540
    roomy_compact = 720
    parameters = 540  # Measured inside the form after card and scrollbar insets.


class Grid:
    columns = 24
    half = columns // 2
    tab = columns // 3
    margins = (Space.md, Space.lg, Space.xxl)
    max_width = 960
    gutter = Space.md
    card = Space.md
    form = Space.compact
    spare_weight = 100


class Radius:
    card, button, entry, inline = 16, 10, 9, 7
    track, thumb, indicator, progress = 11, 8, 3, 3


class Shadow:
    offset_y = 2  # Solid card edge, no blur.


class Size:
    default = (700, 450)
    minimum = (360, 360)
    desktop_fraction = (0.60, 0.68)
    theme = (132, 34)
    logo = 34
    segment_inset = 3
    navigation = 36
    button = 36
    inline = 24
    entry = 32
    field_chars = 6
    field_pad = 7
    option = 20
    progress = 6
    log_inset = 1
    scrollbar = 8
    focus = 3
    min_path = 112
    dialog_width = 520


@dataclass(frozen=True)
class Palette:
    background: str
    surface: str
    text: str
    secondary: str
    border: str
    shadow: str
    accent: str
    primary: str
    primary_hover: str
    primary_pressed: str
    on_primary: str
    button: str
    button_hover: str
    button_pressed: str
    entry: str
    entry_border: str
    disabled_surface: str
    disabled_text: str
    selection: str
    trough: str
    progress: str
    scrollbar: str
    scrollbar_hover: str
    success: str
    error: str
    track: str
    selected: str


PALETTES = {
    "dark": Palette(
        background="#161618", surface="#242427", text="#f5f5f7", secondary="#bcbcc6",
        border="#3b3b42", shadow="#101012", accent="#80b9ff",
        primary="#096acb", primary_hover="#0872d3", primary_pressed="#005bb9",
        on_primary="#ffffff", button="#38383f", button_hover="#44444d", button_pressed="#4f4f59",
        entry="#1b1b1e", entry_border="#787884", disabled_surface="#2e2e33",
        disabled_text="#a4a4af", selection="#0b65bc", trough="#43434c", progress="#80b9ff",
        scrollbar="#82828e", scrollbar_hover="#a7a7b2", success="#80dca6",
        error="#ffaaa3", track="#2a2a2f", selected="#50505b",
    ),
    "light": Palette(
        background="#e8edf4", surface="#ffffff", text="#172335", secondary="#465268",
        border="#adb9ca", shadow="#cdd6e3", accent="#0052a8",
        primary="#0065c9", primary_hover="#005ab5", primary_pressed="#004992",
        on_primary="#ffffff", button="#e2e9f3", button_hover="#d3dfef", button_pressed="#c1d1e7",
        entry="#f7f9fd", entry_border="#68788e", disabled_surface="#edf0f5",
        disabled_text="#59677b", selection="#0064c8", trough="#c4cddd", progress="#0052a8",
        scrollbar="#66768d", scrollbar_hover="#4e5d73", success="#207647",
        error="#b42318", track="#dce3ed", selected="#ffffff",
    ),
}
