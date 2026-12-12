import time, re, os
from tkinter import messagebox, filedialog
from design import *
from storage import *
from engine import screen,info_at,G,C,parse_keys,textured,Halt,check_flow,unlocked
from PIL import ImageGrab

def name_form(app,current='',title="新建流程"):
    w=Sheet(app,title,"给流程起一个方便查找的名字，操作步骤会自动保存。",350)
    v=tk.StringVar(value=current)
    name=field(w.body,"流程名称",v)
    name.selection_range(0,"end")
    def ok():
        text=v.get().strip()
        if not text or len(text)>40:
            messagebox.showwarning("流程名称","请填写 1 至 40 字的流程名称。",parent=w)
            return
        w.finish(text)
    w.buttons(ok,'保存' if current else '创建')
    w.bind('<Return>',lambda e:ok())
    return w.show(name)

def _nearby(box,window):
    """按目标窗口坐标给出搜索范围建议。跨窗口截图不预填。"""
    if not window: return None
    l,t,r,b=window
    x,y,x2,y2=box
    if not (l<=x<x2<=r and t<=y<y2<=b): return None
    x,y=max(x-96,l),max(y-96,t)
    region=[x-l,y-t,min(x2+96,r)-x,min(y2+96,b)-y]
    return region if max(region)<=65535 else None

