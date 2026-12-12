"""轻点流程，Windows 桌面编辑器。界面和定时任务共用同一个执行器。"""
import os,sys,ctypes,traceback,copy,time
from pathlib import Path
if sys.stdout is None: sys.stdout=open(os.devnull,'w',encoding='utf-8')
if sys.stderr is None: sys.stderr=open(os.devnull,'w',encoding='utf-8')
import engine
from engine import Halt,u,DEMO,check_flow
from design import *
from paper import Stationery,tab,underline,tape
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
        ("2   添加与编辑","按 F8 框选按钮，在预览中指定落点。双击步骤可编辑，放大镜可测试匹配度和落点。新步骤插在选中行下方。Ctrl+Z 撤销步骤修改。"),
        ("3   条件、循环与调试","从「添加操作」创建条件或循环，选中起始行后添加内部步骤，选结束行在块外添加。调试也会实际操作，逐步运行时按 F11 继续。"),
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
    def __init__(self):
        super().__init__()
        self.withdraw()
        self.title(APP+" "+VERSION)
        self.logoimg=ImageTk.PhotoImage(logo(px(46)),master=self)
        self.iconbitmap(default=str(APP_ICON))
        self.paper=Stationery(self)
        self.configure(bg=BG)
        self.minsize(px(914),px(580))
        w=min(px(1088),self.winfo_screenwidth()-26)
        h=min(px(718),self.winfo_screenheight()-px(94))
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
        self.status_color=SUB
        self.hotkeys=None
        self.pairs={}
        self.depth=[]
        self.session=None
        self.hotspots=[]
        self.responses={}
        self.tooltip=None
        self.pending=None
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
        self.bind('<Control-n>',lambda e:self.protected(self.create))
        self.bind('<Control-Return>',lambda e:self.protected(self.start))
        self.bind('<Delete>',lambda e:self.protected(lambda:self.remove_step(self.step)) if self.step>=0 else None)
        self.bind('<Return>',lambda e:self.protected(lambda:self.edit(self.step)) if self.step>=0 else None)
        self.bind('<Control-z>',lambda e:self.protected(self.undo))
        self.bind('<Escape>',lambda e:self.protected(lambda:self.choose(-1)))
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
        if self.busy:
            self.session.end.set()
            return
        if self.hotkeys:self.hotkeys.close()
        self.thumbs.clear()
        measure_font.cache_clear()
        self.destroy()
    def capture_hotkey(self):
        if self.busy or self.locked or self.grab_current():return
        free=mutex('run')
        if free:
            win32api.CloseHandle(free)
            self.protected(lambda:self.capture(delay=.20))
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
        return short(self.bar_status or self.last_log or "准备就绪，运行前请确认目标窗口和操作内容。",self.w-319,13)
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
    def press(self,e):
        self.pressed=self.hit(e)
        self.tint(self.pressed,3)
    def action(self,e):
        self.hide_tip()
        h=self.hit(e)
        pressed,self.pressed=self.pressed,None
        self.tint(pressed,1)
        if h and h is pressed: self.protected(h.command)
    def double(self,e):
        self.pressed=None
        h=self.hit(e)
        if h and h.tag=='step':
            h.command()
            self.protected(lambda:self.edit(self.step))
    def right(self,e):
        h=self.hit(e)
        if h and h.tag=='step':
            h.command()
            self.protected(lambda:self.step_menu(self.step))
    def hide_tip(self,*args):
        self.tint(getattr(self,'_over',None),1)
        if self.tooltip:
            self.after_cancel(self.tooltip)
            self.tooltip=None
        self.c.delete("tip")
        self._over=None
    def motion(self,e):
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
        before=(self.left_offset,self.offset)
        direction=-1 if e.delta>0 else 1
        if e.x<px(215):
            self.left_offset=max(0,min(len(self.flows)-self.max_left,self.left_offset+direction))
        else: self.offset=max(0,min(len(self.flow['steps'])-self.visible,self.offset+direction))
        if before!=(self.left_offset,self.offset):self.refresh()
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
    def paint(self):
        self.pending=None
        self.hide_tip()
        ca=self.c
        w=round(ca.winfo_width()/S);h=round(ca.winfo_height()/S)
        if w<400: return
        self.w=w;self.h=h
        ca.delete('all')
        self.hotspots=[]
        self.responses.clear()
        self.images=[]
        self.paper.background(ca,w,h)
        ca.create_image(px(40),px(42),image=self.logoimg)
        txt(ca,74,31,"轻点流程",22,"#FFF7E7",True)
        txt(ca,75,56,f"桌面自动化   /   {VERSION}",12,"#FFE3BD")
        self.button(14,87,183,40,'新建流程','plus',self.create,'dark','Ctrl + N')
        txt(ca,19,157,"我的流程",14,"#FFF1D7",True)
        txt(ca,190,157,str(len(self.flows)),13,"#FFE2B6",False,'e')
        self.max_left=max(1,(h-365)//63)
        self.left_offset=max(0,min(len(self.flows)-self.max_left,self.left_offset))
        self.paper.botanical(ca,h,min(self.max_left,len(self.flows)))
        for i in range(self.left_offset,min(self.left_offset+self.max_left,len(self.flows))):
            f=self.flows[i];on=i==self.index;y=180+(i-self.left_offset)*63
            if on:tab(ca,y)
            else: pad=rect(ca,11,y,198,y+55,7,'')
            ico(ca,'flow',30,y+21,SEA if on else '#FFDA9B',17)
            txt(ca,47,y+18,short(f['name'],143,14,True),14,INK if on else '#FFF8EB',True)
            sub=schedule_text(f["schedule"]) if f["schedule"]["enabled"] else f"{len(f['steps'])} 步  ·  手动运行"
            txt(ca,47,y+39,short(sub,143,12),12,SUB if on else '#F1D9BC')
            self.area(11,y,187,55,lambda i=i:self.select(i),f['name'] if len(f['name'])>9 else '')
            if not on:self.feedback(pad,'','#7C4222','#532513')
        if len(self.flows)>self.max_left:
            txt(ca,20,h-167,"滚轮查看更多流程",12,'#F2DABC')
        for text,icon,y,fn in [('练习板','demo',h-116,lambda:practice(self)),
                               ('存储与清理','storage',h-76,self.storage_settings),
                               ('使用说明','help',h-36,lambda:open_help(self))]:
            pad=rect(ca,12,y-17,198,y+17,6,'')
            ico(ca,icon,32,y,'#FFE4B5',18);txt(ca,53,y,text,14,'#FFF4DF',True)
            self.area(16,y-17,180,36,fn)
            self.feedback(pad,'','#7C4222','#532513')
        left=243;right=w-28
        f=self.flow;steps=f['steps'];s=f["schedule"]
        ca.create_rectangle(px(215),0,px(w+1),px(107),fill='#FFF9ED',width=0)
        line(ca,215,107,w,107)
        head=short(f['name'],right-left-316,24,True)
        dx=left+measure_font(24,True).measure(head)/S
        txt(ca,left,32,head,24,INK,True)
        underline(ca,left,52,min(132,dx-left))
        self.iconbtn('edit',dx+20,36,self.rename,'重命名')
        self.iconbtn('more',dx+54,36,self.menu_flow,'导入、导出、复制或删除')
        ico(ca,'clock',left+9,76,SEA if s['enabled'] else SUB,16)
        sched=schedule_text(s) if s["enabled"] else "未启用定时"
        if s['enabled'] and s['mode']=='仅一次' and next_time(s) is None: sched='单次计划已过期'
        txt(ca,left+24,76,short(sched,255,13),13,SEA if s["enabled"] else SUB)
        self.area(left,61,279,30,self.schedule,'设置执行时间')
        if pending_schedule(f):
            rect(ca,right-245,62,right,91,6,'#FFF4D9')
            txt(ca,right-234,76,'定时仍用上次确认版本',12,'#86551B')
            txt(ca,right-11,76,'确认更新  ›',13,'#8F5607',True,'e')
            self.area(right-245,62,245,29,self.publish,'将当前修改应用于定时执行')
        else:
            ico(ca,'check',right-65,76,GREEN,16)
            txt(ca,right-51,76,'已保存',13,SUB)
        self.button(right-237,18,110,39,"定时设置","clock",self.schedule)
        self.button(right-115,18,115,39,"运行流程","play",self.start,'main','Ctrl + Enter  ·  执行实际操作')
        txt(ca,left,147,'操作步骤',18,INK,True)
        rect(ca,left+85,135,left+121,159,7,'#F6DFBB')
        txt(ca,left+103,147,str(len(steps)),12,INK,True,'center')
        self.iconbtn('undo',left+144,147,self.undo,'撤销步骤修改  Ctrl + Z',bool(self.history))
        self.button(right-350,128,81,38,"调试","debug",self.debug_menu,'plain','逐步运行或从所选步骤开始')
        self.button(right-258,128,137,38,"截图添加   F8","shot",self.capture,'pale','框选屏幕上的目标')
        self.button(right-110,128,110,38,"添加操作","plus",self.add_menu)
        first=179
        footer=h-98
        self.visible=max(1,int((footer-first-6)//76))
        self.offset=max(0,min(len(steps)-self.visible,self.offset))
        if not steps:
            cy=(first+footer)/2
            rect(ca,left,first,right,footer-15,10,PAPER,EDGE)
            mid=(left+right)/2
            ico(ca,'shot',mid,cy-75,SEA,35)
            txt(ca,mid,cy-30,'从第一个按钮开始',19,INK,True,'center')
            txt(ca,mid,cy+6,'切到目标窗口，按 F8 框选；或直接添加等待、文字与快捷键。',14,SUB,False,'center')
            self.button(mid-67,cy+36,134,39,'开始截图','shot',self.capture,'main')
        for i in range(self.offset,min(len(steps),self.offset+self.visible)):
            y=first+(i-self.offset)*76
            st=steps[i];knd=st["kind"]
            indent=self.depth[i]*13
            x=left+indent
            for level in range(self.depth[i]):
                xx=left+6+level*13
                line(ca,xx,y-5,xx,y+71,'#D2AD75',1)
            is_block=knd in BLOCKS or knd=='end'
            selected=self.step==i
            bg='#FFF0CD' if selected else '#FFF5E0' if is_block else PAPER
            rect(ca,x,y+2,right,y+68,9,'#EADBC4')
            body=rect(ca,x,y,right,y+66,9,bg,'#D0811C' if selected else '#D5AF75' if is_block else EDGE)
            if selected:rect(ca,x+1,y+15,x+4,y+51,1,AMBER)
            if i<999:ca.create_image(px(x+24),px(y+33),image=self.paper.stamp)
            txt(ca,x+24,y+33,f'{i+1:02}',12 if i<99 else 10,RED,True,'center')
            col=STEP_COLORS.get(knd,('#EDE6FF','#643DAD'))
            rect(ca,x+46,y+15,x+84,y+53,8,'#EEE0C9')
            rect(ca,x+46,y+14,x+84,y+52,9,col[0])
            ico(ca,'type' if knd in TEXT_MODES else knd,x+65,y+33,col[1],20)
            room=right-x-(341 if knd in VISUAL else 245)
            title=st.get('name') or KINDS[knd]
            sub=caption(st)
            if knd=='end':
                opener=self.pairs[i]
                title="结束"+("循环" if steps[opener]['kind']=='repeat' else '条件')
                sub=f"对应第 {opener+1} 步   ·   选中后在块外添加"
            elif knd in BLOCKS and self.pairs[i]==i+1:sub="空白块   ·   选中此行后添加内部步骤"
            txt(ca,x+99,y+21,short(title,room,16,True),16,INK,True)
            txt(ca,x+99,y+45,short(sub,room,13),13,SUB)
            self.area(left,y,right-left,66,lambda i=i:self.choose(i),'双击编辑  ·  选中后在下方插入','step')
            if not selected:self.feedback(body,bg,'#FFF8E9','#FDEACA')
            if knd in VISUAL:
                rect(ca,right-236,y+10,right-155,y+59,3,'#E7D8BF')
                rect(ca,right-236,y+8,right-155,y+57,3,'#FFFEFB','#E7D5BC')
                try:
                    im=self.thumbnail(st['image'])
                    self.images.append(im)
                    ca.create_image(px(right-195),px(y+33),image=im)
                except Exception: txt(ca,right-195,y+33,'需重截',12,'#A84B2D',False,'center')
                self.iconbtn('test',right-135,y+33,lambda i=i:self.probe(i),'定位测试，不点击')
            self.iconbtn('up',right-106,y+33,lambda i=i:self.move(i,-1),'上移',i>0 and knd!='end')
            self.iconbtn('down',right-78,y+33,lambda i=i:self.move(i,1),'下移',self.pairs.get(i,i)<len(steps)-1 and knd!='end')
            self.iconbtn('edit',right-49,y+33,lambda i=i:self.edit(i),'编辑步骤',knd!='end')
            self.iconbtn('more',right-20,y+33,lambda i=i:self.step_menu(i),'复制、重截或删除')
        if len(steps)>self.visible:
            span=self.visible*76-8
            y0=first+span*self.offset/len(steps)
            rect(ca,right+9,y0,right+13,y0+span*self.visible/len(steps),2,'#C6A17C')
            if right-left>645:txt(ca,left+172,148,f"{self.offset+1}–{self.offset+self.visible} / {len(steps)}",12,SUB)
        rect(ca,left,footer+2,right,h-17,10,'#E7D9BD')
        rect(ca,left,footer,right,h-19,10,'#FFF0C4','#F1D7A2')
        tape(ca,left,footer)
        ico(ca,'logs',left+24,footer+23,SEA,17)
        txt(ca,left+41,footer+23,"运行记录",14,INK,True)
        txt(ca,left+122,footer+23,"F11  暂停 / 继续      F12  停止",12,SUB)
        txt(ca,right-16,footer+24,"查看全部   ›",13,SEA,True,'e')
        self.area(right-120,footer+4,115,36,lambda:logs_form(self),'打开运行记录')
        txt(ca,left+17,footer+53,self.status_line(),13,self.status_color,tags='last_status')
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
        if record:self.history.append((self.flow["steps"],self.step))
        self.flows[self.index]=candidate
        self.layout_steps()
        self.bar_status=''
        self.status_color=SUB
        self.choose(index)
    def undo(self):
        if not self.history:return
        steps,index=self.history[-1]
        self.commit(steps,index,False)
        self.history.pop()
        self.set_status("已撤销上一次步骤修改。")
    def add_flow(self,f):
        save(f)
        self.flows.insert(0,f)
        self.left_offset=0
        self.select(0)
    def create(self):
        name=name_form(self)
        if name:self.add_flow(new_flow(name))
    def rename(self):
        name=name_form(self,self.flow['name'],"重命名流程")
        if name:
            f=dict(self.flow,name=name)
            save(f)
            self.flows[self.index]=f
            self.refresh()
    def menu_at(self,choices):
        m=tk.Toplevel(self,bg=PAPER,highlightcolor=EDGE,highlightbackground=EDGE,highlightthickness=1)
        self.menu=m
        opened_flow=self.flow
        m.withdraw()
        m.overrideredirect(True)
        m.transient(self)
        def close(fn=None):
            if not m.winfo_exists():return
            m.destroy()
            if fn:self.after_idle(lambda:self.protected(fn) if self.flow is opened_flow else None)
        def outside(event):
            if event.widget is m:close()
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
        m.bind('<ButtonPress-1>',outside)
        m.bind('<ButtonPress-3>',lambda e:close())
        m.bind('<FocusOut>',lambda e:m.after_idle(lambda:close() if m.winfo_exists() and m.focus_displayof() is None else None))
        m.deiconify()
        m.update_idletasks()
        engine.G.SetWindowPos(engine.G.GetAncestor(m.winfo_id(),2),0,x,y,width,height,engine.C.SWP_SHOWWINDOW)
        m.grab_set()
        m.focus_force()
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
            return m.scan(self.flows,self.history,days)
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
            count,size=m.remove(report,keys,self.flows,self.history)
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
    def add_menu(self):
        opts=[("截图并添加图片操作   F8",self.capture),("如果图片出现…",lambda:self.capture(kind='if_image')),
              ("循环执行",lambda:self.add_simple('repeat')),("",None)]
        for k in ('focus','delay','download','type','keys','scroll'):
            opts.append((KINDS[k],lambda k=k:self.add_simple(k)))
        opts.extend([("",None),("打开本地练习板",lambda:self.add_simple("demo"))])
        self.menu_at(opts)
    def add_simple(self,k):
        item=dict(kind="demo",name="打开本地练习板") if k=="demo" else step_form(self,k)
        if item:self.put(item)
    def put(self,item,i=None):
        steps=self.flow["steps"].copy()
        if i is None:
            i=self.step+1 if self.step>=0 else len(steps)
            additions=[item]
            if item['kind'] in BLOCKS:additions.append(dict(kind='end'))
            steps[i:i]=additions
        else:steps[i]=item
        self.commit(steps,i)
        if item['kind'] in BLOCKS and self.pairs[i]==i+1:
            self.set_status('当前组为空，点「添加操作」或按 F8 插入内部步骤。选中结束行后可在组外添加。',SEA)
    def capture(self,i=None,old=None,delay=.55,kind="click"):
        while True:
            picture=screenshot(self,delay)
            if not picture:return
            item=step_form(self,old['kind'] if old else kind,old,picture)
            if not item:return
            if isinstance(item,tuple):
                old=item[1]
                continue
            self.put(item,i)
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
        if s["kind"] in VISUAL:opts.append(('重新截图',lambda:self.capture(i,s)))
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

