"""ImgClickFlow 2.0 识图和执行。使用物理像素，匹配前检查窗口，禁止模糊目标输入。"""
import ctypes as c, time, threading, re, io, struct, os, fnmatch
from ctypes import wintypes as W
from contextlib import ExitStack
from pathlib import Path
from uuid import UUID
import win32gui as G, win32process as WP, win32api, win32con as C
from PIL import ImageGrab, ImageStat
from storage import (HOME, VISUAL, KINDS, MIN_SCORE, TEXT_MODES, validate_text_step,
                     dates, template, block_pairs, check_pattern)

u=c.windll.user32
k=c.windll.kernel32
try: u.SetProcessDpiAwarenessContext(c.c_void_p(-4))
except Exception: pass
u.OpenInputDesktop.restype=W.HANDLE
u.CloseDesktop.argtypes=[W.HANDLE]
u.GetUserObjectInformationW.argtypes=[W.HANDLE,c.c_int,W.LPVOID,W.DWORD,c.POINTER(W.DWORD)]
k.OpenProcess.restype=W.HANDLE
k.QueryFullProcessImageNameW.argtypes=[W.HANDLE,W.DWORD,W.LPWSTR,c.POINTER(W.DWORD)]
k.CloseHandle.argtypes=[W.HANDLE]
DEMO="轻点流程 · 本地练习板"
ic=None

def _region_grabber(np,cv2):
    """从可见桌面截取物理坐标矩形，允许副屏负坐标。仅在首次识图时加载。"""
    user=c.WinDLL("user32")
    gdi=c.WinDLL("gdi32")
    def bind(fn,result,*args):
        fn.restype=result
        fn.argtypes=args
        return fn
    get_dc=bind(user.GetDC,W.HDC,W.HWND)
    release=bind(user.ReleaseDC,c.c_int,W.HWND,W.HDC)
    compatible=bind(gdi.CreateCompatibleDC,W.HDC,W.HDC)
    delete_dc=bind(gdi.DeleteDC,W.BOOL,W.HDC)
    create_dib=bind(gdi.CreateDIBSection,W.HBITMAP,W.HDC,W.LPVOID,W.UINT,
                    c.POINTER(W.LPVOID),W.HANDLE,W.DWORD)
    select=bind(gdi.SelectObject,W.HGDIOBJ,W.HDC,W.HGDIOBJ)
    delete=bind(gdi.DeleteObject,W.BOOL,W.HGDIOBJ)
    blit=bind(gdi.BitBlt,W.BOOL,W.HDC,c.c_int,c.c_int,c.c_int,c.c_int,
              W.HDC,c.c_int,c.c_int,W.DWORD)
    flush=bind(gdi.GdiFlush,W.BOOL)

    def capture(area):
        x,y,w,h=area
        # BITMAPINFOHEADER，负高度为自上而下。32 位像素不需要额外行填充。
        info=c.create_string_buffer(struct.pack("<IiiHHIIiiII",40,w,-h,1,32,0,0,0,0,0,0),44)
        pixels=W.LPVOID()
        src=dest=bitmap=old=None
        try:
            src=get_dc(None)
            if not src: raise OSError("GetDC")
            dest=compatible(src)
            if not dest: raise OSError("CreateCompatibleDC")
            bitmap=create_dib(src,info,0,c.byref(pixels),None,0)
            if not bitmap or not pixels.value: raise OSError("CreateDIBSection")
            old=select(dest,bitmap)
            if not old: raise OSError("SelectObject")
            if not blit(dest,0,0,w,h,src,x,y,C.SRCCOPY) or not flush():
                raise OSError("BitBlt")
            buf=(c.c_ubyte*(w*h*4)).from_address(pixels.value)
            bgra=np.frombuffer(buf,dtype=np.uint8).reshape(h,w,4)
            # 返回独立数组，临时位图在 finally 中释放。
            return cv2.cvtColor(bgra,cv2.COLOR_BGRA2RGB)
        finally:
            if old: select(dest,old)
            if dest: delete_dc(dest)
            if bitmap: delete(bitmap)
            if src: release(None,src)
    return capture

