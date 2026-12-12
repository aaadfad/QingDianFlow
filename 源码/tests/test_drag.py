"""在隐藏画布上驱动鼠标事件，不动系统鼠标、热键和真实流程。"""
import os
import tempfile
import tkinter as tk
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, QINGDIAN_DATA=folder):
    import design
    from design import px
    from drag import Drag


def event(x, y):
    return SimpleNamespace(x=px(x), y=px(y))


class DragTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = tk.Tk()
        cls.root.withdraw()

    @classmethod
    def tearDownClass(cls):
        cls.root.destroy()

    def setUp(self):
        canvas = tk.Canvas(self.root, cursor='arrow')
        self.addCleanup(canvas.destroy)
        self.bg = canvas.create_line(0, 0, 50, 50)
        self.timers = {}

        def schedule(delay, callback):
            self.timers[delay] = callback
            return delay

        self.app = SimpleNamespace(
            c=canvas, list_left=220, list_right=780, first=150, pitch=72, row_height=60,
            visible=4, offset=0, flow={'steps': [dict(kind='delay', seconds=i + 1) for i in range(4)]},
            span=lambda i: (i, i + 1), after=schedule, after_cancel=self.timers.pop,
            busy=False, locked=False, refresh=Mock(), drop=Mock())
        self.drag = Drag(self.app)

    def clean(self):
        self.assertFalse(self.drag.active)
        self.assertIsNone(self.drag.source)
        self.assertEqual(self.app.c.find_all(), (self.bg,))
        self.assertEqual(self.app.c.cget('cursor'), 'arrow')
        self.assertFalse(self.timers)

    def tick(self):
        self.assertEqual(len(self.timers), 1)
        self.timers.popitem()[1]()
        self.drag.redraw()

    def test_click_and_small_movement(self):
        self.drag.press(event(310, 167), 0)
        self.assertFalse(self.drag.motion(event(311, 169)))
        self.assertFalse(self.drag.release(event(311, 169)))
        self.app.drop.assert_not_called()
        self.clean()

    def test_library_drag_keeps_canvas_items_bounded(self):
        c = self.app.c
        for scale in (.85, 1, 1.25, 1.5):
            with self.subTest(scale=scale), patch.object(design, 'S', scale):
                self.drag.press(event(50, 360), 'delay')
                self.assertTrue(self.drag.motion(event(510, 209)))
                self.assertTrue(c.find_withtag('drag_slot'))
                self.assertIn('等待时长  ·  2 秒', [c.itemcget(i, 'text')
                              for i in c.find_withtag('drag_card') if c.type(i) == 'text'])
                items = c.find_all()
                self.app.refresh.reset_mock()
                for x in range(490, 520):
                    self.drag.motion(event(x, 209))
                self.assertEqual(c.find_all(), items)
                self.app.refresh.assert_not_called()
                self.drag.redraw()
                self.assertEqual(len(c.find_all()), len(items))
                self.assertTrue(self.drag.release(event(500, 210)))
                self.app.drop.assert_called_once_with('delay', 1)
                self.app.drop.reset_mock()
                self.clean()

    def test_no_motion_event_and_empty_list(self):
        self.app.flow['steps'] = []
        self.drag.press(event(90, 240), 'click')
        self.assertTrue(self.drag.release(event(390, 367)))
        self.app.drop.assert_called_once_with('click', 0)
        self.clean()

    def test_first_and_last_slot(self):
        for source, y, slot in [(3, 144, 0), (0, 430, 4)]:
            self.drag.press(event(350, 175 + source * 72), source)
            self.drag.motion(event(340, y))
            self.assertTrue(self.drag.release(event(340, y)))
            self.app.drop.assert_called_once_with(source, slot)
            self.app.drop.reset_mock()
            self.clean()

    def test_group_own_slots_and_outside_cancel(self):
        self.app.flow['steps'][1:3] = [dict(kind='repeat', count=3), dict(kind='end')]
        self.app.span = lambda i: (1, 3)
        for x, y in [(400, 216), (400, 288), (400, 360),
                     (65, 185), (900, 185), (380, 60), (380, 500)]:
            self.drag.press(event(340, 240), 1)
            self.drag.motion(event(x, y))
            self.assertFalse(self.app.c.find_withtag('drag_slot'))
            self.assertTrue(self.drag.release(event(x, y)))
            self.app.drop.assert_not_called()
            self.clean()

    def test_scroll_both_edges_and_cancel(self):
        self.app.flow['steps'] *= 2
        self.drag.press(event(100, 300), 'repeat')
        self.drag.motion(event(465, 424))
        self.app.refresh.reset_mock()
        self.tick()
        self.tick()
        self.assertEqual(self.app.offset, 2)
        self.drag.motion(event(465, 280))
        self.assertFalse(self.timers)
        self.drag.motion(event(465, 150))
        self.tick()
        self.assertEqual(self.app.offset, 1)
        self.assertEqual(self.app.refresh.call_count, 3)
        self.assertTrue(self.drag.cancel())
        self.clean()
        self.assertFalse(self.drag.release(event(465, 153)))
        self.app.drop.assert_not_called()

    def test_no_drop_on_run_dialog_or_switched_flow(self):
        for flag in ('busy', 'locked'):
            setattr(self.app, flag, True)
            self.drag.press(event(220, 169), 0)
            self.clean()
            setattr(self.app, flag, False)
            self.drag.press(event(220, 169), 0)
            self.drag.motion(event(390, 238))
            setattr(self.app, flag, True)
            self.assertTrue(self.drag.release(event(390, 238)))
            setattr(self.app, flag, False)
            self.clean()
        self.drag.press(event(220, 169), 0)
        self.drag.motion(event(390, 238))
        self.app.flow = {'steps': []}
        self.assertTrue(self.drag.release(event(390, 238)))
        self.clean()
        self.app.drop.assert_not_called()
