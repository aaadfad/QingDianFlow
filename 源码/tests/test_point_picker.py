"""使用隐藏的 Tk 控件和临时模板，验证编辑、存储和执行的坐标一致。"""
import os
import tempfile
import tkinter as tk
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, QINGDIAN_DATA=tmp):
    from PIL import Image
    import editors, engine, storage, transfer
    from point_picker import PointPicker, axis_pixel, view_axis


class PointTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = tk.Tk()
        cls.root.withdraw()
        cls.addClassCleanup(cls.root.destroy)

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name)
        dirs = patch.multiple(storage, FLOWS=self.path, IMAGES=self.path)
        dirs.start()
        self.addCleanup(dirs.stop)
        self.image = Image.new("RGB",(880,117),"white")
        self.image.putpixel((12,73),(10,20,30))

    def picker(self,options=None,large=False):
        p = PointPicker(self.root,self.image,options or {},large=large)
        self.addCleanup(p.destroy)
        p.canvas.winfo_width = lambda: 440
        p.canvas.winfo_height = lambda: 84
        p.render()
        return p

    def test_zoom_mapping_at_edges_and_center(self):
        for size in (10,117,880,3840):
            for point in (0,size//2,size-1):
                for scale in (1,2,4,8,16):
                    first,count,shown = view_axis(size,413,point,scale)
                    self.assertLessEqual(shown,413)
                    self.assertTrue(first<=point<first+count<=size)
                    x = 15+(point-first)*scale+scale//2
                    self.assertEqual(axis_pixel(x,15,shown,first,count),point)
            self.assertEqual(view_axis(size,413,0,413/size),(0,size,413))

    def test_drag_nudge_and_reset_without_changing_template(self):
        p = self.picker()
        original = self.image.tobytes()
        self.assertEqual(p.point,(440,58))
        l,t,w,h = p.rect
        p.press(SimpleNamespace(x=l-1,y=t))
        self.assertFalse(p.dragging)
        p.press(SimpleNamespace(x=l+w//4,y=t+h//3))
        self.assertLessEqual(abs(p.point[0]-220),2)
        p.release(SimpleNamespace(x=l+w+10,y=t-10))
        self.assertEqual(p.point,(879,0))
        p.nudge(1,0)
        p.nudge(0,1)
        self.assertEqual(p.point,(879,1))
        self.assertEqual(p.offsets(),dict(offset_x=439,offset_y=-57))
        p.reset()
        self.assertEqual(p.point,(440,58))
        self.assertEqual(self.image.tobytes(),original)

    def test_zoom_and_existing_outside_offset(self):
        p = self.picker(dict(offset_x=501),large=True)
        self.assertEqual(p.point,(941,58))
        self.assertFalse(p.canvas.find_withtag("pointer"))
        self.assertEqual(p.offsets()["offset_x"],501)
        p.reset()
        p.change_zoom(8)
        left,top,_,_ = p.rect
        x,y,_,_ = p.box
        p.press(SimpleNamespace(x=left+8,y=top))
        self.assertEqual(p.point,(x+1,y))
        p.nudge(0,-1)
        self.assertEqual(p.point,(x+1,y-1))
        self.assertTrue(p.canvas.find_withtag("pointer"))

    def test_wait_hides_marker_and_drops_offset(self):
        p = self.picker(dict(offset_y=-11))
        p.enable(False)
        self.assertFalse(p.canvas.find_withtag("pointer"))
        for kind in ("wait","gone","if_image"):
            self.assertEqual(editors._visual_options(kind,p.offsets()),{})
        p.enable(True)
        self.assertEqual(p.point,(440,47))
        for kind in ("click","move","right","double"):
            self.assertEqual(editors._visual_options(kind,p.offsets()),dict(offset_y=-11))

    def test_zip_and_storage_keep_pixel_and_threshold(self):
        storage_path = storage.template("demo.png")
        self.image.save(storage_path)
        f = storage.new_flow("测试")
        step = dict(kind="move",image="demo.png",title="练习",score=.50,timeout=3,
                    offset_x=-305,offset_y=24)
        f["steps"] = [step]
        storage.save(f)
        transfer.export_flow(storage.load(f["id"]),self.path/"流程.zip")
        copied = transfer.import_flow(self.path/"流程.zip")["steps"][0]
        p = self.picker(copied)
        self.assertEqual(copied["score"],.50)
        self.assertEqual(p.point,(135,82))
        self.assertEqual(engine.pointer_point(*self.image.size,**p.offsets()),p.point)
        for score in (.4999,1.001):
            with self.assertRaises(ValueError): storage.validate_steps([dict(step,score=score)])
        for score in (.50,.749,.93,1):
            storage.validate_steps([dict(step,score=score)])

    def test_edit_and_recapture(self):
        self.image.save(storage.template("original.png"))
        step = dict(kind="click",name="例",image="original.png",exe="example.exe",title="测试",
                    offset_x=-300,offset_y=12,region=[10,10,960,240],score=.68,timeout=3)
        def show(dialog,focus):
            picker = next(c for c in dialog.body.winfo_children() if isinstance(c,PointPicker))
            point = picker.point
            dialog.destroy()
            return point
        with patch.object(editors.Sheet,"show",show):
            self.assertEqual(editors.step_form(self.root,"click",step),(140,70))
            self.assertEqual(editors.step_form(self.root,"click",step,(self.image,{})),(440,58))
        self.assertEqual(step["offset_x"],-300)

    def test_close_releases_images_and_tcl_traces(self):
        names = set(self.root.image_names())
        def close(dialog,focus):
            picker = next(c for c in dialog.body.winfo_children() if isinstance(c,PointPicker))
            picker.canvas.winfo_width = lambda: 440
            picker.canvas.winfo_height = lambda: 84
            picker.render()
            traces = list(dialog._traces)
            self.assertEqual(len(traces),2)
            dialog.destroy()
            self.assertTrue(all(not var.trace_info() for var,_ in traces))
            self.assertIsNone(picker.source)
            self.assertEqual(set(self.root.image_names()),names)
        with patch.object(editors.Sheet,"show",close):
            for _ in range(3):
                editors.step_form(self.root,"move",picture=(self.image,{}))

    def test_save_keeps_real_dpi_and_never_invents_a_scale(self):
        self.image.save(storage.template("original.png"))
        step = dict(kind="move",image="original.png",title="练习",score=.7,timeout=3)
        def buttons(dialog, ok, *args):
            dialog.submit = ok
        def submit(dialog,focus):
            picker = next(c for c in dialog.body.winfo_children() if isinstance(c,PointPicker))
            picker.nudge(-1,0)
            dialog.submit()
            return dialog.result
        with patch.object(editors.Sheet,"show",submit), patch.object(editors.Sheet,"buttons",buttons):
            saved = editors.step_form(self.root,"move",step)
            self.assertNotIn("dpi",saved)
            self.assertEqual((saved["offset_x"],saved["score"]),(-1,.7))
            saved = editors.step_form(self.root,"move",dict(step,dpi=120))
            self.assertEqual(saved["dpi"],120)
