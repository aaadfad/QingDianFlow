"""不接触桌面或调度器。所有鼠标、按键、窗口、时钟和识图操作均由替身提供。"""
import os
import queue
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, call, patch

with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ,QINGDIAN_DATA=folder):
    import engine as e
    import runner_ui


def picture(kind="click",**kw):
    return dict(dict(kind=kind,image="test.png",title="目标",score=.93,timeout=1),**kw)


class Clock:
    def __init__(self):
        self.now=0
        self.stopped=False
        self.on_wait=lambda:None

    def wait(self,seconds):
        self.now+=seconds
        self.on_wait()

    def is_set(self): return self.stopped
    def set(self): self.stopped=True


class EngineTests(unittest.TestCase):
    def setUp(self):
        self.clock=Clock()
        self.foreground=8
        self.paused=threading.Event()
        self.log=[]
        self.locator=Mock(tempsize=(20,10),dedup_radius=5,part_score=.9672)
        self.locator._load_template.return_value=SimpleNamespace(shape=(10,20,3))
        self.locator.find_all.return_value=[(-170,30)]
        self.driver=Mock()
        self.driver.ScreenEngine.return_value=self.locator
        self.gui=Mock()
        self.gui.GetForegroundWindow.side_effect=lambda:self.foreground
        self.gui.GetWindowRect.return_value=(-200,0,400,300)
        self.gui.IsIconic.return_value=False
        self.gui.GetCursorPos.return_value=(-160,35)
        self.gui.GetWindowText.return_value="目标"
        self.api=Mock()
        user=Mock()
        user.GetDpiForWindow.return_value=96
        user.GetAsyncKeyState.return_value=0
        self.wins=Mock(return_value=[8])
        self.point=Mock(return_value=8)
        self.patch=patch.multiple(e,
            template=lambda _:Path(__file__),load_ic=lambda:self.driver,
            screen=lambda:(-1920,0,3840,1080),G=self.gui,win32api=self.api,
            WP=SimpleNamespace(GetWindowThreadProcessId=lambda h:(1,9)),
            u=user,unlocked=lambda:True,looks_like=lambda *a:True,find_windows=self.wins,
            top_at=self.point,unicode_char=Mock(),foreground=lambda w,*a:True,
            time=SimpleNamespace(monotonic=lambda:self.clock.now,time_ns=lambda:1))
        self.patch.start()
        self.addCleanup(self.patch.stop)
        self.runner=e.Runner(self.clock,self.log.append,paused=self.paused)

    def run_steps(self,*steps,start=0):
        self.runner.execute(list(steps),countdown=0,start=start)

    def test_text_modes_require_an_anchor_and_valid_payload(self):
        focus=dict(kind="focus",title="目标")
        for step in [dict(kind="type",value="内容"),dict(kind="replace_text",value="新值"),
                     dict(kind="clear_text")]:
            e.check_flow([focus,step])
            with self.assertRaises(e.Halt): e.check_flow([focus,step],start=1)
        for step in [dict(kind="clear_text",value=""),dict(kind="replace_text",value=""),
                     dict(kind="replace_text",value="\n\t"),dict(kind="type",value="旧值",mode="clear")]:
            with self.assertRaises(e.Halt): e.check_flow([focus,step])
            with self.assertRaises(e.Halt): self.runner._act(step)
        e.u.SendInput.assert_not_called()
        self.api.keybd_event.assert_not_called()

    def test_append_preserves_original_unicode_path(self):
        with patch.object(e,"_FocusedEditor") as ui:
            self.run_steps(dict(kind="focus",title="目标"),dict(kind="type",value="甲\t😀\n乙"))
            ui.assert_not_called()
        self.assertEqual(e.unicode_char.call_args_list,[call("甲"),call("😀"),call("乙")])
        self.assertEqual([a.args[0] for a in self.api.keybd_event.call_args_list],[9,9,13,13])

    def test_replace_and_clear_use_a_single_targeted_write_each(self):
        editor=Mock(value=True)
        with patch.object(e,"_FocusedEditor",return_value=editor):
            text="报表 {今天} 😀"
            self.run_steps(dict(kind="focus",title="目标"),dict(kind="replace_text",value=text),
                           dict(kind="clear_text"))
        self.assertEqual(editor.set_value.call_args_list,[call(e.dates(text)),call("")])
        editor.select_all.assert_not_called()
        e.unicode_char.assert_not_called()
        self.api.keybd_event.assert_not_called()
        e.u.SendInput.assert_not_called()
        self.assertNotIn("报表","".join(self.log))

    def test_direct_write_failure_does_not_trigger_fallback(self):
        editor=Mock(value=True)
        editor.set_value.side_effect=OSError("敏感内容")
        with patch.object(e,"_FocusedEditor",return_value=editor),self.assertRaises(e.Halt) as error:
            self.run_steps(dict(kind="focus",title="目标"),dict(kind="replace_text",value="新内容"))
        self.assertNotIn("敏感内容",str(error.exception))
        editor.set_value.assert_called_once()
        editor.select_all.assert_not_called()
        e.unicode_char.assert_not_called()
        e.u.SendInput.assert_not_called()

    def test_rich_editor_requires_entire_selection_before_overwrite(self):
        editor=Mock(value=False)
        with patch.object(e,"_FocusedEditor",return_value=editor):
            self.run_steps(dict(kind="focus",title="目标"),dict(kind="replace_text",value="甲乙"))
        editor.verify_selection.assert_called_once()
        self.assertEqual(e.unicode_char.call_args_list,[call("甲"),call("乙")])
        e.u.SendInput.assert_not_called()
        self.api.keybd_event.assert_not_called()
        e.u.SendInput.return_value=2
        with patch.object(e,"_FocusedEditor",return_value=editor):
            self.run_steps(dict(kind="focus",title="目标"),dict(kind="clear_text"))
        events=e.u.SendInput.call_args.args[1]
        self.assertEqual([(v.u.key.vk,v.u.key.flags) for v in events],[(8,0),(8,e.C.KEYEVENTF_KEYUP)])
        editor.verify_selection.return_value=False
        with patch.object(e,"_FocusedEditor",return_value=editor):
            self.run_steps(dict(kind="focus",title="目标"),dict(kind="clear_text"))
        e.u.SendInput.assert_called_once()

    def test_pause_stop_or_changed_focus_does_not_erase_selection(self):
        self.runner.set_anchor(8)
        for outcome in ("pause","stop","window","control","selection"):
            with self.subTest(outcome=outcome):
                self.clock.stopped=False
                self.paused.clear()
                self.foreground=8
                editor=Mock(value=False)
                if outcome=="pause": editor.select_all.side_effect=self.paused.set
                elif outcome=="stop": editor.select_all.side_effect=self.clock.set
                elif outcome=="window": editor.verify_selection.side_effect=lambda:setattr(self,"foreground",9)
                elif outcome=="control": editor.verify.side_effect=[None,e.Halt("焦点已改变")]
                else: editor.verify_selection.side_effect=e.Halt("选区已改变")
                with patch.object(e,"_FocusedEditor",return_value=editor),self.assertRaises(e.Halt):
                    self.runner._act(dict(kind="clear_text"))
                editor.set_value.assert_not_called()
                e.u.SendInput.assert_not_called()
                self.api.keybd_event.assert_not_called()

    def test_cross_process_editor_must_belong_to_the_activated_window(self):
        editor=e._FocusedEditor.__new__(e._FocusedEditor)
        editor.element=1
        editor.client=2
        editor._object=Mock(side_effect=lambda *a,**kw:3 if a[1]==16 else 4)
        def hwnd(item,method,out):
            self.assertEqual(method,36)
            out[0]=33 if item==4 else None
        self.gui.IsWindow.return_value=True
        self.gui.GetAncestor.return_value=8
        with patch.object(e,"_uia_int",return_value=333),patch.object(e,"_uia",side_effect=hwnd):
            self.assertTrue(editor.belongs_to(8,9))
            self.assertFalse(editor.belongs_to(7,9))
            editor._object.side_effect=lambda *a,**kw:None
            self.assertFalse(editor.belongs_to(8,9))

    def test_editor_rejects_password_disabled_and_unfocused_fields(self):
        editor=e._FocusedEditor.__new__(e._FocusedEditor)
        editor.element=1
        for flags in ([1,1,1],[1,0],[0]):
            with patch.object(e,"_uia_int",side_effect=flags),self.assertRaises(e.Halt):
                editor.verify()

    def test_deadline_prevents_late_match_and_late_click(self):
        def miss(*args,**kwargs):
            self.clock.wait(.32)
            self.locator.best=.82
            return []
        self.locator.find_all.side_effect=miss
        with self.assertRaisesRegex(e.Halt,"82.00%.*93%"):
            self.run_steps(picture(timeout=.5))
        self.assertEqual(self.locator.find_all.call_count,1)
        self.assertAlmostEqual(self.clock.now,.5)
        def late(*args,**kwargs):
            self.clock.wait(.51)
            return [(-170,30)]
        self.locator.find_all.side_effect=late
        with self.assertRaises(e.Halt): self.run_steps(picture(timeout=.5))
        self.driver.mouse_moveto.assert_not_called()
        self.driver.mouse_left_click.assert_not_called()

    def test_relative_region_offset_and_confirmation(self):
        self.gui.GetCursorPos.return_value=(-138,32)
        self.run_steps(picture(region=[20,10,80,40],offset_x=22,offset_y=-3))
        areas=[call.kwargs["area_real"] for call in self.locator.find_all.call_args_list]
        self.assertEqual(areas,[(-180,10,80,40),(-170,30,20,10)])
        self.driver.mouse_moveto.assert_called_once_with(-138,32)
        self.driver.mouse_left_click.assert_called_once_with(k=1)

    def test_probe_score_and_pointer_at_half_threshold(self):
        self.runner.probe=True
        self.assertEqual(e.pointer_point(21,11),(10,5))
        for op in ("click","double","right","move"):
            self.run_steps(picture(op,score=.5,offset_x=-10,offset_y=-5))
            self.assertEqual(self.runner.probe_point,(-170,30))
            self.assertIn("匹配度 96.72% · 最低 50% · 截图内落点 (0, 0)",self.runner.probe_result)
        self.run_steps(picture(score=.675,offset_x=22,offset_y=-8))
        self.assertEqual(self.runner.probe_point,(-138,27))
        self.assertIn("最低 67.5% · 截图外落点 (32, -3)",self.runner.probe_result)
        self.driver.mouse_moveto.assert_not_called()
        self.driver.mouse_left_click.assert_not_called()
        self.driver.mouse_right_click.assert_not_called()
        with self.assertRaisesRegex(e.Halt,"50%"):
            self.run_steps(picture(score=.4999))
        self.assertIn("99.99%",e._match_text(.99999994,1))
        self.assertIn("100.00%",e._match_text(1,1))
        self.assertIn("92.99%",e._match_text(.92999994,.93))

    def test_probe_wait_and_gone_only_highlight_the_picture(self):
        self.runner.probe=True
        self.run_steps(picture())
        for op in ("wait","gone"):
            self.run_steps(picture(op,score=.5,offset_x=100,require_seen=True))
            self.assertEqual(self.runner.pos,(-170,30,20,10))
            self.assertIsNone(self.runner.probe_point)
            self.assertNotIn("落点",self.runner.probe_result)
            self.assertIn("96.72%",self.runner.probe_result)
        with self.assertRaises(e.Halt):
            self.run_steps(picture(),dict(kind="keys",value="Enter"))
        self.driver.mouse_moveto.assert_not_called()
        self.api.keybd_event.assert_not_called()

    def test_probe_uses_highest_seam_peak_and_not_an_old_score(self):
        self.gui.GetWindowRect.return_value=(0,0,1500,900)
        # 第一片最后一个候选 y=514，第二片首个 y=515。两者是同一个按钮。
        def find(*args,**kwargs):
            self.locator.best=.9999
            left,top,_,_=kwargs["area_real"]
            self.locator.part_score=.9567 if top else .72
            return [(200,515)] if top else [(201,514)]
        self.locator.find_all.side_effect=find
        self.runner.probe=True
        self.run_steps(picture(score=.5))
        self.assertEqual(self.runner.pos,(200,515,20,10))
        self.assertEqual(self.runner.probe_point,(210,520))
        self.assertIn("95.67%",self.runner.probe_result)
        self.driver.mouse_moveto.assert_not_called()

    def test_low_score_still_rejects_multiple_hits_and_cover(self):
        self.runner.probe=True
        self.locator.find_all.return_value=[(-170,30),(100,120)]
        with self.assertRaisesRegex(e.Halt,"96.72%.*最低 50%.*多处"):
            self.run_steps(picture(score=.5))
        self.runner.probe=False
        with self.assertRaisesRegex(e.Halt,"多处"):
            self.run_steps(picture(score=.5,skip=True))
        self.locator.find_all.return_value=[(-170,30)]
        self.point.side_effect=[8,9]
        with self.assertRaisesRegex(e.Halt,"遮挡"):
            self.run_steps(picture(score=.5,offset_x=22))
        self.driver.mouse_moveto.assert_not_called()
        self.driver.mouse_left_click.assert_not_called()

    def test_probe_result_survives_session_cleanup(self):
        s=runner_ui.Session.__new__(runner_ui.Session)
        s.events=queue.Queue()
        s.f={"id":"test","steps":[picture()]}
        s.scheduled=s.step_mode=False
        s.probe=self.runner.probe=True
        s.engine=self.runner
        s.start=s.countdown=0
        s.record=Mock(return_value=True)
        s.work()
        _,(code,result)=s.events.get_nowait()
        self.assertEqual(code,0)
        self.assertIn("96.72%",result)
        self.assertIn("落点 (10, 5)",result)
        s.record.assert_called_with(result)
        self.assertIsNone(self.runner.locator)

    def test_probe_marker_uses_absolute_screen_point(self):
        gui=Mock()
        with patch.multiple(runner_ui,tk=Mock(),G=gui,px=lambda x:x):
            runner_ui.flash(Mock(),(-170,30,20,10),(-138,27))
            self.assertEqual(gui.SetWindowPos.call_count,5)
            x,y,w,h=gui.SetWindowPos.call_args.args[2:6]
            self.assertEqual((x+w//2,y+h//2),(-138,27))
            gui.reset_mock()
            runner_ui.flash(Mock(),(-170,30,20,10))
            self.assertEqual(gui.SetWindowPos.call_count,4)

    def test_bad_offset_or_cover_cannot_be_skipped(self):
        with self.assertRaises(e.Halt): self.run_steps(picture(skip=True,offset_x=-1000))
        self.point.return_value=9
        with self.assertRaises(e.Halt): self.run_steps(picture(skip=True,retries=2))
        self.driver.mouse_left_click.assert_not_called()

    def test_pause_discards_old_hit_and_excludes_pause_time(self):
        def detect(*args,**kwargs):
            if self.locator.find_all.call_count==1:
                self.paused.set()
                return [(-160,30)]
            return [(-170,30)]
        self.clock.on_wait=lambda:self.paused.clear() if self.clock.now>3 else None
        self.locator.find_all.side_effect=detect
        self.run_steps(picture(timeout=.5))
        self.assertEqual(self.locator.find_all.call_count,3)
        self.driver.mouse_moveto.assert_called_once_with(-160,35)
        self.driver.mouse_left_click.assert_called_once()

    def test_pause_foreground_and_stop(self):
        self.paused.set()
        def switch():
            self.paused.clear()
            self.foreground=17
        self.clock.on_wait=switch
        with self.assertRaisesRegex(e.Halt,"暂停期间"): self.runner.poll()
        self.paused.set()
        self.clock.on_wait=self.clock.set
        with self.assertRaises(e.Cancelled): self.runner.poll()

    def test_gone_requires_seen_and_two_misses(self):
        self.locator.find_all.return_value=[]
        with self.assertRaisesRegex(e.Halt,"未见图片"):
            self.run_steps(picture("gone",require_seen=True))
        self.locator.find_all.side_effect=[[],[(-170,30)],[],[]]
        self.run_steps(picture("gone",require_seen=True,timeout=3))
        self.driver.mouse_moveto.assert_not_called()

    def test_branch_repeats_and_step_mode(self):
        self.runner.step_mode=True
        pauses=[]
        def resume():
            if self.paused.is_set():
                pauses.append(self.runner.current)
                self.paused.clear()
        self.clock.on_wait=resume
        self.locator.find_all.return_value=[]
        self.run_steps(dict(kind="repeat",count=2),picture("if_image"),
                       picture(),dict(kind="end"),dict(kind="delay",seconds=.1),dict(kind="end"))
        self.assertEqual(pauses,[1,4,1])
        self.assertEqual(self.runner.current,4)
        self.driver.mouse_left_click.assert_not_called()

    def test_limited_conditional_loop(self):
        self.locator.find_all.side_effect=[[(-170,30)],[(-170,30)],[],[],[]]
        self.run_steps(picture("if_image",limit=4,timeout=.5),dict(kind="delay",seconds=.1),
                       dict(kind="end"),dict(kind="delay",seconds=.2))
        self.assertEqual(sum(line.startswith("2/4") for line in self.log),2)
        self.assertEqual(self.runner.current,3)
        self.locator.find_all.side_effect=None
        self.log.clear()
        self.run_steps(picture("if_image",limit=3),dict(kind="delay",seconds=.1),dict(kind="end"))
        self.assertEqual(sum(line.startswith("2/3") for line in self.log),3)

    def test_preflight_rejects_incomplete_context(self):
        repeat=dict(kind="repeat",count=2)
        end=dict(kind="end")
        key=dict(kind="keys",value="Enter")
        steps=[repeat,picture(),end]
        for seq,start in ((steps,1),(steps,2),(steps+[key],0),([picture(),key],1),
                          ([picture("if_image"),picture(),end,key],0),([repeat],0)):
            with self.assertRaises(e.Halt): e.check_flow(seq,start)
        with self.assertRaisesRegex(e.Halt,"每轮"):
            e.check_flow([dict(kind="focus",title="窗口"),repeat,key,picture(),end])
        self.assertEqual(e.parse_keys("Ctrl+F8"),[17,119])
        for key in ("F8","F11","F12","Alt+F11"):
            with self.assertRaises(e.Halt): e.parse_keys(key)

    def test_timeout_after_move_never_retries(self):
        self.driver.mouse_moveto.side_effect=lambda x,y:self.clock.wait(.49)
        with self.assertRaisesRegex(e.Halt,"点击前超时"):
            self.run_steps(picture(skip=True,retries=2,timeout=.5))
        self.driver.mouse_moveto.assert_called_once()
        self.driver.mouse_left_click.assert_not_called()

    def test_skip_does_not_reuse_earlier_focus(self):
        self.locator.find_all.return_value=[]
        with self.assertRaisesRegex(e.Halt,"输入目标"):
            self.run_steps(dict(kind="focus",title="目标"),picture(skip=True),dict(kind="keys",value="Enter"))
        self.api.keybd_event.assert_not_called()

    def test_retry_only_unmatched_image(self):
        self.locator.find_all.side_effect=[[],[],[(-170,30)],[(-170,30)]]
        self.run_steps(picture(retries=1,timeout=.5))
        self.driver.mouse_left_click.assert_called_once()
        self.wins.return_value=[]
        with self.assertRaisesRegex(e.Halt,"目标窗口"):
            self.run_steps(picture("if_image",skip=True),dict(kind="end"))
        self.wins.return_value=[8]
        self.locator.find_all.side_effect=None
        self.locator.find_all.return_value=[(-170,30),(-90,30)]
        with self.assertRaisesRegex(e.Halt,"多处"):
            self.run_steps(picture("if_image"),dict(kind="end"))

    def test_stable_download_ignore_temp_and_reuse(self):
        with tempfile.TemporaryDirectory() as folder:
            delay=dict(kind="download",folder=folder,pattern="*",stable=1,timeout=2)
            Path(folder,"a.crdownload").write_bytes(b"unfinished")
            Path(folder,"~$office.xlsx").write_bytes(b"lock")
            Path(folder,"empty.xlsx").touch()
            with self.assertRaises(e.WaitTimeout): self.run_steps(delay)
            p=Path(folder,"test.xlsx")
            p.write_bytes(b"data")
            self.run_steps(delay)
            with self.assertRaises(e.WaitTimeout): self.runner.download(delay)
            p.write_bytes(b"updated")
            self.assertTrue(self.runner.download(delay))

    def test_strip_boundaries_cover_every_possible_match_once(self):
        rect=(-3840,-400,3840,2160)
        areas=list(e._strips(rect,92,59))
        self.assertGreater(len(areas),1)
        rows=[i for x,y,w,h in areas for i in range(y,y+h-59+1)]
        self.assertEqual(rows,list(range(-400,-400+2160-59+1)))

    def test_region_capture_cleans_up_on_failure_and_success(self):
        user,gdi,np,cv=Mock(),Mock(),Mock(),Mock()
        user.GetDC.return_value=101
        gdi.CreateCompatibleDC.return_value=102
        gdi.SelectObject.return_value=104
        pixels=e.c.create_string_buffer(80)
        def create(dc,info,mode,pointer,*args):
            pointer._obj.value=e.c.addressof(pixels)
            return 103
        gdi.CreateDIBSection.side_effect=create
        with patch.object(e.c,"WinDLL",side_effect=[user,gdi]):
            capture=e._region_grabber(np,cv)
        gdi.BitBlt.side_effect=[False,True]
        with self.assertRaises(OSError): capture((-202,1,5,4))
        self.assertIs(capture((-202,1,5,4)),cv.cvtColor.return_value)
        gdi.BitBlt.assert_called_with(102,0,0,5,4,101,-202,1,e.C.SRCCOPY)
        for cleanup in (user.ReleaseDC,gdi.DeleteDC,gdi.DeleteObject):
            self.assertEqual(cleanup.call_count,2)

    def test_scroll_requires_mouse_in_target(self):
        focus=dict(kind="focus",title="目标")
        scroll=dict(kind="scroll",lines=-3)
        self.run_steps(focus,scroll)
        self.api.mouse_event.assert_called_once_with(e.C.MOUSEEVENTF_WHEEL,0,0,-360,0)
        self.point.return_value=7
        with self.assertRaises(e.Halt): self.run_steps(focus,scroll)
        self.api.mouse_event.assert_called_once()


if __name__=="__main__":
    unittest.main()
