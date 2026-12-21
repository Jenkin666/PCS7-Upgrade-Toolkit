"""14:55 tooltip and header (reconstruction when original is unavailable), simulated unobscured and selected follow-up frames."""
from copy import deepcopy
from io import BytesIO
import json
from pathlib import Path
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock,patch
from zipfile import ZipFile

import cv2
import numpy as np
from PIL import Image,ImageGrab
from modules import block,cfc_return,windows as w,window_capture
from modules.operations import Review

ROOT=Path(__file__).resolve().parents[2]
from field_fixture import hover_archive
with ZipFile(hover_archive()) as z:
    assert z.testzip() is None
    task=json.loads(z.read('task.json'))
    motion=json.loads(z.read('checks.json'))['motion']
    actual=np.asarray(Image.open(BytesIO(z.read('window.png'))).convert('RGB'))


def after_hover():
    # Preserve visible pixels of the real header. Supply the missing last
    # blank row, body and a complete border only for this simulated repaint.
    frame=actual.copy()
    frame[480:545,351:484]=255
    frame[480:526,352:420]=0
    frame[480:525,353:419]=234
    frame[480,386:418]=[157,206,206]
    frame[482,352:420]=0
    selected=frame.copy()
    selected[462:525,353:419]=[0,0,160]
    selected[471:481,386:418]=frame[471:481,386:418]
    return frame,selected


class ReturnCheck(TestCase):
    def setUp(self):
        d=self.d=block.Replacement()
        d.d=deepcopy(task['state'])
        d.chart=10
        d.opts=task['options']
        d.item=task['item']
        d.left=d.d['original']['left']
        d.job=Mock()
        d.observation={}
        d.activate,d.move,d.click,d.wait,d.drag_return=[Mock() for i in range(5)]
        d.point=lambda p:p
        self.clear,self.selected=after_hover()

    def test_incident_is_occluded_not_a_redrag(self):
        self.assertEqual((motion['step'],motion['steps'],motion['arrived']),(32,32,True))
        self.assertEqual(motion['actual'],motion['target'])
        d=self.d
        box=d.d['original']['box']
        self.assertEqual(cfc_return.tooltip(actual,box),[352,481,129,62])
        with self.assertRaisesRegex(Review,'提示框'):
            cfc_return.locate(actual,d.left,d.d,{})
        d.photo=Mock(side_effect=[actual,actual,self.clear,self.selected])
        self.assertEqual(d.check_returned(),[353,462,66,63])
        x,y=d.move.call_args.args[0]
        self.assertGreaterEqual(actual[y-12:y+13,x-12:x+13].min(),246)
        d.move.assert_called_once()
        d.click.assert_called_once()
        d.drag_return.assert_not_called()
        trace=d.observation['trace']
        self.assertEqual(trace['hoverChecks'][0]['samples'],2)
        self.assertEqual(trace['offset'],[7,0])
        # Preserve the archived bitmap regression, outside live post-drop checks.
        patch_rgb=self.selected[471:481,386:418]
        after=(cv2.inRange(patch_rgb,(123,164,164),(184,227,227))==0).astype(np.uint8)
        self.assertEqual(after.shape,(10,32))
        self.assertTrue(block.same_slot(d.d['original']['slot'],after,width_delta=-1))
        self.assertNotIn('slotCheck',trace)

    def test_selection_may_show_hint_again(self):
        d=self.d
        d.photo=Mock(side_effect=[self.clear,self.clear,actual,self.selected])
        self.assertEqual(d.check_returned(),[353,462,66,63])
        self.assertEqual(d.move.call_count,2)
        d.click.assert_called_once()
        d.drag_return.assert_not_called()

    def test_persistent_hint_stops_before_click(self):
        d=self.d
        d.photo=Mock(return_value=actual)
        with self.assertRaisesRegex(Review,'提示框仍然可见'):
            d.check_returned()
        self.assertEqual(d.photo.call_count,11)
        d.click.assert_not_called()
        d.drag_return.assert_not_called()

    def test_changed_slot_before_motion_and_remaining_copy_after(self):
        d=self.d
        # A changed position is blocked in the detail chart before moving.
        d.d['oldTiming']=dict(ob='OB1',position='284/1')
        different=np.asarray(Image.open(ROOT/'pictue/05.PNG').convert('RGB'))
        d.observation={'trace':{}}
        with self.assertRaisesRegex(Review,'时序不一致'):
            d.check_timing(different,[1544,916,172,162])
        d.drag_return.assert_not_called()
        frame=self.selected.copy()
        frame[654:816,1569:1740]=0
        d.photo=Mock(side_effect=[actual,self.clear,frame])
        with self.assertRaisesRegex(Review,'右侧副本'):
            d.check_returned()
        d.drag_return.assert_not_called()

    def test_slot_never_discards_ink_or_guesses_alignment(self):
        before=np.array(self.d.d['original']['slot'])
        smaller=before[:,1:]
        self.assertFalse(block.same_slot(before,smaller))
        self.assertFalse(block.same_slot(before,smaller,width_delta=1))
        self.assertTrue(block.same_slot(before,smaller,width_delta=-1))
        self.assertTrue(block.same_slot(smaller,before,width_delta=1))
        before[4,0]=1
        self.assertFalse(block.same_slot(before,smaller,width_delta=-1))
        self.assertFalse(block.same_slot(before,before[:,:-1],width_delta=-1))
        self.assertFalse(block.same_slot(before,before[:,2:],width_delta=-2))


class Capture(TestCase):
    def test_exclusion_black_fallback_and_focus(self):
        overlay=w.Overlay.__new__(w.Overlay)
        overlay.presentation=dict(hud=[100,80,150,115],bars=[],excluded=True)
        bounds=[70,60,270,210]
        ok=Image.new('RGB',(200,150),'white')
        hidden=ok.copy()
        hidden.paste('black',(30,20,80,55))
        with patch.object(w.U,'GetForegroundWindow',return_value=11) as focus,\
             patch.object(w.sys,'getwindowsversion',return_value=SimpleNamespace(build=19045)),\
             patch.object(w,'rect',return_value=bounds),\
             patch.object(ImageGrab,'grab',side_effect=[ok,hidden]) as capture,\
             patch.object(window_capture,'render',return_value=ok) as render:
            trace={}
            self.assertIs(w.grab(bounds,overlay,trace,hwnd=11),ok)
            self.assertEqual(trace['overlayCapture'],'exclude')
            render.assert_not_called()
            self.assertIs(w.grab(bounds,overlay,trace,hwnd=11),ok)
            self.assertEqual(trace['overlayCapture'],'window')
            render.assert_called_once_with(11,200,150)
            focus.return_value=99
            with self.assertRaisesRegex(Review,'失焦'):
                w.grab(bounds,overlay,trace,hwnd=11)
            self.assertEqual(capture.call_count,2)
