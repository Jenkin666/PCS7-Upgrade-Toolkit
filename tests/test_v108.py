"""14:08 incident replay, with an isolated fake Win32 event stream."""
import ctypes as C
from ctypes import wintypes as W
from copy import deepcopy
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch,Mock
from zipfile import ZipFile

from PIL import Image
import numpy as np
from modules import windows as w, cfc_return, desktop, block, operations
from modules.operations import Review
from modules.batches import Batch,Stop

ROOT=Path(__file__).resolve().parents[2]
from field_fixture import return_archive
with ZipFile(return_archive()) as z:
    assert z.testzip() is None
    summary=json.loads(z.read('summary.json'))
    task=json.loads(z.read('task.json'))
    frame=np.asarray(Image.open(BytesIO(z.read('window.png'))).convert('RGB'))
    window=json.loads(z.read('window.json'))


def make_job(case):
    tmp=TemporaryDirectory()
    case.addCleanup(tmp.cleanup)
    spec=dict(project=task['project'],cpu=task['cpu'],items=[task['item']],tool='block',
              mode='first',source='list',opts={**task['options'],'learned':{}})
    job=Batch(Path(tmp.name),spec)
    job.bind(0)
    job.data.update(deepcopy(task['state']))
    return job


class Pointer:
    """A desktop with one CFC frame, two MDI children, and no real OS input."""
    def __init__(self):
        self.cursor=(1100,480)
        self.time=0
        self.down=False
        self.actions=[]
        self.points=[]
        self.switch=''
        self.condition=0
        self.moved=False
        self.external=False

    def clock(self):
        return self.time

    def wait(self,seconds):
        self.time+=seconds

    def GetForegroundWindow(self):
        if self.down and len(self.points)==16:
            self.condition+=1
            if self.switch=='transient' and self.condition<=4:return 0
            if self.switch=='own' and self.condition<=3:return 44
            if self.switch=='null':return 0
            if self.switch=='other':return 77
            if self.switch=='dialog':return 88
            if self.switch=='escape':raise Stop()
        return 10

    def IsWindowEnabled(self,h):
        return not (self.down and len(self.points)==16 and self.switch=='busy' and self.condition<5)
    def IsWindowVisible(self,h):return True
    def IsIconic(self,h):return False
    def GetAncestor(self,h,mode):return 10
    def IsChild(self,child,h):return False
    def GetDoubleClickTime(self):return 500
    def WindowFromPoint(self,point):
        if self.external:return 77
        return 30 if point.x>960 else 20

    def GetCursorPos(self,p):
        x,y=self.cursor
        if self.down and self.switch=='displaced' and len(self.points)==32:x+=3
        out=C.cast(p,C.POINTER(W.POINT))
        out.contents.x,out.contents.y=x,y
        return 1

    def SetCursorPos(self,x,y):
        self.cursor=(x,y)
        if self.down:self.points.append(self.cursor)
        return 1

    def GetAsyncKeyState(self,k):
        return -32768 if k==1 and self.down else 0

    def mouse_event(self,kind,*rest):
        assert kind in (2,4)
        self.down=kind==2
        self.actions.append((kind,self.cursor,self.time))


class Motion(TestCase):
    def setUp(self):
        self.job=make_job(self)
        self.d=d=desktop.Desktop(self.job,dict(h=10,tpl=30,pid=100))
        d.chart,d.tpl=20,30
        d.fixed=['fixed']
        d.geometry=Mock(return_value=['fixed'])
        d.overlay=Mock(p=None,avoid=[])
        self.sim=sim=Pointer()
        d.wait=sim.wait
        def rect(h,client=False):
            return {10:window['rectangle'],20:[11,125,951,1119],30:[969,125,1909,1119]}[h]
        patches=(patch.object(w,'U',sim),patch.object(w,'pid',side_effect=lambda h:0 if h==77 else 100),
                 patch.object(w,'cls',side_effect=lambda h:'#32770' if h==88 else 'AfxMDI'),
                 patch.object(w,'title',return_value=window['title']),patch.object(w,'rect',side_effect=rect),
                 patch.object(w,'time',Mock(monotonic=sim.clock)))
        for p in patches:p.start();self.addCleanup(p.stop)
        self.trace={}
        self.a=[1587,653]
        self.b=[418,229]

    def run_drag(self):
        self.d.drag_return(self.a,self.b,self.trace)

    def test_same_pressed_button_across_focus_transition(self):
        for condition in ('transient','own','busy',''):
            with self.subTest(condition=condition):
                sim=self.sim
                sim.__init__()
                sim.switch=condition
                self.d.last_click=(0,())
                self.run_drag()
                self.assertEqual([v[:2] for v in sim.actions],[(2,tuple(self.a)),(4,tuple(self.b))])
                self.assertEqual(sim.points[-1],tuple(self.b))
                self.assertEqual(len(sim.points),32)
                self.assertGreaterEqual(sim.actions[-1][2]-sim.actions[0][2],.8999)
                self.assertEqual(self.trace['arrived'],True)
                self.assertEqual(self.trace['phase'],'released')
                self.assertEqual(self.trace['waitMs']>0,bool(condition))
                self.assertFalse(sim.down or self.d.held)

    def test_cancel_modal_other_app_timeout_and_pointer_motion(self):
        for condition in ('other','dialog','null','displaced','escape'):
            with self.subTest(condition=condition):
                self.sim.__init__()
                self.sim.switch=condition
                self.d.last_click=(0,())
                with self.assertRaises(Stop if condition=='escape' else Review):
                    self.run_drag()
                self.assertFalse(self.d.held or self.sim.down)
                self.assertFalse(self.trace['arrived'])
                self.assertEqual(self.sim.actions[-1][0],4)
                self.assertEqual(len(self.sim.points),32 if condition=='displaced' else 16)
                if condition=='null':self.assertLess(self.sim.time,2.5)

    def test_foreign_endpoint_or_wrong_chart_cannot_start(self):
        self.sim.external=True
        with self.assertRaises(Review):self.run_drag()
        self.assertEqual(self.sim.actions,[])
        self.sim.external=False
        self.b=[1340,222]
        with self.assertRaises(Review):self.run_drag()
        self.assertEqual(self.sim.actions,[])

    def test_operator_slower_drag_setting_kept(self):
        self.d.opts['dragMs']=900
        self.run_drag()
        self.assertEqual(self.trace['durationMs'],900)
        self.assertGreaterEqual(self.sim.actions[-1][2]-self.sim.actions[0][2],1.1999)


