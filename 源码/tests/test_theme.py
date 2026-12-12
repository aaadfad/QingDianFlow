"""使用隔离数据和隐藏画布核对主题，不注册系统快捷键。"""
import os
from pathlib import Path
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

with tempfile.TemporaryDirectory() as folder,patch.dict(os.environ,QINGDIAN_DATA=folder):
    from PIL import Image
    import main, design, storage, paper


class ThemeTests(unittest.TestCase):
    def test_icon_sizes_and_cutout(self):
        with Image.open(design.APP_ICON) as icon:
            for size in (16,20,24,32,40,48,64,96,128,256):
                self.assertIn((size,size),icon.ico.sizes())
                self.assertEqual(design.logo(size).getpixel((0,0))[3],0)
                self.assertGreater(design.logo(size).getpixel((size//2,size//2))[3],240)

    def test_repeatable_light_grain(self):
        tile=paper.grain(design.BG,192,3)
        self.assertEqual(tile.tobytes(),paper.grain(design.BG,192,3).tobytes())
        self.assertTrue(all(high-low<=6 for low,high in tile.getextrema()))

    def test_controls_repaint_at_multiple_scales(self):
        with tempfile.TemporaryDirectory() as folder:
            home=Path(folder)
            paths={key:home/key.lower() for key in ('FLOWS','LOGS','IMAGES')}
            for path in paths.values():path.mkdir()
            fake=SimpleNamespace(keys={},close=lambda:None)
            with patch.multiple(storage,**paths),patch.multiple(main,**paths), \
                    patch.object(main,'Hotkeys',return_value=fake),patch.object(main.tk.Tk,'deiconify'):
                app=main.Studio()
                try:
                    self.assertFalse(app.winfo_viewable())
                    for factor in (1,1.25,1.5):
                        with patch.object(design,'S',factor),patch.object(main,'S',factor), \
                                patch.object(app.c,'winfo_width',return_value=round(1088*factor)), \
                                patch.object(app.c,'winfo_height',return_value=round(718*factor)):
                            app.paper=paper.Stationery(app)
                            app.paint()
                            sprig=app.paper.sprig
                            self.assertIsNotNone(sprig)
                            first=len(app.c.find_all())
                            app.paint()
                            self.assertIs(app.paper.sprig,sprig)
                            self.assertEqual(len(app.c.find_all()),first)
                            self.assertEqual([h.tag for h in app.hotspots if h.tag and h.tag[0]=='step'],
                                             [('step',i) for i in range(4)])
                            self.assertIn(('library','delay'),[h.tag for h in app.hotspots])
                            app.sidebar.show_flows()
                            app.paint()
                            for x,y,fn in [(60,126,app.create),(1008,40,app.start),
                                           (70,642,app.storage_settings),(940,109,app.capture)]:
                                e=SimpleNamespace(x=x*factor,y=y*factor)
                                self.assertEqual(app.hit(e).command,fn)
                                app.motion(e)
                                app.hide_tip()
                            self.assertLessEqual(len(app.responses),len(app.hotspots))
                            self.assertEqual(len(app.images),2)
                            app.sidebar.show_library()
                finally:app.shutdown()
