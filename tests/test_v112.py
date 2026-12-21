"""15:42 Block Types replay and staged wiring checks. No real desktop input."""
from contextlib import ExitStack
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock,patch,call
from zipfile import ZipFile
import json
import numpy as np
from PIL import Image
from modules import batches,block,cfc,desktop,operations,reference,row_vision,sequence,settings,windows as w
from modules.operations import Review
from test_v107 import synth_label

ROOT=Path(__file__).resolve().parents[2]
with ZipFile(ROOT/'PCS7_Debug_20261219-154242-aa804968.zip') as archive:
    assert archive.testzip() is None
    info=json.loads(archive.read('checks.json'))
    task=json.loads(archive.read('task.json'))
    window=json.loads(archive.read('window.json'))
    events=json.loads(archive.read('events.json'))
    original=np.array(Image.open(BytesIO(archive.read('window.png'))).convert('RGB'))

items=[info['selected'],info['neighbor']]
options=settings.options('block',{**task['options'],'learned':{}})


def selection(index,rows=items):
    # Repaint the two list bands using the logged Windows font and columns.
    a=original.copy()
    top,height=info['row'][1],info['row'][3]
    for i,row in enumerate(rows):
        y=top+i*height
        blue=i==index
        a[y:y+height,13:1761]=[0,120,215] if blue else [255]*3
        for x,text in zip(info['textStarts'],reference.expected(row)):
            ink=row_vision.render(text,'Tahoma',17,blue)
            patch=a[y+2:y+2+len(ink),x+2:x+2+ink.shape[1]]
            if blue:
                patch[:,:,0]=ink
            else:
                patch[:]=(255-ink)[:,:,None]
    return a


