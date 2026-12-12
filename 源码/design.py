"""本机 UI 以及练习用无副作用的按钮图片。"""
import math, os, tkinter as tk
from tkinter import ttk
from PIL import Image,ImageDraw,ImageFont,ImageTk
from pathlib import Path
from storage import template
from engine import u

INK="#402314"
SUB="#705641"
BG="#FBF3E6"
EDGE="#DEC7AB"
SEA="#92400E"
LIGHT="#FEF3C7"
NAVY="#633419"
PAPER="#FFFCF5"
AMBER="#F59E0B"
GREEN="#057550"
RED="#AC351F"
APP_ICON=Path(__file__).with_name("qing.ico")
STEP_COLORS={
    **dict.fromkeys(('demo','focus'),('#E2EAFA','#274E98')),
    **dict.fromkeys(('wait','gone','download'),('#DBF0DE','#086647')),
    **dict.fromkeys(('delay','scroll','end'),('#FFE9B6','#8D4510')),
    **dict.fromkeys(('type','keys','repeat','if_image'),('#F1E6FC','#783EB9')),
    **dict.fromkeys(('replace_text','clear_text'),('#FFE5D7','#A7391D')),
}
S=min(u.GetDpiForSystem()/96,(u.GetSystemMetrics(0)-36)/925,(u.GetSystemMetrics(1)-85)/608)
S=max(.85,S)
def px(n): return round(n*S)
def font(size=14,b=False): return ("Microsoft YaHei UI",-px(size),"bold" if b else "normal")
def center(win,w,h,parent=None):
    if parent is not None and parent.winfo_viewable():
        x=parent.winfo_rootx()+parent.winfo_width()//2-w//2
        y=parent.winfo_rooty()+parent.winfo_height()//2-h//2
    else: x=(win.winfo_screenwidth()-w)//2;y=(win.winfo_screenheight()-h)//2-12
    win.geometry(f"{w}x{h}+{max(0,x)}+{max(0,y)}")

def logo(n=128):
    with Image.open(APP_ICON) as img:
        sizes=img.ico.sizes()
        best=min((s for s in sizes if s[0]>=n),default=max(sizes))
        return img.ico.getimage(best).convert("RGBA").resize((n,n),Image.Resampling.LANCZOS)

def practice_imgs():
    # 根据本机缩放生成两张练习模板，演示时按原像素显示。
    names=[]
    for done in (False,True):
        name=("practice_done_" if done else "practice_click_")+str(px(240))+".png"
        names.append(name)
        path=template(name)
        if path.is_file(): continue
        size=(px(240),px(70))
        img=Image.new("RGB",size,"white")
        d=ImageDraw.Draw(img)
        d.rounded_rectangle((0,0,size[0]-1,size[1]-1),px(12),fill="#E1F5F0" if done else "#017665")
        fnt=ImageFont.truetype(str(Path(os.environ['WINDIR'])/'Fonts'/'msyhbd.ttc'),px(19))
        d.text((px(120),px(33)),"已经点到了" if done else "点亮练习按钮",font=fnt,anchor="mm",fill="#017665" if done else "white")
        img.save(path)
    return names

def rect(c,x,y,x2,y2,r=7,color="white",border=None,tags=()):
    r=max(0,min(r,(y2-y)/2,(x2-x)/2))
    p=(x+r,y,x2-r,y,x2,y,x2,y+r,x2,y2-r,x2,y2,x2-r,y2,x+r,y2,x,y2,x,y2-r,x,y+r,x,y)
    return c.create_polygon(*[px(a) for a in p],smooth=True,splinesteps=18,fill=color,outline=border or color,width=1,tags=tags)
def txt(c,x,y,t,size=14,col=INK,b=False,anchor='w',**kw):
    return c.create_text(px(x),px(y),text=t,anchor=anchor,font=font(size,b),fill=col,**kw)
def line(c,x,y,x2,y2,col=EDGE,width=1):
    c.create_line(px(x),px(y),px(x2),px(y2),fill=col,width=px(width))
