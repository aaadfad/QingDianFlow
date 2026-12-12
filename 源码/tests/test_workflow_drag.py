"""用隐藏的真实编辑器和临时流程测试拖放，不发送系统输入、不注册快捷键或任务。"""
import copy
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, QINGDIAN_DATA=folder):
    import main
    import runner_ui
    import storage
    from design import px


class WorkflowDragTests(unittest.TestCase):
    def setUp(self):
        home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, QINGDIAN_DATA=str(home)))
        paths = {key: home / key.lower() for key in ('FLOWS', 'LOGS', 'IMAGES')}
        for path in paths.values():
            path.mkdir()
        for module in (main, runner_ui, storage):
            self.enterContext(patch.multiple(module, HOME=home, **paths))
        self.enterContext(patch.object(main.tk.Tk, 'deiconify'))
        self.enterContext(patch.object(main, 'Hotkeys', return_value=SimpleNamespace(keys={}, close=lambda: None)))
        self.enterContext(patch.object(main.Studio, 'startup_cleanup'))
        for obj, attr in ((main, 'Session'), (main, 'screenshot'), (main, 'step_form'),
                          (main, 'practice'), (storage, 'register'), (main.messagebox, '_show')):
            self.enterContext(patch.object(obj, attr, side_effect=AssertionError(attr)))
        self.app = a = main.Studio()
        self.addCleanup(self.close_app)
        self.assertFalse(a.winfo_viewable())
        self.enterContext(patch.object(a.c, 'winfo_width', return_value=px(1260)))
        self.enterContext(patch.object(a.c, 'winfo_height', return_value=px(794)))
        self.paint()

    def close_app(self):
        a = self.app
        if a.inspector.dirty():
            a.inspector.discard()
        a.shutdown()

    def paint(self):
        a = self.app
        if a.pending:
            a.after_cancel(a.pending)
        a.paint()

    def event(self, x, y):
        return SimpleNamespace(x=px(x), y=px(y), widget=self.app.c)

    def prepare_menu(self):
        # 不显示窗口或切换系统焦点，保留真实菜单、按钮和 Tk 事件队列。
        for method in ('deiconify', 'focus_force'):
            self.enterContext(patch.object(main.tk.Toplevel, method))
        self.enterContext(patch.object(main.engine.G, 'SetWindowPos'))
        self.enterContext(patch.object(main.engine.G, 'GetAncestor', return_value=0))
        self.enterContext(patch.object(main.tk.Toplevel, 'focus_displayof',
                                       side_effect=lambda:self.app.menu))

    def test_menu_releases_on_focus_return_and_never_grabs_input(self):
        self.prepare_menu()
        a = self.app
        for show in (a.menu_flow, a.debug_menu, lambda:a.step_menu(1)):
            show()
            menu = a.menu
            a.update_idletasks()
            self.assertIsNone(a.grab_current())
            self.assertIs(a.menu, menu)
            with patch.object(menu, 'focus_displayof', return_value=a.c):
                menu.event_generate('<FocusOut>')
                a.update_idletasks()
            self.assertIsNone(a.menu)
            self.assertFalse(menu.winfo_exists())

    def test_menu_shutdown_keeps_unsaved_draft_on_cancel(self):
        self.prepare_menu()
        a = self.app
        a.choose(1)
        self.paint()
        a.inspector.fields['seconds'].set('7')
        a.menu_flow()
        with patch.object(main.messagebox, 'askyesnocancel', return_value=None):
            a.shutdown()
        self.assertIsNone(a.menu)
        self.assertTrue(a.inspector.dirty())
        self.assertTrue(a.winfo_exists())

    def test_menu_replacement_escape_and_action(self):
        self.prepare_menu()
        a = self.app
        called = []
        a.menu_flow()
        old = a.menu
        a.debug_menu()
        self.assertFalse(old.winfo_exists())
        self.assertEqual(a.escape(self.event(1,1)), 'break')
        self.assertIsNone(a.menu)
        a.menu_at([('test', lambda:called.append(a.menu))])
        a.menu.winfo_children()[0].invoke()
        a.update_idletasks()
        self.assertEqual(called, [None])

    def source(self, key):
        tag = ('step', key) if isinstance(key, int) else ('library', key)
        area = next(h for h in self.app.hotspots if h.tag == tag)
        x = area.left + 64 if tag[0] == 'step' else area.right - 13
        e = self.event(x, (area.top + area.bottom) / 2)
        self.assertEqual(self.app.hit(e).tag, tag)
        return e

    def begin(self, source, target):
        a = self.app
        start = self.source(source)
        a.motion(start)
        a.press(start)
        self.assertEqual(a.drag.source, source)
        a.motion(target)
        self.assertTrue(a.drag.active)
        self.paint()  # 验证触发重绘后原始按下位置失效也不会丢失本次拖放。
        self.assertTrue(a.c.find_withtag('drag_card'))

    def drop(self, source, slot):
        a = self.app
        y = a.first + (slot - a.offset) * a.pitch - (a.pitch - a.row_height) / 2
        target = self.event(a.list_left + 176, y)
        self.begin(source, target)
        a.action(target)
        self.assertIsNone(a.pressed)
        self.assertIsNone(a.drag.source)
        self.assertFalse(a.c.find_withtag('drag_card'))
        self.assertFalse(a.c.find_withtag('drag_slot'))
        self.paint()
        self.assertEqual(storage.load(a.flow['id']), a.flow)

    def test_search_then_drop_into_blank_flow_and_undo(self):
        a = self.app
        a.add_flow(storage.new_flow('空白流程'))
        a.sidebar.query.set('延时')
        self.paint()
        tools = [h.tag[1] for h in a.hotspots if isinstance(h.tag, tuple) and h.tag[0] == 'library']
        self.assertEqual(tools, ['delay'])
        target = self.event((a.list_left + a.list_right) / 2, a.first + 180)
        self.begin('delay', target)
        self.assertTrue(a.c.find_withtag('drag_slot'))
        a.action(target)
        self.paint()
        self.assertEqual(a.flow['steps'], [dict(kind='delay', seconds=2)])
        self.assertEqual(a.step, 0)
        self.assertTrue(a.panel_visible)
        self.assertEqual(a.inspector.fields['seconds'].get(), '2')
        self.assertEqual(a.sidebar.query.get(), '延时')
        a.undo()
        self.paint()
        self.assertEqual(storage.load(a.flow['id'])['steps'], [])
        a.redo()
        self.paint()
        self.assertEqual(storage.load(a.flow['id'])['steps'], [dict(kind='delay', seconds=2)])

    def test_insert_undo_redo_preserve_approved_schedule(self):
        a = self.app
        original = copy.deepcopy(a.flow['steps'])
        a.flow['schedule'].update(enabled=True, ticket=storage.new_id(), approved=copy.deepcopy(original))
        storage.save(a.flow)
        self.drop('delay', 3)
        changed = original[:3] + [dict(kind='delay', seconds=2)] + original[3:]
        self.assertEqual(a.flow['steps'], changed)
        self.assertTrue(storage.pending_schedule(a.flow))
        self.assertEqual(storage.scheduled_copy(a.flow)['steps'], original)
        a.undo()
        self.assertEqual(a.flow['steps'], original)
        self.assertFalse(storage.pending_schedule(a.flow))
        a.redo()
        self.assertEqual(a.flow['steps'], changed)
        self.assertEqual(storage.scheduled_copy(storage.load(a.flow['id']))['steps'], original)

    def test_drag_nested_condition_by_either_end_and_move_up_down(self):
        a = self.app
        block = [dict(a.flow['steps'][2], kind='if_image'), dict(kind='repeat', count=2),
                 dict(kind='delay', seconds=1), dict(kind='end'), dict(kind='end')]
        left, right = [dict(kind='demo')], [dict(kind='delay', seconds=3)]
        a.add_flow(dict(storage.new_flow('条件与循环'), steps=left + block + right))
        self.paint()
        self.drop(1, 3)  # 拒绝拖入自身
        self.assertFalse(a.history)
        self.drop(5, 0)
        self.assertEqual(a.flow['steps'], block + left + right)
        self.assertEqual(a.span(0), (0, 5))
        self.assertEqual(a.depth, [0, 1, 2, 1, 0, 0, 0])
        self.drop(0, 7)
        self.assertEqual(a.flow['steps'], left + right + block)
        self.assertEqual(a.step, 2)
        a.move(a.step, -1)
        self.assertEqual(a.flow['steps'], left + block + right)
        a.move(a.step, 1)
        self.assertEqual(a.flow['steps'], left + right + block)
        self.assertEqual(a.pairs, {2: 6, 3: 5, 5: 3, 6: 2})

    def test_insert_into_new_group_then_move_out(self):
        a = self.app
        a.add_flow(storage.new_flow('组内插入'))
        self.paint()
        self.drop('repeat', 0)
        self.drop('delay', 1)
        self.assertEqual([s['kind'] for s in a.flow['steps']], ['repeat', 'delay', 'end'])
        self.assertEqual(a.depth, [0, 1, 0])
        self.drop(1, 3)
        self.assertEqual([s['kind'] for s in a.flow['steps']], ['repeat', 'end', 'delay'])
        self.assertEqual(a.pairs, {0: 1, 1: 0})

    def test_image_drop_cancel_or_retry_preserves_target(self):
        a = self.app
        old = copy.deepcopy(a.flow['steps'])
        image = dict(old[2], kind='if_image')
        with patch.object(main, 'screenshot', return_value=None):
            self.drop('if_image', 2)
        self.assertFalse(a.history)
        self.assertEqual(a.flow['steps'], old)
        with patch.object(main, 'screenshot', side_effect=[object(), object()]), \
                patch.object(main, 'step_form', side_effect=[('retry', image), image]) as form:
            self.drop('if_image', 2)
        self.assertEqual(form.call_count, 2)
        self.assertEqual(a.flow['steps'], old[:2] + [image, dict(kind='end')] + old[2:])
        self.assertEqual(a.span(3), (2, 4))

    def test_escape_lost_focus_and_release_over_run_button(self):
        a = self.app
        before = copy.deepcopy(a.flow)
        target = self.event(a.list_left + 120, a.first + 120)
        self.begin('delay', target)
        self.assertEqual(a.escape(target), 'break')
        a.action(target)
        self.begin('delay', target)
        a.focus_out(SimpleNamespace(widget=a))
        a.action(target)
        button = next(h for h in a.hotspots if h.command == a.start)
        run = self.event(button.left + 20, button.top + 15)
        self.begin(0, run)
        a.action(run)
        self.assertEqual(a.flow, before)
        self.assertFalse(a.history)
        self.assertIsNone(a.drag.source)
        self.assertFalse(a.busy)

    def test_transferring_focus_to_canvas_keeps_first_drag(self):
        a = self.app
        a.press(self.source('delay'))
        with patch.object(a, 'focus_displayof', return_value=a.c):
            a.focus_out(SimpleNamespace(widget=a))
        target = self.event(a.list_left+150, a.first-3)
        a.motion(target)
        self.assertTrue(a.drag.active)
        a.action(target)
        self.assertEqual(a.flow['steps'][0], dict(kind='delay', seconds=2))

    def test_editor_keys_do_not_remove_a_step(self):
        a = self.app
        a.choose(1)
        self.paint()
        for widget in (a.sidebar.search, a.inspector.body.winfo_children()[1]):
            with self.subTest(widget=widget):
                called = []
                a.shortcut(SimpleNamespace(widget=widget), lambda: called.append('delete'))
                self.assertEqual(called, [])
        a.shortcut(SimpleNamespace(widget=a.c), lambda: called.append('delete'))
        self.assertEqual(called, ['delete'])

    def test_pending_property_edits_can_cancel_or_apply_before_move(self):
        a = self.app
        e = self.source(1)
        a.press(e)
        a.action(e)
        self.paint()
        self.assertEqual(a.step, 1)
        a.inspector.fields['seconds'].set('7.5')
        with patch.object(main.messagebox, 'askyesnocancel', return_value=None):
            self.drop(1, 4)
        self.assertTrue(a.inspector.dirty())
        self.assertFalse(a.history)
        self.assertEqual(a.step, 1)
        with patch.object(main.messagebox, 'askyesnocancel', return_value=True):
            self.drop(1, 4)
        self.assertEqual(a.step, 3)
        self.assertEqual(a.flow['steps'][3]['seconds'], 7.5)
        self.assertFalse(a.inspector.dirty())

    def test_failed_save_does_not_mutate_selection_or_steps(self):
        a = self.app
        before = copy.deepcopy(a.flow)
        with patch.object(main, 'save', side_effect=PermissionError('拒绝写入')), \
                patch.object(main.messagebox, 'showwarning') as warning:
            self.drop(2, 0)
        warning.assert_called_once()
        self.assertEqual(a.flow, before)
        self.assertEqual(a.step, -1)
        self.assertFalse(a.history)
