"""轻点流程 · 用户数据、Windows 单用户定时任务与运行记录。"""
import os, json, sys, uuid, re, datetime as dt, subprocess, time, hashlib
from pathlib import Path
import win32api, win32security, win32con, win32event, winerror, pywintypes
import copy

# 升级沿用 1.1 的用户目录和任务标识。
HOME = Path(os.environ.get("QINGDIAN_DATA") or Path(os.environ["LOCALAPPDATA"])/"QingDianFlow11")
FLOWS, IMAGES, LOGS = (HOME/x for x in ("flows","images","logs"))
for folder in (FLOWS, IMAGES, LOGS):
    folder.mkdir(exist_ok=True, parents=True)
APP = "轻点流程"
VERSION = "1.2.2"
MIN_SCORE = .50
DEFAULT_SCORE = .93
DAYS = "一二三四五六日"
KINDS = {"click":"单击图片","double":"双击图片","right":"右键图片","move":"移到图片","wait":"等待图片出现","gone":"等待图片消失",
         "delay":"等待时长","type":"输入文字","keys":"按键组合","focus":"激活窗口","demo":"打开练习窗口"}
KINDS.update(if_image="如果图片出现", repeat="循环执行", end="结束", download="等待下载完成",scroll="滚动鼠标")
# 清空操作使用独立类型，旧程序会拒绝未知类型，避免把替换当成追加。
TEXT_MODES = {"type":"append", "replace_text":"replace", "clear_text":"clear"}
KINDS.update(replace_text="清空后输入", clear_text="仅清空")
VISUAL = ("click","double","right","move","wait","gone","if_image")
BLOCKS = ("if_image","repeat")
def block_pairs(steps):
    """返回展开前的首尾索引，避免展开大循环占用内存。"""
    pairs,stack={},[]
    total=0
    for i,step in enumerate(steps):
        op=step['kind']
        if op in BLOCKS:
            if len(stack)>=5: raise ValueError("最多嵌套 5 层条件或循环。")
            count=step.get("count") if op=="repeat" else step.get("limit",1)
            minimum=2 if op=="repeat" else 1
            if type(count) is not int or not minimum<=count<=999:
                raise ValueError(f"第 {i+1} 步执行次数应为 {minimum} 至 999。")
            stack.append((i,total,count))
            total=0
        elif op=='end':
            if not stack: raise ValueError(f"第 {i+1} 步找不到对应的条件或循环。")
            start,before,count=stack.pop()
            pairs[start]=i
            pairs[i]=start
            total=before+count*(total+1)+(count if steps[start]["kind"]=="if_image" else 1)
        else: total+=1
        if total>10000: raise ValueError("循环展开后超过 10000 步，请减少次数或拆分流程。")
    if stack: raise ValueError(f"第 {stack[-1][0]+1} 步缺少结束标记。")
    return pairs
def check_pattern(pattern):
    if (not isinstance(pattern,str) or not 1<=len(pattern)<=160 or not pattern.strip()
        or pattern in ('.','..') or re.search(r'[\\/:<>|"\x00-\x1f]',pattern)):
        raise ValueError('请填写文件名或 *.xlsx 这样的匹配规则，不能含路径。')
    return pattern
MODES = ["仅一次","每天","每周","每月"]
def new_id(): return uuid.uuid4().hex
def checkid(key):
    if not re.fullmatch("[a-f0-9]{32}",key): raise ValueError("无效的流程标识")
    return key
def defaults():
    return dict(enabled=False,mode="每周",at="09:00",days=[0],date=str(dt.date.today()+dt.timedelta(days=1)),day=1)
def new_flow(name):
    return dict(id=new_id(),name=name,steps=[],schedule=defaults(),created=time.time())
def atomic(path,obj):
    tmp=path.with_suffix("."+new_id()+".tmp")
    try:
        with tmp.open("w",encoding="utf-8") as out:
            json.dump(obj,out,ensure_ascii=False,indent=2)
            out.flush()
            os.fsync(out.fileno())
        os.replace(tmp,path)
    finally: tmp.unlink(missing_ok=True)