def screenshot(root,delay=.52,on_ready=None):
    # 整张截图仅保存在内存；保存步骤时只落盘框选的局部图像。
    old=root.state()
    root.withdraw()
    overlay=None
    try:
        root.update_idletasks()
        time.sleep(delay)
        if not unlocked(): raise Halt("请先解锁 Windows 桌面。")
        left,top,a,b=screen()
        shot=ImageGrab.grab(all_screens=True)
        if shot.mode!='RGB': shot=shot.convert('RGB')
        if shot.size!=(a,b): raise Halt("显示设置已变化，请重新启动程序。")
        overlay=tk.Toplevel(root)
        overlay.withdraw()
        overlay.overrideredirect(True)
        overlay.attributes('-topmost',True)
        overlay.geometry(f'{a}x{b}+0+0')
        pad=tk.Canvas(overlay,width=a,height=b,highlightthickness=0,bd=0,cursor="crosshair",bg=NAVY)
        pad.pack(fill='both',expand=True)
        photo=ImageTk.PhotoImage(shot,master=overlay)
        pad.create_image(0,0,image=photo,anchor='nw')
        data={'point':None,'box':None}
        def select(x,y,x2,y2):
            pad.delete('shade')
            x,x2=sorted((x,x2));y,y2=sorted((y,y2))
            for region in [(0,0,a,y),(0,y,x,y2),(x2,y,a,y2),(0,y2,a,b)]:
                pad.create_rectangle(*region,fill=NAVY,stipple='gray50',outline='',tags='shade')
            if x2>x and y2>y:
                # 深浅双线在浅色页面和深色工具栏上都能看清，原截图保持不变。
                pad.create_rectangle(x,y,x2,y2,outline=NAVY,width=4,tags='shade')
                pad.create_rectangle(x,y,x2,y2,outline=AMBER,width=2,tags='shade')
                msg=f"{x2-x} × {y2-y}  像素"
                tx,ty=max(0,min(x,a-px(174))),y-px(34) if y>px(38) else min(y2+px(6),b-px(36))
                pad.create_rectangle(tx,ty,tx+px(160),ty+px(28),fill=NAVY,outline='',tags='shade')
                pad.create_text(tx+px(9),ty+px(14),text=msg,font=font(13,True),anchor='w',fill=PAPER,tags='shade')
            else:
                cx=-left+u.GetSystemMetrics(0)//2;cy=-top+px(45)
                pad.create_rectangle(cx-px(242),cy-px(21),cx+px(242),cy+px(21),outline='',fill=NAVY,tags='shade')
                pad.create_text(cx,cy,text="拖动框选按钮或文字     ·     松开保存选区     ·     Esc 取消",fill=PAPER,font=font(14,True),tags='shade')
        def begin(e): data["point"]=(e.x,e.y)
        def drag(e):
            if data['point']: select(*data["point"],max(0,min(e.x,a)),max(0,min(e.y,b)))
        def release(e):
            if not data['point']: return
            x,y=data['point']
            r1,r2=sorted((x,max(0,min(e.x,a))))
            s1,s2=sorted((y,max(0,min(e.y,b))))
            if r2-r1<10 or s2-s1<8:
                data['point']=None
                select(0,0,0,0)
                return
            data["box"]=(r1,s1,r2,s2)
            overlay.destroy()
        pad.bind('<ButtonPress-1>',begin)
        pad.bind('<B1-Motion>',drag)
        pad.bind('<ButtonRelease-1>',release)
        overlay.bind('<Escape>',lambda e:overlay.destroy())
        overlay.bind('<Button-3>',lambda e:overlay.destroy())
        select(0,0,0,0)
        overlay.deiconify()
        overlay.update_idletasks()
        hwnd=G.GetAncestor(overlay.winfo_id(),2)
        G.SetWindowPos(hwnd,C.HWND_TOPMOST,left,top,a,b,C.SWP_SHOWWINDOW)
        overlay.grab_set()
        overlay.focus_force()
        if on_ready: overlay.after(100,lambda:on_ready(pad))
        overlay.wait_window()
        if not data['box']: return None
        x1,y1,x2,y2=data['box']
        time.sleep(.08)
        info=info_at(left+(x1+x2)//2,top+(y1+y2)//2)
        info['_region']=_nearby((left+x1,top+y1,left+x2,top+y2),info.pop('window_rect',None))
        img=shot.crop(data["box"])
        if not textured(img): raise Halt("选区几乎是纯色。请包含完整的按钮文字或图标。")
        return img,info
    finally:
        if overlay and overlay.winfo_exists(): overlay.destroy()
        root.deiconify()
        if old=='zoomed': root.state('zoomed')
        root.lift()
        root.focus_force()

_POINTER=('click','double','right','move')

def _number(raw,title,low,high,integer=False):
    try: n=(int if integer else float)(raw)
    except (ValueError,OverflowError): n=None
    if n is None or not low<=n<=high:
        raise Halt(f"{title}请填写 {low} 至 {high} 之间的"+("整数。" if integer else "数字。"))
    return n

def _columns(parent,n=2):
    row=tk.Frame(parent,bg=PAPER)
    row.pack(fill='x')
    cols=[]
    for i in range(n):
        row.columnconfigure(i,weight=1,uniform='col')
        c=tk.Frame(row,bg=PAPER)
        c.grid(row=0,column=i,sticky='ew',padx=(px(10) if i else 0,0))
        cols.append(c)
    return cols

def _checkbox(parent,text,var,cmd=None,size=13,bold=False,pad=0):
    return tk.Checkbutton(parent,text=text,variable=var,command=cmd,font=font(size,bold),bg=PAPER,
                          activebackground=LIGHT,fg=SEA if bold else INK,activeforeground=INK,
                          highlightbackground=PAPER,highlightcolor=SEA,selectcolor=LIGHT,
                          cursor='hand2',anchor='w',padx=px(pad))

def _check(parent,text,var,cmd=None):
    _checkbox(parent,text,var,cmd).pack(anchor='w',pady=px(4))

def _retry_fields(parent,data,conditional=False):
    a,b=_columns(parent)
    retries=tk.StringVar(value=str(data.get('retries',0)))
    skip=tk.BooleanVar(value=data.get('skip',False))
    label(a,"超时后重试次数",13,SUB,True).pack(anchor='w',pady=(px(10),px(4)))
    choice(a,retries,['0','1','2','3'],6).pack(fill='x',ipady=px(3))
    label(b,"仍然超时",13,SUB,True).pack(anchor='w',pady=(px(10),px(4)))
    if conditional: label(b,"跳过整个条件块",13,SEA).pack(anchor='w',pady=px(6))
    else: _check(b,"跳过此步，继续执行",skip)
    def read():
        opts={}
        if int(retries.get()): opts['retries']=int(retries.get())
        if not conditional and skip.get(): opts['skip']=True
        return opts
    return read

def _visual_options(op,data):
    # 更换动作时只保存仍适用的选项，保持旧步骤的默认行为。
    opts={}
    if data.get('region'): opts['region']=data['region']
    if data.get('retries'): opts['retries']=data['retries']
    if op!='if_image' and data.get('skip'): opts['skip']=True
    if op=='if_image' and data.get('limit',1)>1: opts['limit']=data['limit']
    if op=='gone' and data.get('require_seen'): opts['require_seen']=True
    if op in _POINTER:
        for key in ('offset_x','offset_y'):
            if data.get(key): opts[key]=data[key]
    return opts

def _image_options(parent,op,data,suggested):
    w=Sheet(parent,"高级设置",KINDS[op]+"   ·   查找范围以目标窗口左上角为原点，单位为像素。",426)
    p=w.body
    area=data.get('region')
    limited=tk.BooleanVar(value=bool(area))
    coords=[tk.StringVar(value=str(area[i]) if area else '') for i in range(4)]
    inputs=[]
    def toggle():
        for entry_box in inputs: entry_box.configure(state='normal' if limited.get() else 'disabled')
    def fill():
        limited.set(True)
        toggle()
        for v,n in zip(coords,suggested): v.set(str(n))
    row=tk.Frame(p,bg=PAPER)
    row.pack(fill='x',pady=(px(10),0))
    if suggested:
        btn(row,"填入截图附近",fill,small=True).pack(side='right')
    _check(row,"仅在指定范围查找",limited,toggle)
    for col,title,v in zip(_columns(p,4),('左边距','上边距','宽度','高度'),coords):
        inputs.append(field(col,title,v,6))
    toggle()
    label(p,"不勾选时查找整个窗口。窗口布局经常变化时建议保留全窗查找。",12,SUB,wraplength=px(424)).pack(anchor='w',pady=(px(6),0))
    if op in _POINTER:
        dx=tk.StringVar(value=str(data.get('offset_x',0)))
        dy=tk.StringVar(value=str(data.get('offset_y',0)))
        a,b=_columns(p)
        field(a,'水平偏移（向右为正）',dx,10)
        field(b,'垂直偏移（向下为正）',dy,10)
        label(p,"从图片中心偏移。填 0 表示不偏移，目标必须在窗口内。",12,SUB,wraplength=px(424)).pack(anchor='w',pady=(px(6),0))
    elif op=='gone':
        seen=tk.BooleanVar(value=data.get('require_seen',False))
        _check(p,"必须先看到图片，再等待它消失",seen)
    elif op=='if_image':
        limit=tk.StringVar(value=str(data.get("limit",1)))
        field(p,"图片仍在时，最多执行几轮（1–999，默认只执行一次）",limit,10)
        label(p,"每轮重新找图，超时未找到或达到上限后退出本组。",12,SUB).pack(anchor="w",pady=(px(5),0))
    retry=_retry_fields(p,data,op=='if_image')
    label(p,"重试和跳过只对查找超时生效。目标不明确或窗口被切换时仍会停止。",12,SUB,wraplength=px(424)).pack(anchor='w',pady=(px(8),0))
    def ok():
        try:
            opts=retry()
            if limited.get():
                opts['region']=[_number(v.get(),t,low,65535,True) for v,t,low in zip(coords,('左边距','上边距','宽度','高度'),(0,0,1,1))]
            if op in _POINTER:
                opts['offset_x']=_number(dx.get(),'水平偏移',-16000,16000,True)
                opts['offset_y']=_number(dy.get(),'垂直偏移',-16000,16000,True)
            if op=='gone': opts['require_seen']=seen.get()
            if op=='if_image':opts['limit']=_number(limit.get(),'最多执行轮数',1,999,True)
            w.finish(_visual_options(op,opts))
        except Halt as e: messagebox.showwarning("请检查",str(e),parent=w)
    w.buttons(ok,'确定')
    w.bind('<Return>',lambda e:ok())
    try: return w.show()
    finally:
        if parent.winfo_exists():
            parent.grab_set()
            parent.focus_force()

def _download_fields(p,data):
    default=Path.home()/'Downloads'
    folder=tk.StringVar(value=data.get('folder',str(default) if default.is_dir() else ''))
    pattern=tk.StringVar(value=data.get('pattern','*.xlsx'))
    timeout=tk.StringVar(value=str(data.get('timeout',120)))
    stable=tk.StringVar(value=str(data.get('stable',2)))
    def browse():
        current=Path(folder.get().strip())
        start=current if current.is_absolute() and current.is_dir() else Path.home()
        selected=filedialog.askdirectory(parent=p.winfo_toplevel(),title='选择下载文件夹',initialdir=str(start),mustexist=True)
        if selected: folder.set(str(Path(selected)))
    label(p,'下载文件夹',13,SUB,True).pack(anchor='w',pady=(px(11),px(5)))
    row=tk.Frame(p,bg=PAPER)
    row.pack(fill='x')
    btn(row,'选择文件夹',browse,small=True).pack(side='right',padx=(px(6),0))
    entry(row,folder,20).pack(side='left',fill='x',expand=True,ipady=px(6))
    name=field(p,'文件名或通配符（如 报表*.xlsx、*.csv）',pattern)
    a,b=_columns(p)
    field(a,'超时秒数  1–3600',timeout,12)
    field(b,'大小稳定秒数  1–60',stable,12)
    retry=_retry_fields(p,data)
    label(p,"只检查当前目录。建议填写文件名前缀，避免误匹配。",12,SUB,wraplength=px(430)).pack(anchor='w',pady=(px(6),0))
    def read():
        path=Path(os.path.expandvars(folder.get().strip().strip('"'))).expanduser()
        if not path.is_absolute() or not path.is_dir(): raise Halt("请选择已存在的下载文件夹。")
        limit=_number(timeout.get(),"超时秒数",1,3600)
        delay=_number(stable.get(),"大小稳定秒数",1,60)
        if delay>=limit: raise Halt("大小稳定秒数必须小于超时秒数。")
        return dict(folder=str(path),pattern=check_pattern(pattern.get().strip()),timeout=limit,stable=delay,**retry())
    return name,read

def _text_fields(p,data):
    dialog=p.winfo_toplevel()
    kind=tk.StringVar(master=p,value=data.get('kind','type'))
    choices=tk.Frame(p,bg=BG,highlightthickness=1,highlightbackground=EDGE)
    choices.pack(fill='x',pady=(px(13),px(6)))
    buttons={}
    for column,key in enumerate(TEXT_MODES):
        choices.columnconfigure(column,weight=1,uniform='modes')
        button=tk.Radiobutton(choices,text="追加输入" if key=='type' else KINDS[key],
                              variable=kind,value=key,indicatoron=False,font=font(13,True),
                              borderwidth=0,highlightthickness=1,relief='flat',offrelief='flat',
                              highlightbackground=BG,highlightcolor=SEA,cursor='hand2',
                              bg=PAPER,fg=SEA,selectcolor=AMBER,activebackground=LIGHT,
                              activeforeground=INK,pady=px(5))
        button.grid(row=0,column=column,sticky='ew',padx=px(2),pady=px(2))
        buttons[key]=button
    hint=label(p,"",12,SUB,wraplength=px(435))
    hint.pack(fill='x')
    fields=tk.Frame(p,bg=PAPER)
    footer=tk.Frame(p,bg=PAPER,height=1)
    footer.pack(fill='x')
    box=tk.Text(fields,height=4,wrap='word',font=font(15),bd=0,highlightthickness=1,
                highlightbackground=EDGE,highlightcolor=AMBER,bg=BG,fg=INK,insertbackground=INK,
                selectbackground=SEA,selectforeground=PAPER,padx=px(8),pady=px(6),undo=True)
    box.pack(fill='x',pady=(px(8),0))
    box.insert('1.0',data.get('value',''))
    row=tk.Frame(fields,bg=PAPER)
    row.pack(fill='x',pady=(px(12),px(6)))
    label(row,"插入日期",13,SUB,True).pack(side='left')
    formats=['YYYY-MM-DD','YYYYMMDD','YYYY/MM/DD']
    fmt=tk.StringVar(value=formats[0])
    choice(row,fmt,formats,16).pack(side='right',ipady=px(3))
    def insert(key):
        suffix='' if fmt.get()==formats[0] else ':'+fmt.get()
        box.insert('insert','{'+key+suffix+'}')
        box.see('insert')
        box.focus_set()
    grid=tk.Frame(fields,bg=PAPER)
    grid.pack(fill='x')
    for i,k in enumerate(('今天','昨天','上周日','上周六','本月第一天','上月第一天','上月最后一天','近7天起')):
        if i<4: grid.columnconfigure(i,weight=1,uniform='date')
        btn(grid,k,lambda k=k:insert(k),small=True).grid(row=i//4,column=i%4,sticky='ew',padx=px(2),pady=px(2))
    label(fields,"先选格式再点日期，运行时自动替换。上周日、上周六指最近完整的周日至周六。近7天起为包含今天的 7 天起始日。",12,SUB,wraplength=px(430)).pack(anchor='w',pady=(px(6),0))
    hints={'type':"在当前光标处输入。已选中的文字会被替换。",
           'replace_text':"将替换目标输入框的全部内容。请先用临时内容测试。",
           'clear_text':"将删除目标输入框的全部文字，无需填写内容。请先用临时内容测试。"}
    def update(*args):
        key=kind.get()
        for op,button in buttons.items():
            button.configure(fg=INK if op==key else SEA,
                             activebackground=AMBER if op==key else LIGHT)
        hint.configure(text=hints[key],fg=SUB if key=='type' else RED)
        clear=key=='clear_text'
        if clear: fields.pack_forget()
        else: fields.pack(fill='x',before=footer)
        if dialog.winfo_viewable():
            dialog.update_idletasks()
            height=dialog.winfo_reqheight()
            top=min(dialog.winfo_y(),max(0,dialog.winfo_screenheight()-height-px(70)))
            dialog.geometry(f"{dialog.winfo_width()}x{height}+{max(0,dialog.winfo_x())}+{top}")
            (buttons[key] if clear else box).focus_set()
    dialog.watch(kind,update)
    update()
    def read():
        item={'kind':kind.get()}
        if item['kind']!='clear_text': item['value']=box.get('1.0','end-1c')
        validate_text_step(item)
        return item
    return (buttons['clear_text'] if kind.get()=='clear_text' else box),read

def step_form(app,kind,original=None,picture=None):
    data=dict(original or {})
    ispic=kind in VISUAL
    conditional=kind=='if_image'
    if picture:
        image,info=picture
        data.update(info)
        # 新截图可能换了控件或窗口，旧区域和落点不再适用。
        for key in ('region','offset_x','offset_y'): data.pop(key,None)
    elif ispic:
        with Image.open(template(data["image"])) as src: image=src.copy()
    notes={
        'if_image':"找到图片时执行到对应的结束标记，超时未找到则跳过这组步骤。此步骤不会点击。",
        'delay':"等待后再继续。页面加载时间不稳定时，建议使用「等待图片出现」。",
        'keys':"按键会发给上一步点击或激活的窗口。可用 Ctrl+A、Tab、Enter 等。F11 暂停或继续，F12 停止。",
        'type':"先添加点击目标输入框的步骤。文字明文保存，请勿填密码。",
        'focus':"按窗口标题的一部分匹配。没有找到或找到多个窗口时停止运行。",
        'scroll':"请先激活窗口或点击目标，再把鼠标移到要滚动的区域。实际距离取决于应用和鼠标设置。",
        'repeat':"在本步和对应的结束标记之间放入要重复执行的步骤。",
        'download':"查找本次运行中新建或更新的文件，等大小稳定后继续。"
    }
    form_kind='type' if kind in TEXT_MODES else kind
    note=notes.get(form_kind,"点击预览或拖动指针选点，方向键微调。等待操作无需选点。")
    if picture and original and any(original.get(k) for k in ('region','offset_x','offset_y')):
        note="已重截，恢复全窗查找。" + ("请重新确认鼠标落点。" if kind in _POINTER else note)
    heading="图片步骤" if ispic and not conditional else KINDS[form_kind]
    w=Sheet(app,('编辑' if original else '添加')+' · '+heading,note,440)
    p=w.body
    namevar=tk.StringVar(value=data.get('name',''))
    if ispic and not conditional:
        left,right=_columns(p)
        focus=field(left,"步骤名称（可选）",namevar,12)
        actions={KINDS[k]:k for k in VISUAL if k!='if_image'}
        kindvar=tk.StringVar(value=KINDS[kind])
        label(right,"识别后的操作",13,SUB,True).pack(anchor='w',pady=(px(11),px(5)))
        choice(right,kindvar,list(actions),14).pack(fill='x',ipady=px(4))
    else: focus=field(p,"步骤名称（可选）",namevar)
    if ispic:
        from point_picker import PointPicker
        def action(): return kind if conditional else actions[kindvar.get()]
        options=_visual_options(kind,data)
        picker=PointPicker(p,image,options)
        picker.pack(fill='x',pady=(px(10),0))
        exe=data.get('exe','')
        target=exe if len(exe)<=22 else exe[:20]+'…'
        title=tk.StringVar(value=data.get('title',''))
        field(p,"窗口标题关键词（留空按程序匹配） · "+target if exe else "窗口标题关键词（必填）",title)
        score=tk.StringVar(value=f"{data.get('score',DEFAULT_SCORE)*100:g}")
        timeout=tk.StringVar(value=str(data.get('timeout',10)))
        a,b=_columns(p)
        minimum=int(MIN_SCORE*100)
        score_title=label(a,"",13,SUB,True)
        score_title.pack(anchor='w',pady=(px(11),px(5)))
        score_entry=entry(a,score,12)
        score_entry.pack(fill='x',ipady=px(6))
        def threshold_hint(*args):
            try: value=float(score.get())
            except ValueError: value=None
            low=value is not None and minimum<=value<75
            invalid=value is None or not minimum<=value<=100
            color=RED if low or invalid else SUB
            text=f"最低匹配度  {minimum}–100%" + (" · 易误判" if low else "")
            score_title.configure(text=text,fg=color)
            score_entry.configure(highlightbackground=color if low or invalid else EDGE,
                                  highlightcolor=color if low or invalid else AMBER)
        w.watch(score,threshold_hint)
        threshold_hint()
        field(b,"超时秒数  0.5–600",timeout,12)
        row=tk.Frame(p,bg=PAPER)
        row.pack(fill='x',pady=(px(12),0))
        summary=label(row,'',12,SUB,wraplength=px(326))
        def describe(*args):
            op=action()
            picker.enable(op in _POINTER)
            opts=_visual_options(op,options)
            parts=['局部查找' if 'region' in opts else '全窗查找']
            if opts.get('require_seen'): parts.append('先出现')
            if opts.get('limit'): parts.append(f"最多 {opts['limit']} 轮")
            if opts.get('retries'): parts.append(f"重试 {opts['retries']} 次")
            parts.append('超时跳过' if conditional or opts.get('skip') else '超时停止')
            summary.configure(text=' · '.join(parts))
        def advanced():
            nonlocal options
            chosen=_image_options(w,action(),dict(options,**picker.offsets()),data.get('_region'))
            if chosen is not None:
                options=chosen
                if action() in _POINTER: picker.load(options)
                describe()
        btn(row,"高级设置",advanced,small=True).pack(side='left',padx=(0,px(8)))
        summary.pack(side='left')
        if not conditional: w.watch(kindvar,describe)
        describe()
    elif kind in TEXT_MODES:
        focus,read_text=_text_fields(p,dict(data,kind=kind))
    elif kind=='download':
        focus,read_download=_download_fields(p,data)
    elif kind=='scroll':
        a,b=_columns(p)
        lines=data.get('lines',-3)
        direction=tk.StringVar(value='向下' if lines<0 else '向上')
        label(a,'滚动方向',13,SUB,True).pack(anchor='w',pady=(px(11),px(5)))
        choice(a,direction,['向下','向上'],12).pack(fill='x',ipady=px(4))
        var=tk.StringVar(value=str(abs(lines)))
        focus=field(b,'滚动格数  1–100',var,10)
        focus.selection_range(0,'end')
    else:
        key,title_text,default={
            'delay':('seconds','等待秒数  0.1–3600',1),
            'focus':('title','窗口标题关键词',''),
            'keys':('value','按键组合','Ctrl+A'),
            'repeat':('count','重复次数  2–999',2)
        }[kind]
        var=tk.StringVar(value=str(data.get(key,default)))
        focus=field(p,title_text,var)
        focus.selection_range(0,'end')
    def ok(reshoot=False):
        try:
            item=dict(kind=kind,name=namevar.get().strip()[:50])
            if ispic:
                item['kind']=action()
                item.update(exe=data.get('exe',''),title=title.get().strip(),
                            score=_number(score.get(),'最低匹配度',minimum,100)/100,
                            timeout=_number(timeout.get(),'超时秒数',.5,600))
                # 练习图或未记录缩放的模板没有原始 DPI，编辑时不能假设为 100%。
                if data.get('dpi'): item['dpi']=data['dpi']
                item.update(_visual_options(item['kind'],dict(options,**picker.offsets())))
                if any(abs(item.get(k,0))>16000 for k in ('offset_x','offset_y')):
                    raise Halt("落点偏移超过 16000 像素，请缩小截图范围。")
                if reshoot:
                    item["image"]=data.get("image","")
                    w.finish(("reshot",item))
                    return
                if not item['title'] and not item["exe"]: raise Halt("请填写要匹配的窗口标题。")
                if picture:
                    item['image']=new_id()+'.png'
                    image.save(template(item['image']))
                else: item['image']=data["image"]
            elif kind in TEXT_MODES:
                item.update(read_text())
            elif kind=='keys':
                item['value']=var.get().strip()
                parse_keys(item['value'])
            elif kind=='delay': item['seconds']=_number(var.get(),'等待秒数',.1,3600)
            elif kind=='repeat': item['count']=_number(var.get(),'重复次数',2,999,True)
            elif kind=='scroll':
                item['lines']=_number(var.get(),'滚动格数',1,100,True)*(-1 if direction.get()=='向下' else 1)
            elif kind=='download': item.update(read_download())
            elif kind=='focus':
                item["title"]=var.get().strip()
                if not item['title']: raise Halt('请填写目标窗口的标题关键词。')
            w.finish(item)
        except (ValueError,Halt,OSError) as e: messagebox.showwarning('请检查',str(e),parent=w)
    w.buttons(ok,"保存修改" if original else "添加步骤",("重新截图",lambda:ok(True)) if ispic else None)
    if kind not in TEXT_MODES: w.bind('<Return>',lambda e:ok())
    return w.show(focus)

def schedule_form(app,f):
    s=f['schedule']
    w=Sheet(app,"定时设置","按电脑本地时间运行。关闭编辑器后依然生效。\n请保持电脑开机、用户已登录并且桌面未锁定。",438)
    p=w.body
    active=tk.BooleanVar(value=s['enabled'])
    _checkbox(p,"启用此流程的定时执行",active,size=15,bold=True).pack(fill='x',pady=(px(14),px(9)))
    mode=tk.StringVar(value=s['mode'])
    at=tk.StringVar(value=s['at'])
    day=tk.StringVar(value=str(s['day']))
    once=tk.StringVar(value=s['date'])
    days=[tk.BooleanVar(value=i in s['days']) for i in range(7)]
    row=tk.Frame(p,bg=PAPER)
    row.pack(fill='x')
    for j,cap in enumerate(["重复方式","运行时间（24 小时制）"]):
        g=tk.Frame(row,bg=PAPER)
        g.pack(side='left',expand=True,fill='x',padx=(0 if not j else px(12),0))
        label(g,cap,13,SUB,True).pack(anchor='w',pady=(0,px(6)))
        if not j: choice(g,mode,MODES,14).pack(fill='x',ipady=px(4))
        else: entry(g,at,14).pack(fill='x',ipady=px(6))
    dynamic=tk.Frame(p,bg=PAPER,height=px(35))
    dynamic.pack(fill='x',pady=px(12))
    dynamic.pack_propagate(False)
    weekly=tk.Frame(dynamic,bg=PAPER)
    for i,d in enumerate(DAYS):
        _checkbox(weekly,d,days[i],size=14,pad=6).pack(side='left')
    month=tk.Frame(dynamic,bg=PAPER)
    label(month,'每月第').pack(side='left')
    choice(month,day,[str(x) for x in range(1,32)],4).pack(side='left',padx=px(9))
    label(month,'日   ·   该月无此日期则跳过',13,SUB).pack(side='left')
    date=tk.Frame(dynamic,bg=PAPER)
    label(date,'执行日期').pack(side='left')
    entry(date,once,14).pack(side='left',padx=px(10),ipady=px(5))
    label(date,"YYYY-MM-DD",13,SUB).pack(side='left')
    status=label(p,'',14,SEA,True,wraplength=px(430))
    status.pack(anchor='w',pady=(px(3),px(4)))
    label(p,"定时只执行本次保存的步骤。后续修改需确认更新。",13,SEA,True,wraplength=px(430)).pack(anchor='w',pady=(0,px(6)))
    label(p,"到点将操作鼠标和键盘，同时只运行一个流程。\n错过不补跑。F11 暂停或继续，F12 停止。",13,SUB,wraplength=px(430)).pack(anchor='w')
    def read():
        a=at.get().strip()
        if not re.fullmatch(r'([01]?\d|2[0-3]):[0-5]\d',a): raise ValueError("时间请填写 09:00 这样的格式。")
        result=dict(enabled=active.get(),at=a.zfill(5),mode=mode.get(),days=[j for j,d in enumerate(days) if d.get()],date=once.get().strip(),day=int(day.get()))
        if result['mode']=='每周' and not result['days']: raise ValueError('请至少勾选一个星期。')
        start=next_time(result)
        if not start: raise ValueError('请选择未来的日期和时间。')
        return result,start
    def update(*args):
        for x in (weekly,date,month): x.pack_forget()
        picked={"每周":weekly,"仅一次":date,"每月":month}.get(mode.get())
        if picked: picked.pack(anchor='w',fill='x')
        try:
            _,n=read()
            status.configure(text=("下次运行  " if active.get() else "未启用  ·  预览  ")+n.strftime("%Y-%m-%d  %H:%M"),
                             fg=GREEN if active.get() else SUB)
        except Exception: status.configure(text="请检查日期、时间或星期。",fg=RED)
    for v in (mode,active,at,day,once,*days): w.watch(v,update)
    def ok():
        try:
            if active.get():
                check_flow(f['steps'])
                cfg,_=read()
                if pending_schedule(f) and not messagebox.askyesno(
                        '更新定时步骤',f"保存后，定时将改用当前的 {len(f['steps'])} 步。确认更新？",parent=w):
                    return
            else:
                try: cfg,_=read()
                except ValueError: cfg=dict(s,enabled=False)
            if not cfg['enabled'] and not s['enabled']:
                save(dict(f,schedule=cfg))
                f['schedule']=cfg
            else: change_schedule(f,cfg)
            w.finish(True)
        except Exception as exc:
            messagebox.showerror("定时未保存",str(exc)[:300]+"\n请检查时间、流程步骤和 Windows 任务计划服务。",parent=w)
    update()
    w.buttons(ok,"保存设置")
    return w.show()

