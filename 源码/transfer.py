"""单流程交换包。只读已知条目，不解压路径，不导入计划、授权或日志。"""
import json, os
from zipfile import ZipFile, BadZipFile, ZIP_DEFLATED, ZIP_STORED
from pathlib import Path
from PIL import Image
from storage import (new_id, new_flow, template, save, validate_steps, VISUAL, TEXT_MODES)

MAX_MANIFEST=4*1024*1024
MAX_IMAGE=24*1024*1024
MAX_PACKAGE=128*1024*1024
MAX_IMAGES=2048

def image_names(steps):
    return {s["image"] for s in steps if s['kind'] in VISUAL}

def package_version(steps):
    return 2 if any(TEXT_MODES.get(s["kind"]) in ("replace","clear") for s in steps) else 1

def check_png(path):
    with Image.open(path,formats=["PNG"]) as img:
        if img.width*img.height>20000000:raise ValueError("图片分辨率过大。")
        img.verify()

def export_flow(flow,dest):
    validate_steps(flow["steps"])
    names=image_names(flow["steps"])
    data=json.dumps(dict(format=package_version(flow['steps']),name=flow['name'],steps=flow['steps']),ensure_ascii=False).encode()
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

def _install(archive):
    with archive.open('flow.json') as f:
        raw=f.read(MAX_MANIFEST+1)
    if len(raw)>MAX_MANIFEST:raise ValueError("流程文件过大。")
    obj=json.loads(raw.decode('utf-8-sig'))
    version=obj.get('format',1)
    if type(version) is not int or version not in (1,2):raise ValueError("无法识别的流程包版本。")
    if not isinstance(obj.get('name'),str) or not obj['name'].strip(): raise ValueError("流程名无效。")
    steps=obj["steps"]
    validate_steps(steps)
    if version<package_version(steps):raise ValueError("流程包版本与清空操作不匹配。")
    refs=image_names(steps)
    if len(refs)>MAX_IMAGES:raise ValueError("图片过多。")
    new=new_flow((obj['name'].strip()[:34]+'（导入）'))
    created=[]
    try:
        mapping={}
        total=len(raw)
        for old in refs:
            target=template(new_id()+'.png')
            with archive.open('images/'+old) as source,target.open("xb") as dest:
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

def import_flow(path):
    path=Path(path)
    try:
        if path.stat().st_size>MAX_PACKAGE+2*1024*1024:raise ValueError("流程包体积过大。")
        with ZipFile(path) as z:
            if len(z.filelist)>MAX_IMAGES+1 or len(set(z.namelist()))!=len(z.filelist):
                raise ValueError("流程包内容异常。")
            return _install(z)
    except (OSError,KeyError,TypeError,ValueError,AttributeError,OverflowError,BadZipFile,
            RuntimeError,RecursionError,Image.DecompressionBombError) as e:
        raise ValueError("导入失败，请检查流程包和截图是否完整。\n"+str(e)[:150]) from e
