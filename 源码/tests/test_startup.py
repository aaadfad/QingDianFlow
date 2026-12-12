"""启动清理与运行锁的集成测试。所有读写都在临时目录。"""
import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ,QINGDIAN_DATA=tmp):
    import main
    import maintenance as m
    import storage as s


class StartupTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root=Path(tmp.name)
        dirs=dict(HOME=root,FLOWS=root/'flows',IMAGES=root/'images',LOGS=root/'logs')
        for folder in dirs.values():folder.mkdir(exist_ok=True)
        for mod in (s,main):
            override=patch.multiple(mod,**dirs)
            override.start()
            self.addCleanup(override.stop)
        self.studio=Mock(busy=False,locked=False,flows=[],history=[],future=[])
        self.studio.grab_current.return_value=None
        self.studio.remove_files.side_effect=lambda *args:main.Studio.remove_files(self.studio,*args)
        self.now=time.time()
        self.expired=self.file(s.LOGS/(s.new_id()+'.prev.log'),40)
        self.active=self.file(s.LOGS/(s.new_id()+'.log'),2)
        self.image=self.file(s.IMAGES/(s.new_id()+'.png'),50)
        self.tmp=self.file(s.FLOWS/(s.new_id()+'.'+s.new_id()+'.tmp'),2)

    def file(self,path,days):
        path.write_bytes(b'sample')
        stamp=self.now-days*86400
        os.utime(path,(stamp,stamp))
        return path

    def due(self):
        m.save_settings(dict(m.load_settings(),last_run=self.now-8*86400))

    def test_first_launch_waits_and_non_due_does_not_scan(self):
        with patch.object(m,'scan') as scan:
            main.Studio.startup_cleanup(self.studio)
            self.assertGreaterEqual(m.load_settings()['last_run'],self.now)
            main.Studio.startup_cleanup(self.studio)
            scan.assert_not_called()
        self.assertTrue(self.expired.exists())

    def test_due_keeps_all_screenshots_and_recent_deleted_flow_logs(self):
        self.due()
        with patch.object(main,'mutex',return_value=11), patch.object(main.win32api,'CloseHandle') as release:
            main.Studio.startup_cleanup(self.studio)
            release.assert_called_once_with(11)
        self.assertFalse(self.expired.exists())
        self.assertFalse(self.tmp.exists())
        self.assertTrue(self.active.exists())
        self.assertTrue(self.image.exists())
        self.assertGreaterEqual(m.load_settings()['last_run'],self.now)
        self.studio.read_log.assert_called_once()
        self.studio.thumbs.clear.assert_not_called()

    def test_running_or_disabled_does_not_clean(self):
        self.due()
        previous=m.load_settings()
        for flag in ('busy','locked'):
            setattr(self.studio,flag,True)
            main.Studio.startup_cleanup(self.studio)
            setattr(self.studio,flag,False)
        with patch.object(main,'mutex',return_value=None):
            main.Studio.startup_cleanup(self.studio)
        self.assertEqual(m.load_settings(),previous)
        m.save_settings(dict(previous,enabled=False))
        with patch.object(m,'scan') as scan:
            main.Studio.startup_cleanup(self.studio)
            scan.assert_not_called()
        self.assertTrue(self.expired.exists())
        self.assertTrue(self.tmp.exists())

    def test_remove_releases_lock_on_failure(self):
        with patch.object(main,'mutex',return_value=11), patch.object(main.win32api,'CloseHandle') as release:
            with patch.object(m,'remove',side_effect=PermissionError):
                with self.assertRaises(PermissionError):
                    main.Studio.remove_files(self.studio,None,('images',))
            release.assert_called_once_with(11)

    def test_saving_settings_restarts_clock_only_on_change(self):
        import cleanup_ui
        self.due()
        initial=m.load_settings()
        with patch.object(cleanup_ui,'settings_form') as dialog:
            main.Studio.storage_settings(self.studio)
            save_options=dialog.call_args.args[-1]
            save_options(initial)
            self.assertEqual(m.load_settings(),initial)
            save_options(dict(initial,keep_days=60,interval_days=30))
        saved=m.load_settings()
        self.assertEqual((saved['keep_days'],saved['interval_days']),(60,30))
        self.assertGreaterEqual(saved['last_run'],self.now)
        self.assertTrue(self.expired.exists())
        self.assertTrue(self.tmp.exists())

    def test_diagnostic_logs_rotate_independently(self):
        for name in ('startup','interface',s.new_id()):
            path=s.LOGS/(name+'.log')
            prev=s.LOGS/(name+'.prev.log')
            prev.write_bytes(b'old')
            path.write_bytes(b'x'*512001)
            with s.log_writer(name) as out:out.write('记录')
            self.assertEqual(path.read_text(encoding='utf-8'),'记录')
            self.assertEqual(prev.stat().st_size,512001)
        with self.assertRaises(ValueError):s.log_writer('../other')
        with self.assertRaises(ValueError):s.log('startup','x')
