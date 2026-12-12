"""存储统计和清理确认。文件操作由主窗口传入，保存设置不会发起清理。"""
from tkinter import messagebox

import pywintypes
import maintenance as m
from design import (AMBER, BG, EDGE, GREEN, INK, LIGHT, PAPER, RED, SEA, SUB,
                    Sheet, btn, choice, font, label, px, rect, tk, txt)


_STORAGE = (
    ('flows', '流程', SEA),
    ('images', '截图', '#8065A5'),
    ('logs', '运行记录', GREEN),
    ('temp', '临时文件', AMBER),
)
_GROUPS = {
    'logs': '过期日志',
    'temp': '临时文件',
    'images': '闲置截图',
    'orphan': '已删流程日志',
}
_WIDTH = 568


def _size(n):
    if n < 1024:
        return f'{n} B'
    for unit in ('KiB', 'MiB', 'GiB', 'TiB'):
        n /= 1024
        if n < 1024 or unit == 'TiB':
            return f'{n:.1f} {unit}'


def _box(parent, title, value, bold=False):
    return tk.Checkbutton(parent, text=title, variable=value, bg=PAPER, activebackground=LIGHT,
                          font=font(14 if bold else 13, bold), fg=INK, activeforeground=SEA,
                          bd=0, padx=px(3), pady=px(3), cursor='hand2', highlightthickness=1,
                          highlightbackground=PAPER, highlightcolor=SEA, selectcolor=LIGHT)


