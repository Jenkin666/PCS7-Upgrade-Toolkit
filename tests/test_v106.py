"""Real PCS 7 field pixels. Desktop input and application windows are mocked."""
from copy import deepcopy
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock,patch
from zipfile import ZipFile

import numpy as np
from PIL import Image

from modules import batches,block,cfc,desktop,operations,placement,settings,target
from modules.operations import Review
from test_operations import Editor
from field_fixture import field_archive

ROOT=Path(__file__).resolve().parents[2]
def image(n):
    return np.asarray(Image.open(ROOT/'pictue'/(n+'.PNG')).convert('RGB'))

class Field(TestCase):
    @classmethod
    def setUpClass(cls):
        with ZipFile(field_archive()) as z:
            cls.task=json.loads(z.read('task.json'))
            cls.frame=np.asarray(Image.open(BytesIO(z.read('window.png'))).convert('RGB'))
        cls.empty=np.pad(image('02'),((9,0),(9,9),(0,0)))[:1168]

    def setUp(self):
        self.opts={**self.task['options'],'learned':{}}
        self.data=deepcopy(self.task['state'])
        self.old=self.data['original']
        self.left,self.right=self.old['left'],self.old['right']
        self.template=self.old['templateBox']
        self.tmp=TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.spec=dict(tool='block',mode='first',items=[self.task['item']],opts=self.opts,
                       project=self.task['project'],cpu=self.task['cpu'],source='list',sequential=True)
        self.job=batches.Batch(Path(self.tmp.name),self.spec)
        self.job.bind(0)
        self.job.data.update(self.data)
        d=self.device=desktop.Desktop(self.job,{'h':1,'tpl':2})
        d.io='DI'
        d.left,d.right,d.templateBox=self.left,self.right,self.template
        d.d=self.job.data
        d.item=self.task['item']
        d.template='00Template'
        d.zones={}
        d.properties=Mock(side_effect=AssertionError('unexpected property window'))
        d.click=Mock(side_effect=AssertionError('unexpected click'))
        d.drag=Mock(side_effect=AssertionError('unexpected drag'))
        d.photo=Mock(return_value=self.frame)
        d.evidence=d.activate=d.release=Mock()
        d.point=lambda p:p

    def plan(self,**kwargs):
        return placement.plan(self.empty,self.right,self.template,'DI',self.opts,
                              kwargs.get('zones',{}),self.old['box'])

    def test_explain_and_recover_actual_incident(self):
        d=self.device
        self.assertEqual(self.data['uncertain'],'staged')
        self.assertEqual(self.task['item']['row'],736)
        self.assertEqual(self.opts['oldX'],70)
        self.assertEqual(cfc.blue_regions(self.frame,self.opts),[(1570,276,169,160)])
        prior=[1588,257,1846,566]
        self.assertFalse(target.inside([1570,276,169,160],prior))
        d.placement=self.plan()
        self.assertEqual(d.placement['old']['point'],[1674,301])
        d.reconcile()
        self.assertEqual(d.d['staged'],[1570,276,169,160])
        self.assertFalse(d.d['uncertain'])
        self.assertTrue(target.inside(d.d['staged'],d.workspace('old')))
        self.assertEqual(d.verify_template(self.frame)['name'],'TPL_DI')
        rows=d.read_connections()
        self.assertEqual([(r['name'],r['target']) for r in rows if r['action']=='move'],
                         [('VALUE','PV_In'),('QBAD','Bad'),('QSIM','SimAct'),('Q','PV_Out')])
        self.assertNotIn('MODE',[r['name'] for r in rows])
        d.properties.assert_not_called()
        d.click.assert_not_called()
        d.drag.assert_not_called()

    def test_field_template_identity_both_types_and_selection(self):
        for n,io in [('02','DI'),('03','DO'),('04','DI'),('05','DO')]:
            rgb=image(n)
            area=[969,125,1909,1119]
            tpl=block.read_template(rgb,self.opts,area,io)
            self.assertEqual(tpl['name'],'TPL_'+io)
            self.assertGreater(tpl['nameScore'],.985)
            with self.assertRaises(Review):block.read_template(rgb,self.opts,area,'DO' if io=='DI' else 'DI')
            with self.assertRaises(Review):
                block.read_template(rgb,dict(self.opts,**{'name'+io:'TPL_'+io+'1'}),area,io)

    def test_verification_at_delete_uses_pixels(self):
        d=self.device
        d.d['staged']=[1570,276,169,160]
        d.choose=Mock(return_value=d.d['staged'])
        d.verify_pair()
        d.properties.assert_not_called()
        d.opts=dict(self.opts,nameDI='Wrong')
        with self.assertRaises(Review):d.verify_pair()

    def test_template_control_does_not_doubleclick(self):
        d=self.device
        d.focus=Mock()
        d.page=Mock(return_value=('A','1'))
        d.local=lambda box:box
        with patch('modules.desktop.rect',return_value=self.right):
            message=d.test_only('template',d.item)
        self.assertIn('Pcs7DiIn',message)
        d.properties.assert_not_called()
        d.click.assert_not_called()

    def test_gray_staged_fallback_reads_whole_outline(self):
        plan=self.plan()
        box,selected=placement.locate_staged(self.frame,self.right,self.template,plan,{},[])
        self.assertFalse(selected)
        self.assertEqual(box,[1570,276,169,160])

    def test_multiple_blues_and_bad_frame_stop(self):
        d=self.device
        d.placement=self.plan()
        good=(1570,276,169,160)
        for blues in [[good,good],[(982,277,169,160)],[(1570,276,50,72)]]:
            with self.assertRaises(Review):
                placement.locate_staged(self.frame,self.right,self.template,d.placement,{},blues)
        with self.assertRaises(Review):
            placement.locate_staged(self.frame,self.right,self.template,d.placement,
                                    {'source':[1580,200,1820,500]},[good])

    def test_blank_planning_avoids_wires_gray_frame_and_overlap(self):
        for oldX,newX in [(70,66),(5,42),(95,95),(66,66)]:
            self.opts.update(oldX=oldX,newX=newX,newY=18)
            a=self.empty.copy()
            a[180:420,1580,0]=0
            p=placement.plan(a,self.right,self.template,'DI',self.opts,{},self.old['box'])
            for key in ('old','new'):
                self.assertTrue(placement.clear(a,p[key]['area']))
                self.assertTrue(placement.contains(self.right,p[key]['area']))
                self.assertGreaterEqual(p[key]['area'][0],1397)
                self.assertTrue(placement.separate(p[key]['area'],target.bounds(self.template)))
            self.assertTrue(placement.separate(p['old']['area'],p['new']['area']))

    def test_no_space_no_drag(self):
        with self.assertRaises(Review):
            placement.plan(np.zeros_like(self.empty),self.right,self.template,'DI',self.opts,{},self.old['box'])
        d=self.device
        d.placement=self.plan()
        d.chart=5
        d.selected=Mock(return_value=self.old['box'])
        d.photo=Mock(return_value=self.frame)
        with self.assertRaisesRegex(Review,'区域已变化'):d.stage()
        d.drag.assert_not_called()

    def test_zones_limit_auto_fit_and_offset_scales(self):
        zones={'source':[1510,210,1760,470],'copy':[1510,550,1800,800]}
        p=self.plan(zones=zones)
        for k,field in [('old','source'),('new','copy')]:
            self.assertTrue(placement.contains(zones[field],p[k]['rect']))
        x,y=p['old']['rect'][:2]
        self.assertEqual(p['old']['point'],[x+63,y+13])
        with self.assertRaises(Review):self.plan(zones={'source':[990,210,1250,470]})
        with self.assertRaises(Review):self.plan(zones={'source':[1560,240,1660,440]})

    def test_preview_real_images(self):
        for name in ['02','03','04','05','07','09_2']:
            r=cfc.calibrate(image(name),self.opts)
            self.assertNotIn('error',r['placement'])
            self.assertTrue(placement.separate(r['placement']['old']['area'],r['placement']['new']['area']))
        p=cfc.calibrate(self.frame,self.opts)['placement']
        self.assertEqual(p['old']['rect'],[1569,275,1740,437])
        self.assertTrue(p['staged'])
        self.assertEqual(p['right'],self.right)

    def test_captured_do_read_and_stage_has_no_template_properties(self):
        d=self.device
        d.chart=3
        d.io='DO'
        d.item=dict(io='DO',block='Q100_0',comment='Digital Output',chart=r'Pre Dryer Section\Pre Dryer Group 6-7\\P03H37_MC75',row=947)
        d.left=[11,125,951,1119]
        d.right=[969,125,1909,1119]
        d.templateBox=[1544,916,172,162]
        d.row_verified=True
        before,after=image('09_2'),image('07')
        d.photo=Mock(side_effect=[before,before,after,after])
        d.drag=Mock()
        d.click=Mock()
        original=d.read_original()
        d.d['original']=original
        self.assertNotIn('templateComment',original)
        self.assertEqual(d.stage(),[1592,285,170,142])
        self.assertEqual(d.drag.call_count,1)
        self.assertEqual(d.drag.call_args.args[0],[802,400])
        dx,dy=d.drag.call_args.args[1]
        d.click.assert_called_once_with([dx+1,dy+10])
        d.properties.assert_not_called()

    def test_independent_trial_only_moves_one_then_stops(self):
        d=self.device
        self.spec.update(mode='stage',probe='stage')
        self.spec['items']=[dict(self.task['item'],block='Other'),self.task['item']]
        self.job.rows=[{},{}]
        d.next_index=Mock(side_effect=lambda p:self.job.bind(1) or 1)
        d.bind=Mock()
        d.read_original=Mock(return_value=deepcopy(self.old))
        d.stage=Mock(return_value=[1570,276,169,160])
        d.predecessor=d.copy=d.delete_old=d.transfer=d.finish=Mock(side_effect=AssertionError('not a trial'))
        with patch('modules.batches.replace',side_effect=AssertionError('replacement forbidden')):
            self.job.execute(d,0)
        self.assertEqual(self.job.state,'complete')
        self.assertEqual(self.job.completed,1)
        self.assertEqual(self.job.index,1)
        self.assertEqual(self.job.status()['total'],1)
        d.stage.assert_called_once()
        d.copy.assert_not_called()
        with self.assertRaises(Review):operations.replace(d,d.item,self.job,self.opts)

    def test_trial_ticket_requires_confirmation(self):
        store=Mock()
        store.path=Path(self.tmp.name)/'local'/'settings.json'
        store.load.return_value=(settings.defaults(),1)
        m=batches.Manager(store)
        m.launch=Mock(return_value={})
        req=dict(self.spec,mode='stage',action='prepare')
        with patch('modules.desktop.preflight',return_value={'title':'test'}):
            ready=m.dispatch(req)
            with self.assertRaises(ValueError):m.dispatch(dict(action='start',ticket=ready['ticket']))
            m.launch.assert_not_called()
            m.dispatch(dict(action='start',ticket=ready['ticket'],confirmed=True))
        job=m.launch.call_args.args[0]
        self.assertEqual(job.spec['probe'],'stage')
        self.assertEqual(job.folder.parent.name,'diagnostics')

    def test_copy_default_and_custom_comment_migrate(self):
        for comment,wanted in [('Digital Input','Digital input driver'),('','Digital input driver'),
                               ('泵 2\r\n反馈 ','泵 2\r\n反馈 ')]:
            with self.subTest(comment=comment),TemporaryDirectory() as tmp:
                item=dict(self.task['item'],comment=comment)
                job=batches.Batch(Path(tmp),dict(self.spec,items=[item]))
                job.bind(0)
                editor=Editor()
                editor.read_original=lambda:dict(name=item['block'],comment=comment)
                editor.copy=lambda:dict(name='TPL_DI1',comment='Digital input driver')
                def rename():
                    self.assertTrue(editor.deleted)
                    self.assertEqual(editor.desired,wanted)
                    return True
                editor.rename=rename
                operations.replace(editor,item,job,self.opts)
                self.assertEqual(job.data['original']['desired'],wanted)
                self.assertTrue(job.data['returned'])