def pending_schedule(flow):
    s=flow["schedule"]
    return s.get("enabled") and s.get("approved")!=flow["steps"]
def scheduled_copy(flow):
    s=flow["schedule"]
    if not s.get("enabled") or not s.get("approved"):
        raise ValueError("未找到已确认的定时版本，请重新保存定时。")
    return dict(flow,steps=s["approved"])

def validate_text_step(step):
    mode=TEXT_MODES.get(step.get("kind"))
    if mode is None or "mode" in step:
        raise ValueError("输入方式无效。")
    if mode=="clear":
        if "value" in step: raise ValueError("仅清空步骤不能包含输入内容。")
    else:
        text=step.get("value")
        if not isinstance(text,str) or not 1<=len(text)<=2000 or not text.strip("\r"):
            raise ValueError("请填写 1 至 2000 字。")
        if mode=="replace" and not text.strip("\r\n\t"):
            raise ValueError("请输入替换文字。如需删除全部内容，请选择「仅清空」。")
    return mode

def validate_steps(steps):
    if not isinstance(steps,list) or len(steps)>10000: raise ValueError("步骤数量或格式异常。")
    for i,st in enumerate(steps,1):
        if not isinstance(st,dict) or st.get('kind') not in KINDS or not isinstance(st.get('name',''),str):
            raise ValueError(f"第 {i} 步格式有误。")
        op=st['kind']
        if op in VISUAL or op=='download':
            if type(st.get("retries",0)) is not int or not 0<=st.get("retries",0)<=3 or type(st.get("skip",False)) is not bool:
                raise ValueError(f"第 {i} 步重试参数有误。")
        if op in VISUAL:
            region=st.get("region")
            if region is not None and not (isinstance(region,list) and len(region)==4 and all(type(v) is int and 0<=v<=65535 for v in region) and min(region[2:])>0):
                raise ValueError(f"第 {i} 步查找范围异常。")
            if any(type(st.get(k,0)) is not int or abs(st.get(k,0))>16000 for k in ('offset_x','offset_y')):
                raise ValueError(f"第 {i} 步偏移量有误。")
            if type(st.get('require_seen',False)) is not bool or type(st.get('dpi',96)) is not int:raise ValueError("截图参数无效。")
            if not valid_image_name(st.get("image")) or not (MIN_SCORE<=st['score']<=1 and .5<=st['timeout']<=600):
                raise ValueError(f"第 {i} 步图片参数异常。")
            if not all(isinstance(st.get(k,""),str) for k in ("exe","title")): raise ValueError('窗口名称无效。')
        if op in TEXT_MODES:
            try: validate_text_step(st)
            except ValueError as e: raise ValueError(f"第 {i} 步：{e}") from e
        if op in ('keys','focus') and not isinstance(st.get("title" if op=="focus" else "value"),str): raise ValueError("步骤参数缺失。")
        if op=='delay' and not .1<=st['seconds']<=3600: raise ValueError("等待时间无效。")
        if op=='download':
            check_pattern(st['pattern'])
            if not isinstance(st.get('folder'),str) or not 1<=st['stable']<=60 or not st['stable']<st['timeout']<=3600: raise ValueError("下载参数有误。")
        if op=='scroll' and (type(st.get('lines')) is not int or not 1<=abs(st['lines'])<=100): raise ValueError("滚轮步数无效。")
    return block_pairs(steps)
def save(flow):
    atomic(FLOWS/(checkid(flow["id"])+".json"),flow)