def load_ic():
    global ic
    if ic is not None: return ic
    # 2.0.0 在导入时即建目录。把日志隔离在用户目录，避免写入安装位置。
    import __main__
    from contextlib import redirect_stdout,redirect_stderr
    # 识图不需要 OpenBLAS 线程池，保留用户已有配置。
    os.environ.setdefault("OPENBLAS_NUM_THREADS","1")
    import numpy as np, cv2, win32clipboard, win32print
    prev=getattr(__main__,'__file__',None)
    __main__.__file__=str(HOME/"engine.py")
    try:
        with redirect_stdout(io.StringIO()),redirect_stderr(io.StringIO()):
            import imgclickflow as flow
            from imgclickflow import core
    finally:
        if prev is not None: __main__.__file__=prev
        else: del __main__.__file__
    flow.Config.auto_screenshot_on_error=False
    flow.Config.uto_screenshot_on_error=False
    flow.logger.disabled=True
    cv2.setNumThreads(2)
    capture=_region_grabber(np,cv2)
    class ScreenEngine(core._ImageEngine):
        best=None
        part_score=None

        def _score_map(self,screen_cmp,temp_cmp):
            # 大模板的 NumPy std() 会额外生成全尺寸 float64 数组。按原算法
            # 将所有颜色值一起统计，临界值和近纯色模板仍由上游选择匹配方法。
            if temp_cmp.nbytes>=256*1024 and temp_cmp.flags.c_contiguous:
                flat=temp_cmp.reshape(temp_cmp.shape[0],-1)
                deviation=cv2.meanStdDev(flat)[1][0,0]
                if deviation>flow.Config.degenerate_template_std+.01:
                    return cv2.matchTemplate(screen_cmp,temp_cmp,cv2.TM_CCOEFF_NORMED)
            return super()._score_map(screen_cmp,temp_cmp)

        def _peaks(self,result,threshold):
            # 复用本次得分图。没有候选时无需额外的整图膨胀和排序。
            score=cv2.minMaxLoc(result)[1]
            if self.best is None or score>self.best: self.best=score
            self.part_score=None
            if score<threshold: return (),(),()
            peaks=super()._peaks(result,threshold)
            # 上游按分数降序返回，去重保留第一项。只记标量，不保留得分图。
            if len(peaks[2]): self.part_score=float(peaks[2][0])
            return peaks

        def _load_template(self,tempname,template_dir=None):
            image=super()._load_template(tempname,template_dir)
            # 单次长流程也限制解码缓存。超大模板最多保留当前这一张。
            cache=self._tpl_cache
            if len(cache)>1 and (len(cache)>64 or sum(v[1].nbytes for v in cache.values())>8*1024**2):
                for key,(_,item) in tuple(cache.items()):
                    if item is not image: del cache[key]
            return image

        # Pillow 的 Windows 后端先取整个虚拟桌面再裁剪，仅作兼容回退。
        def _grab_screen(self,area_real=None):
            if area_real is not None:
                try: return capture(area_real)
                except OSError: pass
            return np.asarray(ImageGrab.grab(bbox=self._bbox(area_real),all_screens=True))
    flow.ScreenEngine=ScreenEngine
    ic=flow
    return flow

class Halt(Exception): pass
class Cancelled(Halt): pass
class WaitTimeout(Halt): pass
class _Rescan(Exception): pass
def guard(test,msg):
    if not test: raise Halt(msg)
def unlocked():
    desk=u.OpenInputDesktop(0,False,1)
    if not desk: return False
    try:
        buf=c.create_unicode_buffer(128)
        n=W.DWORD()
        return bool(u.GetUserObjectInformationW(desk,2,buf,c.sizeof(buf),c.byref(n))) and buf.value.lower()=='default'
    finally: u.CloseDesktop(desk)
def screen():
    return tuple(u.GetSystemMetrics(i) for i in (76,77,78,79))
def exe_of(hwnd):
    if not hwnd: return ""
    pid=WP.GetWindowThreadProcessId(hwnd)[1]
    proc=k.OpenProcess(0x1000,False,pid)
    if not proc: return ""
    try:
        buf=c.create_unicode_buffer(2048)
        size=W.DWORD(len(buf))
        if k.QueryFullProcessImageNameW(proc,0,buf,c.byref(size)): return Path(buf.value).name
    finally: k.CloseHandle(proc)
    return ""
def top_at(x,y):
    w=G.WindowFromPoint((int(x),int(y)))
    return G.GetAncestor(w,2) if w else None
def info_at(x,y):
    w=top_at(x,y)
    return dict(exe=exe_of(w),title=G.GetWindowText(w)[:120] if w else "",
                dpi=(u.GetDpiForWindow(w) or 96) if w else 96,
                window_rect=list(G.GetWindowRect(w)) if w else None)
def looks_like(w,step):
    if not w or not G.IsWindow(w) or not G.IsWindowVisible(w): return False
    title=step.get("title","").strip().casefold()
    exe=step.get("exe","").casefold()
    if title and title not in G.GetWindowText(w).casefold(): return False
    if exe and exe!=exe_of(w).casefold(): return False
    return bool(title or exe)
def find_windows(step):
    found=[]
    def cb(w,_):
        try:
            if looks_like(w,step):
                x,y,r,b=G.GetWindowRect(w)
                if G.IsIconic(w) or (r-x>=8 and b-y>=8): found.append(w)
        except Exception: pass
    G.EnumWindows(cb,None)
    return found
def foreground(w,go=True):
    if G.GetForegroundWindow()==w: return True
    if not go: return False
    if G.IsIconic(w): G.ShowWindow(w,C.SW_RESTORE)
    try: G.SetForegroundWindow(w)
    except Exception: pass
    if G.GetForegroundWindow()!=w: load_ic().core._force_foreground(w)
    return G.GetForegroundWindow()==w

def bounds(w,region=None):
    x,y,r,b=G.GetWindowRect(w)
    if region:
        dx,dy,width,height=region
        x+=dx
        y+=dy
        r,b=min(r,x+width),min(b,y+height)
    ox,oy,sw,sh=screen()
    return (max(x,ox),max(y,oy),min(r,ox+sw)-max(x,ox),min(b,oy+sh)-max(y,oy))
