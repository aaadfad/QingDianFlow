"""手账装饰。只生成小块位图，各窗口尺寸共享，不在空闲时刷新。"""
from random import Random
from PIL import Image, ImageDraw, ImageTk
from design import AMBER, BG, NAVY, RED, px
from wheat import wheat


def grain(color, width, contrast):
    rng=Random(73)
    size=(width,176)
    # 低对比度纸纤维。用调色板一次映射全部像素，避免逐像素 Python 循环。
    tile=Image.frombytes("P",size,rng.randbytes(width*size[1]))
    base=bytes.fromhex(color[1:])
    tile.putpalette([min(255,max(0,v+round((i-127.5)*contrast/128)))
                     for i in range(256) for v in base])
    pen=ImageDraw.Draw(tile)
    for _ in range(185):
        x,y=rng.randrange(width),rng.randrange(size[1])
        pen.line((x,y,x+rng.randrange(-5,7),y+rng.randrange(-3,4)),rng.choice((0,255)))
    return tile.convert("RGB")


def seal():
    # 一个可复用的印泥圈，数字仍由系统字体显示。
    n=px(30)
    im=Image.new("RGBA",(n*4,n*4))
    d=ImageDraw.Draw(im)
    d.ellipse((4,4,n*4-5,n*4-5),outline=RED,width=max(4,px(6)))
    d.arc((3,5,n*4-4,n*4-4),15,124,fill="#B83D21",width=3)
    return im.resize((n,n),Image.Resampling.LANCZOS)


class Stationery:
    def __init__(self,master):
        self.master=master
        self.page=ImageTk.PhotoImage(grain(BG,192,3),master=master)
        self.cover=ImageTk.PhotoImage(grain(NAVY,px(215),5),master=master)
        self.stamp=ImageTk.PhotoImage(seal(),master=master)
        self.sprig=None
        self.sprig_height=0

    def background(self,c,w,h):
        left=px(215)
        for y in range(px(107),px(h+1),self.page.height()):
            for x in range(left,px(w+1),self.page.width()):
                c.create_image(x,y,image=self.page,anchor="nw")
        for y in range(0,px(h+1),self.cover.height()):
            c.create_image(0,y,image=self.cover,anchor="nw")
        stitch=(px(5),px(5))
        c.create_line(px(208),0,px(208),px(h),dash=stitch,fill="#DCAD70")
        c.create_line(px(16),px(h-146),px(192),px(h-146),dash=stitch,fill="#DAB07B")

    def botanical(self,c,h,rows):
        # 留出滚动提示和底部工具栏，调整窗口大小时只切换固定几档。
        room=h-177-(180+rows*63)
        height=next((n for n in (211,166,116) if n<=room),0)
        if not height:return
        if height!=self.sprig_height:
            self.sprig=ImageTk.PhotoImage(wheat(px(height*.88),px(height)),master=self.master)
            self.sprig_height=height
        c.create_image(0,px(h-171),anchor='sw',image=self.sprig)


def tab(c,y):
    """选中流程的手撕纸边，保持位置稳定。"""
    rng=Random(31)
    edges=[(11,y+5),(15,y+1)]
    edges.extend((x,y+rng.uniform(-1,1)) for x in range(18,195,3))
    edges.extend([(197,y+2),(198,y+5),(198,y+49),(195,y+54)])
    edges.extend((x,y+54+rng.uniform(-1,1)) for x in range(192,14,-3))
    edges.extend([(13,y+53),(10,y+49)])
    coords=tuple((px(x),px(yy)) for x,yy in edges)
    shadow=c.create_polygon(*coords,fill="#492412")
    c.move(shadow,0,px(2))
    c.create_polygon(*coords,fill="#FFF0D3",outline="#F9E5C4")
    c.create_rectangle(px(10),px(y+9),px(16),px(y+46),fill=AMBER,width=0)


def underline(c,x,y,length):
    pts=((0,0),(.08,-1),(.29,-2),(.60,-2),(.83,-1.3),(1,.3),
         (.96,1.4),(.78,1),(.66,2),(.37,1.6),(.19,2),(.07,1.5))
    c.create_polygon(*[(px(x+a*length),px(y+b)) for a,b in pts],fill=AMBER)


def tape(c,x,y):
    pts=((-3,7),(0,4),(0,2),(47,-11),(49,-8),(48,-6),(51,-2),(50,1),(52,4),(3,18))
    c.create_polygon(*[(px(x+a),px(y+b)) for a,b in pts],fill='#FFD889')
    c.create_line(px(x),px(y+8),px(x+48),px(y-6),fill='#FFE5AD')
    c.create_line(px(x+4),px(y+15),px(x+49),px(y+2),fill='#F8C66A')
