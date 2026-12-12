"""流程列表与可搜索的操作库，共用编辑器画布和命中检测。"""
import tkinter as tk

from PIL import ImageTk

from design import AMBER, INK, SEA, SUB, font, ico, line, px, rect, txt
from paper import tab
from storage import APP, KINDS, schedule_text
from wheat import wheat


# 清空和替换都在“输入文字”里设置。结束标记由条件或循环自动添加。
GROUPS = (
    ("鼠标与键盘", ("click", "double", "type", "keys")),
    ("流程控制", ("delay", "wait", "if_image", "repeat", "download")),
    ("更多操作", ("right", "move", "scroll", "gone", "focus", "demo")),
)
ALIASES = {
    "click": "鼠标点击图片 左键", "double": "双击鼠标", "right": "鼠标右击 右键点击",
    "move": "移动鼠标 悬停", "scroll": "鼠标滚轮 滚动页面",
    "type": "键盘 追加输入 清空后输入 仅清空 输入日期 文本",
    "keys": "快捷键 键盘 热键", "delay": "延时 暂停 等待时间",
    "if_image": "判断 条件 分支", "repeat": "重复", "download": "下载文件",
    "demo": "练习板", "focus": "窗口切换",
}
ICON_COLOR = {
    "type": "#B5D7FF", "keys": "#F8D5EA", "wait": "#B4DE81",
    "if_image": "#F9BCE9", "repeat": "#FFE4C4", "delay": "#FFD184",
    "download": "#D7E981", "gone": "#B4DE81", "focus": "#B5D7FF",
}


def library_rows(query):
    """标题不参与拖放。过滤时一并隐藏没有匹配项的分组。"""
    words = query.casefold().split()
    rows = []
    for group, kinds in GROUPS:
        matches = []
        for kind in kinds:
            terms = f"{KINDS[kind]} {ALIASES.get(kind, '')} {kind}"
            if all(word in terms or word == group for word in words):
                matches.append((kind, KINDS[kind]))
        if matches:
            rows.append((None, group))
            rows.extend(matches)
    return rows