def ico(c,key,x,y,color=SEA,n=18):
    def pt(a,b):return px(x+(a-12)*n/24),px(y+(b-12)*n/24)
    def path(*p):
        c.create_line(*(pt(a,b) for a,b in p),width=max(1,px(n*.092)),fill=color,capstyle='round',joinstyle='round')
    def circle(x,y,r,fill=""):
        c.create_oval(*pt(x-r,y-r),*pt(x+r,y+r),outline=color,width=max(1,px(n*.08)),fill=fill)
    if key=='play':c.create_polygon(*pt(6,3),*pt(21,12),*pt(6,21),fill=color,outline=color)
    elif key in ('clock','delay','gone'):circle(12,12,9);path((12,6),(12,12),(16,14))
    elif key=='plus':path((4,12),(20,12));path((12,4),(12,20))
    elif key=='edit':path((4,20),(5,15),(16,4),(20,8),(9,19),(4,20));path((14,6),(18,10))
    elif key in ('up','down'):
        yy=8 if key=='down' else 16
        path((5,yy),(12,24-yy),(19,yy))
    elif key=='more':
        for j in (4,12,20):circle(j,12,1,color)
    elif key=='shot':
        for a,b in [(1,1),(-1,1),(1,-1),(-1,-1)]:
            path((12+a*4,12+b*10),(12+a*10,12+b*10),(12+a*10,12+b*4))
        circle(12,12,4)
    elif key=='test':
        circle(10,10,7);path((15,15),(21,21))
    elif key in ('click','right','double','move'):
        path((4,3),(21,12),(14,14),(11,21),(4,3));path((14,14),(20,20))
    elif key in ('focus','demo','window'):
        path((2,4),(22,4),(22,20),(2,20),(2,4));path((2,9),(22,9))
    elif key=='type':path((4,8),(4,4),(20,4),(20,8));path((12,5),(12,20));path((8,20),(16,20))
    elif key=='keys':
        path((2,5),(22,5),(22,19),(2,19),(2,5));path((7,15),(17,15))
        for j in [6,10,14,18]:circle(j,10,.7,color)
    elif key=='flow':circle(6,5,3);circle(18,19,3);path((6,8),(6,15),(10,19),(15,19))
    elif key=='repeat':
        path((4,11),(4,6),(20,6),(17,3));path((20,13),(20,18),(4,18),(7,21))
    elif key=='if_image':
        circle(6,5,2.4);circle(18,9,2.4);circle(6,19,2.4)
        path((6,8),(6,16));path((6,14),(13,14),(16,11))
    elif key=='end':
        path((5,4),(5,16),(19,16));path((15,12),(19,16),(15,20))
    elif key=='download':
        path((12,3),(12,15));path((7,10),(12,15),(17,10));path((3,15),(3,20),(21,20),(21,15))
    elif key=='scroll':
        path((7,7),(12,2),(17,7));path((12,2),(12,22));path((7,17),(12,22),(17,17))
    elif key=='undo':
        path((8,4),(3,9),(8,14));path((3,9),(14,9),(18,11),(20,15),(18,19),(14,20))
    elif key=='redo':
        path((16,4),(21,9),(16,14));path((21,9),(10,9),(6,11),(4,15),(6,19),(10,20))
    elif key=='panel':
        path((2,4),(22,4),(22,20),(2,20),(2,4));path((14,5),(14,19))
    elif key=='grip':
        for a in (8,16):
            for b in (5,12,19):circle(a,b,1.1,color)
    elif key=='debug':
        path((4,4),(15,12),(4,20),(4,4));path((20,4),(20,20))
    elif key in ('check','wait'):
        circle(12,12,9);path((7,12),(11,16),(17,9))
    elif key=='logs':
        for yy in (6,12,18):path((4,yy),(5,yy));path((9,yy),(20,yy))
    elif key=='storage':
        pen=dict(outline=color,width=max(1,px(n*.08)))
        c.create_oval(*pt(3,3),*pt(21,10),**pen)
        for xx in (3,21):path((xx,6.5),(xx,17.5))
        for yy in (12,17.5):
            c.create_arc(*pt(3,yy-3.5),*pt(21,yy+3.5),start=180,extent=180,style='arc',**pen)
    elif key=='help':circle(12,12,10);txt(c,x,y,"?",13,color,True,"center")
    elif key=='close':path((5,5),(19,19));path((5,19),(19,5))
    elif key=='copy':path((8,8),(21,8),(21,21),(8,21),(8,8));path((4,16),(3,16),(3,3),(16,3),(16,4))
    elif key=='save':path((4,13),(9,18),(20,6))