def textured(img): return max(ImageStat.Stat(img.convert("RGB")).stddev)>3
def parse_keys(text):
    special={'ctrl':17,'alt':18,'shift':16,'win':91,'enter':13,'tab':9,'backspace':8,
             'esc':27,'delete':46,'del':46,'space':32,'home':36,'end':35,'pageup':33,
             'pagedown':34,'left':37,'right':39,'down':40,'up':38,'insert':45,'spacebar':32}
    codes=[]
    for token in text.lower().split('+'):
        t=token.strip()
        if re.fullmatch('[a-z0-9]',t): v=ord(t.upper())
        elif re.fullmatch('f([1-9]|10)',t): v=111+int(t[1:])
        else: v=special.get(t)
        guard(v is not None,'可用 Ctrl+A、Enter、Tab、F1 至 F10 等，F11 暂停，F12 停止。')
        codes.append(v)
    guard(len(codes)<=4 and len(codes)==len(set(codes)) and all(i in (16,17,18,91) for i in codes[:-1]) and codes[-1] not in (16,17,18,91),'请输入类似 Ctrl+S、Enter 的按键组合。')
    guard(codes!=[0x77],"单独按 F8 已用于截图，请使用其他按键。")
    return codes

class KEY(c.Structure):
    _fields_=[("vk",W.WORD),("scan",W.WORD),("flags",W.DWORD),("time",W.DWORD),("extra",c.c_size_t)]
class DATA(c.Union):
    _fields_=[("key",KEY),("pad",c.c_byte*(32 if c.sizeof(c.c_void_p)==8 else 24))]
class INPUT(c.Structure):
    _fields_=[("type",W.DWORD),("u",DATA)]
def unicode_char(ch):
    b=ch.encode("utf-16-le")
    events=[]
    for i in range(0,len(b),2):
        code=int.from_bytes(b[i:i+2],'little')
        for f in (4,6): events.append(INPUT(1,DATA(key=KEY(0,code,f,0,0))))
    arr=(INPUT*len(events))(*events)
    guard(u.SendInput(len(events),arr,c.sizeof(INPUT))==len(events),'文字输入受阻，请检查窗口权限。')

# 仅在替换/清空时使用系统 UI Automation。直接调用 Windows 的稳定 COM 接口，
# 仅查控件属性和窗口归属，不读取输入内容或剪贴板。方法序号来自 UIAutomationClient.h。
def _uia(obj,slot,*args):
    table=c.cast(obj,c.POINTER(c.POINTER(W.LPVOID)))[0]
    result=W.ULONG if slot==2 else c.HRESULT  # IUnknown.Release 返回引用计数
    method=c.WINFUNCTYPE(result,W.LPVOID,*(type(a) for a in args))(table[slot])
    return method(obj,*args)

def _uia_int(obj,slot,*args):
    value=c.c_int()
    _uia(obj,slot,*args,c.pointer(value))
    return value.value

def _guid(text):
    return (c.c_byte*16).from_buffer_copy(UUID(text).bytes_le)

