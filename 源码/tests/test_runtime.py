"""检查运行对象能在完成时释放。测试不创建窗口、不注册热键、不访问实际流程。"""
import os
import queue
import tempfile
import threading
import unittest
import weakref
from types import SimpleNamespace
from unittest.mock import Mock, patch

with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ,QINGDIAN_DATA=folder):
    import runner_ui as ui
    import engine as e


class RuntimeTests(unittest.TestCase):
    def setUp(self):
        self.app=SimpleNamespace(state=lambda:"normal",withdraw=Mock(),deiconify=Mock(),
                                 lift=Mock(),focus_force=Mock(),destroy=Mock(),after_cancel=Mock(),
                                 after=lambda ms,fn:fn())
        self.flow={"id":"f"*32,"steps":[{"kind":"wait","name":"检查图片"}]}
        self.api=Mock()
        mocks=patch.multiple(ui,win32api=self.api,log=lambda *a:None,
                             u=SimpleNamespace(GetAsyncKeyState=lambda key:0))
        mocks.start()
        self.addCleanup(mocks.stop)

    def session(self,error=None,scheduled=False):
        class Runner(e.Runner):
            def execute(self,*a,**kw):
                self.current=0
                self.locator=object()
                self._downloads["test"]=(123,456,789)
                self.anchor=8
                self.caption="sample"
                self.say("status")
                if error is not None: raise error("test")

        s=ui.Session.__new__(ui.Session)
        s.app=self.app
        s.f=self.flow
        s.probe=s.step_mode=s.f11_down=False
        s.scheduled=scheduled
        s.busy=True
        s.original_state="normal"
        s.start=s.countdown=0
        s.end=threading.Event()
        s.events=queue.Queue()
        s.handle=42
        s.done=Mock()
        s.strip=s.pause_label=s.msg=Mock()
        s.engine=Runner(s.end,s.say,s.board_request)
        keys=s.hotkeys=ui.Hotkeys.__new__(ui.Hotkeys)
        keys.keys={0x7a:s.toggle_pause}
        keys.closed=False
        keys.hwnd=keys.atom=None
        keys.pending=[]
        return s

    def test_callbacks_and_buffers_released_on_all_exit_paths(self):
        for error,code in [(None,0),(e.Cancelled,2),(e.Halt,1),(RuntimeError,1)]:
            with self.subTest(error=error):
                self.api.reset_mock()
                session=self.session(error)
                runner,keys,done=session.engine,session.hotkeys,session.done
                ref=weakref.ref(session)
                session.work()
                self.assertIsNone(runner.locator)
                self.assertFalse(runner._downloads)
                self.assertFalse(runner.anchor)
                self.assertFalse(runner.caption)
                self.assertIsNone(runner.say)
                self.assertIsNone(runner.demo)
                session.tick()
                self.assertEqual(done.call_args.args[0],code)
                self.assertEqual(runner.current,0)
                self.assertFalse(keys.keys)
                self.assertTrue(keys.closed)
                self.assertTrue(session.events.empty())
                self.assertIsNone(session.done)
                self.assertIsNone(session.f)
                self.assertIsNone(session.app)
                self.assertIsNone(session.strip)
                session.finish(code,"ignored")
                self.api.CloseHandle.assert_called_once_with(42)
                done.assert_called_once()
                del session
                self.assertIsNone(ref())

    def test_scheduled_finish_closes_root_without_editor_callback(self):
        session=self.session(scheduled=True)
        done=session.done
        session.work()
        session.tick()
        self.app.destroy.assert_called_once()
        self.app.deiconify.assert_not_called()
        self.assertEqual(self.app.exitcode,0)
        done.assert_not_called()

    def test_hook_release_is_idempotent_after_window_is_gone(self):
        s=self.session()
        keys=s.hotkeys
        keys.hwnd=5
        keys.atom=8
        keys.instance=11
        keys.pending=[0x7a]
        gui=Mock()
        gui.DestroyWindow.side_effect=ui.pywintypes.error(1400,"DestroyWindow","invalid")
        with patch.object(ui,"G",gui):
            keys.close()
            keys.close()
        gui.UnregisterHotKey.assert_called_once_with(5,0x7a)
        gui.UnregisterClass.assert_called_once_with(8,11)
        self.assertFalse(keys.keys or keys.pending)

    def test_worker_start_failure_releases_pending_timer_and_lock(self):
        self.app.after=lambda ms,callback:"timer"
        toolbar=Mock()
        thread=Mock()
        thread.start.side_effect=RuntimeError("startup")
        keys=Mock()
        with patch.multiple(ui,mutex=lambda tag:42,check_flow=lambda *a,**kw:None,
                            unlocked=lambda:True,Hotkeys=lambda cb:keys,
                            label=lambda *a,**kw:Mock(),tk=SimpleNamespace(
                                Toplevel=lambda *a,**kw:toolbar,TclError=ui.tk.TclError),
                            threading=SimpleNamespace(Event=threading.Event,Thread=lambda **kw:thread),
                            u=SimpleNamespace(GetSystemMetrics=lambda i:(1920,1080)[i])):
            with self.assertRaisesRegex(RuntimeError,"startup"):
                ui.Session(self.app,self.flow)
        self.app.after_cancel.assert_called_once_with("timer")
        self.api.CloseHandle.assert_called_once_with(42)
        keys.close.assert_called_once()
        toolbar.destroy.assert_called_once()


if __name__=="__main__":
    unittest.main()
