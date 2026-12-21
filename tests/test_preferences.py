import base64
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import numpy as np
from openpyxl import Workbook

from modules import cfc, settings, taskfile
from modules.excel import to_bytes
from server import run


class SettingsChecks(unittest.TestCase):
    def setUp(self):
        self.root=TemporaryDirectory()
        self.addCleanup(self.root.cleanup)
        self.store=settings.Store(Path(self.root.name))

    def test_disable_then_reactivate(self):
        current=self.store.snapshot()
        for key in settings.TOOLS:
            current['config']['enabled'][key]=False
        saved=self.store.save(current)
        self.assertEqual(saved['config']['home'],'settings')
        for key in ['block','desktop','taskfile','calibrate','tag','sync','layout']:
            with self.assertRaisesRegex(ValueError,'已关闭'):
                run({'module':key,'demo':True},self.store)
        saved['config']['enabled']['tag']=True
        saved['config']['tools']['tag']['prefix']='A_'
        self.store.save(saved)
        self.assertEqual(run({'module':'tag','demo':True},self.store)['rows'][0][5],'A_RUN')

    def test_bad_import_or_stale_save_keeps_settings(self):
        initial=self.store.snapshot()
        saved=self.store.save(initial)
        original=self.store.path.read_bytes()
        with self.assertRaisesRegex(ValueError,'另一窗口'):
            self.store.save(initial)
        for key,value in [('wireMin',120),('cpuCol',2),('minScore',1.5),('regions',{'1920x1080':{'source':[10,10,2050,90]}})]:
            data=self.store.snapshot()
            data['config']['tools']['block'][key]=value
            with self.assertRaises(ValueError):
                self.store.save(data)
        saved['config']['tools']['block']['targets']['DO']['I']='Bad'
        with self.assertRaisesRegex(ValueError,'重复'):
            self.store.save(saved)
        self.assertEqual(self.store.path.read_bytes(),original)

    def test_spreadsheet_flags_and_column_conflicts(self):
        cfg=settings.defaults()
        cfg['tools']['sync']['special']='L'
        with self.assertRaisesRegex(ValueError,'重复'):
            settings.validate(cfg)
        with self.assertRaises(ValueError):
            settings.options('tag',dict(pairs='INP=TAG\nINP2=TAG'))

    def test_list_import_preserves_blank_columns(self):
        wb=Workbook()
        wb.active.append(['CPU','Chart',None,'Block'])
        wb.active.append(['01','abc',None,'b'])
        encoded=base64.b64encode(to_bytes(wb)).decode('ascii')
        data=run(dict(module='taskfile',files=[dict(name='rows.xlsx',content=encoded)]),self.store)
        self.assertEqual(data['text'],'CPU\tChart\t\tBlock\n01\tabc\t\tb')
        raw='回路,块名\n"A,B",RUN'.encode('gb18030')
        self.assertEqual(taskfile.read('table.csv',raw)['text'],'回路\t块名\nA,B\tRUN')


class ImageChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.di=cfc.read_photo((cfc.ASSETS/'di.png').read_bytes())
        cls.do=cfc.read_photo((cfc.ASSETS/'do.png').read_bytes())

    def test_wrong_template_does_not_allocate_targets(self):
        report,_=cfc.check_block(self.do)
        self.assertEqual(report['target']['state'],'mismatch')
        self.assertEqual(report['verified'],0)
        self.assertNotIn('MODE',str(report))
        self.assertTrue(report['targetIssues'])

    def test_detector_follows_moved_template(self):
        shifted=np.roll(self.di,(-20,35),axis=(0,1))
        report,_=cfc.check_block(shifted)
        self.assertEqual(report['verified'],5)
        self.assertEqual(report['target']['rect'][:2],[1464,782])
        pins={p['name']:p for p in report['rows']}
        self.assertEqual(pins['VALUE']['targetPoint'],[1464,833])
        self.assertEqual(pins['Q']['targetPoint'],[1600,847])
        self.assertEqual(pins['QSUBS']['action'],'move')
        self.assertEqual(pins['QSUBS']['targetPoint'],[1600,876])

    def test_scope_disambiguates_and_off_size_warns(self):
        cut=self.do[205:375,1350:1850]
        img=np.hstack([cut,cut])
        opts={'targetCheck':False,'regions':{'1000x170':{'source':[650,10,880,160]}}}
        report,_=cfc.check_block(img,options=opts)
        self.assertGreater(report['rect'][0],500)
        report,_=cfc.check_block(cut,options=opts)
        self.assertFalse(report['zones'])
        self.assertTrue(any('尺寸' in x for x in report['issues']))
        self.assertEqual(report['target']['state'],'off')

    def test_template_learning_and_mapping(self):
        opts=settings.defaults()['tools']['block']
        draft=cfc.calibrate(self.di,opts)['target']
        pin=next(p for p in draft['pins'] if p['point']==[1565,896])
        opts['learned']={'DI':{'header':draft['header'],'pins':{'out:TestOutput':pin['sample']}}}
        opts['targets']['DI']['QSUBS']='TestOutput'
        report,_=cfc.check_block(self.di,options=opts)
        self.assertEqual(report['verified'],5)
        self.assertEqual(report['issues'],[])
        self.assertEqual(report['targetIssues'],[])
        self.assertEqual(json.loads(json.dumps(report))['kind'],'DI')

    def test_controls_change_detection(self):
        with self.assertRaisesRegex(ValueError,'未确认'):
            cfc.check_block(self.do,options=dict(minArea=50000))
        opts=settings.defaults()['tools']['block']
        opts['regions']={'1920x1080':{'target':[100,100,400,260]}}
        report,_=cfc.check_block(self.di,options=opts)
        self.assertEqual(report['target']['state'],'absent')
        self.assertEqual(report['verified'],0)
        self.assertTrue(report['targetIssues'])


if __name__=='__main__':
    unittest.main()
