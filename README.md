# 轻点流程 · QingDianFlow

轻点流程是一款适用于 Windows 10/11 64 位的本地桌面自动化工具。用截图选中按钮，再把点击、等待、输入和下载检查排成一组可重复执行的步骤。

![轻点流程 1.1 的流程编辑器和入门练习](轻点流程1.1-界面预览.png)

## 第一次运行

1. 下载 [Windows 64 位便携包](https://github.com/aaadfad/QingDianFlow/releases/download/v1.1.1/QingDianFlow-1.1.1-Windows-x64.zip)，完整解压。更新说明和文件校验值见 [1.1.1 发布页](https://github.com/aaadfad/QingDianFlow/releases/tag/v1.1.1)。
2. 保留 `_internal` 文件夹，双击 `轻点流程.exe`。无需单独安装 Python。
3. 打开“入门练习”，点击“运行流程”。程序会在本地练习板上点击按钮，再检查成功提示。

| 快捷键 | 用途 |
| --- | --- |
| F8 | 框选屏幕上的目标图片 |
| F11 | 暂停、继续，或在逐步调试时执行下一步 |
| F12 | 运行中按住以停止后续操作 |
| Ctrl+Z | 撤销当前流程中的步骤修改 |

## 适合哪些操作

- **报表下载**。自动填写日期，点击导出，等待指定目录中的新文件大小和修改时间稳定。
- **处理弹窗**。找到指定图片时执行组内步骤，也可以设置循环次数上限。
- **定位与调试**。限定窗口内的查找范围，设置点击偏移，使用放大镜验证定位。支持从指定步骤运行和逐步调试。
- **定时执行**。Windows 任务计划程序启动已确认的流程版本，编辑器关闭后无需常驻。运行时需要电脑唤醒、用户已登录且桌面已解锁。

查看[快速上手](源码/快速上手.txt)了解条件、循环、日期格式及导入导出。

## 升级和换电脑

从 1.1 升级到 1.1.1 时，关闭编辑器，将新版放到原程序目录。保持 `轻点流程.exe` 路径不变，即可继续使用已设置的定时任务。

流程、截图和运行记录默认保存在当前 Windows 账户的 `%LOCALAPPDATA%\QingDianFlow11`。换电脑时，在流程标题旁的“…”中选择“导出当前流程 ZIP”，再到新电脑选择“导入流程 ZIP”。流程包包含明文输入、窗口信息和截图，不含定时和日志。分享前请检查隐私。调试会实际操作鼠标和键盘，请先确认目标窗口、账号和步骤。

## 从源码运行

使用带 Tcl/Tk 的 64 位 Python 3.14，在项目根目录打开 PowerShell。

```powershell
Set-Location -LiteralPath .\源码
py -3.14 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -B -m unittest discover -s tests -v
.\.venv\Scripts\python.exe -B main.py
```

打包步骤见[构建说明](源码/构建说明.txt)。

## 开源许可

轻点流程采用 [Mozilla Public License 2.0](LICENSE) 开源。图像识别基于 [ImgClickFlow 2.0.0](https://github.com/honggescripts/ImgClickFlow)，该依赖同样采用 MPL-2.0 许可。其他第三方组件保留各自的许可。Windows 便携包附有 ImgClickFlow 上游源码及第三方许可说明。
