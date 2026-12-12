"""手动压测：在源码目录下用 python -B tests/stress_runtime.py --rounds 120。
使用真实工作线程、临时图片、日志和 OpenCV；所有桌面、窗口和热键接口均隔离。
"""
import argparse
import ctypes as c
import json
import logging
import os
from pathlib import Path
import statistics
import sys
import tempfile
import threading
import time
from types import SimpleNamespace
import weakref


class MemoryCounters(c.Structure):
    # PROCESS_MEMORY_COUNTERS_EX，PrivateUsage 为进程专用提交量。
    _fields_=[("cb",c.c_uint32),("faults",c.c_uint32)]+[
        (field,c.c_size_t) for field in ("peak_ws","ws","peak_pool","pool","peak_np",
                                        "np","pagefile","peak_commit","private")]


def memory():
    data=MemoryCounters()
    data.cb=c.sizeof(data)
    count=c.c_uint32()
    process=c.c_void_p(-1)
    if not c.windll.psapi.GetProcessMemoryInfo(process,c.byref(data),data.cb):
        raise c.WinError()
    if not c.windll.kernel32.GetProcessHandleCount(process,c.byref(count)):
        raise c.WinError()
    return dict(private=round(data.private/1048576,3),working_set=round(data.ws/1048576,3),
                peak_commit=round(data.peak_commit/1048576,3),handles=count.value)


