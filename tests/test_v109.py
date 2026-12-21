"""Reproduce the 14:29 transition on an isolated Win32 pointer, without CFC input."""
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
from modules import windows as w,desktop,block,settings,placement,cfc_return
from modules.operations import Review
from modules.batches import Batch
from test_v108 import Pointer

ROOT=Path(__file__).resolve().parents[2]
from field_fixture import switch_archive
with ZipFile(switch_archive()) as z:
    assert z.testzip() is None
    task=json.loads(z.read('task.json'))
    motion=json.loads(z.read('checks.json'))['motion']
    window=json.loads(z.read('window.json'))
    frame=np.asarray(Image.open(BytesIO(z.read('window.png'))).convert('RGB'))


class Preferences(TestCase):
    def test_upgrade_fills_new_fields_preserves_user_data(self):
        opts=settings.options('block',task['options'])
        self.assertEqual(opts['hudTransparency'],50)
        self.assertEqual(opts['hudPosition'],'BC')
        self.assertEqual(opts['oldX'],70)
        self.assertEqual(opts['newX'],66)
        self.assertEqual(opts['dragMs'],450)
        self.assertEqual(opts['returnDragMs'],600)
        self.assertEqual(opts['returnSwitchMs'],1500)
        slow=settings.options('block',dict(task['options'],dragMs=1250,settle=900))
        self.assertEqual(slow['returnDragMs'],1250)
        self.assertEqual(slow['returnSettleMs'],900)
        self.assertEqual(settings.options('block',dict(slow,returnDragMs=400))['returnDragMs'],400)
        self.assertEqual(settings.defaults()['tools']['layout']['hudTransparency'],50)

    def test_bounds(self):
        for field,value in [('hudTransparency',96),('hudOffsetX',10000),('hudPosition','None'),
                            ('returnDragMs',0),('returnSteps',1.2),('returnSwitchMs',-1),
                            ('oldGrabX',100),('selectDy',100),('returnDy',50),('clickMs',float('nan'))]:
            with self.subTest(field=field),self.assertRaises(ValueError):
                settings.options('block',{field:value})

    def test_positions_used_for_plan_and_click(self):
        opts=settings.options('block',dict(task['options'],oldGrabX=20,oldGrabY=6,selectDx=5,
                                    selectDy=8,copyGrabX=22,copyGrabY=9,returnDx=7,returnDy=-3))
        a=np.asarray(Image.open(ROOT/'pictue/02.PNG').convert('RGB'))
        tpl=[1544,916,172,162]
        old=task['state']['original']['box']
        p=placement.plan(a,[969,125,1909,1119],tpl,'DI',opts,{},old)
        x,y=p['old']['rect'][:2]
        self.assertEqual(placement.old_grab(opts),(20,6))
        self.assertEqual(p['old']['point'],[x+51,y+15])
        self.assertEqual(p['old']['select'],[x+56,y+23])
        self.assertEqual(placement.select_point(p['old']['point'],opts),p['old']['select'])
        self.assertEqual(block.block_point(tpl,opts),[1566,925])
        self.assertEqual(p['new']['point'],[p['new']['rect'][0]+22,p['new']['rect'][1]+9])
        self.assertEqual(placement.return_point(old,opts),[278,401])
        with self.assertRaisesRegex(Review,'单击偏移'):
            placement.plan(a,[969,125,1909,1119],tpl,'DI',dict(opts,selectDx=-80),{},old)

    def test_actual_screenshot(self):
        d=block.Replacement()
        d.opts=settings.options('block',task['options'])
        d.io='DI'
        d.d=task['state']
        old=d.d['original']
        d.templateBox=old['templateBox']
        self.assertTrue(cfc_return.origin_free(frame,old['left'],old['box']))
        self.assertEqual(d.read_copy([task['item']['block']],rgb=frame),'I113_0')
        self.assertEqual(block.block_point(d.d['copy']['box'],d.opts),motion['sourceLocal'])
        self.assertEqual(placement.return_point(old['box'],d.opts),motion['targetLocal'])


