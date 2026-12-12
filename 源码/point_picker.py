"""截图落点编辑。坐标始终使用原图像素，标记只画在画布上。"""
from design import (tk, Image, ImageTk, Sheet, btn, label, px, font,
                    AMBER, BG, EDGE, INK, LIGHT, PAPER, RED, SEA, SUB)
from engine import pointer_point


def axis_pixel(value, origin, displayed, first, count):
    """取显示像素的中心，拖出图片时停在边缘。"""
    index = (2 * (value - origin) + 1) * count // (2 * displayed)
    return first + min(count - 1, max(0, index))


def view_axis(size, space, point, zoom):
    count = min(size, max(1, int(space / zoom + 1e-8)))
    first = min(size - count, max(0, point - count // 2))
    displayed = max(1, min(space, round(count * zoom)))
    return first, count, displayed


class PointPicker(tk.Frame):
    def __init__(self, parent, image, options, *, large=False):
        super().__init__(parent, bg=PAPER)
        self.source = image
        self.large = large
        self.enabled = True
        self.dragging = False
        self.zoom = 0
        self.box = None
        self.point = self.center = pointer_point(*image.size)
        self.canvas = c = tk.Canvas(self, width=1, height=px(310 if large else 84),
                                    bg=BG, bd=0, highlightthickness=1,
                                    highlightbackground=EDGE, highlightcolor=SEA)
        c.pack(fill="x")
        c.bind("<Configure>", self.render)
        c.bind("<ButtonPress-1>", self.press)
        c.bind("<B1-Motion>", self.drag)
        c.bind("<ButtonRelease-1>", self.release)
        for key, delta in (("Left",(-1,0)), ("Right",(1,0)), ("Up",(0,-1)), ("Down",(0,1))):
            c.bind("<"+key+">", lambda e, d=delta: self.nudge(*d))

        row = tk.Frame(self, bg=PAPER, height=px(30))
        row.pack(fill="x", pady=(px(3),0))
        row.pack_propagate(False)
        self.info = label(row, "", 12, SUB)
        self.tools = tk.Frame(row, bg=PAPER)
        self.tools.pack(side="right")
        self.info.pack(side="left", fill="x", expand=True)
        self.link("恢复居中", self.reset)
        if large:
            self.scales = {}
            for level in (0, 1, 2, 4, 8, 16):
                self.scales[level] = self.link(f"{level}×" if level else "全图",
                                                lambda z=level: self.change_zoom(z))
        else:
            self.link("放大定位", self.enlarge, True)
        self.load(options)
        self.enable(True)

    def destroy(self):
        super().destroy()
        self.source = self.photo = None

    def link(self, title, command, primary=False):
        b = btn(self.tools, title, command, small=True)
        b.configure(bg=LIGHT if primary else PAPER, fg=SEA, activebackground=AMBER if primary else LIGHT,
                    activeforeground=INK, disabledforeground=SUB, font=font(12,True),
                    highlightbackground=PAPER, highlightcolor=SEA, padx=px(7), pady=px(3))
        b.pack(side="left", padx=(px(4),0))
        return b

    def enable(self, enabled):
        self.enabled = enabled
        self.dragging = False
        self.canvas.configure(cursor="crosshair" if enabled else "arrow", takefocus=int(enabled))
        if enabled:
            self.tools.pack(side="right", before=self.info)
        else:
            self.tools.pack_forget()
        self.mark()

    def load(self, options):
        self.point = pointer_point(*self.source.size, options.get("offset_x",0), options.get("offset_y",0))
        self.mark()

    def offsets(self):
        return {key: v-c for key, v, c in zip(("offset_x","offset_y"), self.point, self.center)}

    def reset(self):
        self.point = self.center
        self.canvas.focus_set()
        self.render()

    def change_zoom(self, zoom):
        self.zoom = zoom
        self.canvas.focus_set()
        self.render()

    def render(self, event=None):
        c = self.canvas
        w, h = c.winfo_width(), c.winfo_height()
        pad = px(7)
        if min(w,h) <= pad*2: return
        sw, sh = self.source.size
        space_x, space_y = w-2*pad, h-2*pad
        fit = min(space_x/sw, space_y/sh, 8 if self.large else 2)
        if self.large:
            for z, b in self.scales.items():
                unavailable = z and z<=fit
                b.configure(bg=AMBER if z==self.zoom else PAPER, fg=INK if z==self.zoom else SEA,
                            activebackground=AMBER if z==self.zoom else LIGHT,
                            state="disabled" if unavailable else "normal",
                            cursor="arrow" if unavailable else "hand2")
        scale = self.zoom or fit
        x, nx, dw = view_axis(sw, space_x, self.point[0], scale)
        y, ny, dh = view_axis(sh, space_y, self.point[1], scale)
        self.box = x, y, nx, ny
        left, top = (w-dw)//2, (h-dh)//2
        self.rect = left, top, dw, dh
        # 只生成当前视口的位图，拖动时仅更新指针。
        method = Image.Resampling.NEAREST if scale>1 else Image.Resampling.LANCZOS
        sample = self.source.resize((dw,dh), method, box=(x,y,x+nx,y+ny))
        self.photo = ImageTk.PhotoImage(sample, master=c)
        c.delete("all")
        c.create_image(left,top,image=self.photo,anchor="nw")
        self.mark()

    def mark(self):
        c = self.canvas
        c.delete("pointer")
        x, y = self.point
        w, h = self.source.size
        inside = 0<=x<w and 0<=y<h
        text = f"{w} × {h} px"
        if self.enabled:
            text += f"    {'落点' if inside else '图外'}  X {x}   Y {y}"
        self.info.configure(text=text, fg=RED if self.enabled and not inside else SUB)
        if not self.enabled or not inside or not self.box: return
        sx, sy, nx, ny = self.box
        if not (sx<=x<sx+nx and sy<=y<sy+ny):
            self.render()
            return
        l, t, dw, dh = self.rect
        x = l + (2*(x-sx)+1)*dw//(2*nx)
        y = t + (2*(y-sy)+1)*dh//(2*ny)
        ax = 1 if x<c.winfo_width()-px(24) else -1
        ay = 1 if y<c.winfo_height()-px(24) else -1
        arrow = [(4,4),(10,20),(12,14),(18,20),(21,17),(15,11),(21,9)]
        c.create_polygon(*[(x+ax*px(i), y+ay*px(j)) for i,j in arrow], fill=SEA,
                         outline=PAPER, width=max(1,px(1.4)), tags="pointer")
        r = max(3,px(3))
        c.create_oval(x-r,y-r,x+r,y+r,fill="#E94B22",outline=PAPER,width=px(1),tags="pointer")

    def press(self, event):
        if not self.enabled or not self.box: return
        l, t, w, h = self.rect
        if not (l<=event.x<l+w and t<=event.y<t+h): return
        self.canvas.focus_set()
        self.dragging = True
        self.drag(event)

    def drag(self, event):
        if not self.dragging: return
        l, t, w, h = self.rect
        sx, sy, nx, ny = self.box
        self.point = axis_pixel(event.x,l,w,sx,nx), axis_pixel(event.y,t,h,sy,ny)
        self.mark()

    def release(self, event):
        self.drag(event)
        self.dragging = False

    def nudge(self, dx, dy):
        if not self.enabled: return
        x, y = self.point
        w, h = self.source.size
        if 0<=x<w and 0<=y<h:
            self.point = min(w-1,max(0,x+dx)), min(h-1,max(0,y+dy))
            self.mark()
        return "break"

    def enlarge(self):
        parent = self.winfo_toplevel()
        dialog = Sheet(parent, "放大定位", "先在全图选点，再放大微调。方向键每次移动原图的 1 个像素。", 760)
        picker = PointPicker(dialog.body, self.source, self.offsets(), large=True)
        picker.pack(fill="x", pady=(px(10),0))
        def accept(): dialog.finish(picker.offsets())
        dialog.buttons(accept, "使用落点")
        dialog.bind("<Return>", lambda e:accept())
        try:
            result = dialog.show(picker.canvas)
            if result is not None: self.load(result)
        finally:
            if parent.winfo_exists():
                parent.grab_set()
                self.canvas.focus_force()
