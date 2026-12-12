"""只用隐藏 Tk 控件和虚拟扫描结果，不执行磁盘清理。"""
import os
import tempfile
import tkinter as tk
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, QINGDIAN_DATA=tmp):
    import cleanup_ui as ui
    import design


def report(warnings=()):
    return SimpleNamespace(
        sizes=dict(flows=1024, images=5120, logs=1024, temp=0),
        groups=dict(logs=[SimpleNamespace(size=1024)], images=[SimpleNamespace(size=2048)],
                    temp=[SimpleNamespace(size=0)], orphan=[SimpleNamespace(size=17)]),
        warnings=warnings)


class CleanupTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = tk.Tk()
        cls.root.withdraw()
        cls.addClassCleanup(cls.root.destroy)

    def setUp(self):
        dialogs = patch.object(ui, 'messagebox')
        self.dialogs = dialogs.start()
        self.addCleanup(dialogs.stop)
        self.dialogs.askyesno.return_value = False
        self.cfg = dict(enabled=True, keep_days=30, interval_days=7, last_run=10)
        self.scan = Mock(return_value=report())
        self.remove = Mock(return_value=(1, 1024))
        self.save = Mock()

    def form(self):
        w = ui._Settings(self.root, self.cfg, self.scan, self.remove, self.save)
        self.addCleanup(lambda: w.destroy() if w.winfo_exists() else None)
        w.refresh()
        return w

    def test_preview_totals_and_manual_choices(self):
        w = self.form()
        self.assertEqual(w._selection(), (['logs', 'temp'], 2, 1024))
        chart = [w.chart.itemcget(i, 'text') for i in w.chart.find_all() if w.chart.type(i) == 'text']
        self.assertIn('7.0 KiB', chart)
        self.assertIn('5.0 KiB', chart)
        self.assertIn('0 B', chart)
        w.selected['images'].set(True)
        w.selected['orphan'].set(True)
        self.assertIn('3.0 KiB', w.release.cget('text'))
        self.scan.assert_called_once_with(30)
        w.confirm()
        self.remove.assert_not_called()
        prompt = self.dialogs.askyesno.call_args
        self.assertEqual(prompt.kwargs['default'], 'no')
        self.assertIn("闲置截图", prompt.args[1])
        self.assertIn("无法撤销", prompt.args[1])
        self.save.assert_not_called()

    def test_clean_confirmed_scan_then_refresh(self):
        w = self.form()
        previous = w.report
        self.scan.return_value = report()
        self.dialogs.askyesno.return_value = True
        w.confirm()
        self.assertIs(self.remove.call_args.args[0], previous)
        self.assertEqual(self.remove.call_args.args[1], ['logs', 'temp'])
        self.assertIsNot(w.report, previous)
        self.assertIn('跳过 1 个', w.notice.cget('text'))
        self.save.assert_not_called()

    def test_retention_refresh_and_save_are_separate(self):
        w = self.form()
        w.keep.set('60 天')
        self.scan.assert_called_with(60)
        self.assertIn('60 天', w.log_note.cget('text'))
        w.interval.set('30 天')
        w.enabled.set(False)
        self.assertTrue(w.period.instate(['disabled']))
        self.save.assert_not_called()
        self.save.side_effect = OSError("只读")
        w.apply()
        self.assertTrue(w.winfo_exists())
        self.dialogs.showerror.assert_called_once()
        self.save.side_effect = None
        w.apply()
        self.save.assert_called_with(dict(enabled=False, keep_days=60, interval_days=30, last_run=10))
        self.assertTrue(self.cfg['enabled'])
        self.remove.assert_not_called()
        self.assertFalse(w.winfo_exists())
        self.assertFalse(w._traces)

    def test_scan_failure_invalidates_old_candidates(self):
        w = self.form()
        self.scan.side_effect = OSError("不可读")
        w.keep.set("7 天")
        self.assertIsNone(w.report)
        self.assertEqual(w.clean.cget("state"), "disabled")
        w.confirm()
        self.remove.assert_not_called()
        self.dialogs.askyesno.assert_not_called()
        self.dialogs.showerror.assert_called_once()

    def test_busy_and_warning(self):
        self.scan.return_value = report(["部分流程无法读取，已保留截图。"])
        w = self.form()
        self.assertIn("已保留截图", w.notice.cget('text'))
        self.dialogs.askyesno.return_value = True
        self.remove.side_effect = ValueError("流程正在运行")
        w.confirm()
        self.assertIn('流程正在运行', self.dialogs.showerror.call_args.args[1])
        self.assertEqual(self.scan.call_count, 2)
        self.assertTrue(w.winfo_exists())
        self.save.assert_not_called()

    def test_zero_byte_file_and_empty_selection(self):
        w = self.form()
        w.selected['logs'].set(False)
        self.assertEqual(w._selection(), (['temp'], 1, 0))
        self.assertEqual(w.clean.cget("state"), "normal")
        w.selected['temp'].set(False)
        self.assertEqual(w.clean.cget("state"), "disabled")
        for files in self.scan.return_value.groups.values():
            files.clear()
        w.refresh()
        self.assertIn('暂无', w.release.cget('text'))

    def test_small_screen_at_125_percent(self):
        factor = min(1.25, (1366 - 36) / 925, (768 - 85) / 608)
        with patch.object(design, 'S', factor):
            w = self.form()
            w.update_idletasks()
            self.assertLessEqual(w.winfo_reqheight(), 768 - 100)
            self.assertLessEqual(w.winfo_reqwidth(), ui.px(w.width + 48) + 2)
            self.assertFalse(w.winfo_viewable())
