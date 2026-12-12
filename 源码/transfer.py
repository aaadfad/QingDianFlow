"""单流程交换包。只读已知条目，不解压路径，不导入计划、授权或日志。"""
import json, os
from zipfile import ZipFile, BadZipFile, ZIP_DEFLATED, ZIP_STORED
from pathlib import Path
from PIL import Image
from storage import (new_id, new_flow, template, save, validate_steps, VISUAL)

MAX_MANIFEST=4*1024*1024
MAX_IMAGE=24*1024*1024
MAX_PACKAGE=128*1024*1024
MAX_IMAGES=2048

def image_names(steps):
    return {s["image"] for s in steps if s['kind'] in VISUAL}

def check_png(path):
    with Image.open(path,formats=["PNG"]) as img:
        if img.width*img.height>20000000:raise ValueError("图片分辨率过大。")
        img.verify()

def export_flow(flow,dest):
    validate_steps(flow["steps"])
    names=image_names(flow["steps"])
    data=json.dumps(dict(format=1,name=flow['name'],steps=flow['steps']),ensure_ascii=False).encode()
    if len(data)>MAX_MANIFEST or len(names)>MAX_IMAGES: raise ValueError("流程过大，请拆分后导出。")
    dest=Path(dest)
    tmp=dest.with_name(new_id()+".tmp")
    try:
        with ZipFile(tmp,"x") as z:
            z.writestr("flow.json",data,compress_type=ZIP_DEFLATED)
            total=len(data)
            for name in sorted(names):
                path=template(name)
                size=path.stat().st_size
                total+=size
                if size>MAX_IMAGE or total>MAX_PACKAGE: raise ValueError("截图过大，请缩小截图范围。")
                check_png(path)
                z.write(path,"images/"+name,compress_type=ZIP_STORED)
        os.replace(tmp,dest)
    finally: tmp.unlink(missing_ok=True)

def _install(raw,open_image):
    if len(raw)>MAX_MANIFEST:raise ValueError("流程文件过大。")
    obj=json.loads(raw.decode('utf-8-sig'))
    if obj.get('format',1)!=1:raise ValueError("无法识别的流程包版本。")
    if not isinstance(obj.get('name'),str) or not obj['name'].strip(): raise ValueError("流程名无效。")
    steps=obj["steps"]
    validate_steps(steps)
    refs=image_names(steps)
    if len(refs)>MAX_IMAGES:raise ValueError("图片过多。")
    new=new_flow((obj['name'].strip()[:34]+'（导入）'))
    created=[]
    try:
        mapping={}
        total=len(raw)
        for old in refs:
            target=template(new_id()+'.png')
            with open_image(old) as source,target.open("xb") as dest:
                created.append(target)
                size=0
                while chunk:=source.read(65536):
                    size+=len(chunk)
                    total+=len(chunk)
                    if size>MAX_IMAGE or total>MAX_PACKAGE:raise ValueError("流程包中的图片过大。")
                    dest.write(chunk)
            check_png(target)
            mapping[old]=target.name
        for s in steps:
            if s["kind"] in VISUAL:s['image']=mapping[s["image"]]
        new["steps"]=steps
        save(new)
        return new
    except Exception:
        for p in created:p.unlink(missing_ok=True)
        raise

def import_flow(path,legacy=False):
    path=Path(path)
    try:
        if legacy:
            images=(path.parent.parent/"images").resolve()
            def read_image(name):
                p=(images/name).resolve()
                if p.parent!=images:raise ValueError("原图路径无效。")
                return p.open("rb")
            with path.open('rb') as f:return _install(f.read(MAX_MANIFEST+1),read_image)
        if path.stat().st_size>MAX_PACKAGE+2*1024*1024:raise ValueError("流程包体积过大。")
        with ZipFile(path) as z:
            if len(z.filelist)>MAX_IMAGES+1 or len(set(z.namelist()))!=len(z.filelist):
                raise ValueError("流程包内容异常。")
            with z.open('flow.json') as f:
                return _install(f.read(MAX_MANIFEST+1),lambda name:z.open('images/'+name))
    except (OSError,KeyError,TypeError,ValueError,AttributeError,OverflowError,BadZipFile,
            RuntimeError,RecursionError,Image.DecompressionBombError) as e:
        raise ValueError("导入失败，请检查流程包和截图是否完整。\n"+str(e)[:150]) from e