class Sidebar:
    def __init__(self, app):
        self.app = app
        self.library = True
        self.offset = self.limit = 0
        self.query = tk.StringVar(master=app.c)
        # 搜索框独立于画布重绘，避免每次输入都丢失光标、选区及输入法状态。
        self.search = tk.Entry(app.c, textvariable=self.query, font=font(14), bd=0,
                               bg="#FFF3E3", fg=INK, highlightthickness=0,
                               insertbackground=INK, selectbackground=SEA,
                               selectforeground="white", relief="flat")
        self.placeholder = tk.Label(self.search, text="搜索操作", font=font(14),
                                    bg="#FFF3E3", fg=SUB, cursor="xterm", bd=0, padx=0)
        self.placeholder.bind("<Button-1>", lambda e: self.search.focus_set())
        self.search.bind("<FocusIn>", self._placeholder)
        self.search.bind("<FocusOut>", self._placeholder)
        self.search.bind("<MouseWheel>", self._search_wheel)
        self.placeholder.bind("<MouseWheel>", self._search_wheel)
        self.search.bind("<Escape>", self._escape)
        trace = self.query.trace_add("write", self._changed)
        self.search.bind("<Destroy>", lambda e: self.query.trace_remove("write", trace))

    def _placeholder(self, event=None):
        focused = self.search.focus_get() is self.search
        self.app.c.itemconfigure("search_border", outline=AMBER if focused else "#FFE0BB")
        if self.query.get() or focused:
            self.placeholder.place_forget()
        else:
            self.placeholder.place(x=0, rely=.5, anchor="w")

    def _changed(self, *_):
        self.offset = 0
        self._placeholder()
        self.app.refresh()

    def _clear(self):
        self.query.set("")
        self.search.focus_set()

    def _escape(self, event):
        if self.query.get():
            self._clear()
        else:
            self.app.c.focus_set()
        return "break"

    def _search_wheel(self, event):
        if not self.app.locked and not self.app.busy:
            self.wheel(-1 if event.delta > 0 else 1)
        return "break"

    def show_library(self):
        self.library = True
        self.app.refresh()

    def show_flows(self):
        self.library = False
        if self.search.focus_get() is self.search:
            self.app.c.focus_set()
        self.search.place_forget()
        self.app.refresh()

    def wheel(self, direction):
        pos = self.offset if self.library else self.app.left_offset
        target = max(0, min(self.limit, pos + direction))
        if pos == target:
            return
        if self.library:
            self.offset = target
        else:
            self.app.left_offset = target
        self.app.refresh()

    def paint(self):
        app, c = self.app, self.app.c
        c.create_image(px(40), px(34), image=app.logoimg)
        txt(c, 74, 34, APP, 23, "#FFF7E7", True)
        for x, title, active, command in ((58, "我的流程", not self.library, self.show_flows),
                                          (156, "操作库", self.library, self.show_library)):
            pad = rect(c, x-44, 62, x+44, 93, 6, "")
            txt(c, x, 78, title, 15, "#FFF8EF" if active else "#FADBB9", True, "center")
            app.area(x-46, 60, 92, 39, command, tag="view")
            app.feedback(pad, "", "#794021", "#502310")
            if active:
                rect(c, x-36, 96, x+36, 99, 2, "#FFB62F")
        if self.library:
            self._library()
        else:
            self._flows()
        self._tool(app.h-27, "使用说明", "help", app.open_help)

    def _tool(self, y, title, icon, command):
        c = self.app.c
        pad = rect(c, 11, y-17, 198, y+17, 6, "")
        ico(c, icon, 32, y, "#FFE4B5", 18)
        txt(c, 53, y, title, 14, "#FFF4DF", True)
        self.app.area(11, y-17, 187, 34, command, tag="view")
        self.app.feedback(pad, "", "#7C4222", "#532513")

    def _pager(self, y, pos, label):
        if not self.limit:
            return
        c = self.app.c
        txt(c, 18, y, label, 12, "#F4D8B6")
        for x, key, delta, enabled in ((149, "up", -1, pos > 0), (183, "down", 1, pos < self.limit)):
            if enabled:
                pad = rect(c, x-14, y-12, x+14, y+12, 5, "#804522")
                self.app.area(x-14, y-12, 28, 24, lambda d=delta: self.wheel(d), tag="view")
                self.app.feedback(pad, "#804522", "#98592B", "#502310")
            ico(c, key, x, y, "#FFE3AA" if enabled else "#B08865", 16)

    def _library(self):
        app, c, h = self.app, self.app.c, self.app.h
        rect(c, 15, 112, 197, 145, 6, "#FFF3E3", "#FFE0BB", tags="search_border")
        ico(c, "test", 33, 128, INK, 18)
        app.area(15, 112, 182, 33, self.search.focus_set, tag="view")
        self.search.place(x=px(50), y=px(116), width=px(117), height=px(25))
        self._placeholder()
        if self.query.get():
            ico(c, "close", 181, 128, SEA, 16)
            app.area(168, 113, 28, 31, self._clear, "清空搜索", tag="view")

        rows = library_rows(self.query.get())
        # 常规窗口优先显示前两组，较小屏幕保留 30 像素的拖放目标。
        stride = min(36, max(30, (h-301)//11))
        count = max(1, (h-301)//stride)
        self.limit = max(0, len(rows)-count)
        self.offset = min(self.offset, self.limit)
        if not rows:
            txt(c, 106, 199, "没有匹配的操作", 14, "#FFE4BD", False, "center")
        for i, (kind, title) in enumerate(rows[self.offset:self.offset+count]):
            y = 151 + stride * (i+.5)
            if kind:
                self._source(kind, title, y, stride)
            elif i < count-1:
                txt(c, 19, y, title, 14, "#FFCF7D", True)
                line(c, 16, y+stride/2-3, 196, y+stride/2-3, "#A76A39")
        self._pager(h-135, self.offset, "滚轮查看更多")
        if app.paper.sprig_height != 74:
            app.paper.sprig = ImageTk.PhotoImage(wheat(px(183), px(74)), master=c)
            app.paper.sprig_height = 74
        c.create_image(px(14), px(h-46), image=app.paper.sprig, anchor="sw")

    def _source(self, kind, title, y, stride):
        app, c = self.app, self.app.c
        drag = getattr(app, "drag", None)
        active = getattr(drag, "active", False) and drag.source == kind
        half = stride/2-1
        pad = rect(c, 10, y-half, 198, y+half, 6, "#FFD17D" if active else "")
        ico(c, kind, 33, y, INK if active else ICON_COLOR.get(kind, "#DEBDFB"), 20)
        txt(c, 57, y, title, 14, INK if active else "#FFF8ED", active)
        ico(c, "grip", 185, y, "#775127" if active else "#E2BE9A", 17)
        app.area(10, y-half, 188, half*2, lambda: app.add_kind(kind),
                 "拖到步骤之间插入，或单击添加", ("library", kind))
        if not active:
            app.feedback(pad, "", "#824821", "#995315")

    def _flows(self):
        app, c, h = self.app, self.app.c, self.app.h
        app.button(14, 110, 183, 36, "新建流程", "plus", app.create, "dark", "Ctrl + N")
        txt(c, 19, 164, f"共 {len(app.flows)} 个流程", 12, "#FFE2B6")
        app.max_left = max(1, (h-355)//63)
        self.limit = max(0, len(app.flows)-app.max_left)
        app.left_offset = max(0, min(self.limit, app.left_offset))
        app.paper.botanical(c, h, min(app.max_left, len(app.flows)))
        for i in range(app.left_offset, min(app.left_offset+app.max_left, len(app.flows))):
            f = app.flows[i]
            on = i == app.index
            y = 180 + (i-app.left_offset)*63
            if on:
                tab(c, y)
            else:
                pad = rect(c, 11, y, 198, y+55, 7, "")
            ico(c, "flow", 30, y+21, SEA if on else "#FFDA9B", 17)
            name = app.short(f["name"], 143, 14, True)
            txt(c, 47, y+18, name, 14, INK if on else "#FFF8EB", True)
            sub = schedule_text(f["schedule"]) if f["schedule"]["enabled"] else f"{len(f['steps'])} 步  ·  手动运行"
            txt(c, 47, y+39, app.short(sub, 143, 12), 12, SUB if on else "#F1D9BC")
            app.area(11, y, 187, 55, lambda i=i: app.select(i), f["name"] if name != f["name"] else "")
            if not on:
                app.feedback(pad, "", "#7C4222", "#532513")
        self._pager(h-161, app.left_offset, "滚轮查看更多")
        line(c, 16, h-141, 192, h-141, "#AB713E")
        self._tool(h-116, "练习板", "demo", app.practice)
        self._tool(h-76, "存储与清理", "storage", app.storage_settings)
