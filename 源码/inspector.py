"""流程编辑器的步骤属性。草稿只属于当前步骤，最终仍由 Studio.put 校验并写入。"""
import os
from pathlib import Path
from tkinter import messagebox

from design import (tk, ttk, Image, ImageTk, px, btn, label, font, entry, choice,
                    PAPER, BG, INK, SUB, AMBER, GREEN, EDGE, RED)
from editors import _number, _visual_options, _POINTER
from engine import Halt, parse_keys
from point_picker import axis_pixel
from storage import KINDS, VISUAL, MIN_SCORE, TEXT_MODES, template, validate_text_step, check_pattern


class Inspector(tk.Frame):
    def __init__(self, app):
        super().__init__(app, bg=PAPER)
        self.app = app
        self.key = self.st = self.photo = self.box = None
        self.fields = {}
        self.initial = {}
        tk.Frame(self, bg=EDGE, width=1).pack(side='left', fill='y')
        header = tk.Frame(self, bg=PAPER)
        header.pack(fill='x', padx=px(16), pady=px(7))
        label(header, '步骤属性', 18, INK, True).pack(side='left')
        fold = btn(header, '»', lambda: app.protected(app.toggle_inspector), small=True)
        fold.configure(bg=PAPER, font=font(17), pady=0, padx=px(7))
        fold.pack(side='right')
        tk.Frame(self, bg=EDGE, height=1).pack(fill='x', padx=px(16))
        self.save = btn(self, '应用修改', lambda: app.protected(self.apply), primary=True)
        self.scroll = ttk.Scrollbar(self)
        self.view = tk.Canvas(self, bg=PAPER, highlightthickness=0, bd=0, width=1,
                              yscrollcommand=self.scroll.set, yscrollincrement=px(12))
        self.scroll.configure(command=self.view.yview)
        self.view.pack(fill='both', expand=True)
        self.body = tk.Frame(self.view, bg=PAPER, padx=px(16), pady=px(4))
        self.window = self.view.create_window(0, 0, anchor='nw', window=self.body)
        self.view.bind('<Configure>', self._resize)
        self.body.bind('<Configure>', self._resize)
        self.view.bind('<MouseWheel>', self._wheel)
        self.body.bind('<MouseWheel>', self._wheel)

    def show(self, x, y, width, height):
        self.place(x=px(x), y=px(y), width=px(width), height=px(height))
        self.sync()

    def hide(self):
        self.place_forget()

    def destroy(self):
        super().destroy()
        self.photo = self.box = self.st = None
        self.initial.clear()
        self.fields.clear()

    def _resize(self, event):
        if event.widget is self.view:
            self.view.itemconfigure(self.window, width=event.width)
        height = self.body.winfo_reqheight()
        self.view.configure(scrollregion=(0, 0, self.view.winfo_width(), height))
        if height > self.view.winfo_height():
            if not self.scroll.winfo_manager():
                self.scroll.pack(side='right', fill='y', before=self.view)
        else:
            self.scroll.pack_forget()
            self.view.yview_moveto(0)

    def _wheel(self, event):
        if event.widget is self.box:
            first, last = self.box.yview()
            if (event.delta > 0 and first > 0) or (event.delta < 0 and last < 1):
                return  # 长文本优先滚动输入框。
        self.view.yview_scroll(-3 if event.delta > 0 else 3, 'units')
        return 'break'  # 鼠标经过下拉框时滚动面板，不改变操作类型。

    def _reveal(self, event):
        widget = event.widget
        top = widget.winfo_rooty() - self.view.winfo_rooty()
        overflow = top + widget.winfo_height() - self.view.winfo_height()
        if top < 0 or overflow > 0:
            offset = self.view.canvasy(0) + (top - px(20) if top < 0 else overflow + px(12))
            self.view.yview_moveto(offset / max(1, self.body.winfo_height()))

    def _bind_fields(self, parent):
        for widget in parent.winfo_children():
            widget.bind('<MouseWheel>', self._wheel)
            widget.bind('<FocusIn>', self._reveal)
            self._bind_fields(widget)

    def _selected(self):
        index = self.app.step
        flow = self.app.flow
        item = flow['steps'][index] if 0 <= index < len(flow['steps']) else None
        return (flow['id'], index), item

    def _values(self):
        values = {key: var.get() for key, var in self.fields.items()}
        if self.box is not None:
            values['value'] = self.box.get('1.0', 'end-1c')
        if self.photo is not None:
            values['point'] = self.point
        return values

    def dirty(self):
        return self._values() != self.initial

    def discard(self):
        self.sync(force=True)

    def sync(self, force=False):
        key, item = self._selected()
        # 步骤用新字典替换。按对象比较，以免同一行被撤销或覆盖后仍显示旧内容。
        if not force and self.key == key and self.st is item:
            return
        self.key, self.st = key, item
        for widget in self.body.winfo_children():
            widget.destroy()
        self.fields.clear()
        self.box = self.photo = None
        self.view.yview_moveto(0)
        self.save.pack_forget()
        if not item:
            self._hint('选中一个步骤，在这里修改它的名称和参数。')
        elif item['kind'] == 'end':
            self._hint('这里是分组的结束位置。选中后添加的步骤会放在组外。')
            btn(self.body, '定位到开始行', self._edit).pack(fill='x', pady=px(12))
        else:
            self._field('name', '步骤名称')
            kind = item['kind']
            if kind in VISUAL:
                self._picture()
            elif kind in TEXT_MODES:
                self._text()
            else:
                self._simple(kind)
            if kind in (*VISUAL, *TEXT_MODES, 'download'):
                btn(self.body, '高级设置  ›', self._edit, small=True).pack(fill='x', pady=px(12))
            self.save.pack(side='bottom', fill='x', padx=px(16), pady=px(12), before=self.view)
        self._bind_fields(self.body)
        self.initial = self._values()

    def _edit(self):
        self.app.with_saved(lambda: self.app.edit(self.app.step))

    def _hint(self, text, color=SUB):
        w = label(self.body, text, 13, color, wraplength=px(224))
        w.pack(fill='x', pady=(px(12), 0))
        return w

    def _title(self, title):
        label(self.body, title, 13, INK, True).pack(fill='x', pady=(px(9), px(4)))

    def _row(self, title=None, margin=9):
        row = tk.Frame(self.body, bg=PAPER)
        row.pack(fill='x', pady=(px(margin), 0))
        if title:
            label(row, title, 13, INK, True).pack(side='left')
        return row

    def _var(self, key, value):
        if isinstance(value, float) and value.is_integer():
            value = int(value)
        self.fields[key] = tk.StringVar(self.body, value)
        return self.fields[key]

    def _field(self, key, title, value=None, inline=False):
        if value is None:
            value = self.st.get(key, '')
        var = self._var(key, value)
        if inline:
            w = entry(self._row(title), var, 12)
            w.pack(side='right', ipady=px(4))
        else:
            self._title(title)
            w = entry(self.body, var, 10)
            w.pack(fill='x', ipady=px(4))
        w.configure(bg='#FFFEFA', font=font(14))
        return w

    def _actions(self, kinds):
        self.actions = {('追加输入' if k == 'type' else KINDS[k]): k for k in kinds}
        self._title('操作类型')
        kind = next(name for name, k in self.actions.items() if k == self.st['kind'])
        w = choice(self.body, self._var('action', kind), list(self.actions), 10)
        w.pack(fill='x', ipady=px(3))
        return w

    def _action(self):
        return self.actions[self.fields['action'].get()]

    def _picture(self):
        st = self.st
        if st['kind'] == 'if_image':
            self._hint('如果图片出现  ·  超时跳过本组')
        else:
            self._actions([k for k in VISUAL if k != 'if_image']).bind(
                '<<ComboboxSelected>>', self._preview)
        self._title('目标图片')
        self.preview = tk.Canvas(self.body, bg=BG, width=1, height=px(80), bd=0,
                                 highlightthickness=1, highlightbackground=EDGE)
        self.preview.pack(fill='x')
        try:
            # 面板只保留小预览，大图原始像素坐标由尺寸换算，不驻留原图。
            with Image.open(template(st['image']), formats=['PNG']) as image:
                self.size = image.size
                image.thumbnail((px(218), px(68)), Image.Resampling.LANCZOS)
                self.photo = ImageTk.PhotoImage(image, master=self)
        except (OSError, ValueError, Image.DecompressionBombError):
            self.photo = None
        self.point = st.get('offset_x', 0), st.get('offset_y', 0)
        self.preview.bind('<Configure>', self._preview)
        self.preview.bind('<Button-1>', self._point)
        self.preview.bind('<B1-Motion>', self._point)
        row = self._row(margin=6)
        app = self.app
        def reshoot():
            app.capture(app.step, app.flow['steps'][app.step])
        for i, (name, callback) in enumerate([('重新截图', reshoot), ('测试定位', lambda: app.probe(app.step))]):
            row.columnconfigure(i, weight=1, uniform='tools')
            b = btn(row, name, lambda fn=callback: app.with_saved(fn), small=True)
            b.grid(row=0, column=i, sticky='ew', padx=(px(7) if i else 0, 0))
            if i and self.photo is None:
                b.configure(state='disabled')
        score = self._var('score', f"{100 * st['score']:.12g}")
        row = self._row('最低匹配度', 12)
        label(row, '%', 13).pack(side='right')
        w = entry(row, score, 6)
        w.configure(bg=PAPER, justify='right', font=font(14))
        w.pack(side='right', padx=px(3))
        w.bind('<KeyRelease>', self._score)
        self.warning = label(row, '', 12, RED)
        self.warning.pack(side='right', padx=px(5))
        self.slider = tk.Canvas(self.body, bg=PAPER, bd=0, highlightthickness=0,
                                width=1, height=px(23), cursor='hand2')
        self.slider.pack(fill='x')
        self.slider.bind('<Configure>', self._score)
        self.slider.bind('<Button-1>', self._slide)
        self.slider.bind('<B1-Motion>', self._slide)
        self._field('timeout', '超时时间（秒）', inline=True)
        self.position = self._row('点击位置')
        self.center = btn(self.position, '居中', self._center, small=True)
        self.center.pack(side='right')
        self.position_text = label(self.position, '', 12, SUB)
        self.position_text.pack(side='right', padx=px(5))
        self._score()
        self._preview()

    def _pointer(self):
        return self.st['kind'] != 'if_image' and self._action() in _POINTER

    def _center(self):
        self.point = (0, 0)
        self._preview()

    def _point(self, event):
        if self.photo and self._pointer():
            left, top = self.origin
            w, h = self.photo.width(), self.photo.height()
            if not (left <= event.x < left + w and top <= event.y < top + h):
                return
            sw, sh = self.size
            self.point = (axis_pixel(event.x, left, w, 0, sw) - sw//2,
                          axis_pixel(event.y, top, h, 0, sh) - sh//2)
            self._preview()

    def _preview(self, event=None):
        c = self.preview
        c.delete('all')
        x, y = c.winfo_width() // 2, c.winfo_height() // 2
        active = self._pointer() and self.photo is not None
        c.configure(cursor='crosshair' if active else 'arrow')
        self.center.configure(state='normal' if active and any(self.point) else 'disabled')
        if not self.photo:
            c.create_text(x, y, text='图片无法读取，请重新截图', fill=RED, font=font(13))
            self.position_text.configure(text='需重新截图')
            return
        w, h = self.photo.width(), self.photo.height()
        self.origin = left, top = x - w // 2, y - h // 2
        c.create_image(left, top, anchor='nw', image=self.photo)
        if not active:
            self.position_text.configure(text='无需选点', fg=SUB)
            return
        dx, dy = self.point
        sw, sh = self.size
        a, b = sw // 2 + dx, sh // 2 + dy
        inside = 0 <= a < sw and 0 <= b < sh
        detail = '图片中心' if not dx and not dy else f'{dx:+}, {dy:+}'
        self.position_text.configure(text=detail if inside else '图外 ' + detail, fg=SUB if inside else RED)
        if inside:
            x = left + (2*a+1)*w // (2*sw)
            y = top + (2*b+1)*h // (2*sh)
            r = px(10)
            c.create_oval(x-r, y-r, x+r, y+r, outline=AMBER, width=2)
            for axis in (-1, 1):
                c.create_line(x, y+axis*px(6), x, y+axis*px(16), fill=AMBER, width=2)
                c.create_line(x+axis*px(6), y, x+axis*px(16), y, fill=AMBER, width=2)

    def _slide(self, event):
        start = px(9)
        fraction = (event.x-start) / max(1, self.slider.winfo_width()-2*start)
        self.fields['score'].set(round(100*(MIN_SCORE + (1-MIN_SCORE)*min(1, max(0, fraction)))))
        self._score()

    def _score(self, event=None):
        c = self.slider
        try:
            score = _number(self.fields['score'].get(), '最低匹配度', MIN_SCORE*100, 100)
        except Halt:
            score = 0
        self.warning.configure(text='范围有误' if not score else '易误判' if score < 75 else '')
        color = RED if score < 75 else GREEN
        left, right, y = px(9), c.winfo_width()-px(9), px(11)
        x = left + round((right-left) * max(0, score/100-MIN_SCORE) / (1-MIN_SCORE))
        c.delete('all')
        c.create_line(left, y, right, y, width=px(4), fill=EDGE, capstyle='round')
        c.create_line(left, y, x, y, width=px(4), fill=color, capstyle='round')
        r = px(7)
        c.create_oval(x-r, y-r, x+r, y+r, fill=PAPER, outline=color, width=px(2))

    def _text(self):
        modes = self._actions(TEXT_MODES)
        self.box = tk.Text(self.body, height=4, width=1, wrap='word', font=font(14),
                           bd=0, highlightthickness=1, highlightbackground=EDGE, highlightcolor=AMBER,
                           bg=BG, fg=INK, padx=px(6), pady=px(5), undo=True)
        self.box.insert('1.0', self.st.get('value', ''))
        self.box.edit_reset()
        note = self._hint('')
        def mode(event=None):
            kind = self._action()
            if kind == 'clear_text':
                self.box.pack_forget()
                note.configure(text='将删除目标输入框的全部文字。请先用临时内容测试。', fg=RED)
            else:
                self.box.pack(fill='x', pady=(px(10), 0), before=note)
                note.configure(text=('将替换原有内容。' if kind == 'replace_text' else '') +
                               '文字明文保存，请勿填密码。在高级设置中可插入日期。',
                               fg=RED if kind == 'replace_text' else SUB)
        modes.bind('<<ComboboxSelected>>', mode)
        mode()

    def _simple(self, kind):
        self._hint('操作类型    ' + KINDS[kind])
        if kind == 'download':
            self._field('folder', '下载文件夹')
            self._field('pattern', '文件名或通配符')
            self._field('timeout', '超时秒数', inline=True)
            self._field('stable', '大小稳定秒数', inline=True)
        elif kind == 'scroll':
            n = self.st['lines']
            self._title('滚动方向')
            choice(self.body, self._var('direction', '向下' if n < 0 else '向上'),
                   ['向下', '向上'], 10).pack(fill='x', ipady=px(3))
            self._field('lines', '滚动格数  1–100', abs(n))
        elif kind == 'demo':
            self._hint('运行到这里时会打开本地练习板。')
        else:
            self._field(*{'delay': ('seconds', '等待秒数  0.1–3600'),
                          'focus': ('title', '窗口标题关键词'),
                          'keys': ('value', '按键组合'),
                          'repeat': ('count', '重复次数  2–999')}[kind])

    def _read(self):
        data = self._values()
        item = dict(self.st, name=data['name'].strip()[:50])
        kind = item['kind']
        if kind in VISUAL:
            action = kind if kind == 'if_image' else self._action()
            if not item.get('exe') and not item.get('title', '').strip():
                raise Halt('请在高级设置中填写目标窗口。')
            if not self.photo:
                raise Halt('请先重新截图。')
            score = _number(data['score'], '最低匹配度', int(MIN_SCORE*100), 100) / 100
            if data['score'] == self.initial['score']:
                score = item['score']
            item.update(kind=action, score=score, timeout=_number(data['timeout'], '超时秒数', .5, 600))
            for key in ('offset_x', 'offset_y', 'require_seen', 'skip', 'limit'):
                item.pop(key, None)
            item.update(_visual_options(action, dict(self.st, offset_x=self.point[0], offset_y=self.point[1])))
            if any(abs(item.get(k, 0)) > 16000 for k in ('offset_x', 'offset_y')):
                raise Halt('落点偏移超过 16000 像素，请缩小截图范围。')
        elif kind in TEXT_MODES:
            item['kind'] = self._action()
            if item['kind'] == 'clear_text':
                item.pop('value', None)
            else:
                item['value'] = data['value']
            validate_text_step(item)
        elif kind == 'download':
            path = Path(os.path.expandvars(data['folder'].strip().strip('"'))).expanduser()
            if not path.is_absolute() or not path.is_dir():
                raise Halt('请选择已存在的下载文件夹。')
            item.update(folder=str(path), pattern=check_pattern(data['pattern'].strip()),
                        stable=_number(data['stable'], '大小稳定秒数', 1, 60),
                        timeout=_number(data['timeout'], '超时秒数', 1, 3600))
            if item['stable'] >= item['timeout']:
                raise Halt('大小稳定秒数必须小于超时秒数。')
        elif kind == 'delay':
            item['seconds'] = _number(data['seconds'], '等待秒数', .1, 3600)
        elif kind == 'repeat':
            item['count'] = _number(data['count'], '重复次数', 2, 999, True)
        elif kind == 'scroll':
            direction = -1 if data['direction'] == '向下' else 1
            item['lines'] = direction * _number(data['lines'], '滚动格数', 1, 100, True)
        elif kind == 'keys':
            item['value'] = data['value'].strip()
            parse_keys(item['value'])
        elif kind == 'focus':
            item['title'] = data['title'].strip()
            if not item['title']:
                raise Halt('请填写目标窗口的标题关键词。')
        return item

    def apply(self):
        key, item = self._selected()
        if key != self.key or item is not self.st:
            return False
        if not self.dirty():
            return True
        try:
            updated = self._read()
            if updated != item:
                self.app.put(updated, self.app.step)
                self.app.set_status('已应用并保存步骤属性。', GREEN)
            self.discard()
            return True
        except (ValueError, OSError, Halt) as error:
            messagebox.showwarning('请检查步骤属性', str(error), parent=self.app)
            return False