class SequenceReplay(TestCase):
    def setUp(self):
        self.tmp=TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        spec=dict(tool='block',mode='auto',items=items,opts=options,source='list',
                  sequential=True,project=task['project'],cpu=task['cpu'])
        self.job=job=batches.Batch(Path(self.tmp.name),spec)
        self.d=d=desktop.Desktop(job,dict(h=10,tpl=20,listH=30,pid=40))
        self.frames=[original,selection(1)]
        self.idx=0
        self.log=[]
        d.focus=d.guard=d.wait=d.evidence=d.release=Mock()
        d.overlay=Mock()
        d.keys=Mock(side_effect=self.key)
        d.click=Mock(side_effect=AssertionError('no single-click navigation'))
        self.stack=stack=ExitStack()
        self.addCleanup(stack.close)
        stack.enter_context(patch.object(w,'U'))
        w.U.GetAsyncKeyState.return_value=0
        w.U.GetForegroundWindow.return_value=30
        stack.enter_context(patch.object(w,'rect',return_value=window['rectangle']))
        stack.enter_context(patch.object(w,'window_info',return_value=window))
        stack.enter_context(patch.object(w,'grab',side_effect=self.grab))
        stack.enter_context(patch.object(desktop,'charts',return_value={20:'00Template'}))

    def key(self,k,h):
        self.assertEqual((k,h),(0x28,30))
        self.log.append('down')
        self.idx+=1

    def grab(self,box,*args,**kwargs):
        x,y=window['rectangle'][:2]
        l,t,r,b=box
        return Image.fromarray(self.frames[self.idx][t-y:b-y,l-x:r-x])

    def test_actual_1542_pair_and_first_then_auto(self):
        self.assertTrue(any('鼠标发生外部移动' in e['message'] for e in events))
        f=sequence.decode(sequence.Catalog(self.job.spec),window['rectangle'],original,{})
        self.assertEqual((f.current,f.following),(0,1))
        self.assertEqual([r['block'] for r in items],['I13_1','I13_2'])
        self.job.spec['mode']='first'
        def confirm(message):
            self.assertIn('首块',message)
            self.log.append('confirm')
        self.job.pause=confirm
        self.run_two()
        self.assertEqual(self.log,['I13_1','confirm','down','I13_2'])

    def run_two(self,pause=False):
        d=self.d
        def replace(device,item,job,opts):
            # Simulate opening only after the real five-column recheck.
            point=d.reference_point(item)
            d.confirm_highlight(30,point)
            self.assertEqual(point,[109,825+self.idx*22])
            self.log.append(item['block'])
            job.save('done',closing=True)
        if not pause and self.job.spec['mode']=='auto':
            self.job.pause=Mock(side_effect=AssertionError('unexpected pause'))
        with patch.object(batches,'replace',side_effect=replace):
            self.job.execute(d,0)
        self.assertEqual(self.job.completed,2)
        self.assertEqual(self.job.state,'complete')
        d.keys.assert_called_once_with(0x28,h=30)
        d.click.assert_not_called()

    def test_actual_open_calls_double_click_only(self):
        d=self.d
        d.tpl=20
        label=items[1]['chart'].split('\\')[-1]+' -- '+task['project']+'\\'+items[1]['chart']
        opened={20:'00Template'}
        d.cursor=(0,1)
        def click(point,h,double=False):
            self.assertTrue(double)
            self.assertEqual(self.log,['down'])
            self.assertEqual((point,h),([109,847],30))
            d.confirm_highlight(h,point)
            opened[31]=label
        d.click=Mock(side_effect=click)
        with patch.object(desktop,'pid',return_value=40),patch.object(desktop,'charts',return_value=opened),\
             patch.object(desktop,'title',return_value=label),patch.object(desktop,'U') as api:
            api.GetForegroundWindow.return_value=10
            idx=d.next_index({1})
            d.open_item(items[idx])
        self.assertEqual(d.chart,31)
        self.assertTrue(d.row_verified)
        d.keys.assert_called_once_with(0x28,h=30)
        d.click.assert_called_once_with([109,847],30,double=True)

    def test_window_rendering_consistent_during_recheck(self):
        d=self.d
        d.catalog=sequence.Catalog(self.job.spec)
        frame=d.read_sequence(30)
        d.observation['trace']['overlayCapture']='window'
        d.matched_row=frame.snapshot(frame.y)
        with patch.object(w,'grab',side_effect=self.grab) as grab:
            d.confirm_highlight(30,frame.point(frame.y))
            self.assertEqual(grab.call_args.args[0],window['rectangle'])
            self.idx=1
            with self.assertRaisesRegex(Review,'发生变化'):
                d.confirm_highlight(30,frame.point(frame.y))

    def test_auto(self):
        self.run_two()
        self.assertEqual(self.log,['I13_1','down','I13_2'])

    def test_pause_between_key_and_repaint_retains_cursor(self):
        def interrupted(k,h):
            self.key(k,h)
            raise batches.Pause()
        self.d.keys.side_effect=interrupted
        def resume(message):
            self.assertEqual(self.d.cursor,(0,1))
            self.log.append('resume')
        self.job.pause=resume
        self.run_two(pause=True)
        self.assertEqual(self.log,['I13_1','down','resume','I13_2'])

    def test_completed_highlight_without_cursor_can_advance(self):
        self.job.rows[0]['done']=True
        self.assertEqual(self.d.next_index({1}),1)
        self.d.keys.assert_called_once_with(0x28,h=30)

    def test_held_key_changed_highlight_and_paused_before_input(self):
        d=self.d
        self.assertEqual(d.next_index({0,1}),0)
        w.U.GetAsyncKeyState.return_value=-32768
        with self.assertRaisesRegex(Review,'方向键'):d.next_index({1})
        d.keys.assert_not_called()
        w.U.GetAsyncKeyState.return_value=0
        self.assertEqual(d.next_index({1}),1)
        d.keys.assert_called_once_with(0x28,h=30)

    def test_no_response_never_repeats_key_or_clicks(self):
        self.d.next_index({0,1})
        self.d.keys.side_effect=None
        with self.assertRaisesRegex(Review,'高亮未移动'):
            self.d.next_index({1})
        self.d.keys.assert_called_once_with(0x28,h=30)
        self.d.click.assert_not_called()

    def test_sort_change_and_unknown_start_never_advance(self):
        with self.assertRaisesRegex(Review,'起点不在'):self.d.next_index({1})
        self.d.cursor=(0,None)
        with self.assertRaisesRegex(Review,'下一行已变化'):self.d.next_index({1})
        self.d.keys.assert_not_called()
        self.d.click.assert_not_called()

    def test_row_already_advanced_and_bottom_neighbor_verification(self):
        self.d.cursor=(0,1)
        self.idx=1
        self.assertEqual(self.d.next_index({1}),1)
        self.d.keys.assert_not_called()
        self.d.cursor=(0,None)
        self.assertEqual(self.d.next_index({1}),1)
        self.d.keys.assert_not_called()

    def test_wrong_and_unchecked_rows_do_not_open(self):
        third=dict(items[1],chart='Other',block='2')
        self.job.spec['items']=[*items,third]
        self.d.next_index({0,1,2})
        self.frames[1]=selection(2,[*items,third])
        with self.assertRaisesRegex(Review,'预读行不同'):
            self.d.next_index({1,2})
        self.d.click.assert_not_called()