class Timings(TestCase):
    def setUp(self):
        folder=TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        spec=dict(tool='block',items=[task['item']],project=task['project'],cpu=task['cpu'],
                  mode='first',opts=settings.options('block',task['options']))
        job=Batch(Path(folder.name),spec)
        d=self.d=desktop.Desktop(job,dict(h=10,tpl=30,pid=100))
        d.tpl,d.chart=30,20
        d.overlay=Mock(p=None,avoid=[])
        self.sim=sim=Pointer()
        d.wait=lambda seconds=None:sim.wait(d.opts['settle']/1000 if seconds is None else seconds)
        self.trace={}
        self.a,self.b=motion['start'],motion['target']
        self.trigger=motion['transitions'][0]
        self.hidden_for=0
        self.hidden_start=None
        self.samples=[]
        def visible(h):
            if sim.down and len(sim.points)==self.trigger['step'] and self.hidden_for:
                if self.hidden_start is None:self.hidden_start=sim.time
                if sim.time-self.hidden_start<self.hidden_for:
                    self.samples.append((sim.cursor,sim.down))
                    return self.trigger['visible']
            return True
        sim.IsWindowVisible=visible
        def rect(h,client=False):
            return {10:window['rectangle'],20:[11,125,951,1119],30:[969,125,1909,1119]}[h]
        for p in (patch.object(w,'U',sim),patch.object(w,'pid',return_value=100),
                  patch.object(w,'cls',return_value=self.trigger['windowClass']),
                  patch.object(w,'title',return_value=window['title']),patch.object(w,'rect',side_effect=rect),
                  patch.object(w,'time',Mock(monotonic=sim.clock))):
            p.start()
            self.addCleanup(p.stop)

    def test_16th_step_recovers_while_held(self):
        self.assertEqual((self.trigger['step'],self.trigger['foreground'],self.trigger['enabled'],
                          self.trigger['visible'],motion['waitMs']),(16,'main',True,False,0))
        self.hidden_for=.37
        self.d.drag_return(self.a,self.b,self.trace)
        self.assertTrue(self.samples)
        self.assertEqual(set(self.samples),{(tuple(motion['commanded']),True)})
        self.assertTrue(self.trace['arrived'])
        self.assertEqual(self.trace['transitions'][0]['step'],16)
        self.assertGreaterEqual(self.trace['waitMs'],370)
        self.assertEqual([r[:2] for r in self.sim.actions],[(2,tuple(self.a)),(4,tuple(self.b))])

    def test_invisible_stops_at_configured_limit(self):
        self.d.opts['returnSwitchMs']=450
        self.hidden_for=2
        with self.assertRaisesRegex(Review,'450 毫秒'):
            self.d.drag_return(self.a,self.b,self.trace)
        self.assertEqual(self.trace['waitMs'],450)
        self.assertEqual(self.trace['transitions'][0]['waitMs'],450)
        self.assertFalse(self.trace['arrived'] or self.sim.down)
        self.assertEqual(len(self.sim.points),16)

    def test_minimize_stops_immediately(self):
        self.sim.IsIconic=lambda h:len(self.sim.points)==16
        with self.assertRaisesRegex(Review,'最小化'):
            self.d.drag_return(self.a,self.b,self.trace)
        self.assertEqual(self.trace['waitMs'],0)
        self.assertFalse(self.sim.down)

    def test_return_custom_steps_and_timings(self):
        self.d.opts.update(returnApproachMs=740,returnHoldMs=220,returnDragMs=880,returnSteps=44,
                           returnEndMs=180,returnSettleMs=780,moveSettleMs=50)
        self.d.drag_return(self.a,self.b,self.trace)
        self.assertEqual(len(self.sim.points),44)
        self.assertAlmostEqual(self.sim.actions[0][2],.79)
        self.assertAlmostEqual(self.sim.actions[1][2],.79+.22+.88+.18)
        self.assertAlmostEqual(self.sim.time,.79+.22+.88+.18+.78)
        self.assertEqual(self.trace['durationMs'],880)

    def test_move_drag_and_click_timings(self):
        self.d.opts.update(moveMs=190,moveSettleMs=50,dragMs=840,dragSteps=22,dragStartMs=240,
                           dragEndMs=170,settle=650,clickMs=55,doubleGapMs=70)
        self.d.drag(self.a,self.b)
        self.assertEqual(len(self.sim.points),22)
        self.assertAlmostEqual(self.sim.actions[0][2],.24)
        self.assertAlmostEqual(self.sim.actions[1][2],.24+.24+.84+.17)
        self.assertAlmostEqual(self.sim.time,.24+.24+.84+.17+.65)
        self.sim.actions.clear()
        start=self.sim.time
        self.d.click(self.a,double=True)
        self.assertEqual([r[0] for r in self.sim.actions],[2,4,2,4])
        self.assertAlmostEqual(self.sim.time-start,.19+.05+.055+.07+.05+.055+.65)

    def test_incompatible_double_click_stops_before_input(self):
        self.sim.GetDoubleClickTime=lambda:100
        self.d.opts.update(doubleGapMs=70,clickMs=60)
        with self.assertRaisesRegex(Review,'双击时间'):
            self.d.click(self.a,double=True)
        self.assertFalse(self.sim.actions)