def load(key):
    f=json.loads((FLOWS/(checkid(key)+".json")).read_text(encoding="utf-8"))
    if f["id"]!=key or not isinstance(f["name"],str) or not isinstance(f.get("created",0),(int,float)): raise ValueError("记录格式异常")
    validate_steps(f["steps"])
    s=f['schedule']
    if type(s['enabled']) is not bool or s['mode'] not in MODES or not isinstance(s['at'],str): raise ValueError("定时设置异常。")
    if s["enabled"]:
        checkid(s['ticket'])
        schedule_text(s)
        next_time(s)
        if "approved" in s: validate_steps(s["approved"])
    return f
def valid_image_name(name):
    return isinstance(name,str) and bool(re.fullmatch(r"[a-z0-9_-]{1,80}\.png",name))
def template(name):
    if not valid_image_name(name): raise ValueError("截图名称无效")
    p=IMAGES/name
    if p.resolve().parent!=IMAGES.resolve(): raise ValueError("截图路径无效")
    return p
def log_writer(name):
    """运行、界面和启动记录分别只留当前文件与上一份。"""
    if name not in ("interface","startup"): checkid(name)
    p=LOGS/(name+".log")
    if p.exists() and p.stat().st_size>512000:
        try: os.replace(p,p.with_suffix(".prev.log"))
        except OSError: pass
    return p.open("a",encoding="utf-8")
def log(key,line):
    with log_writer(checkid(key)) as out:
        out.write(dt.datetime.now().strftime("%m-%d %H:%M:%S")+"   "+line.replace("\n"," ")[:300]+"\n")
def log_stamp(key):
    try:
        st=(LOGS/(checkid(key)+".log")).stat()
        return st.st_mtime_ns,st.st_size
    except OSError: return None
def recent(key,n=160):
    if n<=0: return []
    try:
        with (LOGS/(checkid(key)+".log")).open("rb") as f:
            end=f.seek(0,2)
            size=min(end,4096)
            while True:
                f.seek(end-size)
                data=f.read(size)
                if size==end or data.count(b"\n")>n: break
                size=min(end,size*2)
        return data.decode("utf-8",errors="replace").splitlines()[-n:]
    except OSError: return []
def schedule_text(s,off=True):
    if off and not s["enabled"]: return "未定时"
    mode=s["mode"]
    if mode=="每周": a="每周"+"、".join(DAYS[i] for i in s["days"])
    elif mode=="每月": a=f"每月 {s['day']} 日"
    elif mode=="每天": a=mode
    else: a=s["date"]
    return a+"  "+s["at"]
def next_time(s,now=None):
    now=now or dt.datetime.now()
    t=dt.datetime.strptime(s['at'],"%H:%M").time()
    if s["mode"]=="仅一次":
        stamp=dt.datetime.combine(dt.date.fromisoformat(s["date"]),t)
        return stamp if stamp>now else None
    for j in range(63):
        d=now.date()+dt.timedelta(days=j)
        if s["mode"]=="每周" and d.weekday() not in s["days"]: continue
        if s["mode"]=="每月" and d.day!=int(s["day"]): continue
        stamp=dt.datetime.combine(d,t)
        if stamp>now: return stamp
    return None
def account():
    token=win32security.OpenProcessToken(win32api.GetCurrentProcess(),win32con.TOKEN_QUERY)
    return win32security.ConvertSidToStringSid(win32security.GetTokenInformation(token,win32security.TokenUser)[0])
def job_name(key):
    user=hashlib.sha256(account().encode()).hexdigest()[:8]
    return "QingDian11_"+user+"_"+checkid(key)
def open_scheduler():
    import win32com.client
    svc=win32com.client.dynamic.Dispatch("Schedule.Service")
    svc.Connect()
    return svc
def task_object(svc,key):
    try: return svc.GetFolder("\\").GetTask(job_name(key))
    except pywintypes.com_error as e:
        codes=[e.hresult]+([e.excepinfo[5]] if e.excepinfo else [])
        if any(v in (-2147024894,-2147024893) for v in codes): return None
        raise
def cancel_job(key):
    svc=open_scheduler()
    if task_object(svc,key) is not None: svc.GetFolder("\\").DeleteTask(job_name(key),0)