class _Settings(Sheet):
    def __init__(self, app, cfg, scan, remove, save):
        super().__init__(app, "设置 · 存储与清理", width=_WIDTH)
        self.scan, self.remove, self.save = scan, remove, save
        self.cfg = cfg
        self.report = None
        self.totals = {}
        self.selected = {}
        self.values = {}
        self.enabled = tk.BooleanVar(self, value=cfg['enabled'])
        self.keep = tk.StringVar(self, value=f"{cfg['keep_days']} 天")
        self.interval = tk.StringVar(self, value=f"{cfg['interval_days']} 天")

        p = self.body
        self.chart = tk.Canvas(p, bg=PAPER, height=px(80), width=px(_WIDTH), bd=0, highlightthickness=0)
        self.chart.pack(fill='x', pady=(px(8), px(10)))
        self._draw(None)
        top = tk.Frame(p, bg=PAPER)
        top.pack(fill='x')
        label(top, "手动清理", 15, INK, True).pack(side='left')
        btn(top, "重新扫描", self.refresh, small=True).pack(side='right')
        self.notice = label(top, "", 12, SUB)
        self.notice.pack(side='left', padx=px(12))

        table = tk.Frame(p, bg=PAPER, highlightbackground=EDGE, highlightthickness=1)
        table.pack(fill='x', pady=(px(6), px(6)))
        table.columnconfigure(1, weight=1)
        notes = dict(logs='', temp='超过 24 小时未更新的残留文件',
                     images='流程、定时版本和撤销记录均未引用',
                     orphan='保留期内的记录，过期的计入过期日志')
        for i, (key, title) in enumerate(_GROUPS.items()):
            if i:
                tk.Frame(table, bg=EDGE, height=1).grid(row=i*2-1, column=0, columnspan=4, sticky='ew')
            v = self.selected[key] = tk.BooleanVar(self, value=key in ('logs', 'temp'))
            _box(table, title, v).grid(row=i*2, column=0, sticky='w', padx=px(8), pady=px(2))
            desc = label(table, notes[key], 12, SUB)
            desc.grid(row=i*2, column=1, sticky='w')
            if key == 'logs':
                self.log_note = desc
            count, amount = label(table, '—', 12, SUB), label(table, '—', 13, INK, True)
            count.grid(row=i*2, column=2, sticky='e', padx=px(6))
            amount.grid(row=i*2, column=3, sticky='e', padx=(px(8), px(12)))
            self.values[key] = count, amount
            self.watch(v, self._selection)

        row = tk.Frame(p, bg=PAPER)
        row.pack(fill='x')
        self.release = label(row, '', 13, SEA, True)
        self.release.pack(side='left')
        self.clean = btn(row, "清理所选…", self.confirm, small=True)
        self.clean.pack(side='right')
        self.clean.configure(state='disabled', fg=RED, activeforeground=RED, disabledforeground=SUB,
                             cursor='arrow')
        tk.Frame(p, bg=EDGE, height=1).pack(fill='x', pady=px(10))

        policy = tk.Frame(p, bg=PAPER)
        policy.pack(fill='x')
        _box(policy, "启用自动清理", self.enabled, True).pack(side='left')
        self.period = choice(policy, self.interval, [f"{n} 天" for n in m.INTERVAL_DAYS], 6)
        self.period.pack(side='right', ipady=px(3))
        label(policy, "检查周期", 13).pack(side='right', padx=(px(16), px(8)))
        choice(policy, self.keep, [f"{n} 天" for n in m.KEEP_DAYS], 6).pack(side='right', ipady=px(3))
        label(policy, "日志保留", 13).pack(side='right', padx=px(8))
        label(p, "启用后，编辑器启动时按周期清理过期日志和临时文件。截图只可手动清理。",
              12, SUB).pack(anchor='w', pady=(px(8), 0))
        self.watch(self.enabled, self._update_enabled)
        self._update_enabled()
        self.watch(self.keep, self.refresh)

        footer = tk.Frame(p, bg=PAPER)
        footer.pack(fill='x', pady=(px(12), 0))
        label(footer, "运行结束后自动释放识图资源。", 12, SUB).pack(side='left')
        btn(footer, "保存设置", self.apply, True).pack(side='right')
        btn(footer, "关闭", self.destroy).pack(side='right', padx=px(8))

    def _update_enabled(self, *_):
        self.period.configure(state='readonly' if self.enabled.get() else 'disabled')

    def _draw(self, sizes):
        c = self.chart
        c.delete('all')
        rect(c, 1, 1, _WIDTH-1, 79, 9, BG, EDGE)
        total = sum(sizes[k] for k, _, _ in _STORAGE) if sizes is not None else 0
        txt(c, 15, 19, "本机数据占用", 12, SUB)
        txt(c, 15, 44, _size(total) if sizes is not None else '—', 19, INK, True)
        c.create_line(px(138), px(13), px(138), px(53), fill=EDGE, dash=(px(4),px(3)))
        start = 15
        c.create_rectangle(px(start), px(65), px(_WIDTH-15), px(71), fill=EDGE, width=0)
        cumulative = 0
        for i, (key, title, color) in enumerate(_STORAGE):
            x = 157+i*103
            c.create_oval(px(x), px(15), px(x+8), px(23), fill=color, width=0)
            txt(c, x+13, 19, title, 12, SUB)
            txt(c, x, 44, _size(sizes[key]) if sizes is not None else '—', 14, INK, True)
            if total and sizes[key]:
                cumulative += sizes[key]
                end = 15+(_WIDTH-30)*cumulative/total
                if px(end) > px(start):
                    c.create_rectangle(px(start), px(65), px(end), px(71), fill=color, width=0)
                start = end

    def refresh(self, *_):
        self.report = None
        self.totals.clear()
        days = int(self.keep.get().split()[0])
        self.log_note.configure(text=f"超过 {days} 天未更新的日志，按整份删除")
        self.notice.configure(text="扫描中…", fg=SUB)
        self.clean.configure(state='disabled', cursor='arrow')
        try:
            report = self.scan(days)
        except (OSError, ValueError, pywintypes.error) as exc:
            self._draw(None)
            for count, amount in self.values.values():
                count.configure(text='—')
                amount.configure(text='—')
            self.notice.configure(text="扫描失败，请重试。", fg=RED)
            self._selection()
            messagebox.showerror("扫描失败", str(exc)[:250], parent=self)
            return
        self.report = report
        self._draw(report.sizes)
        for k, (count, amount) in self.values.items():
            entries = report.groups[k]
            size = sum(item.size for item in entries)
            self.totals[k] = len(entries), size
            count.configure(text=f"{len(entries):,} 个")
            amount.configure(text=_size(size), fg=INK if entries else SUB)
        warnings = getattr(report, 'warnings', ())
        self.notice.configure(text=warnings[0] if warnings else "", fg=RED)
        self._selection()

    def _selection(self, *_):
        keys = [k for k, (n, _) in self.totals.items() if n and self.selected[k].get()]
        count = sum(self.totals[k][0] for k in keys)
        size = sum(self.totals[k][1] for k in keys)
        self.clean.configure(state='normal' if count else 'disabled', cursor='hand2' if count else 'arrow')
        text = f"已选 {count:,} 个文件，预计可释放 {_size(size)}" if count else "请选择要清理的文件"
        if not any(n for n, _ in self.totals.values()):
            text = "暂无可清理的文件" if self.report is not None else ""
        self.release.configure(text=text, fg=GREEN if count else SUB)
        return keys, count, size

    def confirm(self):
        keys, count, size = self._selection()
        if not count:
            return
        report = self.report
        lines = [f"{_GROUPS[k]}　{self.totals[k][0]:,} 个，{_size(self.totals[k][1])}" for k in keys]
        prompt = (f"永久删除 {count:,} 个文件，合计 {_size(size)}？\n\n"
                  + "\n".join(lines) + "\n\n只清理本次扫描到的文件，删除后无法撤销。")
        if not messagebox.askyesno("确认清理", prompt, parent=self, icon='warning', default='no'):
            return
        try:
            removed, freed = self.remove(report, keys)
        except (OSError, ValueError, pywintypes.error) as exc:
            messagebox.showerror("清理未完成", str(exc)[:250], parent=self)
            self.refresh()
            return
        self.refresh()
        text = f"已清理 {removed:,} 个文件，释放 {_size(freed)}。"
        if removed < count:
            text += f"已跳过 {count-removed:,} 个文件。"
        if self.report is not None and not getattr(self.report, 'warnings', ()):
            self.notice.configure(text=text, fg=GREEN)
        else:
            messagebox.showinfo("清理结果", text, parent=self)

    def apply(self):
        cfg = dict(self.cfg, enabled=self.enabled.get(), keep_days=int(self.keep.get().split()[0]),
                   interval_days=int(self.interval.get().split()[0]))
        try:
            self.save(cfg)
        except (OSError, ValueError, pywintypes.error) as exc:
            messagebox.showerror("设置未保存", str(exc)[:250], parent=self)
            return
        self.finish(True)


def settings_form(app, scan, remove, save):
    try:
        cfg = m.load_settings()
    except (OSError, ValueError, pywintypes.error) as exc:
        messagebox.showerror("无法读取设置", str(exc)[:250], parent=app)
        return None
    w = _Settings(app, cfg, scan, remove, save)
    w.after(20, w.refresh)
    return w.show()