class _FocusedEditor:
    """短生命周期的控件引用。失败时不降级成对未知窗口发送删除键。"""
    def __init__(self,stack,anchor,pid):
        self.stack=stack
        ole=c.oledll.ole32
        ole.CoInitializeEx(None,0)
        stack.callback(c.windll.ole32.CoUninitialize)
        self.client=W.LPVOID()
        ole.CoCreateInstance(_guid("e22ad333-b25f-460c-83d0-0581107395c9"),None,1,
                             _guid("34723aff-0c9d-49d0-9896-7ab52df8cd8a"),c.byref(self.client))
        stack.callback(_uia,self.client,2)
        # IUIAutomation2：仅设置本次客户端，不让自动化接口把焦点抢回来。
        _uia(self.client,59,W.BOOL(False))
        _uia(self.client,61,W.DWORD(1500))  # ConnectionTimeout
        _uia(self.client,63,W.DWORD(1200))  # TransactionTimeout
        self.element=self._object(self.client,8)  # GetFocusedElement
        guard(_uia_int(self.element,21) in (50004,50030) and self.belongs_to(anchor,pid),
              "未识别到目标窗口内的编辑框，请先点击输入区域。")
        self.verify()
        # GetCurrentPatternAs 取得指定接口，不能将 IUnknown 直接当作模式接口。
        self.value=self._object(self.element,14,c.c_int(10002),
                                _guid("a94cd8b1-0844-4cd6-9d2d-640537ab39e9"),optional=True)
        if self.value:
            guard(not _uia_int(self.value,5),"输入框只读，已停止。")
        else:
            self.text=self._object(self.element,14,c.c_int(10014),
                                   _guid("32eba289-3583-42c9-9c59-3b6d9a1e9b6a"))
            self.document=self._object(self.text,7)  # DocumentRange
            # UIA_IsReadOnlyAttributeId，混合值或未公开的属性均不能视为可写。
            variant=(c.c_uint64*3)()
            try:
                _uia(self.document,9,c.c_int(40015),c.pointer(variant))
                guard((variant[0]&0xffff)==11 and (variant[1]&0xffff)==0,"无法确认输入框可写，已停止。")
            finally: c.windll.oleaut32.VariantClear(c.byref(variant))

    def _object(self,obj,slot,*args,optional=False):
        ref=W.LPVOID()
        _uia(obj,slot,*args,c.pointer(ref))
        if ref: self.stack.callback(_uia,ref,2)
        elif not optional: raise Halt("当前输入框不支持安全替换或清空。")
        return ref

    def belongs_to(self,anchor,pid):
        # Chromium 等跨进程编辑框可能没有自己的 HWND。沿 UIA 树找到最近的
        # 原生窗口，必须属于已激活的顶层窗口，不能仅凭应用名称或进程放行。
        item=self.element
        for depth in range(17):
            hwnd=W.HWND()
            _uia(item,36,c.pointer(hwnd))
            if hwnd.value:
                return G.IsWindow(hwnd.value) and G.GetAncestor(hwnd.value,2)==anchor
            if depth==16: break
            if depth==0:
                if _uia_int(item,20)==pid: return True
                walker=self._object(self.client,16)  # RawViewWalker
            item=self._object(walker,3,item,optional=True)
            if not item: break
        return False

    def verify(self):
        # CurrentHasKeyboardFocus、CurrentIsEnabled、CurrentIsPassword。
        guard(_uia_int(self.element,26) and _uia_int(self.element,28) and not _uia_int(self.element,35),
              "输入框焦点已改变，或该控件已禁用、受保护。")

    def set_value(self,text):
        # ValuePattern.SetValue 直接作用于确认过的控件，无需先删除旧值。
        alloc=c.windll.oleaut32.SysAllocString
        alloc.restype=W.LPVOID
        value=W.LPVOID(alloc(c.c_wchar_p(text)))
        guard(value.value,"无法准备输入内容。")
        try: _uia(self.value,3,value)
        finally: c.windll.oleaut32.SysFreeString(value)

    def select_all(self):
        # 富文本框可能只实现 TextPattern。只选择当前编辑框内的文本范围。
        _uia(self.document,16)

    def verify_selection(self):
        selection=self._object(self.text,5)
        guard(_uia_int(selection,3)==1,"无法确认选区，已停止。")
        selected=self._object(selection,4,c.c_int(0))
        guard(_uia_int(selected,4,self._object(self.text,7)),"选区已改变，已停止。")
        # 比较选区两端，空输入框不发退格键。
        return bool(_uia_int(selected,5,c.c_int(0),selected,c.c_int(1)))

_CLICK=("click","double","right")
_POINTER=(*_CLICK,"move")

def pointer_point(width,height,offset_x=0,offset_y=0):
    """以原图左上角为 (0,0)，允许落点在图片外、目标窗口内。"""
    return width//2+offset_x,height//2+offset_y

def _match_text(score,minimum,*,highest=False):
    requirement=f"最低 {minimum*100:g}%"
    if score is None: return "尚未完成匹配 · "+requirement
    # 未达到最低要求时，避免四舍五入后看似达标，尤其不能将近似值显示为 100%。
    shown=round(score*100,2)
    if score<minimum and shown>=minimum*100: shown=int(score*10000)/100
    if score<1: shown=min(shown,99.99)
    return f"{'最高' if highest else ''}匹配度 {shown:.2f}% · {requirement}"

