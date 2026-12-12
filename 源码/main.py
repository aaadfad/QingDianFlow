"""轻点流程，Windows 桌面编辑器。界面和定时任务共用同一个执行器。"""
import os,sys,ctypes,traceback,copy,time
from pathlib import Path
if sys.stdout is None: sys.stdout=open(os.devnull,'w',encoding='utf-8')
if sys.stderr is None: sys.stderr=open(os.devnull,'w',encoding='utf-8')
import engine
from engine import Halt,u,DEMO,check_flow
from design import *
from paper import Stationery,underline
from drag import Drag
from inspector import Inspector
from sidebar import Sidebar
from storage import *
from editors import name_form,step_form,schedule_form,screenshot
from runner_ui import Session,example,practice,Hotkeys
from tkinter import messagebox
from tkinter import font as tkfont
from collections import namedtuple,OrderedDict,deque
from functools import lru_cache
Region=namedtuple("Region","left top right bottom command hint tag")

def caption(step):
    k=step['kind']
    if k in VISUAL:
        where=step.get('title') or step.get('exe') or "当前窗口"
        extras=[]
        if step.get('limit'):extras.append(f"最多 {step['limit']} 轮")
        if step.get('region'):extras.append('局部')
        if step.get('offset_x') or step.get('offset_y'):extras.append('偏移')
        if step.get('require_seen'):extras.append('先出现')
        if step.get('retries'):extras.append(f"重试 {step['retries']} 次")
        if step.get('skip'):extras.append('可跳过')
        return '  ·  '.join([KINDS[k],f"{step['score']*100:g}%",f"{step['timeout']:g} 秒",*extras,where])
    if k=='demo':return "仅供本地练习"
    if k=='keys':return '按键组合   ·   '+step['value']
    if k=='clear_text':return "仅清空   ·   删除输入框中的全部文字"
    if k in TEXT_MODES:
        mode="追加输入" if k=='type' else KINDS[k]
        return f"{mode}   ·   {len(step['value'])} 字符"
    if k=='delay':return f"等待时长   ·   {step['seconds']:g} 秒"
    if k=='focus':return '激活窗口   ·   '+step['title']
    if k=='scroll':return ('向上' if step['lines']>0 else '向下')+f"滚动 {abs(step['lines'])} 格"
    if k=='download':return f"{step['pattern']}   ·   稳定 {step['stable']:g} 秒   ·   {step['timeout']:g} 秒超时"
    if k=='repeat':return f"共执行 {step['count']} 次   ·   选中此行可在循环内添加"
    return ''
@lru_cache(maxsize=18)
def measure_font(size,b=False):
    return tkfont.Font(font=font(size,b))
def short(text,width,size=14,b=False):
    ft=measure_font(size,b)
    text=text.replace('\n',' ').replace('\r',' ')
    limit=px(width)
    if ft.measure(text)<=limit: return text
    lo,hi=0,len(text)
    while lo<hi:
        mid=(lo+hi+1)//2
        if ft.measure(text[:mid]+'…')<=limit:lo=mid
        else:hi=mid-1
    return text[:lo]+'…'
def open_help(app):
    d=Sheet(app,"使用说明",f"{APP}  {VERSION}    /    本地运行",480)
    for title,t in [
        ("1   试一次","选「入门练习」并运行。练习板会在本地打开。F11 暂停或继续，按住 F12 可停止。"),
        ("2   添加与编辑","从操作库拖到橙线处，或按 F8 截图。拖动卡片排序，单击修改属性，双击打开完整设置。Ctrl+Z 撤销，Ctrl+Y 重做。"),
        ("3   条件、循环与调试","拖动条件或循环时整组移动。放在结束行前可插入组内，放在结束行后可移到组外。调试也会实际操作，逐步运行时按 F11 继续。"),
        ("4   定时","定时设置只对当前流程生效。执行时需要用户已登录、桌面解锁、目标程序可用。修改步骤后，请点击「确认更新」或重新保存定时设置。"),
        ("5   备份与导入","流程标题旁的「…」可导入或导出流程。包内含明文输入、路径和截图，不含定时和日志。请勿记录密码。导入后先逐步检查。")]:
        label(d.body,title,14,SEA,True).pack(anchor='w',pady=(px(10),px(3)))
        label(d.body,t,13,INK,wraplength=px(470)).pack(anchor='w')
    f=tk.Frame(d.body,bg=PAPER);f.pack(fill="x",pady=(px(14),0))
    btn(f,"打开数据目录",lambda:os.startfile(HOME)).pack(side="left")
    btn(f,"我知道了",d.destroy,True).pack(side="right")
    d.show()
def logs_form(app):
    d=Sheet(app,"运行记录",app.flow["name"]+"  ·  最近 300 条记录，保存在本机。",560)
    area=tk.Text(d.body,font=font(13),fg=INK,bg=BG,bd=0,padx=px(12),pady=px(10),height=17,wrap="word",spacing3=px(4))
    area.pack(fill='x',pady=px(14))
    area.insert('end','\n'.join(recent(app.flow["id"],300)) or "还没有运行记录。")
    area.configure(state='disabled')
    area.see('end')
    btn(d.body,'关闭',d.destroy,True).pack(side='right')
    btn(d.body,'打开日志目录',lambda:os.startfile(LOGS)).pack(side='left')
    d.show()

