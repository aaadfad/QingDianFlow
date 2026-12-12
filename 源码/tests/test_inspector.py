"""属性面板直接使用 Tk 控件，测试只读写临时图片，不打开程序、不发送输入。"""
import os
from pathlib import Path
import tempfile
import tkinter as tk
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, QINGDIAN_DATA=tmp):
    from PIL import Image
    import storage
    import inspector


class InspectorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = tk.Tk()
        cls.app.withdraw()
        cls.addClassCleanup(cls.app.destroy)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        pictures = patch.object(storage, 'IMAGES', self.folder)
        pictures.start()
        self.addCleanup(pictures.stop)
        warn = patch.object(inspector.messagebox, 'showwarning')
        self.warning = warn.start()
        self.addCleanup(warn.stop)
        self.app.flow = storage.new_flow('测试')
        self.app.step = 0
        self.app.protected = self.app.with_saved = lambda fn: fn()
        self.app.set_status = Mock()
        def put(item, i):
            steps = self.app.flow['steps'].copy()
            steps[i] = item
            storage.validate_steps(steps)
            self.app.flow = dict(self.app.flow, steps=steps)
        self.app.put = Mock(side_effect=put)
        self.panel = inspector.Inspector(self.app)
        self.addCleanup(self.panel.destroy)
        self.delay = dict(kind='delay', name='等待', seconds=2)
        self.click = dict(kind='click', name='单击', image='one.png', title='例',
                          score=.945, timeout=2, dpi=120, region=[0, 0, 500, 400], retries=1)
        Image.new('RGB', (140, 40), 'green').save(storage.template('one.png'))

    def select(self, *steps):
        self.app.flow['steps'] = list(steps)
        self.panel.show(0, 0, 285, 490)
        self.app.update_idletasks()

    def test_resize_retains_edits_and_saves_through_put(self):
        self.select(self.delay)
        panel = self.panel
        panel.fields['seconds'].set('2.5')
        panel.hide()
        panel.show(0, 0, 350, 700)
        panel.sync()
        self.assertTrue(panel.dirty())
        self.assertEqual(self.delay['seconds'], 2)
        panel.save.invoke()
        self.app.put.assert_called_once_with(dict(self.delay, seconds=2.5), 0)
        self.assertFalse(panel.dirty())
        panel.apply()
        self.app.put.assert_called_once()

    def test_invalid_save_and_write_error_preserve_draft(self):
        self.select(self.delay)
        panel = self.panel
        for invalid in ('nan', '0', '3601', ''):
            panel.fields['seconds'].set(invalid)
            self.assertFalse(panel.apply())
            self.app.put.assert_not_called()
        panel.fields['seconds'].set('3')
        self.app.put.side_effect = PermissionError('无法写入')
        self.assertFalse(panel.apply())
        self.assertTrue(panel.dirty())
        panel.discard()
        self.assertFalse(panel.dirty())
        self.assertEqual(panel.fields['seconds'].get(), '2')

    def test_stale_draft_never_replaces_another_step(self):
        self.select(self.delay, self.click)
        panel = self.panel
        panel.fields['name'].set('草稿')
        self.app.step = 1
        self.assertFalse(panel.apply())
        self.app.put.assert_not_called()
        panel.sync()
        self.assertFalse(panel.dirty())
        self.assertEqual(panel.fields['name'].get(), '单击')
        self.app.flow['steps'][1] = dict(self.click, name='新')
        panel.sync()
        self.assertEqual(panel.fields['name'].get(), '新')

    def test_preview_keeps_original_pixel_coordinates(self):
        image = storage.template('one.png')
        original = image.read_bytes()
        self.select(self.click)
        panel = self.panel
        x, y = panel.origin
        panel._point(SimpleNamespace(x=x-1, y=y))
        self.assertFalse(panel.dirty())
        panel._point(SimpleNamespace(x=x+11, y=y+12))
        self.assertEqual(panel.point, (-59, -8))
        self.assertTrue(panel.apply())
        self.assertEqual(self.app.flow['steps'][0], dict(self.click, offset_x=-59, offset_y=-8))
        self.assertEqual(image.read_bytes(), original)
        panel._center()
        panel.fields['score'].set('65')
        panel._score()
        self.assertIn('易误判', panel.warning.cget('text'))
        self.assertTrue(panel.apply())
        self.assertEqual(self.app.flow['steps'][0], dict(self.click, score=.65))

    def test_visual_actions_and_threshold_validation(self):
        self.select(dict(self.click, offset_x=3))
        panel = self.panel
        for invalid in ('49', '101', 'abc'):
            panel.fields['score'].set(invalid)
            self.assertFalse(panel.apply())
        panel.fields['score'].set('100')
        panel.fields['action'].set('等待图片出现')
        self.assertTrue(panel.apply())
        self.assertEqual(self.app.flow['steps'][0], dict(self.click, kind='wait', score=1.0))
        self.select(dict(self.click, kind='if_image', limit=4), dict(kind='end'))
        self.assertNotIn('action', panel.fields)
        panel.fields['timeout'].set('15')
        self.assertTrue(panel.apply())
        self.assertEqual(self.app.flow['steps'][0]['limit'], 4)

    def test_slider_rounds_and_clamps_to_supported_range(self):
        self.select(self.click)
        panel = self.panel
        with patch.object(panel.slider, 'winfo_width', return_value=200 + 2*inspector.px(9)):
            for x, percent in [(-30, '50'), (100+inspector.px(9), '75'), (400, '100')]:
                panel._slide(SimpleNamespace(x=x))
                self.assertEqual(panel.fields['score'].get(), percent)

    def test_recapture_waits_for_draft_and_uses_saved_version(self):
        self.select(self.click)
        panel = self.panel
        panel.fields['timeout'].set('11')
        recapture = next(button for row in panel.body.winfo_children() for button in row.winfo_children()
                         if isinstance(button, tk.Button) and button.cget('text') == '重新截图')
        self.app.capture = Mock()
        self.app.with_saved = lambda fn: None
        recapture.invoke()
        self.app.capture.assert_not_called()
        self.app.with_saved = lambda fn: panel.apply() and fn()
        recapture.invoke()
        self.app.capture.assert_called_once_with(0, dict(self.click, timeout=11))

    def test_template_disappeared(self):
        self.select(dict(self.click, image='missing.png'))
        self.assertIsNone(self.panel.photo)
        self.panel.fields['name'].set('需重截')
        self.assertFalse(self.panel.apply())
        self.app.put.assert_not_called()

    def test_text_modes_keep_plaintext_out_of_clear_step(self):
        self.select(dict(kind='type', name='文字', value='{昨天}'))
        panel = self.panel
        panel.fields['action'].set('清空后输入')
        panel.box.delete('1.0', 'end')
        self.assertFalse(panel.apply())
        panel.box.insert('1.0', '第一行\n第二行')
        self.assertTrue(panel.apply())
        self.assertEqual(self.app.flow['steps'][0]['value'], '第一行\n第二行')
        panel.fields['action'].set('仅清空')
        self.assertTrue(panel.apply())
        self.assertEqual(self.app.flow['steps'][0], dict(kind='clear_text', name='文字'))

    def test_simple_steps(self):
        for step, key, value in [
            (dict(kind='keys', value='Ctrl+A'), 'value', 'Tab'),
            (dict(kind='scroll', lines=-5), 'lines', '12'),
            (dict(kind='focus', title='A'), 'title', 'B'),
            (dict(kind='repeat', count=3), 'count', '9'),
            (dict(kind='download', folder=str(self.folder), pattern='*.csv', timeout=60,
                  stable=3, retries=2, skip=True), 'pattern', '报表*.xlsx'),
        ]:
            with self.subTest(kind=step['kind']):
                self.select(*([step, dict(kind='end')] if step['kind'] == 'repeat' else [step]))
                self.panel.fields[key].set(value)
                self.assertTrue(self.panel.apply())
                expected = {'lines': -12, 'count': 9}.get(key, value)
                self.assertEqual(self.app.flow['steps'][0], dict(step, name='', **{key: expected}))

    def test_repeated_selection_releases_images_and_tcl_callbacks(self):
        self.select(self.delay, self.click, dict(kind='type', value='例'))
        tkapp = self.app.tk
        def counts():
            return (len(self.app.image_names()), len(tkapp.call('info', 'commands')),
                    len(tkapp.call('info', 'vars', 'PY_VAR*')), len(self.panel.body.winfo_children()))
        original = counts()
        for i in (1, 2, -1, 0) * 20:
            self.app.step = i
            self.panel.sync()
            self.app.update_idletasks()
        self.assertEqual(counts(), original)
