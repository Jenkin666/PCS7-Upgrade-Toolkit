"""No actual desktop input. Exercise the shipped reader, guard, and write order."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch,Mock
import json

import numpy as np
from PIL import Image

from modules import batches,settings,reference,taskfile,desktop,windows,row_vision
from modules.block import Replacement
from modules.operations import Review,replace
from modules.search import Search
from test_operations import Editor

ROOT=Path(__file__).resolve().parents[2]
REF=r'Display Chart Reference Data - [PreDryer (Block Types) -- AS02_test\AS02\CPU 410-5H]'
CFC=r'00Template -- AS02_test\AS02\CPU 410-5H'
def task(block='IE96_1'):
    return dict(chart=r'Pre Dryer Section\PDS Sheetbreak\\P03H50_CH04',
                io='DI',block=block,s7='FC277',comment='Digital Input')
def config():
    return settings.defaults()['tools']['block']

class Data(TestCase):
    def test_raw_csv(self):
        data=taskfile.read('C.CSV',(ROOT/'pictue/refrence data.csv').read_bytes())
        self.assertEqual(data['delimiter'],';')
        head,*rows=data['matrix']
        self.assertEqual(head[:5],list(reference.HEADERS))
        self.assertEqual(len(rows),3946)
        self.assertEqual(reference.selection(head,rows[944]),reference.expected(task()))
        self.assertEqual(rows[946][4],'Knock-off DS')
        self.assertEqual(sum(1 for r in rows if r[0] in ('CH_DI','CH_DO')
                             and not reference.is_template(r[2],'00Template')),393)

    def test_quoted_comments(self):
        for encoding in ('utf8','utf-16','gb18030'):
            data='Block type;S7 name;Chart;Block;Block comment;\r\n"CH_DI";"FC277";"A";"B";"泵,1; ""号""\r\n 反馈 ";\r\n'
            row=taskfile.read('D.csv',data.encode(encoding))['matrix'][1]
            self.assertEqual(row[4],'泵,1; "号"\r\n 反馈 ')
        with self.assertRaisesRegex(ValueError,'CSV'):
            taskfile.read('bad.csv',b'A;B;C\nX;"Y;Z\n')

    def test_title(self):
        self.assertEqual(reference.parse_title(REF),{'project':'AS02_test','cpu':'AS02','scope':'PreDryer'})
        self.assertFalse(reference.parse_title(REF.replace('Block Types','Cross-References')))
        self.assertFalse(reference.parse_title('CFC - '+CFC))

    def test_snapshot(self):
        opts=config()
        req=dict(project='AS02_test',cpu='AS02',tool='block',source='list',mode='first',items=[task()])
        spec=batches.normalize(req,opts)
        self.assertEqual(spec['items'][0],task())
        with patch('modules.windows.windows',return_value=[11]),patch('modules.desktop.U'),\
             patch('modules.desktop.pid',return_value=123),patch('modules.desktop.title',return_value='CFC - 00Template'),\
             patch('modules.desktop.charts',return_value={22:CFC}),patch('modules.search.reference_windows',return_value=[33]),\
             patch('modules.windows.title',return_value=REF),patch('modules.windows.pid',return_value=222),\
             patch('modules.desktop.bridge',side_effect=AssertionError('Must not traverse all rows')):
            live=desktop.preflight(spec,[0])
            self.assertEqual(live['listH'],33)
            spec['cpu']='AS03'
            with self.assertRaises(ValueError):desktop.preflight(spec,[0])
        for bad in ('00Template','00template(2)','A\\00Template'):
            with self.assertRaises(ValueError):batches.normalize(dict(req,items=[dict(task(),chart=bad)]),opts)

    def test_exact_selected_control(self):
        item=task()
        self.assertTrue(reference.check_selected(item,reference.expected(item)))
        for k,v in zip(('io','s7','chart','block','comment'),('DO','FC278','Other','IE96_10','edited')):
            with self.assertRaises(Review):
                reference.check_selected(item,reference.expected(dict(item,**{k:v})))

    def test_visual_row_and_mismatches(self):
        rgb=np.asarray(Image.open(ROOT/'pictue/10.PNG').convert('RGB'))
        self.assertEqual(row_vision.verify(rgb,task()),[186,847])
        for change in [dict(block='IE96_10'),dict(block='IE96_2'),dict(io='DO'),
                       dict(chart=task()['chart'][:-1]+'8'),dict(comment='Digital Output')]:
            with self.assertRaises(Review):
                row_vision.verify(rgb,dict(task(),**change))
        missing=rgb.copy()
        missing[836:858]=255
        with self.assertRaises(Review):row_vision.verify(missing,task())
        missing[200:222]=rgb[836:858]
        missing[400:422]=rgb[836:858]
        with self.assertRaises(Review):row_vision.verify(missing,task())

    def test_unavailable_controls_and_postcheck(self):
        from modules.search import selected_line
        image=Image.open(ROOT/'pictue/10.PNG').convert('RGB')
        box=[0,0,image.width,image.height]
        with patch('modules.search.w.U') as u,patch('modules.search.w.rect',return_value=box),\
             patch('modules.search.w.bridge',return_value=dict(selected=[])),\
             patch('PIL.ImageGrab.grab',return_value=image) as capture:
            u.GetForegroundWindow.return_value=1
            point,via,snap=selected_line(1,task())
            self.assertEqual(point,[186,847])
            device=Search()
            device.matched_row=snap
            capture.return_value=image.crop((0,836,image.width,858))
            device.confirm_highlight(1,point)
            capture.return_value=image.crop((0,858,image.width,880))
            with self.assertRaises(Review):device.confirm_highlight(1,point)

    def test_conflicting_row_never_uses_image(self):
        from modules.search import selected_line
        with patch('modules.search.w.U') as u,patch('modules.search.w.rect',return_value=[0,0,1920,1200]),\
             patch('modules.search.read_controls',return_value=(reference.expected(task('IE96_10')),[2,835,1896,858])),\
             patch('PIL.ImageGrab.grab') as capture:
            u.GetForegroundWindow.return_value=1
            with self.assertRaises(Review):selected_line(1,task())
            capture.assert_not_called()

    def test_busy_and_offscreen_rows_fail_closed(self):
        from modules.search import read_controls
        row=dict(headers=reference.HEADERS,fields=reference.expected(task()),offscreen=True,box=[1,2,3,4])
        with patch('modules.search.w.bridge',return_value=dict(selected=[row])):
            self.assertEqual(read_controls(1),(None,None))
        with patch('modules.search.w.bridge',return_value=dict(selected=[row,row])):
            with self.assertRaises(Review):read_controls(1)

    def test_staged_block_name(self):
        for name,y,text in [('06',231,'IE96_1'),('07',285,'Q100_0')]:
            rgb=np.asarray(Image.open(ROOT/('pictue/'+name+'.PNG')).convert('RGB'))
            ink=row_vision.tight(rgb[y:y+18,1592:1674,0])
            self.assertGreater(row_vision.compare(ink,row_vision.render(text,'Courier New',12,True)),.985)

class Scenario(TestCase):
    def setUp(self):
        self.tmp=TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.spec=dict(mode='single',project='Test',cpu='AS02',tool='block',opts=config(),
                       source='list',items=[dict(task(),comment='泵 2\r\n反馈 ')])
        self.job=batches.Batch(Path(self.tmp.name),self.spec)
        self.job.bind(0)

    def test_command_sequence(self):
        device=Search()
        device.job=self.job
        device.opts=config()
        device.guard=Mock()
        device.keys=Mock()
        device.wait=Mock()
        with patch('modules.search.w.U') as u, patch('modules.search.w.pid',return_value=123),\
             patch('modules.search.w.cls',side_effect=lambda h:'#32770' if h==2 else 'Edit'),\
             patch('modules.search.w.listing',return_value=[3]),patch('modules.search.w.title',return_value='Find'),\
             patch('modules.search.w.value',return_value='IE96_1'),patch('modules.search.w.send',return_value=1):
            u.GetForegroundWindow.side_effect=[2,1]
            u.IsWindowVisible.return_value=False
            device.find_block(1,task())
            self.assertEqual([c.args for c in device.keys.call_args_list],[(17,70),(13,)])
            self.assertEqual([c.kwargs for c in device.keys.call_args_list],[{'h':1},{'h':2}])
            device.keys.reset_mock()
            u.GetForegroundWindow.side_effect=[2]
            with patch('modules.search.w.title',return_value='Delete'):
                with self.assertRaises(Review):device.find_block(1,task())
            self.assertEqual(device.keys.call_count,1)

    def test_focus_waits_for_window_and_released_input(self):
        self.exercise_focus('startDelay',5,6)
        self.exercise_focus('resumeDelay',3,1)
        self.exercise_focus('keyDelay',1,0)
        self.exercise_focus(None,0,0)

    def exercise_focus(self,kind,duration,switch_at):
        now=[0]
        self.job.handover=kind
        self.job.spec['opts']['chime']=False
        device=windows.Transport(self.job,{'h':1})
        device.verify_window=Mock()
        device.guard=Mock()
        device.overlay=Mock()
        device.wait=lambda t:now.__setitem__(0,now[0]+t)
        with patch('modules.windows.time.monotonic',side_effect=lambda:now[0]),patch('modules.windows.U') as u,\
             patch('modules.windows.screen'),patch('modules.windows.title',return_value='fixture'):
            self.job.heartbeat=0
            u.IsIconic.return_value=False
            u.IsWindowEnabled.return_value=True
            u.GetForegroundWindow.side_effect=lambda:2 if now[0]<switch_at else 1
            u.GetAsyncKeyState.side_effect=lambda k:-1 if now[0]<.1 else 0
            device.focus(1)
            self.assertGreaterEqual(now[0],max(duration,switch_at+.18))
            self.assertLess(now[0],max(duration,switch_at+.18,.28)+.16)
            self.assertIsNone(self.job.handover)
            self.assertEqual(self.job.state,'running')

    def test_timeout_never_sends_input(self):
        self.spec['opts'].update(autoFocus=False,focusTimeout=3,startDelay=0)
        d=windows.Transport(self.job,{'h':1})
        d.verify_window=Mock()
        d.overlay=Mock()
        d.wait=Mock()
        with patch('modules.windows.time.monotonic',side_effect=iter(range(100))),patch('modules.windows.U') as u,\
             patch('modules.windows.screen'),patch('modules.windows.title',return_value='fixture'):
            u.GetForegroundWindow.return_value=2
            u.GetAsyncKeyState.return_value=0
            with self.assertRaisesRegex(Review,'超时'):d.focus(1)
            u.SetForegroundWindow.assert_not_called()
            u.keybd_event.assert_not_called()
            u.mouse_event.assert_not_called()

    def test_resume_method(self):
        self.job.state='paused';self.job.hold.set();self.job.control('continue')
        self.assertEqual(self.job.handover,'resumeDelay')
        self.job.hold.set();self.job.resume('keyDelay')
        self.assertEqual(self.job.handover,'keyDelay')

    def test_probe_cannot_call_replace(self):
        self.spec['probe']='find'
        device=Mock()
        device.test_only.return_value='ok'
        with patch('modules.batches.replace',side_effect=AssertionError('write path')):
            self.job.execute(device,0)
        device.test_only.assert_called_once()
        device.delete_old.assert_not_called()

    def test_mismatched_comment_before_stage(self):
        editor=Editor()
        with self.assertRaisesRegex(Review,'Block comment'):
            replace(editor,task(),self.job,self.spec['opts'])
        self.assertFalse(editor.events)

    def test_failed_rename_restores_only_after_verified_delete(self):
        editor=Editor()
        def fail():raise Review('写入失败')
        editor.rename=fail
        with self.assertRaises(Review):replace(editor,self.spec['items'][0],self.job,self.spec['opts'])
        state=json.loads((self.job.folder/'item-0.json').read_text('utf8'))
        self.assertTrue(state['deleted'])
        self.assertEqual(state['uncertain'],'renamed')
        self.assertEqual(state['original']['desired'],'泵 2\r\n反馈 ')
        self.assertNotIn('return',editor.events)
        self.assertFalse(state.get('done'))

    def test_single_property_write(self):
        for original in ('自定义注释','Digital input driver'):
            device=Replacement()
            device.io='DI'
            device.tplname='TPL_DI'
            device.template='00Template'
            device.d=dict(deleted=True,copy={'box':[1,2,3,4],'name':'tmp'},original=dict(
                name='I1',desired=original,templateComment='Digital input driver'))
            device.properties=Mock(return_value={'name':'I1','comment':original})
            device.read_copy=Mock(return_value='I1')
            self.assertTrue(device.rename())
            self.assertEqual(device.properties.call_count,1)
            device.read_copy.assert_called_once_with(['I1'])
            self.assertTrue(device.d['fieldsVerified'])
            changes=device.properties.call_args_list[0].args[-1]
            self.assertEqual(changes,dict(name='I1',comment=original) if original.startswith('自') else dict(name='I1'))
            device.d['deleted']=False
            with self.assertRaises(Review):device.rename()