def label(parent,t,size=14,col=INK,b=False,**kw):
    return tk.Label(parent,text=t,bg=parent.cget('bg'),fg=col,font=font(size,b),bd=0,padx=0,pady=0,anchor='w',justify='left',**kw)
def btn(parent,t,cmd,primary=False,small=False,w=None):
    a=tk.Button(parent,text=t,command=cmd,relief='flat',bd=0,padx=px(14 if not small else 10),pady=px(8 if not small else 5),font=font(14 if not small else 13,True),cursor='hand2',
           background=GREEN if primary else '#F5E9D7',foreground='white' if primary else INK,
           activebackground='#045B3D' if primary else '#F9D991',activeforeground='white' if primary else INK)
    if w: a.config(width=w)
    return a
def entry(parent,var,width=24):
    return tk.Entry(parent,textvariable=var,font=font(15),width=width,relief='flat',fg=INK,bg=BG,bd=0,highlightbackground=EDGE,highlightcolor=AMBER,highlightthickness=1,insertbackground=INK,selectbackground=SEA,selectforeground=PAPER)
def choice(parent,var,values,width=20):
    return ttk.Combobox(parent,textvariable=var,values=values,width=width,state='readonly',font=font(14))
def field(parent,title,var,width=24):
    label(parent,title,13,SUB,True).pack(anchor='w',pady=(px(11),px(5)))
    w=entry(parent,var,width)
    w.pack(fill='x',ipady=px(6))
    return w

class Sheet(tk.Toplevel):
    def __init__(self,parent,title,note='',width=440):
        super().__init__(parent,bg=PAPER)
        self._traces=[]
        self.withdraw()
        self.title(title+"  ·  轻点流程")
        self.transient(parent)
        self.resizable(False,False)
        self.body=tk.Frame(self,bg=PAPER,width=px(width))
        self.body.pack(fill='both',expand=True,padx=px(24),pady=px(20))
        self.width=width
        header=tk.Frame(self.body,bg=PAPER)
        header.pack(anchor='w')
        tk.Frame(header,width=px(4),height=px(20),bg=AMBER).pack(side='left',padx=(0,px(9)))
        label(header,title,21,INK,True).pack(side='left')
        if note: label(self.body,note,13,SUB,wraplength=px(width-6)).pack(anchor='w',pady=(px(5),px(3)))
        self.bind('<Escape>',lambda e:self.destroy())
        self.result=None
    def watch(self,variable,callback):
        self._traces.append((variable,variable.trace_add("write",callback)))
    def destroy(self):
        # Tcl 变量回调会引用整个对话框，关闭时显式释放截图和控件。
        for var,token in self._traces: var.trace_remove("write",token)
        self._traces.clear()
        super().destroy()
    def buttons(self,onok,title='确定',extra=None):
        f=tk.Frame(self.body,bg=PAPER)
        f.pack(fill='x',pady=(px(20),0))
        if extra: btn(f,*extra,small=True).pack(side='left')
        btn(f,title,onok,True).pack(side='right')
        btn(f,'取消',self.destroy).pack(side='right',padx=px(8))
    def show(self,focus=None):
        self.update_idletasks()
        center(self,px(self.width+48),self.winfo_reqheight(),self.master)
        self.deiconify()
        self.lift()
        self.grab_set()
        (focus or self).focus_force()
        self.wait_window()
        return self.result
    def finish(self,v):
        self.result=v
        self.destroy()

