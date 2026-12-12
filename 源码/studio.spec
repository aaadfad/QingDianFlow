# -*- mode: python ; coding: utf-8 -*-
from pathlib import Path
import shutil
import sys
from PyInstaller.utils.hooks import copy_metadata
root=Path(SPECPATH)
vendor=Path(sys.prefix)/"Lib"/"site-packages"
data=[(str(root/'qing.ico'),'.')]
for package in ('imgclickflow','pywin32','opencv-python','numpy','pillow'):
    data.extend(copy_metadata(package))
for p in (vendor/"cv2").glob("LICENSE*"):
    data.append((str(p),"cv2"))
data.append((str(Path(sys.base_prefix)/'LICENSE.txt'),'python'))
# 应用仅保存 PNG 模板。排除 Pillow 自动发现的两组可选编解码器。
unused_codecs=['PIL.AvifImagePlugin','PIL.WebPImagePlugin','PIL._avif','PIL._webp']
a=Analysis([str(root/'main.py')],pathex=[str(root)],binaries=[],datas=data,
           hiddenimports=['win32print','win32clipboard','imgclickflow.core','win32timezone','PIL.PngImagePlugin','PIL.IcoImagePlugin'],
           hookspath=[],hooksconfig={},runtime_hooks=[],
           excludes=unused_codecs+['pytest','matplotlib','pandas','scipy','PyQt5','PyQt6','IPython','notebook','setuptools','unittest','pydoc','doctest','pdb','idlelib','test'],
           noarchive=False,optimize=1)
a.binaries=[b for b in a.binaries if 'opencv_videoio_ffmpeg' not in b[0].lower()]
pyz=PYZ(a.pure)
exe=EXE(pyz,a.scripts,[],exclude_binaries=True,name='轻点流程',debug=False,bootloader_ignore_signals=False,
        strip=False,upx=False,console=False,disable_windowed_traceback=False,icon=str(root/'qing.ico'))
coll=COLLECT(exe,a.binaries,a.datas,strip=False,upx=False,name='轻点流程1.2.1-Windows')

# 保持说明与实际安装的引擎版本一致，不从旧发布目录复制文件。
out=Path(coll.name)
notices=out/'开源说明'
(notices/'imgclickflow').mkdir(exist_ok=True,parents=True)
shutil.copy2(root/'快速上手.txt',out)
shutil.copy2(root/'构建说明.txt',notices)
shutil.copy2(root.parent/'LICENSE',notices)
shutil.copy2(vendor/'imgclickflow-2.0.0.dist-info'/'licenses'/'LICENSE',notices/'ImgClickFlow-LICENSE.txt')
for p in (vendor/'imgclickflow').glob('*.py'):
    shutil.copy2(p,notices/'imgclickflow')

