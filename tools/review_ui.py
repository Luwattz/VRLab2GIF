"""Render the actual Windows UI, audit its layout and write a local gallery.

Run from the checkout with: python tools/review_ui.py
"""
from __future__ import annotations

import argparse
from datetime import datetime
from html import escape
import json
from pathlib import Path
import sys
import traceback

from tkinterdnd2 import TkinterDnD

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools.ui_checks import contrast_report, layout_issues
from vrlab2gif.app import GifCreatorApp
from vrlab2gif.appearance import enable_dpi_awareness
from vrlab2gif.design_tokens import Breakpoint, Size
from vrlab2gif.native import VRLabRegistrationError
from vrlab2gif.ppt_dialog import PptExportDialog
from vrlab2gif.theme_scene import capture_client


PROFILES = {"desktop": (1200, 760), "tablet": (768, 900), "phone": (390, 844)}
SCENES = ("settings", "filters", "logs", "ppt")
SAMPLE = Path(r"D:\光学验证\2026 年样件\前灯配光\第二轮评审\观察视角导出\左前灯长路径示例")
GIFS = (SAMPLE / "collection_all_angles.gif", SAMPLE / "V_0.gif")


def prepare(app, scene):
    app._set_processing(False)
    app._set_registration_issue(None)
    app.clear_filters()
    app.input_file_var.set(str(SAMPLE) if scene != "empty" else "")
    app.output_dir_var.set(str(SAMPLE.with_name("左前灯_GIF")) if scene != "empty" else "")
    app.input_entry.xview_moveto(1)
    app.output_entry.xview_moveto(1)
    app.progress_var.set(0)
    app.status_var.set("已选择左前灯观察视角，点击开始生成 GIF。" if scene != "empty" else "就绪，选择或拖入视角文件 / PNG 文件夹。")
    app._set_status_tone("secondary")
    app.select_page(scene if scene in ("filters", "logs") else "settings")
    if scene == "filters":
        for var, value in zip((app.h_min_var, app.h_max_var, app.v_min_var, app.v_max_var),
                              ("-30.5", "30.5", "-10", "10")):
            var.set(value)
    elif scene == "logs":
        app.log_message("已读取 35 个观察视角，按垂直角度分组。", clear=True)
        for index in range(1, 26):
            app.log_message(f"正在编码视角 {index:02} / 35    H = {index - 13}°    V = 0°")
        app.log_message(f"[成功] 已写入 {GIFS[1]}")
        app._set_processing(True)
        app.progress_var.set(.72)
        app.status_var.set("正在生成 GIF（25/35）")
    elif scene == "drag":
        app._drop_hover = True
        app._paint_drop_area()
    elif scene == "registration":
        app.input_file_var.set(str(SAMPLE.with_suffix(".OptisVR")))
        app.input_entry.xview_moveto(1)
        app._set_registration_issue(VRLabRegistrationError())
    elif scene == "invalid":
        app.select_page("filters")
        app.h_min_var.set("30")
        app.h_max_var.set("-30")
    elif scene.startswith("ppt"):
        app.ppt_button.configure(state="normal")
        app.progress_var.set(1)
        app.status_var.set("生成完成，35 张图片，2 个 GIF。")
        app._set_status_tone("success")
        app.root.update()
        dialog = PptExportDialog(app.root, app.appearance, GIFS, SAMPLE / "观察视角汇报.pptx")
        if scene == "ppt-error":
            dialog.title_var.set("")
            dialog.confirm()
        return dialog
    return None


def render_group(directory, cases, zoom):
    root = TkinterDnD.Tk()
    errors = []
    root.report_callback_exception = lambda *exc: errors.append("".join(traceback.format_exception(*exc)))
    root.withdraw()
    root.tk.call("tk", "scaling", zoom * 96 / 72)
    app = GifCreatorApp(root)
    app.navigation.motion_enabled = False
    app.theme_switch.motion_enabled = False
    navigation = {}
    try:
        for profile, size, mode, scene in cases:
            name = f"{profile}-{mode}-{scene}"
            requested = tuple(round(value * zoom) for value in size)
            root.geometry(f"{requested[0]}x{requested[1]}+24+24")
            root.deiconify()
            app.set_theme(mode)
            root.update()
            dialog = prepare(app, scene)
            try:
                root.update()
                area = dialog.scroll_area if dialog else app.scroll_area
                if scene != "registration":
                    area.canvas.yview_moveto(0)
                if scene == "logs":
                    app.log_text.see("end")
                root.update()
                target = dialog or root
                actual = root.winfo_width(), root.winfo_height()
                issues = list(layout_issues(app, dialog))
                if actual != requested:
                    issues.append(f"请求 {requested}，实测 {actual}")
                nav_y = app.navigation.winfo_rooty() - root.winfo_rooty()
                if navigation.setdefault(actual, nav_y) != nav_y:
                    issues.append(f"切换页面后导航移动了 {nav_y - navigation[actual]} px")
                if scene == "logs" and area._scrolling:
                    issues.append("日志区和页面产生双层滚动")
                if dialog and (dialog.winfo_width() > actual[0] or dialog.winfo_height() > actual[1]):
                    issues.append("弹窗大于父窗口")
                if abs(app.appearance.scale - zoom) > .02:
                    issues.append(f"实测缩放 {app.appearance.scale} 与请求 {zoom} 不符")
                if profile in PROFILES or profile == "default":
                    if area._scrolling:
                        issues.append("常用尺寸下出现额外页面滚动")
                picture = capture_client(target)
                if picture.getcolors(32) is not None:
                    issues.append("截图颜色过少，可能没有完成绘制")
                path = directory / (name + ".png")
                picture.save(path)
                issues.extend(errors)
                errors.clear()
                print(name, actual, "OK" if not issues else issues, flush=True)
                yield dict(name=name, profile=profile, theme=mode, scene=scene, zoom=zoom,
                           requested=requested, actual=actual, screenshot=path.name, captured=picture.size,
                           nav_y=nav_y, viewport=area.canvas.winfo_height(), content=area.content.winfo_reqheight(),
                           scrolling=area._scrolling, issues=issues)
            finally:
                if dialog:
                    dialog.destroy()
    finally:
        app.on_close()