class Replay(TestCase):
    def setUp(self):
        self.job=make_job(self)
        self.d=d=desktop.Desktop(self.job,dict(h=10,tpl=30,pid=100))
        d.d=self.job.data
        d.chart,d.tpl=20,30
        d.item=task['item']
        d.io='DI'
        d.tplname='TPL_DI'
        d.templateBox=d.d['original']['templateBox']
        d.left,d.right=d.d['original']['left'],d.d['original']['right']
        d.photo=Mock(return_value=frame)
        d.drag_return=Mock()
        d.check_returned=Mock(return_value=[422,238,65,62])
        d.point=lambda p:[p[0]+window['rectangle'][0],p[1]+window['rectangle'][1]]

    def test_real_incident_source_target_and_interruption(self):
        d=self.d
        self.assertTrue(summary['hasImage'])
        self.assertIn('失焦',summary['reason'])
        self.assertEqual(d.d['uncertain'],'returned')
        self.assertEqual(d.read_copy(['I112_7'],rgb=frame),'I112_7')
        self.assertTrue(cfc_return.origin_free(frame,d.left,d.d['original']['box']))
        with self.assertRaises(Review):cfc_return.locate(frame,d.left,d.d,{})
        d.return_block()
        start,end,motion=d.drag_return.call_args.args
        self.assertEqual(start,[1587,653])
        self.assertEqual(end,[418,229])
        self.assertEqual(motion['targetLocal'],[427,238])
        self.assertEqual(motion['sourceLocal'],block.block_point(d.d['copy']['box']))
        self.assertEqual(d.d['returnAttempts'],1)

    def test_resume_only_attempts_return_and_no_delete(self):
        d=self.d
        d.d['returnAttempts']=1
        d.bind=Mock(side_effect=lambda *_:d.reconcile())
        d.verify_final=Mock()
        d.finish=Mock()
        d.delete_old=d.rename=d.copy=d.transfer=Mock(side_effect=AssertionError('already done'))
        operations.replace(d,d.item,self.job,d.opts)
        d.drag_return.assert_called_once()
        self.assertEqual(d.d['returnAttempts'],2)
        self.assertEqual(d.d['returned'],[422,238,65,62])
        d.verify_final.assert_called_once()
        d.finish.assert_called_once()
        d.delete_old.assert_not_called()
        self.assertFalse(d.d['uncertain'])

    def test_no_blind_replay_when_source_moved_or_changed(self):
        d=self.d
        d.photo.return_value=frame.copy()
        d.photo.return_value[654:816,1584:1756]=255
        with self.assertRaises(Review):d.reconcile()
        d.photo.return_value=frame
        d.item=dict(task['item'],block='I112_1')
        with self.assertRaises(Review):d.reconcile()
        d.drag_return.assert_not_called()

    def test_no_drag_if_occupied_or_already_returned(self):
        d=self.d
        moved=frame.copy()
        moved[237:302,421:490]=frame[259:324,270:339]
        moved[654:816,1584:1756]=255
        d.photo.return_value=moved
        self.assertFalse(cfc_return.origin_free(moved,d.left,d.d['original']['box']))
        with self.assertRaises(Review):d.return_block()
        d.reconcile()
        d.drag_return.assert_not_called()
        d.check_returned.assert_called_once()

    def test_no_unbounded_retries_or_unconfirmed_writes(self):
        d=self.d
        d.d['returnAttempts']=2
        with self.assertRaises(Review):d.reconcile()
        d.d['returnAttempts']=0
        for key in ('fieldsVerified','deleted','renamed'):
            d.d[key]=False
            with self.assertRaises(Review):d.return_block()
            d.d[key]=True
        d.drag_return.assert_not_called()
