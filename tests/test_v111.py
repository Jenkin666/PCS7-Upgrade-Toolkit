"""Read real CFC detail labels. All interactions use an isolated batch and fake desktop input."""
from copy import deepcopy
import json
from pathlib import Path
from unittest import TestCase
from unittest.mock import Mock,patch
import numpy as np
from PIL import Image
from modules import desktop,operations,timing
from modules.operations import Review
from modules.row_vision import render
import test_v108 as replay

ROOT=Path(__file__).resolve().parents[2]/'pictue'


def image(name):
    return np.asarray(Image.open(ROOT/(name+'.PNG')).convert('RGB'))


class Label(TestCase):
    def test_selected_unselected_faint_and_dark_labels(self):
        frames=[('02',[1544,916,172,162],'284/1'),('03',[1544,916,172,180],'284/2'),
                ('04',[1545,917,170,160],'284/1'),('05',[1545,917,170,178],'284/2'),
                ('06',[1592,231,170,214],'93/9'),('07',[1592,285,170,142],'77/6'),
                ('08_1',[1608,231,169,214],'93/9'),('08_2',[1591,284,172,144],'77/6')]
        for name,box,value in frames:
            with self.subTest(name=name):
                result=timing.read(image(name),box)
                self.assertEqual((result['ob'],result['position']),('OB1',value))
                self.assertNotIn('reason',result)
                self.assertEqual(result['region'][3],28)

    def test_digits_and_multi_digit_ob(self):
        # Guard characters are only for rendering consistent cell bearings.
        for text in ('OB35','OB100','OB1','123/456','90/78'):
            ink=render('H'+text+'H','Courier New',12,False)[:8,7:-7]
            band=np.full((14,86),206,np.uint8)
            band[6:,8:8+ink.shape[1]]=206-(ink.astype(float)*.3).astype(np.uint8)
            self.assertEqual(timing._line(band,r'OB[0-9]+|[0-9]+/[0-9]+'),text)

    def test_unreliable_ink_tiny_frame_and_background_warn(self):
        small=timing.read(image('09_2'),[777,395,67,56])
        self.assertIn('过小',small['reason'])
        frame=image('06').copy()
        box=[1592,231,170,214]
        frame[274:282,1692:1695]=[157,206,206]
        unread=timing.read(frame,box)
        self.assertEqual(unread['ob'],'OB1')
        self.assertIsNone(unread['position'])
        frame[254:282,1675:1761]=255
        self.assertIsNone(timing.read(frame,box)['region'])
        with patch.object(timing,'_font',side_effect=Review('无法生成本机字体样本')):
            self.assertIn('识别失败',timing.read(image('06'),box)['reason'])

    def test_independent_fields_and_unresolved_conflict(self):
        old=dict(ob='OB1',position='284/1')
        other=dict(ob='OB35',position=None)
        state=timing.compare(old,other)
        self.assertEqual(state['conflicts'],['ob'])
        for field in timing.FIELDS:
            missing=dict(old,**{field:None})
            self.assertEqual(timing.compare(missing,old)['state'],'warning')
            self.assertEqual(timing.compare(old,missing)['state'],'warning')
        self.assertEqual(timing.compare(old,{},state)['state'],'mismatch')
        self.assertEqual(timing.compare(old,old,state)['state'],'match')


class BeforeMotion(TestCase):
    def setUp(self):
        job=self.job=replay.make_job(self)
        d=self.d=desktop.Desktop(job,dict(h=10,tpl=30,pid=100))
        d.chart,d.tpl=20,30
        d.d=job.data
        d.d.update(uncertain='',oldTiming=dict(ob='OB1',position='284/1'))
        d.item=replay.task['item']
        d.io='DI'
        d.templateBox=d.d['original']['templateBox']
        d.left,d.right=d.d['original']['left'],d.d['original']['right']
        d.point=lambda p:p
        d.photo=Mock(return_value=replay.frame)
        d.drag_return=Mock()
        d.click=d.properties=d.delete_old=d.rename=d.copy=Mock(side_effect=AssertionError('unexpected edit'))
        d.check_returned=Mock(return_value=[422,238,65,62])
        d.bind=Mock()
        d.finish=d.verify_final=Mock()

    def run_item(self):
        operations.replace(self.d,self.d.item,self.job,self.d.opts)

    def test_identity_before_read_then_persisted_match_before_drag(self):
        d=self.d
        order=[]
        read_copy=d.read_copy
        d.read_copy=lambda *a,**kw:(order.append('identity'),read_copy(*a,**kw))[1]
        read=timing.read
        def observe(frame,box):
            self.assertIs(frame,replay.frame)
            self.assertEqual(box,d.d['copy']['box'])
            order.append('read')
            return read(frame,box)
        def drag(*args):
            order.append('drag')
            saved=json.loads((self.job.folder/'item-0.json').read_text('utf8'))
            self.assertEqual(saved['timingCheck']['state'],'match')
            self.assertEqual(saved['timingCheck']['new']['position'],'284/1')
        d.drag_return.side_effect=drag
        with patch.object(timing,'read',side_effect=observe):
            self.run_item()
        self.assertEqual(order,['identity','read','drag'])
        d.photo.assert_called_once()
        d.click.assert_not_called()

    def test_new_unreadable_logs_and_continues(self):
        d=self.d
        frame=replay.frame.copy()
        x,y,w,h=timing.runtime_patch(frame,d.d['copy']['box'])
        frame[y:y+h,x:x+w]=[0,0,160]
        d.photo.return_value=frame
        self.run_item()
        self.assertEqual(d.d['timingCheck']['state'],'warning')
        self.assertTrue(any('警告' in row['message'] for row in self.job.events))
        d.drag_return.assert_called_once()

    def test_missing_old_timing_warns_never_reopens_old_block(self):
        self.d.d.pop('oldTiming')
        self.run_item()
        self.assertEqual(self.d.d['timingCheck']['state'],'warning')
        self.d.drag_return.assert_called_once()
        self.d.properties.assert_not_called()

    def test_conflict_stops_without_consuming_attempt_and_resumes_only_after_correction(self):
        d=self.d
        changed=replay.frame.copy()
        x,y,w,h=timing.runtime_patch(changed,d.d['copy']['box'])
        changed[y:y+h,x:x+w]=image('05')[940:968,1628:1714]
        d.photo.return_value=changed
        with self.assertRaisesRegex(Review,'284/1.*284/2'):
            self.run_item()
        saved=json.loads((self.job.folder/'item-0.json').read_text('utf8'))
        self.assertEqual(saved['timingCheck']['conflicts'],['position'])
        self.assertTrue(saved['deleted'] and saved['renamed'])
        self.assertFalse(saved['uncertain'])
        self.assertEqual(saved.get('returnAttempts',0),0)
        d.d=self.job.data=deepcopy(saved)
        changed[y:y+h,x:x+w]=[0,0,160]
        with self.assertRaisesRegex(Review,'时序不一致'):
            self.run_item()
        d.drag_return.assert_not_called()
        d.photo.return_value=replay.frame
        self.run_item()
        d.drag_return.assert_called_once()
        self.assertEqual(d.d['timingCheck']['state'],'match')
        d.delete_old.assert_not_called()

    def test_no_timing_read_or_motion_on_identity_failure(self):
        self.d.read_copy=Mock(side_effect=Review('身份不符'))
        with patch.object(timing,'read') as read,self.assertRaisesRegex(Review,'身份不符'):
            self.run_item()
        read.assert_not_called()
        self.d.drag_return.assert_not_called()
