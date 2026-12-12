"""所有扫描和删除均限于临时目录，不读用户数据，不启动应用。"""
import json
import os
import stat
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, QINGDIAN_DATA=tmp):
    import maintenance as m
    import storage as s


class MaintenanceTests(unittest.TestCase):
    now = 1_820_000_000

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        home = Path(tmp.name)
        folders = dict(HOME=home, FLOWS=home/"flows", IMAGES=home/"images", LOGS=home/"logs")
        for path in folders.values():
            path.mkdir(exist_ok=True)
        self.enterContext(patch.multiple(s, **folders))
        self.enterContext(patch.object(m.time, "time", return_value=self.now))
        self.settings = home/"settings.json"

    def file(self, path, days=0, content=b"fixture"):
        path.write_bytes(content)
        stamp = self.now - days*86400
        os.utime(path, (stamp, stamp))
        return path

    def image(self):
        return self.file(s.IMAGES/(s.new_id()+".png"))

    def step(self, path):
        return dict(kind="wait", image=path.name, score=.93, timeout=5, title="演示")

    def test_settings_first_read_is_passive_and_saves_last_run(self):
        cfg = m.load_settings()
        self.assertEqual(cfg, dict(enabled=True, keep_days=30, interval_days=7, last_run=0.0))
        self.assertFalse(self.settings.exists())
        m.save_settings(dict(cfg, last_run=self.now))
        m.save_settings(dict(enabled=False, keep_days=90, interval_days=30))
        self.assertEqual(m.load_settings(), dict(enabled=False, keep_days=90,
                                                 interval_days=30, last_run=self.now))
        self.assertFalse(list(s.HOME.glob("*.tmp")))

    def test_invalid_settings_disable_cleaning_without_rewriting(self):
        cfg = m.load_settings()
        for raw in ("{", "null", "[]", "{}", "x"*17000, *(
            json.dumps(dict(cfg, **fields)) for fields in
            (dict(enabled=1), dict(keep_days=0), dict(interval_days=True),
             dict(last_run=-1), dict(last_run=float("nan")))
        )):
            self.settings.write_text(raw, encoding="utf-8")
            self.assertFalse(m.load_settings()["enabled"])
            self.assertEqual(self.settings.read_text(encoding="utf-8"), raw)
        with self.assertRaises(ValueError):
            m.scan([], [], 0)

    def test_log_age_and_category_priority(self):
        disk = s.new_flow("本地")
        s.save(disk)
        memory = s.new_flow("未保存")
        fresh = self.file(s.LOGS/(disk["id"]+".log"), 2, b"01-01 00:00:00   mixed\n")
        self.file(s.LOGS/(memory["id"]+".prev.log"), 1)
        old = self.file(s.LOGS/(disk["id"]+".prev.log"), 31)
        old_orphan = self.file(s.LOGS/(s.new_id()+".log"), 32)
        deleted = self.file(s.LOGS/(s.new_id()+".prev.log"), 1)
        error = self.file(s.LOGS/"interface.prev.log", 38)
        self.file(s.LOGS/"startup.log", 30)
        self.file(s.LOGS/"other.log", 365)
        report = m.scan([memory], [], 30)
        self.assertEqual({i.path for i in report.groups["logs"]}, {old, old_orphan, error})
        self.assertEqual([i.path for i in report.groups["orphan"]], [deleted])
        self.assertEqual(report.sizes["logs"], fresh.stat().st_size+6*7)
        self.assertEqual(m.remove(report, ["orphan"], [memory], []), (1, 7))
        self.assertFalse(deleted.exists())
        self.assertTrue(old_orphan.exists())

    def test_image_references_include_persisted_memory_approved_and_undo(self):
        a,b,c,d,e,unused = [self.image() for _ in range(6)]
        disk = s.new_flow("磁盘")
        disk["steps"] = [self.step(a)]
        disk["schedule"].update(enabled=True, ticket=s.new_id(), approved=[self.step(b)])
        s.save(disk)
        memory = s.new_flow("内存")
        memory["steps"] = [self.step(c)]
        memory["schedule"]["approved"] = [self.step(d)]
        history = [([self.step(e)], 0)]
        demo = self.file(s.IMAGES/"practice_click_300.png")
        other = self.file(s.IMAGES/"personal.png")
        report = m.scan([memory], history, 30)
        self.assertFalse(report.warnings)
        self.assertEqual([i.path for i in report.groups["images"]], [unused])
        self.assertEqual(report.sizes["images"], 7*7)
        self.assertEqual(report.sizes["flows"], next(s.FLOWS.glob("*.json")).stat().st_size)
        self.assertEqual(m.remove(report, ["images"], [memory], history), (1, 7))
        self.assertEqual(set(s.IMAGES.iterdir()), {a,b,c,d,e,demo,other})

    def test_automatic_has_no_image_or_recent_orphan_candidates(self):
        old = self.file(s.LOGS/(s.new_id()+".log"), 31)
        orphan = self.file(s.LOGS/(s.new_id()+".log"), 1)
        image = self.image()
        stale = self.file(s.FLOWS/(s.new_id()+"."+s.new_id()+".tmp"), 2)
        settings_temp = self.file(s.HOME/("settings."+s.new_id()+".tmp"), 2)
        fresh = self.file(s.FLOWS/(s.new_id()+"."+s.new_id()+".tmp"), .5)
        protected = [self.file(folder/name, 365) for folder,name in (
            (s.HOME, "personal.tmp"), (s.FLOWS, s.new_id()+".tmp"),
            (s.LOGS, "notes.tmp"), (s.IMAGES, "images.tmp"),
            (s.HOME, "other."+s.new_id()+".tmp")
        )]
        self.file(s.FLOWS/(s.new_id()+".json"), 200, b"{")
        with patch.object(s, "load", side_effect=AssertionError("自动清理不读流程内容")):
            report = m.scan([], [], 30, automatic=True)
            self.assertFalse(report.groups["images"] or report.groups["orphan"])
            self.assertEqual(report.sizes["temp"], 3*7)
            self.assertEqual(m.remove(report, report.groups, [], []), (3, 21))
        self.assertTrue(all(p.exists() for p in [image, orphan, fresh, *protected]))
        self.assertTrue(all(not p.exists() for p in [old, stale, settings_temp]))

    def test_corrupt_flow_blocks_reference_based_deletion_only(self):
        self.file(s.FLOWS/(s.new_id()+".json"), 10, b"{")
        image = self.image()
        orphan = self.file(s.LOGS/(s.new_id()+".log"))
        self.file(s.LOGS/"startup.prev.log", 90)
        report = m.scan([], [], 30)
        self.assertTrue(report.warnings)
        self.assertEqual(m.remove(report, report.groups, [], []), (1, 7))
        self.assertTrue(image.exists() and orphan.exists())

    def test_recheck_changed_removed_referenced_and_new_files(self):
        referenced, replaced, vanished = self.image(), self.image(), self.image()
        changed = self.file(s.LOGS/"startup.log", 60)
        future_flow = s.new_flow("恢复")
        restored = self.file(s.LOGS/(future_flow["id"]+".log"))
        report = m.scan([], [], 30)
        self.file(changed, 60, b"added line")
        os.replace(self.image(), replaced)  # 同名、同大小、同修改时间，文件身份已变。
        vanished.unlink()
        new = self.image()
        future_flow["steps"] = [self.step(referenced)]
        s.save(future_flow)
        self.assertEqual(m.remove(report, report.groups, [], []), (0, 0))
        self.assertTrue(all(p.exists() for p in [referenced, replaced, new, changed, restored]))

    def test_hardlinks_and_reparse_entries_are_protected(self):
        target = self.file(s.HOME/"private.data", 90)
        os.link(target, s.LOGS/"startup.log")
        os.link(target, self.settings)
        self.assertFalse(m.load_settings()["enabled"])
        with self.assertRaises(OSError):
            m.save_settings(dict(enabled=True, keep_days=7, interval_days=1, last_run=0))
        image = self.image()
        report = m.scan([], [], 30)
        original = Path.lstat
        for unsafe in (image, s.IMAGES, s.HOME):
            def linked(path):
                if path == unsafe:
                    st = original(path)
                    return SimpleNamespace(st_mode=st.st_mode, st_file_attributes=stat.FILE_ATTRIBUTE_REPARSE_POINT)
                return original(path)
            with patch.object(Path, "lstat", linked):
                self.assertEqual(m.remove(report, report.groups, [], []), (0, 0))
        self.assertTrue(image.exists() and self.settings.exists() and (s.LOGS/"startup.log").exists())
        self.assertEqual(target.read_bytes(), b"fixture")

    def test_locked_file_does_not_hide_other_results(self):
        stuck = self.file(s.LOGS/"interface.log", 90)
        self.file(s.LOGS/"startup.log", 90)
        report = m.scan([], [], 30)
        original = Path.unlink
        def unlink(path):
            if path == stuck:
                raise PermissionError()
            original(path)
        with patch.object(Path, "unlink", unlink):
            self.assertEqual(m.remove(report, ["logs"], [], []), (1, 7))
        self.assertTrue(stuck.exists())
