"""Pure contrast checks and live Tk geometry checks for the visual review."""
from itertools import combinations
import tkinter as tk
from tkinter import ttk

from vrlab2gif.design_tokens import PALETTES, Grid, Size, Space


def luminance(color):
    def linear(channel):
        c = int(channel, 16) / 255
        return c / 12.92 if c <= .04045 else ((c + .055) / 1.055) ** 2.4
    return sum(weight * linear(color[i:i + 2])
               for weight, i in zip((.2126, .7152, .0722), (1, 3, 5)))


def contrast(a, b):
    lo, hi = sorted((luminance(a), luminance(b)))
    return (hi + .05) / (lo + .05)


def contrast_report():
    pairs = {
        "text": "background surface entry selected button button_hover button_pressed",
        "secondary": "background surface track button button_hover",
        "on_primary": "primary primary_hover primary_pressed selection",
        "accent": "surface button button_hover",
        "success": "surface", "error": "surface", "disabled_text": "disabled_surface surface",
    }
    indicators = {
        "accent": "surface background track selected", "entry_border": "surface entry",
        "progress": "trough", "scrollbar": "surface background", "scrollbar_hover": "surface background",
    }
    for mode, palette in PALETTES.items():
        for minimum, group in ((4.5, pairs), (3, indicators)):
            for ink, backgrounds in group.items():
                for bg in backgrounds.split():
                    ratio = contrast(getattr(palette, ink), getattr(palette, bg))
                    yield dict(theme=mode, pair=f"{ink}/{bg}", ratio=ratio, minimum=minimum, ok=ratio >= minimum)


def bounds(widget):
    x, y = widget.winfo_x(), widget.winfo_y()
    return x, y, x + widget.winfo_width(), y + widget.winfo_height()


def overlaps(a, b):
    return (max(a[0], b[0]) < min(a[2], b[2]) and
            max(a[1], b[1]) < min(a[3], b[3]))


def geometry_issues(parent):
    """Look at real allocated boxes. Only the scroll canvas may clip vertically."""
    width, height = parent.winfo_width(), parent.winfo_height()
    boxes = {}
    for child in parent.winfo_children():
        if not child.winfo_ismapped() or isinstance(child, tk.Toplevel):
            continue
        box = bounds(child)
        # The decorative card canvas sits under its content.
        if getattr(parent, "canvas", None) is child and child.winfo_manager() == "place":
            continue
        boxes[str(child)] = box
        scroll_content = isinstance(parent, tk.Canvas) and getattr(parent.master, "content", None) is child
        if box[0] < 0 or box[2] > width or (not scroll_content and (box[1] < 0 or box[3] > height)):
            yield f"{child} 越界 {box} / {width}×{height}"
        if isinstance(child, (ttk.Button, ttk.Label, ttk.Radiobutton, ttk.Checkbutton)):
            if child.winfo_width() < child.winfo_reqwidth() or child.winfo_height() < child.winfo_reqheight():
                yield f"{child} 文字或控件被压缩 {box} / {child.winfo_reqwidth()}×{child.winfo_reqheight()}"
        yield from geometry_issues(child)
    if isinstance(parent, tk.Canvas):
        for item in parent.find_all():
            if parent.type(item) != "text":
                continue
            box = parent.bbox(item)
            if not box:
                continue
            name = f"{parent} {parent.itemcget(item, 'text')}"
            boxes[name] = box
            if box[0] < 0 or box[1] < 0 or box[2] > width or box[3] > height:
                yield f"{name} 画布文字越界 {box} / {width}×{height}"
    for (left, a), (right, b) in combinations(boxes.items(), 2):
        if overlaps(a, b):
            yield f"{left} {a} 与 {right} {b} 重叠"


def layout_issues(app, dialog=None):
    target = dialog or app.root
    yield from geometry_issues(target)
    area = dialog.scroll_area if dialog else app.scroll_area
    if not area.winfo_viewable():
        yield "选中的页面没有显示"
    if not area._scrolling and area.canvas.winfo_width() != area.winfo_width():
        yield "滚动条收起后画布未铺满内容区"
    if area.winfo_height() != area.canvas.winfo_height():
        yield "画布高度未随容器更新"
    if area.content.winfo_reqheight() > area.canvas.winfo_height() + 1 and not area._scrolling:
        yield "内容超高且不可滚动"
    if dialog:
        required = [dialog.export_button, dialog.title_entry, dialog.footer_entry, dialog.path_entry]
    else:
        required = [app.start_button, app.open_output_button, app.ppt_button, *app.page_buttons.values()]
        if app._processing:
            required.append(app.cancel_button)
        if app.page_var.get() == "logs":
            required.append(app.log_text)
        elif app.page_var.get() == "filters":
            required.extend((app.filters_frame, app.filter_reset_button))
        p = app.appearance.px
        if app.main_frame.winfo_width() > p(Grid.max_width) + 1:
            yield "超过内容最大宽度"
        if app.page_var.get() == "settings":
            required += [app.input_entry, app.output_entry, app.delay_entry, app.font_size_entry,
                         app.input_browse_button, app.input_folder_button, app.output_browse_button]
            if app.input_entry.winfo_width() < p(Size.min_path):
                yield "路径框过窄"
            if any(bounds(app.input_entry)[i] != bounds(app.output_entry)[i] for i in (0, 2)):
                yield "输入和输出路径列未对齐"
        if app.page_var.get() != "logs" and not area._scrolling:
            gap = area.canvas.winfo_height() - area.content.winfo_reqheight()
            if gap > p(Space.xxl):
                yield f"表单与操作区之间多出 {gap} px"
        widths = [button.winfo_width() for button in app.page_buttons.values()]
        if max(widths) - min(widths) > 1 or len(widths) * Grid.tab != Grid.columns:
            yield "分段导航未等分"
    for widget in required:
        if not widget.winfo_ismapped() or widget.winfo_width() <= 1:
            yield f"{widget} 未显示"
