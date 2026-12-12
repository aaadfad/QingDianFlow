"""运行时面板与可重复练习的本地窗口。"""
from design import *
from engine import G,C,DEMO,Runner,check_flow,Cancelled,Halt,unlocked,u
from storage import *
from tkinter import messagebox
from contextlib import suppress
import threading,queue,traceback

def example():
    a,b=practice_imgs()
    f=new_flow("入门练习")
    def img(name,pic,kind): return dict(kind=kind,name=name,image=pic,title=DEMO,exe='',timeout=6,score=.94)
    f['steps']=[dict(kind='demo',name='打开本地练习板'),dict(kind='delay',name='等待窗口就绪',seconds=.7),
                img('点击绿色按钮',a,'click'),img('检查是否出现成功提示',b,'wait')]
    return f

class Board(tk.Toplevel):
    def __init__(self,app):
        super().__init__(app,bg=PAPER)
        self.title(DEMO)
        self.resizable(False,False)
        center(self,px(440),px(304))
        self.images=[ImageTk.PhotoImage(Image.open(template(x)),master=self) for x in practice_imgs()]
        label(self,"本地练习板",23,INK,True).pack(anchor="center",pady=(px(24),0))
        stroke=tk.Canvas(self,width=px(126),height=px(8),highlightthickness=0,bd=0,bg=PAPER)
        stroke.pack(pady=(0,px(5)))
        stroke.create_polygon(*[px(n) for n in (2,6,14,3,54,2,97,2,124,5,67,4,27,6,9,7)],
                              fill=AMBER,outline='')
        label(self,"这里的按钮只会改变颜色，不会发送任何内容。",13,SUB).pack()
        self.target=tk.Label(self,image=self.images[0],cursor="hand2",bg=PAPER,bd=0,padx=0,pady=0,highlightthickness=0)
        self.target.pack(pady=px(21))
        self.target.bind('<ButtonRelease-1>',lambda e:self.set(1))
        self.state_text=label(self,"",13,SUB)
        self.state_text.pack()
        btn(self,"重置按钮",lambda:self.set(0),small=True).pack(pady=px(12))
        self.set(0)
    def set(self,n=0):
        self.done=bool(n)
        self.target.config(image=self.images[n])
        self.state_text.config(text="已完成一次点击，可重置后再练习。" if n else "也可以按 F8，自己截图添加这个按钮。",fg=GREEN if n else SUB)
    def destroy(self):
        if getattr(self.master,"board",None) is self: self.master.board=None
        self.images=[]
        super().destroy()

def practice(app,reset=True):
    b=getattr(app,"board",None)
    if not b or not b.winfo_exists(): app.board=Board(app)
    elif reset: app.board.set()
    b=app.board
    b.deiconify()
    b.lift()
    b.focus_force()
    b.update_idletasks()
    return b

def flash(root,pos,point=None):
    if not pos: return
    l,t,a,b=pos
    def marker(x,y,w,h,dot=False):
        bg="#010203" if dot else "#24C783"
        v=tk.Toplevel(root,bg=bg)
        v.overrideredirect(True)
        v.geometry(f"{w}x{h}+0+0")
        v.attributes("-topmost",True)
        v.attributes("-disabled",True)
        if dot:
            v.attributes("-transparentcolor",bg)
            canvas=tk.Canvas(v,bg=bg,bd=0,highlightthickness=0,width=w,height=h)
            canvas.pack()
            canvas.create_oval(1,1,w-2,h-2,fill="#E94B22",outline=PAPER,width=2)
        v.update_idletasks()
        G.SetWindowPos(G.GetAncestor(v.winfo_id(),2),C.HWND_TOPMOST,x,y,w,h,C.SWP_NOACTIVATE|C.SWP_SHOWWINDOW)
        v.after(1200,v.destroy)
    for box in ((l-3,t-3,a+6,3),(l-3,t+b,a+6,3),(l-3,t,3,b),(l+a,t,3,b)):
        marker(*box)
    if point is not None:
        radius=px(7)
        marker(point[0]-radius,point[1]-radius,2*radius+1,2*radius+1,True)

