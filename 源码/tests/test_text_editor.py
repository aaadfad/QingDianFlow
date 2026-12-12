"""隐藏窗口验证输入方式切换。测试不发送系统按键。"""
import os
import tempfile
import tkinter as tk
import unittest
from unittest.mock import patch

with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, QINGDIAN_DATA=tmp):
    import editors


def controls(parent):
    for child in parent.winfo_children():
        yield child
        yield from controls(child)


class TextEditorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = tk.Tk()
        cls.root.withdraw()
        cls.addClassCleanup(cls.root.destroy)

    def edit(self, original, change):
        def buttons(dialog, ok, *args):
            dialog.submit = ok

        def show(dialog, focus):
            widgets = list(controls(dialog.body))
            options = {w.cget('value'):w for w in widgets if isinstance(w,tk.Radiobutton)}
            box = next(w for w in widgets if isinstance(w,tk.Text))
            date = next(w for w in widgets if isinstance(w,tk.Button) and w.cget('text')=='昨天')
            self.assertEqual(set(options),{'type','clear_text','replace_text'})
            self.assertIs(focus, options['clear_text'] if original['kind']=='clear_text' else box)
            change(options,box,date)
            dialog.submit()
            return dialog.result

        with patch.object(editors.Sheet,'show',show), patch.object(editors.Sheet,'buttons',buttons):
            return editors.step_form(self.root,original['kind'],original)

    def test_ordinary_input_preserves_saved_step(self):
        old = dict(kind='type',name='测试',value='甲\n乙')
        self.assertEqual(self.edit(old,lambda *args:None),old)

    def test_switch_to_clear_excludes_content(self):
        def change(options,box,date):
            options['clear_text'].invoke()
            self.assertFalse(box.master.winfo_manager())
            self.assertIs(date.master.master,box.master)
        item = self.edit(dict(kind='replace_text',name='例',value='不保存的文字'),change)
        self.assertEqual(item,dict(kind='clear_text',name='例'))

    def test_switch_back_preserves_draft_with_date(self):
        def change(options,box,date):
            options['type'].invoke()
            box.insert('1.0','日期')
            options['clear_text'].invoke()
            options['replace_text'].invoke()
            self.assertEqual(box.master.winfo_manager(),'pack')
            box.mark_set('insert','end-1c')
            date.invoke()
        item = self.edit(dict(kind='clear_text'),change)
        self.assertEqual(item,dict(kind='replace_text',name='',value='日期{昨天}'))
