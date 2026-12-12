"""用隐藏的 Tk 画布测试搜索、滚动及侧栏命中区域。"""
import os
import tempfile
import tkinter as tk
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, QINGDIAN_DATA=folder):
    import design
    import main
    import storage
    from sidebar import Sidebar


class SidebarTests(unittest.TestCase):
    def setUp(self):
        app = self.app = main.Studio.__new__(main.Studio)
        tk.Tk.__init__(app)
        app.withdraw()
        self.addCleanup(app.destroy)
        self.addCleanup(main.measure_font.cache_clear)
        app.c = tk.Canvas(app)
        app.logoimg = tk.PhotoImage(master=app, width=46, height=46)
        app.paper = main.Stationery(app)
        app.h = 718
        app.index = app.left_offset = 0
        app.flows = [storage.new_flow(f"流程{i}") for i in range(12)]
        app.busy = app.locked = False
        app.drag = SimpleNamespace(active=False, source=None)
        for name in ("refresh", "add_kind", "open_help", "create", "storage_settings", "practice", "select"):
            setattr(app, name, Mock())
        self.bar = Sidebar(app)

    def paint(self):
        app = self.app
        app.c.delete("all")
        app.hotspots = []
        app.responses = {}
        self.bar.paint()
        return {h.tag[1]: h for h in app.hotspots if h.tag and h.tag[0] == "library"}

    def click(self, x, y):
        region = self.app.hit(SimpleNamespace(x=x*main.S, y=y*main.S))
        self.assertIsNotNone(region)
        region.command()

    def test_library_source_and_highlight(self):
        actions = self.paint()
        self.assertEqual(list(actions), ["click", "double", "type", "keys", "delay",
                                         "wait", "if_image", "repeat", "download"])
        self.assertTrue(self.bar.placeholder.place_info())
        self.assertIsNotNone(self.app.paper.sprig)
        for kind, region in actions.items():
            self.assertIn(id(region), self.app.responses)
            self.click(184, (region.top+region.bottom)/2)
            self.app.add_kind.assert_called_with(kind)
        self.app.drag.active, self.app.drag.source = True, "delay"
        active = self.paint()
        self.assertNotIn(id(active["delay"]), self.app.responses)
        self.assertIn(id(active["wait"]), self.app.responses)

    def test_entry_updates_filter_preserves_selection_and_clears(self):
        self.paint()
        self.bar.wheel(1)
        self.bar.search.insert(0, "等待")
        self.assertEqual(self.bar.offset, 0)
        self.bar.search.select_range(0, 1)
        self.assertEqual(set(self.paint()), {"delay", "wait", "gone", "download"})
        self.assertTrue(self.bar.search.selection_present())
        self.assertFalse(self.bar.placeholder.place_info())
        self.bar.query.set("仅清空")
        self.assertEqual(list(self.paint()), ["type"])
        self.bar.query.set("未知操作")
        self.assertFalse(self.paint())
        self.click(181, 128)
        self.assertEqual(self.bar.query.get(), "")
        self.assertIn("delay", self.paint())

    def test_every_action_is_reachable_and_paging_stays_in_bounds(self):
        for height, scale in ((580, .85), (718, 1), (800, 1.25), (1024, 1.5)):
            with self.subTest(height=height), patch.object(design, "S", scale):
                self.app.h = height
                self.bar.offset = 0
                seen = set(self.paint())
                for _ in range(self.bar.limit):
                    self.bar.wheel(1)
                    actions = self.paint()
                    self.assertTrue(all(145 < h.top < h.bottom < height-149 for h in actions.values()))
                    seen.update(actions)
                self.bar.wheel(1)
                self.assertEqual(self.bar.offset, self.bar.limit)
                self.assertEqual(seen, set(storage.KINDS)-{"end", "clear_text", "replace_text"})

    def test_tabs_tools_and_independent_offsets(self):
        self.paint()
        self.click(183, 718-135)
        self.assertEqual(self.bar.offset, 1)
        self.click(58, 78)
        self.assertFalse(self.paint())
        self.assertFalse(self.bar.search.place_info())
        self.bar.wheel(1)
        self.paint()
        self.assertEqual(self.app.left_offset, 1)
        self.click(53, 205)
        self.app.select.assert_called_once_with(1)
        for y, method in ((128, self.app.create), (602, self.app.practice),
                          (642, self.app.storage_settings), (691, self.app.open_help)):
            self.click(53, y)
            method.assert_called_once_with()
        self.click(156, 78)
        self.paint()
        self.assertTrue(self.bar.search.place_info())
        self.click(149, 718-135)
        self.assertEqual(self.bar.offset, 0)
        self.assertEqual(self.app.left_offset, 1)

    def test_navigating_and_searching_do_not_commit_property_edits(self):
        app = self.app
        app.with_saved = Mock()
        app.protected = lambda fn: fn()
        app.step = -1
        app.tooltip = None
        app.drag.release = lambda e: False
        self.bar.query.set("日期")
        self.paint()
        for x, y in ((181, 128), (183, 718-135), (58, 78), (156, 78)):
            event = SimpleNamespace(x=x*main.S, y=y*main.S)
            app.pressed = app.hit(event)
            self.assertEqual(app.pressed.tag, "view")
            app.action(event)
            self.paint()
        self.assertTrue(self.bar.library)
        self.assertEqual(self.bar.query.get(), "")
        self.assertEqual(self.bar.offset, 1)
        app.with_saved.assert_not_called()