def check_flow(steps,start=0):
    """只校验将执行的步骤；块必须完整，不能从块的中间启动。"""
    guard(steps,"先添加操作步骤。")
    guard(type(start) is int and 0<=start<len(steps),"请选择有效的起始步骤。")
    try: pairs=block_pairs(steps)
    except ValueError as e: raise Halt(str(e)) from e
    guard(not any(a<start<=b for a,b in pairs.items()),"请从重复或条件块的开头开始运行。")
    target=None
    outer=[]
    for i,s in enumerate(steps[start:],start+1):
        op=s["kind"]
        label=f"第 {i} 步"
        guard(op in KINDS,label+"操作无法识别。")
        if op in VISUAL or op=="download":
            count=s.get("retries",0)
            guard(type(count) is int and 0<=count<=3 and type(s.get("skip",False)) is bool,
                  label+"重试次数或跳过设置有误。")
        if op in VISUAL:
            guard(template(s["image"]).is_file(),label+"图片丢失，请重新截图。")
            guard(s.get("exe") or s.get("title","").strip(),label+"需要指定窗口。")
            guard(MIN_SCORE<=s['score']<=1 and .5<=s['timeout']<=600,
                  label+f"最低匹配度应为 {MIN_SCORE:.0%}–100%，超时应为 0.5–600 秒。")
            region=s.get("region")
            if region is not None:
                guard(isinstance(region,(list,tuple)) and len(region)==4
                      and all(type(n) is int and 0<=n<=65535 for n in region)
                      and min(region[2:])>0,label+"搜索区域有误。")
            if op in _POINTER:
                for key in ("offset_x","offset_y"):
                    n=s.get(key,0)
                    guard(type(n) is int and abs(n)<=16000,label+"偏移量超出范围。")
            if op=="gone":
                guard(type(s.get("require_seen",False)) is bool,label+"等待消失设置有误。")
        if op=="focus": guard(s["title"].strip(),label+"需要填写窗口标题。")
        if op in (*_CLICK,"focus","demo"): target=i
        if op in TEXT_MODES or op in ("keys","scroll"):
            guard(target is not None,label+"前请先激活或点击目标窗口，避免操作到其他窗口。")
            for block in outer:
                if block["before"]==target: block["uses_previous"]=True
            if op=="keys": parse_keys(s["value"])
            elif op in TEXT_MODES:
                try: validate_text_step(s)
                except ValueError as error: raise Halt(label+str(error)) from error
            else:
                n=s["lines"]
                guard(type(n) is int and 1<=abs(n)<=100,label+"请设置 1 至 100 格滚动。")
        if op=="delay": guard(.1<=s["seconds"]<=3600,label+"等待时间应在 0.1 至 3600 秒之间。")
        if op=="download":
            guard(Path(s["folder"]).is_absolute(),label+"请使用下载目录的完整路径。")
            try: check_pattern(s["pattern"])
            except ValueError as e: raise Halt(label+str(e)) from e
            guard(1<=s["stable"]<=60 and s["stable"]<s["timeout"]<=3600,
                  label+"稳定时间应为 1–60 秒，且小于超时时间（最多 3600 秒）。")
        if op=="repeat":
            guard(type(s["count"]) is int and 2<=s["count"]<=999,label+"重复次数应为 2–999。")
        if op in ("repeat","if_image"):
            outer.append(dict(before=target,loop=op=="repeat" or s.get("limit",1)>1,uses_previous=False))
        elif op=="end":
            # 条件可能未进入，循环不同轮次的目标也可能不同。
            block=outer.pop()
            if block["before"]!=target:
                guard(not block["loop"] or not block["uses_previous"],
                      label+"所在循环会改变输入目标，请在每轮输入或滚动前重新激活或点击目标。")
                target=None
    return pairs