def run(rounds,width,height):
    import engine as e
    import runner_ui as ui
    import win32event

    def forbidden(*a,**kw):
        raise AssertionError("压测禁止桌面交互")
    def noop(*a,**kw): pass

    e._region_grabber=lambda *args:forbidden
    e.ImageGrab.grab=forbidden
    lib=e.load_ic()
    import numpy as np
    from PIL import Image

    lib.mouse_moveto=lib.mouse_left_click=lib.mouse_right_click=forbidden
    e.unicode_char=forbidden
    e.win32api=SimpleNamespace(mouse_event=forbidden,keybd_event=forbidden)
    e.screen=lambda:(0,0,width,height)
    e.find_windows=lambda s:[1]
    e.looks_like=e.foreground=lambda *a:True
    e.top_at=lambda *a:1
    e.G=SimpleNamespace(IsIconic=lambda w:False,GetForegroundWindow=lambda:1,
                        GetWindowRect=lambda w:(0,0,width,height))
    ui.unlocked=e.unlocked=lambda:True
    ui.u=e.u=SimpleNamespace(GetSystemMetrics=lambda i:(width,height)[i],
                             GetDpiForWindow=lambda w:96,GetAsyncKeyState=lambda k:0)
    # 以无名事件替代程序的运行锁，仍验证真实句柄随每次运行释放。
    ui.mutex=lambda tag:win32event.CreateEvent(None,False,False,None)
    ui.flash=noop
    ui.tk=SimpleNamespace(Toplevel=lambda *a,**k:widget,TclError=ui.tk.TclError)
    ui.label=lambda *a,**k:widget
    widget=SimpleNamespace(overrideredirect=noop,attributes=noop,geometry=noop,pack=noop,
                           update_idletasks=noop,destroy=noop,configure=noop)

    class Hotkeys(ui.Hotkeys):
        def __init__(self,callbacks):
            self.keys=callbacks
            self.closed=False
            self.pending=[]
            self.hwnd=self.atom=None

    class Runner(e.Runner):
        def pause(self,seconds): self.poll()
        def _scan(self,*args):
            hits=super()._scan(*args)
            if case==2: self.stop.set()
            return hits

    class Thread(threading.Thread):
        def start(self):
            workers.append(self)
            super().start()

    ui.Hotkeys=Hotkeys
    ui.Runner=Runner
    ui.threading=SimpleNamespace(Event=threading.Event,Thread=Thread)
    callbacks=[]
    workers=[]
    app=SimpleNamespace(state=lambda:"normal",withdraw=noop,deiconify=noop,lift=noop,
                        focus_force=noop,after=lambda ms,callback:callbacks.append(callback))
    marker=np.random.default_rng(42).integers(0,256,(48,112,3),dtype=np.uint8)
    frame=np.empty((height,width,3),dtype=np.uint8)
    def captured(self,area):
        x,y,w,h=area
        return frame[y:y+h,x:x+w].copy()
    lib.ScreenEngine._grab_screen=captured
    Image.fromarray(marker).save(e.template("target.png"))
    flow=ui.new_flow("Synthetic")
    flow["steps"]=[dict(kind="wait",title="Synthetic",image="target.png",score=.93,timeout=10)]
    live=weakref.WeakSet()

    def once():
        results=[]
        session=ui.Session(app,flow,probe=probe,countdown=0,
                           done=lambda code,result:results.append((code,result)))
        live.update((session,session.engine,session.hotkeys))
        worker=workers.pop()
        worker.join(15)
        if worker.is_alive(): raise RuntimeError("压测工作线程未退出。")
        while callbacks: callbacks.pop(0)()
        if len(results)!=1 or results[0][0]!=case:
            raise AssertionError((i,case,results))
        if case==0 and session.engine.pos!=(x,y,112,48):
            raise AssertionError((i,session.engine.pos))
        if case==1 and "多处" not in results[0][1]:
            raise AssertionError(results[0][1])

    print(json.dumps(dict(resolution=[width,height],units="MiB",start=memory())),flush=True)
    history=[]
    outcomes=[0,0,0]
    begin=time.monotonic()
    for i in range(1,rounds+1):
        case=1 if i%10==9 else 2 if i%10==0 else 0
        probe=i%2==0
        x,y=(i*79)%(width-264),(i*113)%(height-49)
        frame.fill(213)
        frame[y:y+48,x:x+112]=marker
        if case==1: frame[-48:,-112:]=marker
        once()
        outcomes[case]+=1
        sample=memory()
        history.append(sample["private"])
        if i%10==0 or i==rounds:
            print(json.dumps(dict(round=i,live=len(live),**sample)),flush=True)
    steady=history[10:]
    print(json.dumps(dict(elapsed_s=round(time.monotonic()-begin,2),results=outcomes,
                          private_range=[min(steady),max(steady)],
                          median_first20=round(statistics.median(steady[:20]),3),
                          median_last20=round(statistics.median(steady[-20:]),3))))

    # 单独检查大模板优化，放在压测统计之后，防止干扰内存样本。
    locator=lib.ScreenEngine()
    original=super(lib.ScreenEngine,locator)._score_map
    rng=np.random.default_rng(7)
    for contrast in (0,1,2,65,223):
        sample=rng.integers(0,contrast+1,(320,320,3),dtype=np.uint8)
        if contrast==1:
            sample[::2]=2
            sample[1::2]=0
        screen=np.pad(sample,((15,15),(13,13),(0,0)))
        if not np.array_equal(original(screen,sample),locator._score_map(screen,sample)):
            raise AssertionError("大模板得分图与原算法不一致。")
    print(json.dumps(dict(identical_large_template_checks=5)))


if __name__=="__main__":
    source=Path(__file__).resolve().parents[1]
    sys.path.insert(0,str(source))
    args=argparse.ArgumentParser()
    args.add_argument("--rounds",type=int,default=120)
    args.add_argument("--width",type=int,default=1920)
    args.add_argument("--height",type=int,default=1080)
    args.add_argument("--scratch",type=Path,default=source.parent/"build"/"release-1.2.2"/"stress")
    options=args.parse_args()
    if options.rounds<30 or options.width<320 or options.height<120:
        args.error("请使用至少 30 轮、320×120 或更大画面。")
    options.scratch.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=options.scratch) as folder:
        os.environ.update(QINGDIAN_DATA=folder,IMGCLICKFLOW_HOME=folder)
        try: run(options.rounds,options.width,options.height)
        finally: logging.shutdown()
