"""隔离文件、计划和输入。回归测试不访问用户流程，不创建 Windows 任务。"""
import datetime as dt
import json, os, queue, tempfile, unittest
from types import SimpleNamespace
from pathlib import Path
from unittest.mock import Mock, patch
from zipfile import ZipFile

with tempfile.TemporaryDirectory() as tmp,patch.dict(os.environ,QINGDIAN_DATA=tmp):
    from PIL import Image
    import main, runner_ui, storage as s, transfer


class StudioTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        dirs=dict(HOME=self.root, FLOWS=self.root/'flows', IMAGES=self.root/'images',LOGS=self.root/'logs')
        for p in dirs.values():p.mkdir(exist_ok=True)
        for module in (s,main,runner_ui):
            p=patch.multiple(module,**dirs)
            p.start()
            self.addCleanup(p.stop)
        self.f=s.new_flow("测试")
        self.f["steps"]=[dict(kind='delay',seconds=.5)]
        s.save(self.f)

    def test_date_across_year(self):
        self.assertEqual(s.dates("{今天:YYYYMMDD} {昨天:YYYY/MM/DD} {上月第一天} {近7天起}",dt.date(2026,1,1)),
                         "20260101 2025/12/31 2025-12-01 2025-12-26")
        self.assertEqual(s.dates("{上周日} {上周六} {保留}",dt.date(2026,12,14)),"2026-12-06 2026-12-12 {保留}")

    def test_log_tail_chinese(self):
        path=s.LOGS/(self.f['id']+'.log')
        path.write_text('记录\n'*40000+'最后\n',encoding='utf8')
        self.assertEqual(s.recent(self.f['id'],2),['记录','最后'])
        self.assertEqual(len(s.recent(self.f['id'],300)),300)

    def test_write_failure_still_posts_done(self):
        session=runner_ui.Session.__new__(runner_ui.Session)
        session.events=queue.Queue()
        session.f=self.f
        session.scheduled=session.probe=session.step_mode=False
        session.engine=Mock(current=-1)
        session.start=0
        with patch.object(runner_ui,"log",side_effect=PermissionError):
            session.work()
        kind,(code,text)=session.events.get_nowait()
        self.assertEqual((kind,code),('done',1))
        self.assertIn("不可写",text)
        session.engine.execute.assert_not_called()

    def test_save_failure_does_not_change_steps(self):
        stub=SimpleNamespace(flow=self.f,step=0)
        stub.commit=lambda *args:main.Studio.commit(stub,*args)
        with patch.object(main,'save',side_effect=PermissionError):
            with self.assertRaises(PermissionError):main.Studio.put(stub,dict(kind="repeat",count=4))
        self.assertEqual(self.f,s.load(self.f['id']))
        self.assertEqual(len(self.f["steps"]),1)

    def test_schedule_uses_only_approved_steps(self):
        with patch.object(s,"register") as register:
            s.change_schedule(self.f,dict(s.defaults(),enabled=True))
            register.assert_called_once()
        self.f['steps'][0]['seconds']=5
        s.save(self.f)
        f=s.load(self.f['id'])
        self.assertTrue(s.pending_schedule(f))
        self.assertEqual(s.scheduled_copy(f)['steps'][0]['seconds'],.5)
        with patch.object(main,"Session") as session:
            self.assertEqual(main.scheduled(f['id'],'old'),3)
            session.assert_not_called()
        with patch.object(s,'register'):
            s.change_schedule(f,dict(f['schedule'],enabled=False))
        self.assertNotIn('approved',f['schedule'])
        self.assertFalse(f['schedule']['enabled'])

    def test_failed_schedule_save_rolls_back(self):
        with patch.object(s,"register") as register,patch.object(s,"save",side_effect=PermissionError):
            with self.assertRaises(PermissionError):s.change_schedule(self.f,dict(s.defaults(),enabled=True))
            self.assertEqual(register.call_count,2)
            self.assertFalse(register.call_args[0][0]["schedule"]["enabled"])
        self.assertFalse(self.f["schedule"]["enabled"])

    def test_round_trip_no_task(self):
        Image.new("RGB",(50,30),"white").save(s.template('one.png'))
        pic=dict(kind='if_image',image='one.png',title='测试',score=.9,timeout=2,region=[1,2,30,40])
        self.f['steps']=[pic,dict(pic,kind='wait'),dict(kind='end')]
        self.f['schedule'].update(enabled=True,ticket=s.new_id())
        path=self.root/'流程.zip'
        transfer.export_flow(self.f,path)
        with ZipFile(path) as z:
            self.assertEqual(set(z.namelist()),{'flow.json','images/one.png'})
            self.assertNotIn('schedule',json.loads(z.read('flow.json')))
        imported=transfer.import_flow(path)
        self.assertEqual(imported,s.load(imported['id']))
        self.assertNotEqual(imported['id'],self.f['id'])
        self.assertFalse(imported['schedule']['enabled'])
        self.assertEqual(imported['steps'][0]['image'],imported['steps'][1]['image'])
        self.assertNotEqual(imported['steps'][0]['image'],'one.png')
        self.assertTrue(s.template(imported['steps'][0]['image']).is_file())

    def test_only_zip_import_in_flow_menu(self):
        app=Mock()
        main.Studio.menu_flow(app)
        entries=app.menu_at.call_args.args[0]
        self.assertEqual([(name,fn) for name,fn in entries if name.startswith('导入')],
                         [('导入流程 ZIP',app.import_zip)])
        self.assertIn(('导出当前流程 ZIP',app.export_zip),entries)

    def test_text_modes_roundtrip_and_legacy_package(self):
        old=dict(kind='type',value='文字{今天}',name='测试输入')
        self.f['steps']=[old]
        package=self.root/'文字.zip'
        transfer.export_flow(self.f,package)
        with ZipFile(package) as z:
            self.assertEqual(json.loads(z.read('flow.json'))['format'],1)
        self.assertEqual(transfer.import_flow(package)['steps'],[old])
        self.f['steps']+=[dict(kind='replace_text',value='{昨天}'),dict(kind='clear_text')]
        transfer.export_flow(self.f,package)
        with ZipFile(package) as z:
            manifest=json.loads(z.read('flow.json'))
            self.assertEqual(manifest['format'],2)
            self.assertNotIn('value',manifest['steps'][-1])
        imported=transfer.import_flow(package)
        self.assertEqual(s.load(imported['id'])['steps'],self.f['steps'])
        self.assertEqual([s.validate_text_step(st) for st in imported['steps']],['append','replace','clear'])
        self.assertNotIn(old['value'],main.caption(old))
        self.assertIn('清空后输入',main.caption(imported['steps'][1]))
        self.assertIn('仅清空',main.caption(imported['steps'][2]))
        for bad_version in (1,3):
            with ZipFile(package,'w') as z:
                z.writestr('flow.json',json.dumps(dict(manifest,format=bad_version)))
            with self.assertRaises(ValueError): transfer.import_flow(package)

    def test_text_mode_validation(self):
        for invalid in [dict(kind='type',value=''),dict(kind='replace_text',value='\r\n'),
                        dict(kind='replace_text',value='a'*2001),dict(kind='replace_text'),
                        dict(kind='type',mode='delete',value='x'),dict(kind='clear_text',value='遗留内容')]:
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                s.validate_steps([invalid])
        s.validate_steps([dict(kind='type',value='\n'),dict(kind='replace_text',value='文'*2000)])

    def test_change_to_clear_does_not_change_approved_copy(self):
        self.f['steps']=[dict(kind='type',value='保留')]
        with patch.object(s,'register'):
            s.change_schedule(self.f,dict(s.defaults(),enabled=True))
        self.f['steps']=[dict(kind='clear_text')]
        s.save(self.f)
        loaded=s.load(self.f['id'])
        self.assertTrue(s.pending_schedule(loaded))
        self.assertEqual(s.scheduled_copy(loaded)['steps'],[dict(kind='type',value='保留')])

    def test_raw_json_is_not_a_flow_package(self):
        path=s.FLOWS/(self.f['id']+'.json')
        before=path.read_bytes()
        with self.assertRaises(ValueError):transfer.import_flow(path)
        self.assertEqual(path.read_bytes(),before)
        self.assertEqual(list(s.FLOWS.iterdir()),[path])

    def test_existing_flow_opens_without_rewriting(self):
        path=s.FLOWS/(self.f['id']+'.json')
        before=path.read_bytes()
        app=SimpleNamespace(flows=[],select=Mock())
        with patch.object(main,'save') as save,patch.object(main,'example') as example:
            main.Studio.configure_data(app)
            save.assert_not_called()
            example.assert_not_called()
        app.select.assert_called_once_with(0)
        self.assertEqual(app.flows,[self.f])
        self.assertEqual(path.read_bytes(),before)

    def test_bad_package_no_residue(self):
        path=self.root/'错误.zip'
        step=dict(kind='wait',image='bad.png',title='x',score=.9,timeout=2)
        for name in ('bad.png','../bad.png'):
            with ZipFile(path,'w') as z:
                z.writestr('flow.json',json.dumps(dict(name='测试',steps=[dict(step,image=name)])))
                z.writestr('images/'+name,b'bad data')
            with self.assertRaises(ValueError):transfer.import_flow(path)
            self.assertFalse(list(s.IMAGES.iterdir()))
            self.assertEqual(len(list(s.FLOWS.iterdir())),1)

    def test_guard_limits(self):
        for pattern in ('../x','',r'C:\test','a:b'):
            with self.assertRaises(ValueError):s.check_pattern(pattern)
        with self.assertRaises(ValueError):
            s.block_pairs([dict(kind="repeat",count=999)]*2+[dict(kind='end')]*2)
        self.assertEqual(s.block_pairs([dict(kind="repeat",count=2),dict(kind='end')]),{0:1,1:0})

    def test_drag_release_does_not_start(self):
        launch=Mock()
        drag=Mock()
        drag.release.return_value=False
        fake=SimpleNamespace(menu=None,pressed=None,hit=lambda e:e,protected=lambda fn:fn(),hide_tip=lambda:None,tint=Mock(),
                             c=Mock(),drag=drag,step=-1,cancel_drag=Mock(),with_saved=lambda fn:fn(),toggle_inspector=Mock())
        button=SimpleNamespace(command=launch,tag='')
        main.Studio.press(fake,SimpleNamespace(tag=('step',0)))
        main.Studio.action(fake,button)
        launch.assert_not_called()
        main.Studio.press(fake,button)
        fake.tint.assert_called_with(button,3)
        main.Studio.action(fake,button)
        fake.tint.assert_called_with(button,1)
        launch.assert_called_once()