class Hotkeys:
    """独立消息窗口接收全局热键，不占用前台窗口或常驻线程。"""
    def __init__(self,callbacks):
        self.keys={}
        self.closed=False
        self.pending=[]
        self.hwnd=None
        self.atom=None
        self.instance=win32api.GetModuleHandle(None)
        def dispatch(hwnd,msg,key,data):
            if msg==C.WM_HOTKEY and key in self.keys:
                if not self.closed:self.pending.append(key)
                return 0
            return G.DefWindowProc(hwnd,msg,key,data)
        cls=G.WNDCLASS()
        cls.hInstance=self.instance
        cls.lpszClassName="QingDianHotkey_"+new_id()
        cls.lpfnWndProc=dispatch
        try:
            self.atom=G.RegisterClass(cls)
            self.hwnd=G.CreateWindow(self.atom,"",0,0,0,0,0,C.HWND_MESSAGE,0,self.instance,None)
            for vk,fn in callbacks.items():
                try:G.RegisterHotKey(self.hwnd,vk,0x4000,vk)
                except pywintypes.error:continue
                self.keys[vk]=fn
        except pywintypes.error:self.close()
    def dispatch_pending(self):
        if not self.pending:return
        pending,self.pending=self.pending,[]
        for vk in pending:
            if not self.closed:self.keys[vk]()
    def close(self):
        if self.closed:return
        self.closed=True
        hwnd,atom=self.hwnd,self.atom
        self.hwnd=self.atom=None
        keys=tuple(self.keys)
        self.keys.clear()
        self.pending.clear()
        if hwnd:
            for vk in keys:
                with suppress(pywintypes.error): G.UnregisterHotKey(hwnd,vk)
            with suppress(pywintypes.error): G.DestroyWindow(hwnd)
        if atom:
            with suppress(pywintypes.error): G.UnregisterClass(atom,self.instance)

