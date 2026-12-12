"""操作库和步骤列表共用的拖放。只画临时标记，松手时由编辑器提交。"""
import design
from design import INK, SEA, ico, px, rect, txt
from storage import KINDS, TEXT_MODES


class Drag:
    def __init__(self, app):
        self.app = app
        self.source = self._steps = self._timer = None
        self.active = False
        self._direction = 0
        self._gap = None

    def press(self, e, source):
        self.cancel()
        if self.app.locked or self.app.busy or source is None:
            return
        self.source = source
        self._steps = self.app.flow['steps']
        self._origin = e.x, e.y

    def _ready(self):
        return (not self.app.busy and not self.app.locked
                and self._steps is self.app.flow['steps'])

    def _moved(self, e):
        x, y = self._origin
        return (e.x - x)**2 + (e.y - y)**2 >= px(5)**2

    def motion(self, e):
        if self.source is None:
            return False
        if not self._ready():
            self.cancel()
            return True
        if not self.active and not self._moved(e):
            return False
        self._x, self._y = e.x / design.S, e.y / design.S
        if not self.active:
            self.active = True
            self._cursor = self.app.c.cget('cursor')
            self.app.c.configure(cursor='hand2')
            self.redraw()
            self.app.refresh()  # 高亮来源；后续移动只移动浮层
        else:
            self._position()
        return True

    def _target(self, x, y):
        """返回原列表中两行间的插槽及滚动方向，不在区内就取消。"""
        a = self.app
        bottom = a.first + (a.visible - 1) * a.pitch + a.row_height
        if not (a.list_left <= x <= a.list_right and a.first - 16 <= y <= bottom + 16):
            return None, 0
        direction = 0
        if y <= a.first + 18 and a.offset > 0:
            direction = -1
        elif y >= bottom - 18 and a.offset + a.visible < len(self._steps):
            direction = 1
        # 临时让出的空隙属于同一落点。下方卡片以移动后的位置命中。
        if self._gap is not None and y > self._gap:
            y = max(self._gap, y - 44)
        # 在卡片中线上方插到前面，下方插到后面。空白区域可直接追加。
        row = int((y - a.first - a.row_height / 2) // a.pitch) + 1
        slot = min(len(self._steps), a.offset + max(0, min(row, a.visible)))
        if isinstance(self.source, int):
            start, stop = a.span(self.source)
            if start <= slot <= stop:  # 整组移动时禁止投进自身，也不记录原地移动
                return None, direction
        return slot, direction

    def _scroll(self):
        self._timer = None
        if not self._ready():
            self.cancel()
            return
        _, direction = self._target(self._x, self._y)
        if direction:
            self.app.offset += direction
            self.app.refresh()
            self._timer = self.app.after(135, self._scroll)

    def _autoscroll(self, direction):
        if self._direction == direction:
            return
        if self._timer is not None:
            self.app.after_cancel(self._timer)
            self._timer = None
        self._direction = direction
        if direction:
            self._timer = self.app.after(330, self._scroll)

    def _card(self):
        c = self.app.c
        if isinstance(self.source, int):
            start, stop = self.app.span(self.source)
            step = self._steps[start]
            kind = step['kind']
            name = (step.get('name') or KINDS[kind]).replace('\n', ' ').replace('\r', ' ')
            if len(name) > 9:
                name = name[:8] + '…'
            if stop > start + 1:
                name += '  ·  整组'
            elif kind == 'delay':
                name += f"  ·  {step['seconds']:g} 秒"
        else:
            kind = self.source
            name = KINDS[kind] + ('  ·  2 秒' if kind == 'delay' else '')
        if kind in TEXT_MODES:
            kind = 'type'
        tag = 'drag_card'
        caption = txt(c, 72, 23, name, 14, INK, True, tags=tag)
        width = max(210, c.bbox(caption)[2] / design.S + 32)
        self._width = width
        rect(c, 1, 3, width + 1, 49, 8, '#D4B581', tags=tag)
        rect(c, 0, 0, width, 46, 8, '#FFEBBC', '#F4AA36', tags=tag)
        for x in (15, 21):
            for y in (17, 23, 29):
                c.create_oval(px(x-1.3), px(y-1.3), px(x+1.3), px(y+1.3),
                              fill=SEA, outline='', tags=tag)
        badge = rect(c, 32, 8, 62, 38, 6, '#FFD883', tags=tag)
        ico(c, kind, 47, 23, SEA, 19)
        # ico 由若干画布图元组成，将它们和卡片一起移动。
        while above := c.find_above(badge):
            badge = above[0]
            c.addtag_withtag(tag, badge)
        c.tag_raise(caption)
        self._pos = (0, 0)

    def _close_gap(self):
        if self._gap is None:
            return
        c = self.app.c
        c.move('drag_lower', 0, -px(44))
        c.dtag('drag_lower')
        self._gap = None

    def _marker(self, slot):
        a = self.app
        c = a.c
        self._close_gap()
        tag = 'drag_slot'
        c.delete(tag)
        if slot is None:
            return
        x1, x2 = a.list_left + 8, a.list_right - 5
        y = a.first + (slot - a.offset) * a.pitch - (a.pitch - a.row_height) / 2
        orange = '#F48A07'
        # 有足够空间时让开一张浮卡的位置。长列表仅标记插入线，滚动范围保持不变。
        if 0 < len(self._steps) < a.visible:
            self._gap = y
            end = a.first + len(self._steps) * a.pitch + 7
            c.addtag_enclosed('drag_lower', px(a.list_left-3), px(y-1),
                              px(a.list_right+6), px(end+16))
            c.dtag('drag_card', 'drag_lower')
            c.move('drag_lower', 0, px(44))
            c.create_line(px(a.list_left+16), px(end), px(a.list_left+16), px(end+38),
                          fill='#C08A53', tags=tag)
            y += 38
        c.create_line(px(x1), px(y), px(x2), px(y), fill=orange, width=px(2), tags=tag)
        for x in (x1, x2):
            c.create_oval(px(x-5), px(y-5), px(x+5), px(y+5),
                          fill=orange, outline='white', tags=tag)
        rect(c, x2-83, y-11, x2-12, y+11, 6, '#FFF2D3', orange, tags=tag)
        text = '松开移动' if isinstance(self.source, int) else '松开插入'
        txt(c, x2-47, y, text, 12, SEA, True, 'center', tags=tag)
        c.tag_raise('drag_card')

    def _position(self):
        slot, direction = self._target(self._x, self._y)
        self._autoscroll(direction)
        if slot != self._slot:
            self._marker(slot)
            self._slot = slot
        right = self.app.list_right - (94 if slot is not None else 0)
        x = px(max(2, min(self._x + 20, right) - self._width))
        y = px(self._gap-2 if self._gap is not None else max(2, self._y - 34))
        self.app.c.move('drag_card', x - self._pos[0], y - self._pos[1])
        self._pos = x, y

    def redraw(self):
        if not self.active:
            return
        self._close_gap()
        if not self._ready():
            self.cancel()
            return
        self.app.c.delete('drag_card', 'drag_slot')
        self._slot = None
        self._card()
        self._position()

    def release(self, e):
        if self.source is None:
            return False
        source = self.source
        dragged = self.active or self._moved(e)
        ready = self._ready()
        slot = None
        if dragged and ready:
            slot, _ = self._target(e.x / design.S, e.y / design.S)
        self.cancel()  # 弹窗、截图或写文件之前就结束拖动，避免重入。
        if slot is not None:
            self.app.drop(source, slot)
        return dragged or not ready

    def cancel(self):
        active = self.active
        self._autoscroll(0)
        if active:
            self._close_gap()
            self.app.c.delete('drag_card', 'drag_slot')
            self.app.c.configure(cursor=self._cursor)
        self.source = self._steps = None
        self.active = False
        if active:
            self.app.refresh()
        return active
