"""Exercise actual widgets, including the same window resized between tiers."""
from pathlib import Path
import unittest

from tkinterdnd2 import TkinterDnD

from tools.ui_checks import contrast, contrast_report, layout_issues, overlaps
from vrlab2gif.app import GifCreatorApp
from vrlab2gif.appearance import enable_dpi_awareness
from vrlab2gif.ppt_dialog import PptExportDialog


class DesignChecks(unittest.TestCase):
    def test_contrast_includes_state_colors_and_uses_unrounded_ratios(self):
        self.assertAlmostEqual(contrast("#ffffff", "#000000"), 21.0)
        self.assertLess(contrast("#777777", "#ffffff"), 4.5)
        self.assertGreater(contrast("#767676", "#ffffff"), 4.5)
        rows = list(contrast_report())
        self.assertEqual({row["theme"] for row in rows}, {"dark", "light"})
        self.assertEqual([row for row in rows if not row["ok"]], [])

    def test_touching_edges_are_not_overlaps(self):
        self.assertFalse(overlaps((2, 2, 10, 10), (10, 0, 20, 20)))
        self.assertTrue(overlaps((2, 2, 10, 10), (9, 0, 20, 20)))


class ResponsiveWindowTests(unittest.TestCase):
    def setUp(self):
        enable_dpi_awareness()
        self.root = TkinterDnD.Tk()
        self.root.withdraw()
        self.root.tk.call("tk", "scaling", 96 / 72)
        self.app = GifCreatorApp(self.root)
        self.addCleanup(self.app.on_close)
        self.app.navigation.motion_enabled = False
        self.root.deiconify()

    def resize(self, width, height):
        self.root.geometry(f"{width}x{height}+24+24")
        self.root.update()
        self.assertEqual((self.root.winfo_width(), self.root.winfo_height()), (width, height))

    def test_switch_pages_and_restore_default_after_narrow_window(self):
        app = self.app
        app.h_min_var.set("20")
        app.h_max_var.set("10")
        for width, height in [(1200, 760), (390, 844), (700, 450)]:
            with self.subTest(width=width):
                self.resize(width, height)
                nav_y = app.navigation.winfo_rooty()
                for page in ("filters", "logs", "settings"):
                    app.select_page(page)
                    self.root.update()
                    self.assertEqual(list(layout_issues(app)), [])
                    self.assertFalse(app.scroll_area._scrolling)
                    self.assertEqual(nav_y, app.navigation.winfo_rooty())
                    self.assertIn("检查", app.filter_tab_var.get())
                self.assertEqual(app._parameters_stacked, width == 390)
                gap = app.input_browse_button.winfo_rooty() - app.input_entry.winfo_rooty()
                self.assertEqual(gap > app.input_entry.winfo_height(), width == 390)

    def test_minimum_window_scroll_focus_cancel_and_long_error(self):
        self.resize(360, 360)
        app = self.app
        missing = Path("unavailable") / ("光学导出" * 32 + ".OptisVR")
        self.assertFalse(app.select_input_file(str(missing)))
        self.assertIn(str(missing), app.log_text.get("1.0", "end"))
        self.root.update()
        self.assertEqual(list(layout_issues(app)), [])
        app.font_size_entry.focus_force()
        self.root.update()
        viewport = app.scroll_area.canvas
        y = app.font_size_entry.winfo_rooty() - viewport.winfo_rooty()
        self.assertGreaterEqual(y, 0)
        self.assertLessEqual(y + app.font_size_entry.winfo_height(), viewport.winfo_height())
        app._set_processing(True)
        app.select_page("logs")
        self.root.update()
        self.assertFalse(app.scroll_area._scrolling)
        self.assertEqual(list(layout_issues(app)), [])
        app._set_processing(False)

    def test_short_dialog_can_scroll_to_path_without_hiding_export(self):
        self.resize(360, 360)
        dialog = PptExportDialog(self.root, self.app.appearance,
                                 (Path("collection_all_angles.gif"),), Path("report.pptx"))
        self.addCleanup(dialog.destroy)
        dialog.title_var.set("")
        dialog.confirm()
        self.root.update()
        self.assertTrue(dialog.error_var.get())
        self.assertTrue(dialog.scroll_area._scrolling)
        self.assertLessEqual(dialog.winfo_height(), self.root.winfo_height())
        self.assertEqual(list(layout_issues(self.app, dialog)), [])
        dialog.path_entry.focus_force()
        self.root.update()
        bottom = dialog.path_entry.winfo_rooty() + dialog.path_entry.winfo_height()
        self.assertLessEqual(bottom, dialog.export_button.winfo_rooty())