def picture(name):
    return np.array(Image.open(ROOT/'pictue'/(name+'.PNG')).convert('RGB'))


class WirePlan(TestCase):
    def workspace(self,kind):
        di=kind=='DI'
        a=picture('06' if di else '07')
        box=list(cfc.blue_regions(a,options)[0])
        d=block.Replacement()
        d.item=dict(block='IE96_1' if di else 'Q100_0',io=kind,chart='loop',comment='')
        d.io,d.opts=kind,options
        d.tplname='TPL_'+kind
        d.right=[969,125,1909,1119]
        d.templateBox=[1544,916,172,162]
        d.d=dict(staged=box,original=dict(name=d.item['block'],comment=''))
        d.photo=Mock(return_value=a)
        d.point=lambda p:p
        d.job=Mock(data=d.d)
        d.click=d.choose=Mock(side_effect=AssertionError('unnecessary selection'))
        d.workspace=lambda key:[1490,600,1810,830]
        template=picture('02' if di else '03')
        a[916:1078,1490:1780]=template[916:1078,1490:1780]
        d.d['plan']=d.read_connections()
        a[640:802,1490:1780]=template[916:1078,1490:1780]
        synth_label(a,1545,641,170,d.tplname+'1',False)
        d.d['copy']=d.find_copy()
        self.ops=[op for op in operations.operations(d.d['plan']) if op.method=='move']
        if not di:
            grey=picture('08_2')
            a[210:490]=grey[210:490]
        self.a=a
        self.d=d
        return d

    def test_full_di_and_grey_do_no_old_selection(self):
        for io,n in [('DI',5),('DO',4)]:
            d=self.workspace(io)
            self.assertEqual(len(self.ops),n)
            plan=d.d['plan']
            moves=[]
            def drag(src,dst):
                moves.append((src,dst))
                x,y=src
                X,Y=dst
                side=next(p['side'] for p in plan if p['sourcePoint']==src)
                if side=='in':
                    self.a[y-1:y+2,x-90:x-11]=255
                    self.a[Y,X-65:X]=0
                else:
                    self.a[y-1:y+2,x+12:x+91]=255
                    self.a[Y,X+1:X+66]=0
            d.drag=drag
            with patch.object(d,'source',side_effect=AssertionError('must use plan')):
                for op in self.ops:
                    operations.transfer(d,op,d.job,options)
                for op in self.ops:
                    self.assertEqual(d.wire_state(op),(False,True))
            self.assertEqual(moves,[(r['sourcePoint'],d.d['copy']['points'][r['name']])
                                   for r in plan if r['action']=='move'])
            d.click.assert_not_called()

    def test_no_selection_needed_at_predecessor_if_already_blue(self):
        d=self.workspace('DI')
        d.keys=d.predecessor_enter=Mock()
        d.workspace=lambda which:[1480,190,1820,500]
        self.assertTrue(d.predecessor())
        self.assertEqual(d.keys.call_args_list,[call(16,0x7A),call()])
        d.click.assert_not_called()

    def test_changed_frame_identity_pin_and_copy_stop_without_drag(self):
        d=self.workspace('DO')
        op=self.ops[0]
        d.drag=Mock()
        before=self.a.copy()
        for area in [(284,285,1591,1763),(285,303,1592,1762),(356,372,1592,1670),(641,659,1545,1715)]:
            y,b,x,r=area
            self.a[y:b,x:r]=255
            with self.assertRaises(Review):d.wire_state(op)
            self.a[:]=before
        d.d['copy']['points'][op.source][1]+=2
        with self.assertRaisesRegex(Review,'落点变化'):d.wire_state(op)
        d.click.assert_not_called()
        d.drag.assert_not_called()