class Studio(tk.Tk):
    short=staticmethod(short)

    def __init__(self):
        super().__init__()
        self.withdraw()
        self.title(APP+" "+VERSION)
        self.logoimg=ImageTk.PhotoImage(logo(px(46)),master=self)
        self.iconbitmap(default=str(APP_ICON))
        self.paper=Stationery(self)
        self.configure(bg=BG)
        self.minsize(px(914),px(580))
        w=min(px(1260),self.winfo_screenwidth()-26)
        h=min(px(794),self.winfo_screenheight()-px(94))
        center(self,w,h)
        self.option_add('*TCombobox*Listbox.font',font(14))
        style=ttk.Style(self)
        style.configure("TCombobox",font=font(14),foreground=INK,fieldbackground=PAPER)
        self.option_add('*TCombobox*Listbox.selectBackground',SEA)
        self.option_add('*TCombobox*Listbox.selectForeground',PAPER)
        self.c=tk.Canvas(self,highlightthickness=0,bg=BG,bd=0)
        self.c.pack(fill='both',expand=True)
        self.index=0
        self.offset=self.left_offset=0
        self.step=-1
        self.flows=[]
        self.locked=False
        self.busy=False
        self.menu=None
        self.bar_status=''
        self.last_log=''
        self.thumbs=OrderedDict()
        self.history=deque(maxlen=20)
        self.future=deque(maxlen=20)
        self.status_color=SUB
        self.hotkeys=None
        self.pairs={}
        self.depth=[]
        self.session=None
        self.hotspots=[]
        self.responses={}
        self.tooltip=None
        self.pending=None
        self.drag=Drag(self)
        self.sidebar=Sidebar(self)
        self.inspector=Inspector(self)
        self.show_panel=None
        self.panel_visible=False
        self.protocol('WM_DELETE_WINDOW',self.shutdown)
        self.c.bind('<Configure>',self.refresh)
        self.c.bind('<Motion>',self.motion)
        self.c.bind('<Leave>',self.hide_tip)
        self.pressed=None
        self.c.bind('<ButtonPress-1>',self.press)
        self.c.bind('<ButtonRelease-1>',self.action)
        self.c.bind('<Double-Button-1>',self.double)
        self.c.bind('<Button-3>',self.right)
        self.c.bind('<MouseWheel>',self.wheel)
        self.bind('<FocusOut>',self.focus_out)
        self.bind('<Unmap>',lambda e:self.dismiss_menu() if e.widget is self else None,add='+')
        self.bind('<ButtonPress-1>',lambda e:self.dismiss_menu(),add='+')
        self.bind('<Escape>',self.escape)
        # 快捷键只属于画布和主窗口。在文字、搜索和数字框内保留原生编辑行为。
        for key,cmd in [('<Control-n>',self.create),('<Control-Return>',self.start),
                        ('<Delete>',lambda:self.remove_step(self.step)),
                        ('<Return>',lambda:self.step>=0 and self.edit(self.step)),
                        ('<Alt-Up>',lambda:self.step>=0 and self.move(self.step,-1)),
                        ('<Alt-Down>',lambda:self.step>=0 and self.move(self.step,1)),
                        ('<Control-z>',self.undo),('<Control-y>',self.redo)]:
            self.bind(key,lambda e,cmd=cmd:self.shortcut(e,cmd))
        self.configure_data()
        self.deiconify()
        self.hotkeys=Hotkeys({0x77:self.capture_hotkey})
        if not self.hotkeys.keys:
            self.bar_status="F8 已被占用，请用「截图添加」按钮。"
        if self.hotkeys.keys:self.after(90,self.process_capture)
        self.after(2300,self.watch)
        self.after(1100,self.startup_cleanup)
    def process_capture(self):
        self.hotkeys.dispatch_pending()
        if not self.hotkeys.closed:self.after(90,self.process_capture)
    def configure_data(self):
        bad=0
        for path in FLOWS.glob('*.json'):
            try: self.flows.append(load(path.stem))
            except Exception: bad+=1
        self.flows.sort(key=lambda f:f.get('created',0),reverse=True)
        if not self.flows:
            f=example()
            save(f)
            self.flows=[f]
        self.select(0)
        if bad: self.after(300,lambda:messagebox.showwarning('数据异常',f'{bad} 个流程文件无法读取，已保留原文件。',parent=self))
    @property
    def flow(self): return self.flows[self.index]
    def shutdown(self):
        self.dismiss_menu()
        if self.busy:
            self.session.end.set()
            return
        self.cancel_drag()
        if not self.confirm_draft():return
        if self.hotkeys:self.hotkeys.close()
        self.thumbs.clear()
        measure_font.cache_clear()
        self.destroy()
    def capture_hotkey(self):
        if self.menu or self.busy or self.locked or self.grab_current() or self.drag.source is not None:return
        free=mutex('run')
        if free:
            win32api.CloseHandle(free)
            self.with_saved(lambda:self.capture(delay=.20))
    def watch(self):
        if not self.busy and not self.locked:
            stamp=log_stamp(self.flow['id'])
            if stamp!=self.stamp:
                self.read_log()
                self.set_status('')
        self.after(2300,self.watch)
    def read_log(self):
        self.stamp=log_stamp(self.flow['id'])
        self.last_log=(recent(self.flow['id'],1) or [''])[0]
    def set_status(self,text,color=SUB):
        self.bar_status=text
        self.status_color=color
        if hasattr(self,'w') and self.c.find_withtag('last_status'):
            self.c.itemconfigure('last_status',text=self.status_line(),fill=color)
        else:self.refresh()
    def status_line(self):
        return short(self.bar_status or self.last_log or "就绪",self.list_right-self.list_left-155,13)
    def layout_steps(self):
        steps=self.flow['steps']
        self.pairs=block_pairs(steps)
        self.depth=[]
        level=0
        for step in steps:
            if step['kind']=='end':level-=1
            self.depth.append(level)
            if step['kind'] in BLOCKS:level+=1
    def select(self,i):
        if i!=self.index or not self.flows or getattr(self,'history_key',None)!=self.flows[i]['id']:
            self.history.clear()
            self.future.clear()
        self.history_key=self.flows[i]['id']
        self.index=i
        self.offset=0
        self.step=-1
        self.bar_status=''
        self.status_color=SUB
        self.layout_steps()
        self.read_log()
        self.refresh()
    def thumbnail(self,name):
        path=template(name)
        stamp=path.stat().st_mtime_ns
        old=self.thumbs.get(name)
        if old and old[0]==stamp:
            self.thumbs.move_to_end(name)
            return old[1]
        with Image.open(path,formats=['PNG']) as img:
            img.thumbnail((px(72),px(40)),Image.Resampling.LANCZOS)
            photo=ImageTk.PhotoImage(img,master=self)
        self.thumbs[name]=(stamp,photo)
        self.thumbs.move_to_end(name)
        while len(self.thumbs)>max(12,2*self.visible):self.thumbs.popitem(last=False)
        return photo
    def refresh(self,*args):
        if not self.pending:self.pending=self.after(16,self.paint)
    def area(self,x,y,w,h,cmd,hint="",tag=""):
        self.hotspots.append(Region(x,y,x+w,y+h,cmd,hint,tag))
    def feedback(self,item,normal,hover,down):
        self.responses[id(self.hotspots[-1])]=(item,normal,hover,down)
    def tint(self,region,state):
        colors=self.responses.get(id(region))
        if colors:self.c.itemconfigure(colors[0],fill=colors[state])
    def hit(self,e):
        for h in reversed(self.hotspots):
            if h.left<=e.x/S<=h.right and h.top<=e.y/S<=h.bottom: return h
    def protected(self,fn):
        if self.locked or self.busy or self.grab_current(): return
        self.locked=True
        try: fn()
        except (Halt,OSError,ValueError,pywintypes.error) as ex: messagebox.showwarning(APP,str(ex),parent=self)
        finally: self.locked=False

    def confirm_draft(self):
        if not self.inspector.dirty():return True
        yes=messagebox.askyesnocancel("步骤属性","是否应用当前步骤的修改？\n选择「否」会放弃未应用的修改。",
                                    parent=self)
        if yes is None:return False
        if yes:return self.inspector.apply()
        self.inspector.discard()
        return True

    def with_saved(self,fn):
        self.protected(lambda:self.confirm_draft() and fn())

    def shortcut(self,e,cmd):
        if e.widget in (self,self.c) and self.drag.source is None:
            self.with_saved(cmd)
            return 'break'

    def cancel_drag(self):
        self.tint(self.pressed,1)
        self.pressed=None
        return self.drag.cancel()

    def escape(self,e):
        if self.menu:
            self.dismiss_menu()
            return 'break'
        if self.cancel_drag():return 'break'
        if e.widget in (self,self.c):self.with_saved(lambda:self.choose(-1))
        else:self.c.focus_set()

    def focus_out(self,e):
        # Tk 也把主窗口向内部画布转交焦点记作 FocusOut。第一次按下时不能取消拖动。
        if e.widget is self and self.drag.source is not None and self.focus_displayof() is None:
            self.cancel_drag()

    def toggle_inspector(self):
        self.show_panel=not self.panel_visible
        self.c.focus_set()
        self.refresh()

    def press(self,e):
        if self.menu:
            self.dismiss_menu()
            return 'break'
        self.c.focus_set()
        self.cancel_drag()
        self.pressed=self.hit(e)
        self.tint(self.pressed,3)
        if self.pressed:
            tag=self.pressed.tag
            if isinstance(tag,tuple) and tag[0] in ('step','library'):
                self.drag.press(e,tag[1])

    def action(self,e):
        self.hide_tip()
        h=self.hit(e)
        pressed,self.pressed=self.pressed,None
        self.tint(pressed,1)
        if self.drag.release(e):return
        if h and h is pressed:
            # 浏览操作库、折叠面板等不必放弃正在输入的属性。
            if h.tag=='view' or h.tag==('step',self.step) or h.command==self.toggle_inspector:
                self.protected(h.command)
            else:self.with_saved(h.command)

    def double(self,e):
        self.cancel_drag()
        h=self.hit(e)
        if h and isinstance(h.tag,tuple) and h.tag[0]=='step':
            self.with_saved(lambda:self.open_row(h.tag[1],self.edit))

    def right(self,e):
        if self.cancel_drag():return
        h=self.hit(e)
        if h and isinstance(h.tag,tuple) and h.tag[0]=='step':
            self.with_saved(lambda:self.open_row(h.tag[1],self.step_menu))

    def open_row(self,i,cmd):
        self.choose(i)
        cmd(i)

    def hide_tip(self,*args):
        self.tint(getattr(self,'_over',None),1)
        if self.tooltip:
            self.after_cancel(self.tooltip)
            self.tooltip=None
        self.c.delete("tip")
        self._over=None
    def motion(self,e):
        if self.drag.motion(e):
            if self._over or self.tooltip:self.hide_tip()
            return
        h=self.hit(e)
        if getattr(self,'_over',None)==h: return
        self.c.config(cursor="hand2" if h else "")
        self.hide_tip()
        self._over=h
        self.tint(h,3 if h is self.pressed else 2)
        if h and h.hint:
            def show():
                self.tooltip=None
                t=h.hint
                width=max(40,measure_font(12).measure(t)/S+18)
                x=min(self.w-width-8,max(4,(h.left+h.right-width)/2))
                y=h.top-30 if h.top>54 else h.bottom+5
                rect(self.c,x,y,x+width,y+26,4,NAVY,tags='tip')
                txt(self.c,x+width/2,y+13,t,12,'white',False,'center',tags='tip')
            self.tooltip=self.after(520,show)
    def wheel(self,e):
        if not hasattr(self,'visible') or self.locked or self.busy:return
        before=self.offset
        direction=-1 if e.delta>0 else 1
        if e.x<px(215):
            self.sidebar.wheel(direction)
            return
        self.offset=max(0,min(len(self.flow['steps'])-self.visible,self.offset+direction))
        if before!=self.offset:self.refresh()
    def button(self,x,y,w,h,title,key,cmd,theme='plain',tooltip=''):
        bg,fg,edge,hover,down={
            'main':(GREEN,'white','#056345','#059669','#045739'),
            'plain':(PAPER,INK,'#AF8056','#FFF1D6','#F9DDAB'),
            'pale':('#FFE3A4',INK,'#E5AE4F','#FFDA89','#FBC45A'),
            'dark':('#FFBA42',INK,'#FFCE76','#FFC75F',AMBER)}[theme]
        rect(self.c,x,y+2,x+w,y+h+2,8,'#44200F' if theme=='dark' else '#E8D6BB')
        body=rect(self.c,x,y,x+w,y+h,8,bg,edge)
        ico(self.c,key,x+18,y+h/2,fg,18)
        txt(self.c,x+33,y+h/2,title,14,fg,True)
        self.area(x,y,w,h,cmd,tooltip)
        self.feedback(body,bg,hover,down)
    def iconbtn(self,key,x,y,fn,tip,enabled=True):
        if enabled:
            pad=rect(self.c,x-12,y-12,x+12,y+12,6,'')
            self.area(x-14,y-15,28,30,fn,tip)
            self.feedback(pad,'','#FAE6C2','#F6CE8F')
        ico(self.c,key,x,y,'#714425' if enabled else '#C8B39A',18)
    def practice(self):
        practice(self)

    def open_help(self):
        open_help(self)

    def paint(self):
        self.pending=None
        self.hide_tip()
        ca=self.c
        w=round(ca.winfo_width()/S);h=round(ca.winfo_height()/S)
        if w<400 or h<200:return
        self.w=w;self.h=h
        ca.delete('all')
        self.hotspots=[]
        self.responses.clear()
        self.images=[]
        self.paper.background(ca,w,h)
        self.sidebar.paint()
        self.paint_header()
        # 较窄的屏幕初始折叠，手动展开后仍保留可操作的画布宽度。
        self.panel_visible=(w>=1030 and self.step>=0) if self.show_panel is None else self.show_panel
        panel_width=min(350,max(285,round(w*.255))) if self.panel_visible else 0
        if self.panel_visible:
            self.inspector.show(w-panel_width,80,panel_width,h-80)
        else:
            self.inspector.hide()
        margin=20 if w-panel_width>740 else 13
        self.list_left=215+margin
        self.list_right=w-panel_width-margin
        self.paint_list()
        self.drag.redraw()

    def paint_header(self):
        ca=self.c
        left,right=238,self.w-20
        f=self.flow;s=f["schedule"]
        ca.create_rectangle(px(215),0,px(self.w+1),px(80),fill='#FFF9ED',width=0)
        line(ca,215,80,self.w,80)
        head=short(f['name'],right-left-413,23,True)
        dx=left+measure_font(23,True).measure(head)/S
        txt(ca,left,26,head,23,INK,True)
        underline(ca,left,45,min(132,dx-left))
        self.iconbtn('edit',dx+20,27,self.rename,'重命名')
        self.iconbtn('more',dx+52,27,self.menu_flow,'导入、导出、复制或删除')
        sched=schedule_text(s) if s["enabled"] else "未启用定时"
        if s['enabled'] and s['mode']=='仅一次' and next_time(s) is None:sched='单次计划已过期'
        ico(ca,'clock',left+7,62,SEA if s['enabled'] else SUB,15)
        txt(ca,left+20,62,short(sched,188,12),12,SEA if s["enabled"] else SUB)
        self.area(left,49,193,26,self.schedule,'设置执行时间')
        if pending_schedule(f):
            txt(ca,left+209,62,'定时仍用旧版  ·  确认更新  ›',12,SEA,True)
            self.area(left+202,49,170,25,self.publish,'将当前修改应用于定时执行')
        else:
            x=left+min(205,measure_font(12).measure(sched)/S+42)
            ico(ca,'flow',x,62,SEA,15)
            txt(ca,x+12,62,f"共 {len(f['steps'])} 步",12,SUB)
        self.button(right-334,19,110,40,'定时设置','clock',self.schedule)
        self.button(right-213,19,84,40,'调试','debug',self.debug_menu,'plain','逐步运行或从所选步骤开始')
        self.button(right-118,19,118,40,'运行流程','play',self.start,'main','Ctrl + Enter  ·  执行实际操作')

    def paint_list(self):
        ca=self.c
        left,right=self.list_left,self.list_right
        w=right-left
        steps=self.flow['steps']
        txt(ca,left,109,'操作步骤',17,INK,True)
        self.iconbtn('undo',left+98,109,self.undo,'撤销  Ctrl + Z',bool(self.history))
        self.iconbtn('redo',left+130,109,self.redo,'重做  Ctrl + Y',bool(self.future))
        self.iconbtn('panel',right-12,109,self.toggle_inspector,
                     '收起步骤属性' if self.panel_visible else '展开步骤属性')
        self.button(right-172,91,134,35,'截图添加   F8','shot',self.capture,'pale','框选屏幕上的目标')
        if not self.sidebar.library:
            if w>=470:
                self.button(right-283,91,100,35,'操作库','plus',self.sidebar.show_library)
            else:
                self.iconbtn('plus',right-192,109,self.sidebar.show_library,'展开操作库')
        line(ca,left,137,right,137)
        self.first=174
        self.pitch=76 if self.h>=680 else 68
        self.row_height=self.pitch-12
        footer=self.h-57
        self.visible=max(1,(footer-self.first-28)//self.pitch)
        n=len(steps)
        self.offset=max(0,min(n-self.visible,self.offset))
        last=min(self.offset+self.visible,n)
        if not steps:
            cy=(self.first+footer-22)/2
            rect(ca,left,self.first-10,right,footer-20,12,PAPER,EDGE)
            mid=(left+right)/2
            ico(ca,'shot',mid,cy-74,SEA,34)
            txt(ca,mid,cy-29,'把第一个操作拖到这里',18,INK,True,'center')
            txt(ca,mid,cy+5,'也可以按 F8，框选屏幕上的按钮。',14,SUB,False,'center')
            self.button(mid-64,cy+38,128,39,'开始截图','shot',self.capture,'main')
        else:
            spine=left+16
            end_y=self.first+(last-self.offset)*self.pitch+7
            line(ca,spine,self.first-19,spine,end_y,'#C08A53')
            for y,cap,hidden,delta in [(self.first-19,'开始',self.offset,-1),
                                       (end_y,'结束',n-last,1)]:
                if hidden:
                    ico(ca,'up' if delta<0 else 'down',spine,y,SEA,17)
                    txt(ca,spine+24,y,('上方' if delta<0 else '下方')+f'还有 {hidden} 步',12,SEA)
                    self.area(left,y-12,156,24,lambda d=delta:self.page_steps(d),'翻页','view')
                else:
                    ca.create_oval(px(spine-7),px(y-7),px(spine+7),px(y+7),outline=GREEN,fill=PAPER)
                    ca.create_oval(px(spine-4),px(y-4),px(spine+4),px(y+4),outline='',fill=GREEN)
                    rect(ca,spine+20,y-11,spine+70,y+11,10,'#FFF0D4','#E3C095')
                    txt(ca,spine+45,y,cap,12,INK,True,'center')
            for i in range(self.offset,last):self.paint_step(i)
            if n>self.visible:
                span=self.visible*self.pitch-12
                thumb=max(18,span*self.visible/n)
                y0=self.first+(span-thumb)*self.offset/(n-self.visible)
                rect(ca,right+7,y0,right+11,y0+thumb,2,'#C6A17C')
        rect(ca,left,footer,right,self.h-11,8,'#FFF8E9','#E6CBA4')
        ico(ca,'logs',left+21,footer+23,SEA,18)
        txt(ca,left+38,footer+23,'运行记录',14,INK,True)
        line(ca,left+111,footer+14,left+111,footer+32)
        txt(ca,left+124,footer+23,self.status_line(),13,self.status_color,tags='last_status')
        ico(ca,'up',right-19,footer+23,SEA,16)
        self.area(left,footer,w,46,lambda:logs_form(self),'查看运行记录  ·  F11 暂停或继续，F12 停止','view')

    def page_steps(self,direction):
        self.offset+=direction*self.visible
        self.refresh()

    def paint_step(self,i):
        ca=self.c
        left,right=self.list_left,self.list_right
        steps=self.flow['steps']
        y=self.first+(i-self.offset)*self.pitch
        height=self.row_height
        center=y+height/2
        st=steps[i];kind=st['kind']
        indent=12
        x=left+46+self.depth[i]*indent
        for level in range(self.depth[i]):
            xx=left+51+level*indent
            line(ca,xx,y-6,xx,y+height+6,'#D2AD75')
        grouped=kind in BLOCKS or kind=='end'
        selected=self.step==i
        bg='#F0FAF2' if selected else '#FFF3DA' if grouped else PAPER
        rect(ca,x,y+2,right,y+height+2,8,'#EADBC4')
        body=rect(ca,x,y,right,y+height,8,bg,GREEN if selected else '#D5AF75' if grouped else EDGE)
        spine=left+16
        ca.create_oval(px(spine-15),px(center-15),px(spine+15),px(center+15),
                       fill=PAPER,outline='#B56732',width=px(1))
        txt(ca,spine,center,f'{i+1:02}',13 if i<99 else 10 if i<999 else 8,INK,True,'center')
        ico(ca,'grip',x+18,center,'#8C6543',18)
        col=STEP_COLORS.get(kind,('#EDE6FF','#643DAD'))
        rect(ca,x+34,center-19,x+72,center+19,7,col[0])
        ico(ca,'type' if kind in TEXT_MODES else kind,x+53,center,col[1],22)
        title=st.get('name') or KINDS[kind]
        sub=caption(st)
        if kind=='end':
            opener=self.pairs[i]
            title="结束"+("循环" if steps[opener]['kind']=='repeat' else '条件')
            sub=f"对应第 {opener+1} 步   ·   选中后在组外添加"
        elif kind in BLOCKS and self.pairs[i]==i+1:
            sub="空白组   ·   拖到结束行之前添加组内步骤"
        preview=kind in VISUAL and right-x>=365
        room=right-x-132-(93 if preview else 0)
        txt(ca,x+85,center-11,short(title,room,16,True),16,INK,True)
        txt(ca,x+85,center+12,short(sub,room,13),13,SUB)
        self.area(left,y,right-left,height,lambda:self.choose(i),
                  '拖动整组排序  ·  双击编辑' if grouped else '拖动排序  ·  单击查看属性  ·  双击编辑',('step',i))
        if not selected:self.feedback(body,bg,'#FFF8E9','#FDEACA')
        if preview:
            rect(ca,right-130,center-23,right-46,center+23,5,'#FFFEFB','#E7D5BC')
            try:
                im=self.thumbnail(st['image'])
                self.images.append(im)
                ca.create_image(px(right-88),px(center),image=im)
            except (ValueError,OSError,Image.DecompressionBombError):
                txt(ca,right-88,center,'需重截',12,RED,False,'center')
        self.iconbtn('more',right-21,center,lambda:self.open_row(i,self.step_menu),'编辑、移动、复制或删除')
    def choose(self,i):
        self.step=i
        if i>=0:
            if i<self.offset:self.offset=i
            if i>=self.offset+getattr(self,'visible',1):self.offset=i-getattr(self,'visible',1)+1
        self.refresh()
    def commit(self,steps,index,record=True):
        # 步骤通过替换来编辑，历史只留旧列表和选择位置，无需复制截图或正文。
        validate_steps(steps)
        candidate=dict(self.flow,steps=steps)
        save(candidate)
        if record:
            self.history.append((self.flow["steps"],self.step))
            self.future.clear()
        self.flows[self.index]=candidate
        self.layout_steps()
        self.bar_status=''
        self.status_color=SUB
        self.choose(index)
    def undo(self):
        if not self.history:return
        current=(self.flow['steps'],self.step)
        steps,index=self.history[-1]
        self.commit(steps,index,False)
        self.future.append(current)
        self.history.pop()
        self.set_status("已撤销上一次步骤修改。")
    def redo(self):
        if not self.future:return
        current=(self.flow['steps'],self.step)
        steps,index=self.future[-1]
        self.commit(steps,index,False)
        self.history.append(current)
        self.future.pop()
        self.set_status("已重做上一次步骤修改。")
    def add_flow(self,f):
        save(f)
        self.flows.insert(0,f)
        self.left_offset=0
        self.select(0)
    def create(self):
        name=name_form(self)
        if name:
            self.add_flow(new_flow(name))
            self.sidebar.show_library()
    def rename(self):
        name=name_form(self,self.flow['name'],"重命名流程")
        if name:
            f=dict(self.flow,name=name)
            save(f)
            self.flows[self.index]=f
            self.refresh()
    def dismiss_menu(self):
        menu,self.menu=self.menu,None
        if menu is not None:
            menu.destroy()

    def menu_at(self,choices):
        self.dismiss_menu()
        m=tk.Toplevel(self,bg=PAPER,highlightcolor=EDGE,highlightbackground=EDGE,highlightthickness=1)
        self.menu=m
        opened_flow=self.flow
        m.withdraw()
        m.overrideredirect(True)
        m.transient(self)
        def close(fn=None):
            if self.menu is not m:return
            self.dismiss_menu()
            if fn:self.after_idle(lambda:self.protected(fn) if self.flow is opened_flow else None)
        def check_focus():
            if self.menu is not m:return
            focus=m.focus_displayof()
            if focus is None or focus.winfo_toplevel() is not m:close()
        for text,fn in choices:
            if not fn:
                tk.Frame(m,height=1,bg=EDGE).pack(fill='x',padx=px(8),pady=px(4))
                continue
            b=tk.Button(m,text=text,font=font(14),bg=PAPER,relief='flat',anchor='w',padx=px(13),pady=px(7),
                        bd=0,fg=RED if text.startswith('删除') else INK,activebackground=LIGHT,
                        activeforeground=SEA,command=lambda fn=fn:close(fn),cursor='hand2')
            b.bind('<Enter>',lambda e:e.widget.configure(bg=LIGHT))
            b.bind('<Leave>',lambda e:e.widget.configure(bg=PAPER))
            b.pack(fill='x',pady=1,padx=px(3))
        m.update_idletasks()
        width=max(px(176),m.winfo_reqwidth())
        height=m.winfo_reqheight()
        x,y=self.winfo_pointerxy()
        x=max(self.winfo_rootx(),min(x,self.winfo_rootx()+self.winfo_width()-width-px(16)))
        y=max(self.winfo_rooty(),min(y,self.winfo_rooty()+self.winfo_height()-height-px(8)))
        m.geometry(f'{width}x{height}+0+0')
        m.bind('<Escape>',lambda e:close())
        m.protocol('WM_DELETE_WINDOW',close)
        m.bind('<ButtonPress-3>',lambda e:close())
        # 菜单不能独占输入，否则退到主窗口后面时会拦截标题栏关闭操作。
        m.bind('<FocusOut>',lambda e:self.after_idle(check_focus))
        m.deiconify()
        m.update_idletasks()
        engine.G.SetWindowPos(engine.G.GetAncestor(m.winfo_id(),2),0,x,y,width,height,engine.C.SWP_SHOWWINDOW)
        m.focus_force()
        self.after_idle(check_focus)
    def menu_flow(self):
        def duplicate():
            name=name_form(self,self.flow['name']+" 副本","复制流程")
            if name:
                f=new_flow(name)
                f['steps']=copy.deepcopy(self.flow['steps'])
                self.add_flow(f)
        def remove():
            f=self.flow
            if not messagebox.askyesno("删除流程",f"删除「{f['name']}」及其定时任务？截图与运行记录仍保留。",parent=self):return
            if f['schedule']['enabled']:change_schedule(f,dict(f['schedule'],enabled=False))
            replacement=None
            if len(self.flows)==1:
                replacement=new_flow("我的流程")
                save(replacement)
            (FLOWS/(checkid(f['id'])+'.json')).unlink(missing_ok=True)
            self.flows.pop(self.index)
            if replacement:self.flows.append(replacement)
            self.left_offset=0
            self.select(0)
        self.menu_at([("复制流程（不含定时）",duplicate),("新建入门练习",lambda:self.add_flow(example())),
                      ("",None),("导出当前流程 ZIP",self.export_zip),("导入流程 ZIP",self.import_zip),
                      ("",None),("删除流程",remove)])
    def export_zip(self):
        from tkinter import filedialog
        from transfer import export_flow
        if not messagebox.askokcancel("导出流程","导出当前步骤和截图，包含输入的文字、窗口标题和路径。分享前请检查隐私。\n不含定时计划或运行记录。",parent=self):return
        name=re.sub(r'[\\/:*?"<>|]+','_',self.flow["name"])
        path=filedialog.asksaveasfilename(parent=self,title='导出当前流程',initialfile=name+'.zip',
                                         defaultextension=".zip",filetypes=[("流程包","*.zip")])
        if path:
            if Path(path).suffix.lower()!='.zip':raise Halt("请选择 .zip 文件名。")
            export_flow(self.flow,path)
            self.set_status("已导出当前流程。")
    def imported(self,f):
        self.flows.insert(0,f)
        self.left_offset=0
        self.select(0)
        self.set_status('已导入，未启用定时。请检查步骤、目标窗口和文件路径再运行。')
    def import_zip(self):
        from tkinter import filedialog
        from transfer import import_flow
        path=filedialog.askopenfilename(parent=self,title="导入轻点流程包",filetypes=[("流程包","*.zip")])
        if path:self.imported(import_flow(path))
    def storage_settings(self):
        from cleanup_ui import settings_form
        import maintenance as m
        def scan(days):
            return m.scan(self.flows,[*self.history,*self.future],days)
        def save_options(cfg):
            # 新开启或更改周期后重新计时，避免下次打开立即删文件。
            old=m.load_settings()
            changed=any(old[k]!=cfg[k] for k in ("enabled","keep_days","interval_days"))
            last=time.time() if changed or not old["last_run"] else old["last_run"]
            m.save_settings(dict(cfg,last_run=last))
        settings_form(self,scan,self.remove_files,save_options)

    def remove_files(self,report,keys):
        import maintenance as m
        # 只在确认后占用运行锁，预览期间不影响定时任务。
        lock=mutex("run")
        if not lock:raise ValueError("已有流程在运行，请等运行结束再清理。")
        try:
            count,size=m.remove(report,keys,self.flows,[*self.history,*self.future])
        finally:
            win32api.CloseHandle(lock)
        if count:
            if "images" in keys:self.thumbs.clear()
            self.read_log()
            self.set_status(f"已清理 {count} 个文件。")
        return count,size

    def startup_cleanup(self):
        # 仅在编辑器启动后检查一次。定时执行器不维护目录，也不新增常驻任务。
        if self.busy or self.locked or self.grab_current():return
        import maintenance as m
        try:
            cfg=m.load_settings()
            if not cfg["enabled"]:return
            now=time.time()
            last=cfg["last_run"]
            if not last or last>now:
                m.save_settings(dict(cfg,last_run=now))
                return
            if now-last<cfg["interval_days"]*86400:return
            report=m.scan((),(),cfg["keep_days"],automatic=True)
            keys=("logs","temp")
            if any(report.groups[k] for k in keys):
                self.remove_files(report,keys)
            m.save_settings(dict(cfg,last_run=now))
        except (OSError,ValueError,pywintypes.error):
            self.set_status("自动清理未完成，下次启动时重试。")
    def drop(self,source,slot):
        """slot 始终指向原列表两项间的空隙，移动前不改变选择或列表。"""
        def finish():
            steps=self.flow['steps']
            if not 0<=slot<=len(steps):return
            if isinstance(source,str):
                self.add_kind(source,slot)
                return
            if not 0<=source<len(steps):return
            a,b=self.span(source)
            if a<=slot<=b:return
            target=slot if slot<a else slot-(b-a)
            rest=steps[:a]+steps[b:]
            self.commit(rest[:target]+steps[a:b]+rest[target:],target)
        self.with_saved(finish)

    def add_kind(self,kind,slot=None):
        if kind in VISUAL:
            self.capture(kind=kind,slot=slot)
            return
        if kind=='demo':item=dict(kind='demo',name='打开本地练习板')
        elif kind=='delay' and slot is not None:item=dict(kind='delay',seconds=2)
        elif kind=='repeat' and slot is not None:item=dict(kind='repeat',count=2)
        else:item=step_form(self,kind)
        if item:self.put(item,slot=slot)

    def put(self,item,i=None,*,slot=None):
        steps=self.flow["steps"].copy()
        if i is None:
            i=slot if slot is not None else (self.step+1 if self.step>=0 else len(steps))
            additions=[item]
            if item['kind'] in BLOCKS:additions.append(dict(kind='end'))
            steps[i:i]=additions
        else:steps[i]=item
        self.commit(steps,i)
        if item['kind'] in BLOCKS and self.pairs[i]==i+1:
            self.set_status('将操作拖到结束行前，添加组内步骤。',SEA)

    def capture(self,i=None,old=None,delay=.55,kind="click",*,slot=None):
        while True:
            picture=screenshot(self,delay)
            if not picture:return
            item=step_form(self,old['kind'] if old else kind,old,picture)
            if not item:return
            if isinstance(item,tuple):
                old=item[1]
                continue
            self.put(item,i,slot=slot)
            break
    def edit(self,i):
        old=self.flow['steps'][i]
        if old["kind"]=="end":
            self.choose(self.pairs[i])
            return
        if old["kind"]=="demo":
            messagebox.showinfo("练习板","此步骤会打开本地练习板。可通过行尾菜单复制或删除。",parent=self)
            return
        if old['kind'] in VISUAL and not template(old['image']).exists():
            self.capture(i,old)
            return
        item=step_form(self,old['kind'],old)
        if isinstance(item,tuple):self.capture(i,item[1])
        elif item:self.put(item,i)
    def debug_menu(self):
        choices=[("逐步调试整个流程",lambda:self.start(0,True))]
        if self.step>=0:
            i=self.step
            choices.extend([(f"从第 {i+1} 步运行",lambda:self.start(i)),(f"从第 {i+1} 步逐步调试",lambda:self.start(i,True))])
        self.menu_at(choices)
    def span(self,i):
        other=self.pairs.get(i,i)
        return min(i,other),max(i,other)+1
    def step_menu(self,i):
        steps=self.flow['steps'];s=steps[i]
        a,b=self.span(i)
        def duplicate():
            self.commit(steps[:b]+copy.deepcopy(steps[a:b])+steps[b:],b)
        opts=[('编辑步骤' if s['kind']!='end' else '定位到开始行',lambda:self.edit(i)),
              ('复制整组' if b-a>1 else '复制此步',duplicate)]
        if a>0:opts.append(('上移    Alt+↑',lambda:self.move(i,-1)))
        if b<len(steps):opts.append(('下移    Alt+↓',lambda:self.move(i,1)))
        if s["kind"] in VISUAL:
            opts.extend([('重新截图',lambda:self.capture(i,s)),('测试定位',lambda:self.probe(i))])
        if s["kind"]!='end':
            opts.extend([('',None),('从该步运行',lambda:self.start(i)),('逐步调试',lambda:self.start(i,True))])
        if b-a>1:opts.extend([('',None),('解散分组，保留内部步骤',lambda:self.commit(steps[:a]+steps[a+1:b-1]+steps[b:],min(a,len(steps)-3)))])
        opts.extend([('',None),('删除整组' if b-a>1 else '删除步骤',lambda:self.remove_step(i))])
        self.menu_at(opts)
    def remove_step(self,i):
        if i<0 or i>=len(self.flow["steps"]): return
        steps=self.flow['steps']
        a,b=self.span(i)
        text=f'移除第 {a+1} 至 {b} 步，包括组内所有操作？' if b-a>1 else f'移除第 {a+1} 步？'
        if messagebox.askyesno('删除步骤',text,parent=self):
            self.commit(steps[:a]+steps[b:],-1)
    def move(self,i,n):
        items=self.flow['steps']
        a,b=self.span(i)
        target=a-1 if n<0 else a+1
        if target<0 or (n>0 and b>=len(items)):return
        # 以完整块移动，跨过开头或结束一行即可移入、移出块。
        rest=items[:a]+items[b:]
        self.commit(rest[:target]+items[a:b]+rest[target:],target)
    def publish(self):
        check_flow(self.flow['steps'])
        if not messagebox.askyesno("更新定时版本","将当前步骤用于今后的定时执行？已开始的任务不受影响。",parent=self):return
        s=dict(self.flow['schedule'],approved=copy.deepcopy(self.flow['steps']))
        f=dict(self.flow,schedule=s)
        save(f)
        self.flows[self.index]=f
        self.set_status("已更新定时执行版本。")
        self.refresh()
    def schedule(self):
        if schedule_form(self,self.flow):
            self.set_status("已保存定时计划和当前步骤。" if self.flow["schedule"]["enabled"] else "流程仅在手动启动时运行。")
            self.refresh()
    def probe(self,i):
        step=dict(self.flow['steps'][i])
        if step['kind']=='if_image':step['kind']='wait'
        if step.get('title')==DEMO:practice(self,False)
        self.choose(i)
        self.run(dict(self.flow,steps=[step]),True)
    def start(self,start=None,step_mode=False):
        if start is not None:
            check_flow(self.flow['steps'],start)
            mode="执行一步后暂停，按 F11 继续。" if step_mode else "将执行此步及后续步骤。"
            if not messagebox.askokcancel("确认调试",f"从第 {start+1} 步开始，{mode}\n本次会真实操作鼠标和键盘。按 F12 停止。",parent=self):return
        self.run(self.flow,start=start or 0,step_mode=step_mode)
    def run(self,flow,probe=False,start=0,step_mode=False):
        self.busy=True
        try:self.session=Session(self,flow,probe=probe,done=self.finished,start=start,step_mode=step_mode)
        except Exception:
            self.busy=False
            self.deiconify()
            raise
    def finished(self,code,result):
        self.busy=False
        session=self.session
        self.session=None
        self.read_log()
        if code==1 and not session.probe and session.engine.current>=0:self.choose(session.engine.current)
        self.set_status(result,'#AE422B' if code==1 else SUB if code else '#107259')
        self.refresh()
        if code==1:messagebox.showwarning("流程停止",result,parent=self)
    def report_callback_exception(self,typ,value,tb):
        with log_writer('interface') as file:traceback.print_exception(typ,value,tb,file=file)
        messagebox.showerror(APP,"操作未完成，请检查设置。\n"+str(value)[:220],parent=self)
def scheduled(key,ticket):
    f=load(key)
    s=f['schedule']
    if not ticket or not s.get('enabled') or s.get('ticket')!=ticket:return 3
    if not engine.unlocked():
        log(key,"定时跳过，桌面锁定或不可用。")
        return 4
    try:
        root=tk.Tk()
        root.withdraw()
        root.exitcode=1
        session=Session(root,scheduled_copy(f),scheduled=True)
        root.mainloop()
        return root.exitcode
    except Exception as e:
        log(key,"定时未能执行  "+str(e)[:180])
        return 1

def main():
    if len(sys.argv)==4 and sys.argv[1]=='--scheduled':return scheduled(*sys.argv[2:])
    lock=mutex('studio11')
    if not lock:
        h=engine.G.FindWindow(None,APP+" "+VERSION)
        if h:
            if engine.G.IsIconic(h):engine.G.ShowWindow(h,9)
            try: engine.G.SetForegroundWindow(h)
            except Exception:pass
        return 0
    try:
        root=Studio()
        root.mainloop()
    finally:win32api.CloseHandle(lock)
    return 0
if __name__=='__main__':
    try:sys.exit(main())
    except Exception:
        with log_writer('startup') as out:traceback.print_exc(file=out)
        if '--scheduled' not in sys.argv:
            ctypes.windll.user32.MessageBoxW(None,"启动异常，详见 "+str(LOGS/'startup.log'),APP,16)
        sys.exit(1)