class Session:
    def __init__(self,app,f,probe=False,scheduled=False,done=None,countdown=None,start=0,step_mode=False):
        self.app=app
        self.f=f
        self.probe=probe
        self.scheduled=scheduled
        self.done=done
        self.start=start
        self.step_mode=step_mode
        self.paused=threading.Event()
        self.end=threading.Event()
        self.events=queue.Queue()
        self.handle=mutex('run')
        self.busy=False
        self.hotkeys=None
        self.engine=self.strip=None
        timer=None
        self.log_error=False
        self.last_status="正在启动…"
        self.f11_down=False
        if not self.handle: raise Halt('已有流程运行中，请等待结束。')
        try:
            check_flow(f['steps'],start=start)
            if not unlocked(): raise Halt("桌面未解锁，已跳过。")
            self.original_state=app.state()
            app.withdraw()
            self.strip=tk.Toplevel(app,bg=NAVY)
            bar=self.strip
            bar.overrideredirect(True)
            bar.attributes('-topmost',True)
            bar.attributes('-disabled',True)
            w,h=px(462),px(36)
            left,top=u.GetSystemMetrics(0)-w-8,u.GetSystemMetrics(1)-h-2
            bar.geometry(f"{w}x{h}+{left}+{top}")
            bar.configure(highlightthickness=1,highlightbackground=AMBER,highlightcolor=AMBER)
            label(bar,"F12 停止",12,"#FFD0B4",True).pack(side='right',padx=(px(6),px(12)))
            self.pause_label=label(bar,"F11 暂停",12,LIGHT,True)
            self.pause_label.configure(padx=px(5),pady=px(2))
            self.pause_label.pack(side='right',padx=px(6))
            self.msg=label(bar,self.last_status,13,PAPER,True)
            self.msg.pack(side='left',padx=px(12))
            bar.update_idletasks()
            self.engine=Runner(self.end,self.say,self.board_request,probe,paused=self.paused,step_mode=step_mode)
            self.countdown=countdown if countdown is not None else (1 if probe else 5 if scheduled else 3)
            self.busy=True
            self.hotkeys=Hotkeys({0x7a:self.toggle_pause,0x7b:self.end.set})
            timer=self.app.after(40,self.tick)
            threading.Thread(target=self.work,daemon=True).start()
        except Exception:
            if timer is not None:
                with suppress(tk.TclError): app.after_cancel(timer)
            if self.engine: self.engine.close()
            self.close_strip()
            self.release()
            raise
    def close_strip(self):
        self.busy=False
        if self.hotkeys: self.hotkeys.close()
        self.hotkeys=None
        if self.strip:
            with suppress(tk.TclError): self.strip.destroy()
        self.strip=self.msg=self.pause_label=None
    def release(self):
        handle,self.handle=self.handle,None
        self.app=self.done=self.f=None
        if handle: win32api.CloseHandle(handle)
    def toggle_pause(self):
        if not self.busy or self.end.is_set():return
        if self.paused.is_set(): self.paused.clear()
        else:self.paused.set()
    def record(self,line):
        try:log(self.f['id'],line)
        except (OSError,UnicodeError):
            self.log_error=True
            return False
        return True
    def say(self,line):
        self.events.put(('status',line))
        if '秒后开始' not in line and not self.record(line):
            raise Halt("运行记录无法写入，请检查磁盘空间和目录权限。")
    def board_request(self):
        ready=threading.Event()
        self.events.put(('board',ready))
        if not ready.wait(5): raise Halt("练习板没有打开。")
    def work(self):
        code,result=1,'流程异常中断。'
        try:
            mode="定时触发" if self.scheduled else '定位测试' if self.probe else '逐步运行' if self.step_mode else '手动运行'
            if not self.record(mode+(f" · 从第 {self.start+1} 步开始" if self.start else "")):
                raise Halt("运行记录不可写，未开始操作。请检查磁盘空间和权限。")
            self.engine.execute(self.f['steps'],self.countdown,start=self.start)
            result=self.engine.probe_result if self.probe else "流程运行完成。"
            code=0
        except Cancelled as e: code,result=2,str(e)
        except (Halt,ValueError) as e: code,result=1,str(e)
        except BaseException as e:
            code,result=1,'操作中断（'+type(e).__name__+'），请检查桌面和目标程序。'
            self.record('异常位置 '+str(traceback.extract_tb(e.__traceback__)[-1].lineno))
        finally:
            try:
                idx=getattr(self.engine,'current',-1)
                if code==1 and 0<=idx<len(self.f['steps']) and not self.probe:
                    step=self.f['steps'][idx]
                    name=step.get("name") or KINDS[step["kind"]]
                    if not result.startswith(f'第 {idx+1} 步'):result=f"第 {idx+1} 步 · {name}\n"+result
                if not self.record(result) and not code:result+=" 记录未能保存。"
            finally:
                try:self.engine.close()
                finally:self.events.put(('done',(code,result)))
    def tick(self):
        if not self.busy: return
        self.hotkeys.dispatch_pending()
        if u.GetAsyncKeyState(0x7B)&0x8000:self.end.set()
        if 0x7a not in self.hotkeys.keys:
            pressed=bool(u.GetAsyncKeyState(0x7a)&0x8000)
            if pressed and not self.f11_down:self.toggle_pause()
            self.f11_down=pressed
        while not self.events.empty():
            kind,arg=self.events.get()
            if kind=='board':
                try: practice(self.app)
                except Exception:self.end.set()
                finally:arg.set()
            elif kind=='status': self.last_status=arg
            elif kind=='done':
                code,result=arg
                show=self.probe and not code
                try:
                    self.close_strip()
                    if show:flash(self.app,self.engine.pos,self.engine.probe_point)
                finally:
                    try:self.app.after(1320 if show else 280,lambda:self.finish(code,result))
                    except tk.TclError:self.release()
                return
        paused=self.paused.is_set()
        if getattr(self,'was_paused',None)!=paused:
            self.was_paused=paused
            self.pause_label.configure(text=('F11 下一步' if self.step_mode else 'F11 继续') if paused else 'F11 暂停',
                                       fg=INK if paused else LIGHT, bg=AMBER if paused else NAVY)
        message="正在停止…" if self.end.is_set() else ("已暂停 · " if paused else "")+self.last_status
        if message!=getattr(self,'shown',None):
            self.shown=message
            self.msg.configure(text=message)
        self.app.after(45,self.tick)
    def finish(self,code,result):
        app,done=self.app,self.done
        if app is None:return
        close_board=not self.probe and any(s['kind']=='demo' for s in self.f['steps'])
        self.release()
        board=getattr(app,'board',None)
        if close_board and board and board.winfo_exists(): board.destroy()
        if self.scheduled:
            app.exitcode=code
            app.destroy()
            return
        app.deiconify()
        if self.original_state=='zoomed': app.state('zoomed')
        app.lift()
        app.focus_force()
        if done: done(code,result)