def _strips(area,tw,th):
    """大窗口按候选左上角拆分；相邻分片重叠模板高度减一，跨边界不漏图。"""
    x,y,w,h=area
    guard(w>=tw and h>=th,"搜索区域比截图小，请放大窗口或修改搜索范围。")
    rows=h-th+1
    stride=rows if w*h<=1024**2 else max(64,th//2,786432//w-th+1)
    for offset in range(0,rows,stride):
        yield (x,y+offset,w,min(h-offset,stride+th-1))

_TEMP_EXT=(".tmp",".temp",".crdownload",".part",".partial",".download",".opdownload",".filepart")

class Runner:
    def __init__(self,stop,say,demo=None,probe=False,paused=None,step_mode=False):
        self.stop=stop
        self.say=say
        self.demo=demo
        self.probe=probe
        self.paused=paused if paused is not None else threading.Event()
        self.step_mode=step_mode
        self.current=-1
        self._paused_time=0.0
        self._revision=0
        self.anchor=0
        self.locator=None
        self.pos=None
        self.probe_point=None
        self.probe_result=""
        self.match_score=None
        self._downloads={}

    def close(self):
        """会话结束即断开回调和运行数据，保留界面需要的步骤号和定位结果。"""
        self.locator=None
        self._downloads.clear()
        self.anchor=self.pid=0
        self.caption=""
        self.say=self.demo=None

    def now(self):
        return time.monotonic()-self._paused_time

    def _alive(self):
        if self.stop.is_set() or u.GetAsyncKeyState(0x7B)&0x8000:
            self.stop.set()
            raise Cancelled("已停止")
        guard(unlocked(),"桌面已锁定或当前桌面不可用，停止操作。")

    def poll(self):
        self._alive()
        if not self.paused.is_set(): return
        begin=time.monotonic()
        window=G.GetForegroundWindow()
        while self.paused.is_set():
            self.stop.wait(.06)
            self._alive()
        self._paused_time+=time.monotonic()-begin
        self._revision+=1
        guard(G.GetForegroundWindow()==window,"暂停期间目标窗口已改变，已停止。")

    def pause(self,seconds):
        end=self.now()+seconds
        while True:
            self.poll()
            left=end-self.now()
            if left<=0: return
            self.stop.wait(min(.06,left))

    def set_anchor(self,h):
        self.anchor=h
        self.pid=WP.GetWindowThreadProcessId(h)[1]
        self.caption=G.GetWindowText(h)

    def check_anchor(self,typing=False):
        self.poll()
        guard(self.anchor and G.GetForegroundWindow()==self.anchor
              and WP.GetWindowThreadProcessId(self.anchor)[1]==self.pid
              and (typing or G.GetWindowText(self.anchor)==self.caption),
              "输入目标已改变。请在该步之前重新激活或点击目标窗口。")

    def shortcut(self,codes):
        # 在完整组合键之间暂停，不能让 Ctrl、Alt 等一直保持按下。
        self.check_anchor()
        held=[]
        try:
            for key in codes:
                self._alive()
                guard(G.GetForegroundWindow()==self.anchor,"快捷键目标已改变，已停止。")
                win32api.keybd_event(key,0,0,0)
                held.append(key)
                self.stop.wait(.025)
        finally:
            for key in reversed(held): win32api.keybd_event(key,0,C.KEYEVENTF_KEYUP,0)

    def _replace_text(self,value):
        guard("\0" not in value,"替换文字不能包含空字符。")
        try: value.encode("utf-16-le")
        except UnicodeError as error: raise Halt("替换文字包含无效字符。") from error
        revision=self._revision

        def confirm(typing=False):
            self._alive()
            guard(not self.paused.is_set(),"清空或替换过程中已暂停，请确认内容后重新运行。")
            editor.verify()
            self.check_anchor(typing)
            guard(revision==self._revision and not self.paused.is_set(),
                  "暂停后无法确认原输入框，已停止。")
            if not editor.value:
                guard(not any(u.GetAsyncKeyState(vk)&0x8000 for vk in (16,17,18,91,92)),
                      "有辅助按键未松开，已停止。")

        try:
            with ExitStack() as stack:
                editor=_FocusedEditor(stack,self.anchor,self.pid)
                confirm()
                if editor.value:
                    editor.set_value(value)
                    return
                # 不在富文本回退路径发送可能提交表单、切换控件的 Enter 或 Tab。
                guard(not any(ch in value for ch in "\r\n\t"),"当前输入框无法安全替换多行或带制表符的文字。")
                editor.select_all()
                self.stop.wait(.05)
                confirm()
                nonempty=editor.verify_selection()
                confirm()
                if value:
                    # 首字符直接覆盖已确认的选区，避免先删除再输入中途失败。
                    for i,ch in enumerate(value):
                        if i: confirm(typing=True)
                        unicode_char(ch)
                        self.stop.wait(.006)
                elif nonempty:
                    events=(INPUT*2)(*(INPUT(1,DATA(key=KEY(8,0,f,0,0))) for f in (0,C.KEYEVENTF_KEYUP)))
                    sent=u.SendInput(2,events,c.sizeof(INPUT))
                    if sent==1: u.SendInput(1,c.byref(events[1]),c.sizeof(INPUT))
                    guard(sent==2,"清空输入受阻，请检查窗口权限。")
        except OSError as error:
            raise Halt("无法确认或更新当前编辑框，请先点击可编辑的输入区域。") from error

    def _scan(self,path,area,threshold,checkpoint):
        locator=self.locator
        th,tw=locator._load_template(path).shape[:2]
        best=None
        self.match_score=None
        ambiguous=None
        for part in _strips(area,tw,th):
            checkpoint()
            hits=locator.find_all(path,timeout=0,area_real=part,threshold=threshold)
            checkpoint()
            if not hits: continue
            # 分片接缝处可能出现同一按钮的相邻峰。坐标与分数必须取自同一峰。
            hit=hits[0]
            if len(hits)>1: ambiguous=hits[:2]
            elif best is not None and max(abs(a-b) for a,b in zip(hit,best))>locator.dedup_radius:
                ambiguous=[best,hit]
            if ambiguous and not self.probe: return ambiguous
            if best is None or locator.part_score>self.match_score:
                best=hit
                self.match_score=locator.part_score
        return ambiguous or ([best] if best is not None else [])

    def locate(self,s):
        engine=load_ic()
        if self.locator is None: self.locator=engine.ScreenEngine()
        path=str(template(s["image"]))
        end=self.now()+float(s["timeout"])
        op=s["kind"]
        gone=op=="gone" and not self.probe
        region=s.get("region")
        self.locator.best=None
        self.pos=None
        self.probe_point=None
        self.probe_result=""
        active=0
        misses=0
        seen=False
        interval=.25
        revision=self._revision
        dpi=0
        found=[]
        moved=False

        def scaling():
            original=s.get("dpi")
            if original and dpi and original!=dpi:
                return f" · 缩放 {original/96:.0%} → {dpi/96:.0%}"
            return ""

        def diagnosis():
            return _match_text(self.locator.best,s["score"],highest=True)+scaling()

        def checkpoint():
            self.poll()
            if self.now()>=end:
                if not found: raise Halt("未找到目标窗口，请打开原程序并检查标题关键词。")
                if moved: raise Halt("已移动鼠标，点击前超时，已停止。")
                if active:
                    guard(G.GetForegroundWindow()==active and looks_like(active,s),
                          "等待期间目标已改变，已停止。")
                if gone:
                    msg="等待超时，未见图片出现" if s.get("require_seen") and not seen else "未确认图片消失"
                else: msg="图片匹配超时"
                raise WaitTimeout(f"{msg}。{diagnosis()}。")
            if self._revision!=revision: raise _Rescan()

        while True:
            try:
                self.poll()
                if revision!=self._revision:
                    revision=self._revision
                    misses=0
                checkpoint()
                found=find_windows(s)
                guard(len(found)<=1,"匹配到多个窗口。请把标题关键词写得更具体。")
                if found:
                    w=found[0]
                    if not active:
                        checkpoint()
                        if G.IsIconic(w) or not foreground(w,False):
                            guard(foreground(w),"无法激活目标窗口，请先切到目标程序。")
                            self.pause(min(.3,end-self.now()))
                        active=w
                    guard(w==active and G.GetForegroundWindow()==w,"目标窗口已改变，已停止执行。")
                    dpi=u.GetDpiForWindow(w) or 96
                    rect=G.GetWindowRect(w)
                    area=bounds(w,region)
                    guard(area[2]>0 and area[3]>0 and not G.IsIconic(w),
                          "目标或搜索区域不可见，请还原窗口并检查区域。")
                    hits=self._scan(path,area,s["score"],checkpoint)
                    guard(G.GetForegroundWindow()==w and looks_like(w,s) and G.GetWindowRect(w)==rect,
                          "匹配期间目标窗口已改变，请重试。")
                    checkpoint()
                    if gone:
                        seen=seen or bool(hits)
                        if not seen and not hits and s.get("dpi") and dpi!=s["dpi"]:
                            raise Halt("无法确认图片已消失。"+diagnosis()+"。")
                        misses=0 if hits else misses+1
                        if misses>=2 and (seen or not s.get("require_seen")): return True
                    elif hits:
                        if len(hits)>1:
                            details=_match_text(self.match_score,s["score"],highest=True)+"。" if self.probe else ""
                            raise Halt(details+"找到多处相似图案，请提高匹配度、缩小范围或重截。")
                        left,top=hits[0]
                        tw,th=self.locator.tempsize
                        rx,ry=pointer_point(tw,th)
                        cx,cy=left+rx,top+ry
                        if op in _POINTER:
                            rx,ry=pointer_point(tw,th,s.get("offset_x",0),s.get("offset_y",0))
                        px,py=left+rx,top+ry
                        summary=""
                        if self.probe:
                            summary=_match_text(self.match_score,s["score"])
                            if op in _POINTER:
                                zone="截图内" if 0<=rx<tw and 0<=ry<th else "截图外"
                                summary+=f" · {zone}落点 ({rx}, {ry})"
                            summary+=" · 未点击"+scaling()
                        x,y,width,height=bounds(w)
                        details=summary+"。" if summary else ""
                        guard(x<=px<x+width and y<=py<y+height,details+"偏移后的目标在窗口之外，已停止。")
                        guard(top_at(cx,cy)==w and top_at(px,py)==w,details+"目标或偏移位置被遮挡，已停止。")
                        self.pos=(left,top,tw,th)
                        if self.probe or op in ("wait","if_image"):
                            checkpoint()
                            if self.probe:
                                self.probe_result=summary
                                if op in _POINTER: self.probe_point=(px,py)
                            return True
                        # 唯一匹配后重新采集按钮。暂停恢复后抛弃旧位置，重新搜索。
                        checkpoint()
                        again=self.locator.find_all(path,timeout=0,area_real=self.pos,threshold=s["score"])
                        checkpoint()
                        if again:
                            guard(G.GetForegroundWindow()==w and looks_like(w,s) and G.GetWindowRect(w)==rect
                                  and top_at(cx,cy)==w and top_at(px,py)==w,"目标已移动或被遮挡。")
                            checkpoint()
                            engine.mouse_moveto(px,py)
                            moved=True
                            if op=="move": return True
                            self.pause(min(.055,end-self.now()))
                            checkpoint()
                            guard(G.GetCursorPos()==(px,py) and top_at(px,py)==w and top_at(cx,cy)==w
                                  and G.GetForegroundWindow()==w and looks_like(w,s) and G.GetWindowRect(w)==rect,
                                  "鼠标或窗口已移动，请重试。")
                            checkpoint()
                            if op=="right": engine.mouse_right_click()
                            else: engine.mouse_left_click(k=2 if op=="double" else 1)
                            self.set_anchor(w)
                            return True
                else:
                    guard(not active,"目标窗口已关闭或标题已改变，已停止。")
                checkpoint()
                self.pause(min(interval,end-self.now()))
                interval=min(.8,interval*1.25)
            except _Rescan:
                continue

    def download(self,s):
        end=self.now()+s["timeout"]
        folder=Path(s["folder"])
        # 仅 * 和 ? 是通配符，报表名里的方括号按原文字匹配。
        pattern=s["pattern"].casefold().replace("[","[[]")
        pending={}

        def checkpoint():
            self.poll()
            if self.now()>=end: raise WaitTimeout("等待下载超时，未发现新的稳定文件。")

        while True:
            checkpoint()
            current={}
            try:
                with os.scandir(folder) as files:
                    for i,file in enumerate(files):
                        if i%64==0: checkpoint()
                        name=file.name.casefold()
                        if name.startswith(("~$",".")) or name.endswith(_TEMP_EXT): continue
                        if not fnmatch.fnmatchcase(name,pattern): continue
                        try:
                            if not file.is_file(follow_symlinks=False): continue
                            stat=file.stat(follow_symlinks=False)
                        except FileNotFoundError: continue
                        birth=getattr(stat,"st_birthtime_ns",0)
                        if stat.st_size<=0 or max(birth,stat.st_mtime_ns)<self.started_ns: continue
                        key=os.path.normcase(file.path)
                        version=(stat.st_size,stat.st_mtime_ns,birth)
                        if self._downloads.get(key)==version: continue
                        previous=pending.get(key)
                        since=previous[1] if previous and previous[0]==version else self.now()
                        current[key]=(version,since)
                        if self.now()-since>=s["stable"]:
                            checkpoint()
                            self._downloads[key]=version
                            self.say(f"下载已稳定，{stat.st_size:,} 字节")
                            return True
            except OSError as e:
                raise Halt("无法读取下载文件夹，请检查路径和权限。") from e
            pending=current
            self.pause(min(.5,s["stable"]/3,end-self.now()))

    def _wait_step(self,s):
        retries=s.get("retries",0) if not self.probe else 0
        for attempt in range(retries+1):
            self.poll()
            try:
                return self.download(s) if s["kind"]=="download" else self.locate(s)
            except WaitTimeout as e:
                if attempt<retries:
                    self.say(f"超时，重试 {attempt+1}/{retries}")
                    continue
                if not self.probe and (s["kind"]=="if_image" or s.get("skip")):
                    if s["kind"] in _CLICK: self.anchor=0
                    self.say("已跳过 · "+str(e))
                    return False
                raise

    def _act(self,s):
        op=s["kind"]
        if op in VISUAL or op=="download":
            return self._wait_step(s)
        if op=="demo":
            guard(self.demo is not None,"请先打开练习板。")
            self.demo()
            self.pause(.38)
            wins=find_windows({"title":DEMO})
            guard(len(wins)==1 and foreground(wins[0]),"请只保留一个练习板。")
            self.set_anchor(wins[0])
        elif op=="delay": self.pause(float(s["seconds"]))
        elif op=="focus":
            wins=find_windows(s)
            guard(len(wins)==1,"未能唯一识别窗口，请检查标题关键词和窗口数量。")
            self.poll()
            guard(foreground(wins[0]),"无法激活该窗口。")
            self.set_anchor(wins[0])
        elif op in TEXT_MODES:
            try: mode=validate_text_step(s)
            except ValueError as error: raise Halt(str(error)) from error
            self.check_anchor()
            value="" if mode=="clear" else dates(s["value"])
            if mode=="append":
                for ch in value:
                    self.check_anchor(typing=True)
                    if ch=="\n": self.shortcut([13])
                    elif ch=="\t": self.shortcut([9])
                    elif ch!="\r": unicode_char(ch)
                    self.stop.wait(.006)
            else:
                self._replace_text(value)
            self.check_anchor(typing=True)
            self.caption=G.GetWindowText(self.anchor)
        elif op=="keys": self.shortcut(parse_keys(s["value"]))
        elif op=="scroll":
            self.check_anchor()
            guard(top_at(*G.GetCursorPos())==self.anchor,"鼠标未在目标窗口内，请先移到或点击目标。")
            win32api.mouse_event(C.MOUSEEVENTF_WHEEL,0,0,120*s["lines"],0)
        return True

    def execute(self,steps,countdown=3,start=0):
        if self.probe:
            guard(len(steps)==1 and start==0 and steps[0]["kind"] in VISUAL,"定位测试仅支持单个图片步骤。")
        pairs=check_flow(steps,start)
        self.poll()
        if any(s["kind"] in VISUAL for s in steps[start:]): load_ic()
        for i in range(countdown,0,-1):
            self.say(f"{i} 秒后开始，按 F12 可停止")
            self.pause(1)
        self.started_ns=time.time_ns()
        self._downloads.clear()
        self.anchor=0
        index=start
        remaining={}
        previous=False
        while index<len(steps):
            s=steps[index]
            op=s["kind"]
            if op=="repeat":
                remaining[index]=s["count"]
                index+=1
                continue
            if op=="end":
                begin=pairs[index]
                if begin in remaining:
                    remaining[begin]-=1
                    if remaining[begin]:
                        index=begin if steps[begin]["kind"]=="if_image" else begin+1
                        continue
                    del remaining[begin]
                index+=1
                continue
            if previous and self.step_mode: self.paused.set()
            self.poll()
            self.current=index
            if op=="if_image" and s.get("limit",1)>1:
                remaining.setdefault(index,s["limit"])
            progress=""
            if remaining:
                loop=next(reversed(remaining))
                count=steps[loop].get("count") if steps[loop]["kind"]=="repeat" else steps[loop]["limit"]
                progress=f"  ·  第 {count-remaining[loop]+1}/{count} 轮"
            self.say(f"{index+1}/{len(steps)}　{KINDS[op]}"+progress)
            result=self._act(s)
            previous=True
            if op=="if_image" and not result:
                remaining.pop(index,None)
                index=pairs[index]+1
            else:index+=1
            self.pause(.20)

