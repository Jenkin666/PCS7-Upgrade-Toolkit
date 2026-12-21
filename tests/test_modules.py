from pathlib import Path
from io import BytesIO
import unittest

import numpy as np
from openpyxl import load_workbook

from modules import cfc, excel
from server import demo_excel, run


class CfcChecks(unittest.TestCase):
    def setUp(self):
        self.do=cfc.read_photo((cfc.ASSETS/'do.png').read_bytes())

    def test_mode_not_counted_or_logged(self):
        item,_=cfc.check_block(self.do)
        self.assertEqual((item['kind'],item['connected'],item['moved']),('DO',4,4))
        self.assertFalse(item['issues'])
        self.assertNotIn('MODE',str(item))
        self.assertNotIn('discard',str(item))

    def test_di_verified_mapping(self):
        item,_=cfc.check_block(cfc.read_photo((cfc.ASSETS/'di.png').read_bytes()))
        self.assertEqual(item['kind'],'DI')
        self.assertFalse(item['issues'])
        self.assertEqual(next(r['target'] for r in item['rows'] if r['name']=='QSUBS'),'OosAct')

    def test_rejects_wrong_type_and_ambiguous_selection(self):
        with self.assertRaisesRegex(ValueError,'指定类型'):
            cfc.check_block(self.do,'DI')
        cut=self.do[205:375,1350:1850]
        with self.assertRaisesRegex(ValueError,'多个'):
            cfc.check_block(np.hstack([cut,cut]))

    def test_layout(self):
        result=run(dict(module='layout',demo=True))['items'][0]
        self.assertEqual((len(result['cells']),result['total'],len(result['alerts'])),(6,9,2))
        subset=run(dict(module='layout',demo=True,options=dict(filter='outside')))['items'][0]
        self.assertEqual([a['sheet'] for a in subset['alerts']],['4'])

    def test_blank_screen_fails(self):
        blank=np.full((1080,1920,3),128,np.uint8)
        for method,params in [(cfc.check_block,()),(cfc.layout,({},))]:
            with self.assertRaises(ValueError):
                method(blank,*params)


class SheetChecks(unittest.TestCase):
    def test_tags_and_exact_marker(self):
        src=demo_excel('tag')
        report,out=excel.tag(src,{})
        self.assertIsNone(out)
        report2,out=excel.tag(src,{},True)
        self.assertEqual(report,report2)
        self.assertEqual(report['stats']['写入副本'],2)
        self.assertEqual(excel.book(src).active['L2'].value,"'@'")
        sheet=excel.book(out).active
        self.assertEqual([sheet[a].value for a in ['L2','L4','L6','L8','L12']],['&RUN','LEGACY',"'@'",'&OPEN','@'])
        _,out=excel.tag(src,dict(marker='@'),True)
        self.assertEqual(excel.book(out).active['L12'].value,'&READY')

    def test_invalid_settings_and_invalid_book(self):
        for spec in ['A,A,F','F,L','A,B,999']:
            with self.assertRaises(ValueError):
                excel.tag(demo_excel('tag'),dict(columns=spec))
        with self.assertRaises(ValueError):
            excel.tag(b'not an excel file',{})

    def test_sync(self):
        report,out=excel.sync(demo_excel('old'),demo_excel('new'),{},True)
        self.assertEqual(list(report['stats'].values()),[4,2,5,0])
        self.assertEqual(excel.book(out).active['N4'].value,'x')
        self.assertEqual(excel.book(out).active['N3'].value,'signal_3')

    def test_ambiguous_fallback_cannot_take_an_exact_match(self):
        new=excel.book(demo_excel('new'))
        for col in [2,4,6]:
            new.active.cell(1,col,new.active.cell(2,col).value)
        new.active.cell(1,1,'Renamed')
        report,out=excel.sync(demo_excel('old'),excel.to_bytes(new),{},True)
        self.assertEqual(report['rows'][0][-1],'冲突待复核')
        self.assertEqual(report['rows'][1][-1],'精确匹配')
        self.assertEqual(excel.book(out).active['L1'].value,0)

    def test_legacy_16bo_result(self):
        folder=Path(__file__).resolve().parents[2]/'99old/VP_DUMMY'
        self.assertTrue(folder.is_dir())
        old,new,expected=[(folder/f'CPU21_16BO_{s}.xlsx').read_bytes() for s in ('OLD','NEW','NEW_Final')]
        report,out=excel.sync(old,new,{},True)
        self.assertEqual(list(report['stats'].values()),[4400,2080,1296,0])
        a,b=[load_workbook(BytesIO(buf)).active for buf in (expected,out)]
        self.assertEqual((a.max_row,a.max_column),(b.max_row,b.max_column))
        self.assertEqual(list(a.values),list(b.values))
        self.assertEqual(sum(a.cell(i,j)._style!=b.cell(i,j)._style for i in range(1,a.max_row+1) for j in [12,14,15]),0)

if __name__=='__main__':
    unittest.main()
