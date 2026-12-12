"""本机数据清理。只检查应用目录的直接子项，清理前由调用方取得运行锁。"""
import json
import math
import re
import stat
import time
from collections import namedtuple

import storage as store

KEEP_DAYS = (7, 30, 60, 90)
INTERVAL_DAYS = (1, 7, 30)
_DEFAULTS = dict(enabled=True, keep_days=30, interval_days=7, last_run=0.0)
_DAY = 86400
_ID = r"[0-9a-f]{32}"
_LOG = re.compile(rf"({_ID}|startup|interface)(?:\.prev)?\.log")
_IMAGE = re.compile(rf"{_ID}\.png")
_PRACTICE = re.compile(r"practice_(?:click|done)_[0-9]+\.png")
_FLOW_TEMP = re.compile(rf"{_ID}\.{_ID}\.tmp")
_SETTINGS_TEMP = re.compile(rf"settings\.{_ID}\.tmp")

_Item = namedtuple("_Item", "path size modified_ns identity")
_Report = namedtuple("_Report", "sizes groups warnings keep_days automatic")


def _link(st):
    return (stat.S_ISLNK(st.st_mode) or
            getattr(st, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def _directory(path):
    # 先检查上层，避免通过目录联接进入其他文件夹。
    path = path.absolute()
    for folder in (*reversed(path.parents), path):
        st = folder.lstat()
        if _link(st) or not stat.S_ISDIR(st.st_mode):
            raise OSError("数据目录包含链接或不是文件夹。")


def _item(path):
    st = path.lstat()
    if _link(st) or not stat.S_ISREG(st.st_mode) or st.st_nlink != 1:
        raise OSError("已跳过链接或非常规文件。")
    identity = (st.st_dev, st.st_ino, st.st_birthtime_ns if hasattr(st, "st_birthtime_ns") else st.st_ctime_ns)
    return _Item(path, st.st_size, st.st_mtime_ns, identity)


def _settings(cfg):
    if (type(cfg["enabled"]) is not bool or type(cfg["keep_days"]) is not int
            or cfg["keep_days"] not in KEEP_DAYS or type(cfg["interval_days"]) is not int
            or cfg["interval_days"] not in INTERVAL_DAYS):
        raise ValueError("清理设置无效。")
    last = cfg["last_run"]
    if type(last) not in (int, float) or not math.isfinite(last) or last < 0:
        raise ValueError("上次清理时间无效。")
    return dict(enabled=cfg["enabled"], keep_days=cfg["keep_days"],
                interval_days=cfg["interval_days"], last_run=float(last))


def load_settings():
    path = store.HOME / "settings.json"
    try:
        _directory(path.parent)
        try:
            item = _item(path)
        except FileNotFoundError:
            return _DEFAULTS.copy()
        if item.size <= 16384:
            return _settings(json.loads(path.read_text(encoding="utf-8")))
    except (OSError, ValueError, TypeError, KeyError, OverflowError, RecursionError):
        pass
    # 损坏或不可读不能当成首次启动。保留原文件，等待用户重新确认。
    return dict(_DEFAULTS, enabled=False)


def save_settings(cfg):
    path = store.HOME / "settings.json"
    _directory(path.parent)
    try:
        _item(path)
    except FileNotFoundError:
        pass
    if "last_run" not in cfg:
        cfg = dict(cfg, last_run=load_settings()["last_run"])
    store.atomic(path, _settings(cfg))


def _collect(steps, used):
    store.validate_steps(steps)
    for step in steps:
        if "image" in step:
            used.add(step["image"])


def _references(flow, ids, used):
    ids.add(store.checkid(flow["id"]))
    _collect(flow["steps"], used)
    _collect(flow["schedule"].get("approved", []), used)


def scan(flows, history, keep_days, *, automatic=False):
    if type(keep_days) is not int or keep_days not in KEEP_DAYS:
        raise ValueError("日志保留时间无效。")
    sizes = dict.fromkeys(("flows", "images", "logs", "temp"), 0)
    groups = {key: [] for key in ("images", "logs", "orphan", "temp")}
    warnings = []
    now = time.time()
    expired = (now - keep_days * _DAY) * 1e9
    stale = (now - _DAY) * 1e9
    ids, used = set(), set()
    refs_ok = True

    if not automatic:
        try:
            for flow in flows:
                _references(flow, ids, used)
            for steps, _ in history:
                _collect(steps, used)
        except (ValueError, TypeError, KeyError, AttributeError):
            refs_ok = False

    def entries(folder):
        nonlocal refs_ok
        try:
            _directory(folder)
            yield from folder.iterdir()
        except OSError:
            if folder == store.FLOWS:
                refs_ok = False
            warnings.append("部分数据目录不可读或含有链接，已跳过。")

    def record(path, key):
        try:
            item = _item(path)
        except OSError:
            if "存在无法检查的文件或链接，已跳过。" not in warnings:
                warnings.append("存在无法检查的文件或链接，已跳过。")
            return None
        sizes[key] += item.size
        return item

    # 仅处理 storage.atomic 产生的临时文件，绝不搜索用户的导出、下载目录。
    for folder, pattern in ((store.HOME, _SETTINGS_TEMP), (store.FLOWS, _FLOW_TEMP)):
        for path in entries(folder):
            if pattern.fullmatch(path.name):
                item = record(path, "temp")
                if item and item.modified_ns < stale:
                    groups["temp"].append(item)
            elif not automatic and folder == store.FLOWS and path.suffix.lower() == ".json":
                if not record(path, "flows") or not re.fullmatch(rf"{_ID}\.json", path.name):
                    refs_ok = False
                elif refs_ok:
                    try:
                        _references(store.load(path.stem), ids, used)
                    except (OSError, ValueError, TypeError, KeyError, IndexError,
                            OverflowError, AttributeError, RecursionError):
                        refs_ok = False

    if not automatic:
        if not refs_ok:
            warnings.insert(0, "部分流程无法读取，已跳过闲置截图和已删除流程日志。")
        for path in entries(store.IMAGES):
            screenshot = _IMAGE.fullmatch(path.name)
            if screenshot or _PRACTICE.fullmatch(path.name):
                item = record(path, "images")
                if item and refs_ok and screenshot and path.name not in used:
                    groups["images"].append(item)

    # 日志行不含年份，按整份日志最后写入时间判断，避免误删跨年或混有新记录的文件。
    for path in entries(store.LOGS):
        match = _LOG.fullmatch(path.name)
        if match:
            item = record(path, "logs")
            if not item:
                continue
            key = match[1]
            if item.modified_ns < expired:
                groups["logs"].append(item)
            elif not automatic and refs_ok and re.fullmatch(_ID, key) and key not in ids:
                groups["orphan"].append(item)
    return _Report(sizes, groups, list(dict.fromkeys(warnings)), keep_days, automatic)


def remove(report, keys, flows, history):
    """锁内重新判断引用及文件身份。只删除两次扫描均属于所选类别的同一文件。"""
    fresh = scan(flows, history, report.keep_days, automatic=report.automatic)
    count = total = 0
    for key in set(keys) & fresh.groups.keys():
        approved = set(report.groups[key])
        for item in fresh.groups[key]:
            if item not in approved:
                continue
            try:
                _directory(item.path.parent)
                if _item(item.path) != item:
                    continue
                item.path.unlink()
            except OSError:
                continue
            count += 1
            total += item.size
    return count, total