def cases():
    for profile, size in PROFILES.items():
        for mode in ("dark", "light"):
            for scene in SCENES:
                yield profile, size, mode, scene
    yield "default", Size.default, "dark", "empty"
    yield "minimum", Size.minimum, "light", "registration"
    yield "minimum", Size.minimum, "dark", "logs"
    yield "minimum", Size.minimum, "dark", "ppt-error"
    yield "default", Size.default, "light", "ppt"
    yield "phone", PROFILES["phone"], "light", "ppt-error"
    yield "phone", PROFILES["phone"], "dark", "invalid"
    for scene in ("filters", "logs", "settings"):
        yield "restored", Size.default, "dark", scene
    for edge in (Breakpoint.medium, Breakpoint.expanded):
        for width in (edge - 1, edge):
            yield f"width-{width}", (width, 660), "light", "drag"


def gallery(directory, results, colors):
    failed = [row for row in colors if not row["ok"]]
    failures = len(failed) + sum(len(item["issues"]) for item in results)
    report = dict(failures=failures, contrasts=colors, windows=results)
    (directory / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    cards = []
    for row in results:
        w, h = row["actual"]
        details = "<br>".join(map(escape, row["issues"]))
        cards.append(f"""<figure><figcaption>{row['name']} · {w}×{h} · {row['zoom']:.0%}</figcaption>
            <strong>{details}</strong><a href="{row['screenshot']}">
            <img alt="{row['name']}" src="{row['screenshot']}"></a></figure>""")
    warnings = "".join(f"<li>{row['theme']} {row['pair']} {row['ratio']:.3f}</li>" for row in failed)
    html = """<!doctype html><html lang="zh-CN"><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1"><title>VRLab2GIF 视觉验收</title>
    <style>body{font:16px/1.5 "Microsoft YaHei UI",sans-serif;background:#eef2f8;color:#172335;margin:3%}
    h1{font-size:24px}main{display:grid;gap:16px;grid-template-columns:repeat(auto-fit,minmax(min(460px,100%),1fr))}
    figure{margin:0;background:white;border-radius:12px;padding:16px;overflow-wrap:anywhere}
    img{max-width:100%;display:block;margin:12px auto}strong,li{color:#b42318}a{color:#0052a8}</style>"""
    html += f"""<h1>VRLab2GIF 视觉验收</h1><p>Windows 客户区 · {len(results)} 张截图 ·
    {len(colors)} 组颜色 · 自动检查发现 {failures} 个问题 · <a href="report.json">查看实测数据</a></p>
    <p>尺寸指父窗口的实际像素。点击截图查看原图，逐项复查排版、留白和状态层级。</p>
    <ul>{warnings}</ul><main>{''.join(cards)}</main></html>"""
    (directory / "index.html").write_text(html, encoding="utf-8")
    print(directory.resolve() / "index.html", f"({failures} issues)")
    for row in failed:
        print(row)
    return int(bool(failures))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path(".test-design") / datetime.now().strftime("%Y%m%d-%H%M%S-%f"))
    args = parser.parse_args()
    if sys.platform != "win32":
        parser.error("真实客户区截图需要 Windows 交互桌面")
    args.output.mkdir(parents=True, exist_ok=False)
    enable_dpi_awareness()
    results = list(render_group(args.output, cases(), 1))
    results.extend(render_group(args.output, [
        ("dpi150", Size.default, "light", "settings"),
        ("dpi150", (390, 550), "dark", "registration"),
        ("dpi150", (390, 550), "dark", "ppt"),
    ], 1.5))
    results.extend(render_group(args.output, [
        ("dpi200", Size.minimum, "dark", scene) for scene in ("filters", "logs", "settings")
    ], 2))
    return gallery(args.output, results, list(contrast_report()))


if __name__ == "__main__":
    raise SystemExit(main())
