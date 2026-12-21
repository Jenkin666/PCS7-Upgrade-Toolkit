"""Offline field regression. Static image checks do not demonstrate control interaction."""
import json
import unittest
from pathlib import Path
import numpy as np
from PIL import Image

from modules import cfc,settings,block,layout,planner,target,operations
from server import run
ROOT=Path(__file__).resolve().parents[2]/'pictue'

def photo(name):
    return cfc.read_photo((ROOT/(name+'.PNG')).read_bytes())

class FieldImages(unittest.TestCase):
    def setUp(self):
        self.opts=settings.defaults()['tools']['block']

    def test_all_frames(self):
        names={'01','02','03','04','05','06','07','08_1','08_2','09_1','09_2','10','11','12','13','14','15','16','16_1','17','18','19,20,21'}
        for name in sorted(names):
            data=photo(name)
            self.assertEqual(data.shape,(1200,1920,3))
            if name in ('01','08_2','10','12','13','14','15','16','16_1','17','18'):
                with self.assertRaises(ValueError,msg=name):
                    cfc.check_block(data)
            if name in ('09_1','09_2','11'):
                b=cfc.blue_regions(data,self.opts)
                self.assertEqual(len(b),1)
                self.assertTrue(block.runtime_patch(data,b[0]))
            if name in ('12','13','14','15'):
                self.assertGreater(np.count_nonzero(data[184:280,326:590].min(2)<140),30)
            if name in ('16','17'):
                self.assertGreater(np.count_nonzero(data[338:410,670:990].min(2)<140),60)
            if name=='16_1':
                self.assertGreater(np.count_nonzero(data[415:565,870:1280].min(2)<140),50)
        self.assertTrue(np.array_equal(photo('09_1'),photo('11')))

    def test_selected_and_unselected_target_and_wire_state(self):
        for name,io,sel in [('02','DI',False),('03','DO',False),('04','DI',True),('05','DO',True)]:
            a=photo(name)
            obj=target.inspect(a,self.opts)
            self.assertEqual((obj['kind'],obj['selected']),(io,sel))
            points={p['name']:p['point'] for p in obj['pins']}
            self.assertEqual(points['SimAct'],[1715,1015 if io=='DI' else 1033])
            self.assertEqual(points['OosAct'],[1715,1033 if io=='DI' else 1051])
            for pin in obj['pins']:
                self.assertFalse(block.connection(a,pin,self.opts))
            x,y=points['SimAct']
            a[y,x+1:x+51]=[127,0,0]
            obj=target.inspect(a,self.opts)
            sim=next(p for p in obj['pins'] if p['name']=='SimAct')
            self.assertTrue(block.connection(a,sim,self.opts))

    def test_field_block_compatibility(self):
        for name in ['06','07','08_1']:
            report,_=cfc.check_block(photo(name))
            self.assertEqual(report['issues'],[])
            self.assertNotIn('MODE',json.dumps(report))
            self.assertEqual(report['target']['state'],'matched' if name=='07' else 'mismatch')
            self.assertEqual(report['verified'],4 if name=='07' else 0)
            if name=='08_1':
                ops=operations.operations(report['rows'])
                self.assertEqual([(op.path,op.value) for op in ops if op.method=='constant'],
                                 [(('SimPV_In','Value'),'1'),(('SimOn','Value'),'1')])
        with self.assertRaises(ValueError):cfc.check_block(photo('07'),'DI')

    def test_complete_overview(self):
        a=photo('19,20,21')
        cfg=layout.config(settings.defaults()['tools']['layout'])
        cfg['cells']=planner.locate_grid(a,cfg)
        self.assertEqual(len(cfg['cells']),6)
        self.assertEqual(len(planner.detect(a,cfg)),13)
        self.assertEqual(len(planner.detect_partition_tabs(a,[0,1107,255,1128])[0]),8)
        self.assertEqual(layout.overview_button(a),(565,67))

    def test_example_selection_uses_correct_type(self):
        for io in ('DI','DO'):
            output=run(dict(module='block',demo=True,options={'io':io}))['items']
            self.assertEqual(len(output),1)
            self.assertEqual(output[0]['target']['kind'],io)
            self.assertEqual(output[0]['target']['state'],'matched')
            for selected in (True,False):
                c=run(dict(module='calibrate',sample=io.lower(),demo=True,selected=selected))
                self.assertEqual(c['count'],1)
                self.assertEqual(c['target']['kind'],io)
                self.assertEqual(c['target']['selected'],selected)
                self.assertEqual(c['check']['targetIssues'],[])