def register(f):
    key=f['id']
    s=f['schedule']
    if not s['enabled']:
        cancel_job(key)
        return
    start=next_time(s)
    if not start: raise ValueError("没有未来的运行时间，请检查日期和星期。")
    svc=open_scheduler()
    job=svc.NewTask(0)
    job.RegistrationInfo.Description=APP+" · "+f["name"]+"（仅在当前用户已登录时执行）"
    sid=account()
    job.Principal.UserId=sid
    job.Principal.LogonType=3
    job.Principal.RunLevel=0
    opts=job.Settings
    opts.Enabled=True
    opts.StartWhenAvailable=False
    opts.DisallowStartIfOnBatteries=False
    opts.StopIfGoingOnBatteries=False
    opts.MultipleInstances=2
    opts.ExecutionTimeLimit="PT2H"
    opts.AllowDemandStart=True
    kind=s['mode']
    trigger=job.Triggers.Create({"仅一次":1,"每天":2,"每周":3,"每月":4}[kind])
    trigger.StartBoundary=start.isoformat(timespec='seconds')
    trigger.Enabled=True
    if kind=='每周':
        trigger.WeeksInterval=1
        trigger.DaysOfWeek=sum(1<<((x+1)%7) for x in set(s['days']))
    if kind=='每天': trigger.DaysInterval=1
    if kind=='每月':
        trigger.MonthsOfYear=4095
        trigger.DaysOfMonth=1<<(int(s['day'])-1)
    action=job.Actions.Create(0)
    if getattr(sys,'frozen',False):
        exe=Path(sys.executable)
        args=[]
    else:
        exe=Path(sys.executable).with_name("pythonw.exe")
        args=[str(Path(__file__).with_name("main.py").resolve())]
    action.Path=str(exe)
    action.WorkingDirectory=str(exe.parent)
    action.Arguments=subprocess.list2cmdline(args+['--scheduled',key,s['ticket']])
    result=svc.GetFolder("\\").RegisterTaskDefinition(job_name(key),job,6,None,None,3)
    if not result.Enabled: raise RuntimeError("Windows 没有启用这个任务。")
    return result
def change_schedule(f,s):
    # 调度器和流程文件使用同一版本号。旧触发器在文件更新后不会误跑。
    base=defaults()
    cfg={k:s.get(k,v) for k,v in base.items()}
    if cfg['enabled']:
        cfg.update(ticket=new_id(),approved=copy.deepcopy(f['steps']))
    candidate=dict(f,schedule=cfg)
    register(candidate)
    try: save(candidate)
    except Exception:
        register(f)
        raise
    f['schedule']=cfg
def mutex(tag):
    h=win32event.CreateMutex(None,False,"Local\\QingDian_"+tag)
    if win32api.GetLastError()==winerror.ERROR_ALREADY_EXISTS:
        win32api.CloseHandle(h)
        return None
    return h
def dates(text,now=None):
    d=now or dt.date.today()
    last=d-dt.timedelta(days=(d.weekday()+1)%7+1)
    first=d.replace(day=1)
    previous=first-dt.timedelta(days=1)
    parts={"今天":d,"昨天":d-dt.timedelta(days=1),"上周日":last-dt.timedelta(days=6),"上周六":last,
           "本月第一天":first,"上月第一天":previous.replace(day=1),"上月最后一天":previous,"近7天起":d-dt.timedelta(days=6)}
    def replace_date(match):
        day=parts.get(match[1])
        if not day:return match[0]
        mask=match[2] or "YYYY-MM-DD"
        return mask.replace("YYYY",str(day.year).zfill(4)).replace("MM",str(day.month).zfill(2)).replace("DD",str(day.day).zfill(2))
    return re.sub(r"\{([^{}:]{1,12})(?::([YMD年月日 /.-]{1,20}))?\}",replace_date,text)
