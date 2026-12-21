"""Replay the 13:41 field packet. The packet contains dialog metadata, no pixels."""
from contextlib import ExitStack
from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock,patch,call
from zipfile import ZipFile
from PIL import Image
import numpy as np

from modules import block,block_identity as identity,cfc,cfc_dialogs,settings,taskfile
from modules.batches import Batch,normalize
from modules.operations import Review,replace
from modules.row_vision import render
from test_operations import Editor

ROOT=Path(__file__).resolve().parents[2]
from field_fixture import delete_archive
with ZipFile(delete_archive()) as z:
    assert z.testzip() is None
    checks=json.loads(z.read('checks.json'))
    task=json.loads(z.read('task.json'))
    summary=json.loads(z.read('summary.json'))

def photo(name):
    return np.array(Image.open(ROOT/'pictue'/(name+'.PNG')).convert('RGB'))

def synth_label(rgb,x,y,w,text,blue):
    # Model one field in a test frame, using the local GDI font.
    rgb[y:y+18,x:x+w]=[0,0,160] if blue else [234,234,234]
    ink=render(text,'Courier New',12,blue)
    field=rgb[y+5:y+5+len(ink),x+3:x+3+ink.shape[1]]
    if blue:field[:,:,0]=ink
    else:field[:]=(255-ink)[:,:,None]

def fixture():
    # Construct a staged layout from genuine DI captures at the logged
    # coordinates. No real engineering window or system input is used.
    rgb=np.pad(photo('02'),((9,0),(9,9),(0,0)))[:1168]
    x,y,w,h=task['state']['copy']['box']
    rgb[y:y+h,x-20:x+w+20]=rgb[925:925+h,1553-20:1553+w+20]
    synth_label(rgb,x+1,y+1,w-2,'TPL_DI1',False)
    x,y,w,h=task['state']['staged']
    source=photo('06')
    rgb[y-1:y+h+1,x-1:x+w+1]=source[230:230+h+2,1591:1591+w+2]
    rgb[y+h,x-1:x+w+1]=0
    synth_label(rgb,x,y,w,'I105_2',True)
    return rgb


class FieldDelete(TestCase):
    def setUp(self):
        d=self.d=block.Replacement()
        d.d=deepcopy(task['state'])
        d.item=deepcopy(task['item'])
        d.template='00Template'
        d.tplname='TPL_DI'
        d.io='DI'
        d.opts={**task['options'],'learned':{}}
        d.right=d.d['original']['right']
        d.templateBox=d.d['original']['templateBox']
        d.h,d.tpl=10,20
        d.job=Mock()
        d.guard=Mock()
        d.wait=Mock()
        d.keys=Mock()
        d.click=Mock()
        d.wait_result=Mock(return_value=30)
        d.photo=Mock(return_value=fixture())
        d.confirm_removed=Mock(return_value=True)
        d.properties=Mock(side_effect=AssertionError('no property dialog for identification'))
        stack=ExitStack()
        self.addCleanup(stack.close)
        def stub(name,**opts):
            return stack.enter_context(patch('modules.cfc_dialogs.'+name,**opts))
        self.user=stub('U')
        self.user.GetAncestor.side_effect=lambda h,mode:10 if mode==3 else 30
        self.user.GetForegroundWindow.return_value=10
        self.title=stub('title',return_value=checks['dialogTitle'])
        self.pid=stub('pid',return_value=53)
        stub('cls',side_effect={30:'#32770',40:'Static',50:'Button',60:'Button',70:'Button'}.get)
        self.controls=stub('listing',return_value=[40,50,60])
        self.words={40:checks['question'],50:checks['buttons'][0],60:checks['buttons'][1],70:'yes'}
        stub('value',side_effect=self.words.get)
        stack.enter_context(patch('modules.block.U'))
        self.active=stack.enter_context(patch('modules.block.send',return_value=20))

    def test_actual_empty_prompt_with_scoped_selection(self):
        self.assertFalse(summary['hasImage'])
        self.assertEqual(checks,dict(stage='删除确认',dialogTitle='Delete (254:61034)',question='',buttons=['yes','no']))
        self.assertEqual(task['state']['uncertain'],'deleted')
        self.assertTrue(self.d.delete_old())
        self.assertEqual(self.d.keys.call_args_list,[call(0x2E),call(0x59,h=30)])
        self.d.click.assert_not_called()
        self.d.confirm_removed.assert_called_once()
        self.d.properties.assert_not_called()

    def test_unknown_empty_or_conflicting_dialog_is_rejected(self):
        for title,question in [('CFC',''),('Delete (254:61035)',''),('Delete (254:61034)','Delete block I105_3?'),
                               ('Delete (254:61034)','Delete all objects?')]:
            self.title.return_value=title
            self.words[40]=question
            with self.assertRaises(Review):self.d.delete_old()
        self.assertNotIn(call(0x59,h=30),self.d.keys.call_args_list)
        self.d.click.assert_not_called()
        self.d.confirm_removed.assert_not_called()

    def test_multiple_buttons_unowned_window_or_wrong_process(self):
        self.controls.return_value.append(70)
        with self.assertRaises(Review):self.d.delete_old()
        self.controls.return_value.pop()
        self.user.GetAncestor.side_effect=lambda h,mode:h
        with self.assertRaises(Review):self.d.delete_old()
        self.pid.side_effect=lambda h:h
        with self.assertRaises(Review):self.d.delete_old()
        self.d.click.assert_not_called()

        self.assertNotIn(call(0x59,h=30),self.d.keys.call_args_list)

    def test_stuck_confirmation_does_not_try_twice(self):
        self.user.GetForegroundWindow.return_value=30
        with self.assertRaisesRegex(Review,'按 Y 后'):self.d.delete_old()
        self.assertEqual(self.d.keys.call_args_list,[call(0x2E),call(0x59,h=30)])
        self.d.click.assert_not_called()
        self.d.confirm_removed.assert_not_called()

    def test_empty_title_code_alone_never_authorizes_yes(self):
        with self.assertRaises(Review):self.d.delete_yes({})
        self.d.click.assert_not_called()

    def test_readable_yes_prompt_still_works(self):
        self.title.return_value='CFC'
        self.words[40]='Do you want to delete the selected object(s)?'
        self.assertTrue(self.d.delete_old())
        self.assertEqual(self.d.keys.call_args_list,[call(0x2E),call(0x59,h=30)])
        self.d.click.assert_not_called()

    def test_changed_io_name_or_active_child_never_sends_delete(self):
        d=self.d
        d.item['block']='I105_20'
        d.d['original']['name']='I105_20'
        with self.assertRaises(Review):d.delete_old()
        d.item['block']=d.d['original']['name']='I105_2'
        d.io=d.item['io']='DO'
        with self.assertRaises(Review):d.delete_old()
        d.io=d.item['io']='DI'
        self.active.return_value=21
        with self.assertRaises(Review):d.delete_old()
        d.keys.assert_not_called()
        d.click.assert_not_called()

    def test_copy_mismatch_never_sends_delete(self):
        self.d.d['copy']['name']='TPL_DI2'
        with self.assertRaises(Review):self.d.delete_old()
        self.d.keys.assert_not_called()

    def test_template_copy_is_read_by_image(self):
        d=self.d
        d.workspace=lambda key:d.d['original']['placement']['new']['area']
        self.assertEqual(d.find_copy(),dict(box=d.d['copy']['box'],name='TPL_DI1'))
        d.properties.assert_not_called()
        self.assertEqual(d.read_copy(),'TPL_DI1')
        self.assertEqual(d.d['copy']['name'],task['state']['copy']['name'])

    def test_no_confirmation_is_replayed_during_recovery(self):
        d=self.d
        d.reconcile()
        d.confirm_removed.assert_called_once()
        d.keys.assert_not_called()
        d.click.assert_not_called()


class LabelsAndFlow(TestCase):
    def test_csv_and_field_task_agree(self):
        matrix=taskfile.read('tasks.csv',(ROOT/'pictue/refrence data.csv').read_bytes())['matrix']
        row=matrix[task['item']['row']-1]
        self.assertEqual(row[:5],['CH_DI','FC277',task['item']['chart'],'I105_2','Digital Input'])

    def test_real_di_and_do_block_headers(self):
        for name,expected,io in [('06','IE96_1','DI'),('07','Q100_0','DO')]:
            rgb=photo(name)
            box=cfc.blue_regions(rgb,settings.defaults()['tools']['block'])[0]
            item=dict(chart='A',block=expected,comment='sample',io=io,row=4)
            original=dict(name=expected,comment='sample',binding=identity.binding(item))
            self.assertGreater(identity.verify_old(rgb,box,item,original)['typeScore'],.985)
            for change in [dict(row=5),dict(chart='B'),dict(block=expected+'1'),dict(io='DO' if io=='DI' else 'DI')]:
                with self.assertRaises(Review):identity.verify_old(rgb,box,dict(item,**change),original)

    def test_repeated_numeric_names_need_chart_and_row(self):
        a=photo('06')
        box=cfc.blue_regions(a,settings.defaults()['tools']['block'])[0]
        synth_label(a,*box[:3],'2',True)
        item=dict(chart='Area\\A',block='2',io='DI',comment='comment',row=735)
        original=dict(name='2',comment='comment',binding=identity.binding(item))
        self.assertEqual(identity.verify_old(a,box,item,original)['block'],'2')
        with self.assertRaises(Review):identity.verify_old(a,box,dict(item,chart='Area\\B'),original)

    def test_direct_input_preserves_manual_comment(self):
        cfg=settings.defaults()['tools']['block']
        item=dict(chart='Loop',block='B1',io='DI',comment='自定义备注')
        spec=normalize(dict(tool='block',project='test',cpu='cpu',mode='single',source='current',items=[item]),cfg)
        self.assertEqual(spec['items'][0]['comment'],'自定义备注')

    def test_selected_step_precedes_first_postdrag_capture(self):
        d=block.Replacement()
        d.opts=settings.defaults()['tools']['block']
        d.chart=1
        d.right=[969,125,1909,1119]
        d.left=[11,125,951,1119]
        d.item=dict(chart='Loop',block='Q100_0',io='DO',comment='Digital Output',row=947)
        d.templateBox=[1544,916,172,162]
        d.zones={}
        d.io='DO'
        d.row_verified=True
        d.spec={'source':'list'}
        d.job=Mock()
        d.activate=d.evidence=Mock()
        d.point=lambda p:p
        d.properties=Mock(side_effect=AssertionError('no old properties'))
        before,after=photo('09_2'),photo('07')
        timeline=[]
        def grab():
            timeline.append('capture')
            return after if 'select' in timeline else before
        def drag(a,b):
            timeline.append('drag')
            self.drop=b
        def click(p):
            timeline.append('select')
            self.assertEqual(p,[self.drop[0]+1,self.drop[1]+10])
        d.photo,d.drag,d.click=grab,drag,click
        with patch.object(block.timing,'read',wraps=block.timing.read) as read:
            d.d=dict(original=d.read_original())
            self.assertNotIn('slot',d.d['original'])
            read.assert_not_called()
            self.assertEqual(d.stage(),[1592,285,170,142])
            read.assert_called_once()
            self.assertIs(read.call_args.args[0],after)
            self.assertEqual(d.d['oldTiming']['ob'],'OB1')
            self.assertEqual(d.d['oldTiming']['position'],'77/6')
        self.assertEqual(timeline,['capture','capture','drag','select','capture','capture'])

    def test_default_and_nondefault_comments_with_no_copy_dialog(self):
        for comment,desired in [('Digital Input',None),('',None),('P03 泵\r\n故障','P03 泵\r\n故障')]:
            with TemporaryDirectory() as folder:
                item=dict(task['item'],comment=comment)
                spec=dict(tool='block',mode='single',source='list',items=[item])
                job=Batch(Path(folder),spec)
                job.bind(0)
                e=Editor()
                e.read_original=lambda:dict(name=item['block'],comment=comment)
                e.copy=lambda:dict(name='TPL_DI1')
                e.check_fields=lambda old:self.assertEqual(old['desired'],desired)
                e.delete_old=lambda:True
                e.rename=lambda:True
                replace(e,item,job,task['options'])
                self.assertEqual(job.data['original']['desired'],desired)

    def test_one_dialog_checks_controls_and_preserves_default(self):
        for desired in (None,'回路 105\r\n状态反馈'):
            d=block.Replacement()
            d.io='DI'
            d.template='00Template'
            d.tplname='TPL_DI'
            d.opts=settings.defaults()['tools']['block']
            d.d=deepcopy(task['state'])
            d.d.update(deleted=True)
            d.d['original'].update(desired=desired,templateComment=None)
            d.point=lambda p:p
            d.click=Mock()
            d.popup=Mock(return_value=20)
            d.field=lambda h,label:{'Name':31,'Comment':32}[label]
            d.button=d.guard=Mock()
            d.job=Mock()
            d.read_copy=Mock(return_value='I105_2')
            fields={30:'Pcs7DiIn',31:'TPL_DI1',32:'Digital input driver'}
            d.set_value=Mock(side_effect=lambda h,ctrl,text:fields.__setitem__(ctrl,text))
            with patch('modules.block.listing',return_value=[30]),patch('modules.block.cls',return_value='Static'),\
                 patch('modules.block.title',return_value=r'Properties - Block 00Template\TPL_DI1'),\
                 patch('modules.block.U') as u,patch('modules.block.send',return_value=512),\
                 patch('modules.block.value',side_effect=fields.get):
                u.GetWindowLongW.return_value=0
                self.assertTrue(d.rename())
            d.click.assert_called_once()
            d.popup.assert_called_once()
            d.read_copy.assert_called_once_with(['I105_2'])
            self.assertEqual(fields[31],'I105_2')
            self.assertEqual(fields[32],desired or 'Digital input driver')
            self.assertEqual(d.set_value.call_count,1 if desired is None else 2)
            self.assertTrue(d.d['fieldsVerified'])

    def test_no_second_submit_after_successful_field_write(self):
        d=block.Replacement()
        d.d=deepcopy(task['state'])
        d.d.update(deleted=True,fieldsVerified=True)
        d.template='00Template'
        d.tplname='TPL_DI'
        d.io='DI'
        d.read_copy=Mock(return_value='I105_2')
        d.properties=Mock(side_effect=AssertionError('cannot submit twice'))
        self.assertTrue(d.rename(recovering=True))
        d.properties.assert_not_called()

    def test_visual_postcommit_required(self):
        d=block.Replacement()
        d.d=dict(copy=dict(name='TPL_DI1',box=[1,2,3,4]),deleted=True,original=dict(name='Old',desired=None))
        d.template='00Template'
        d.tplname='TPL_DI'
        d.io='DI'
        d.properties=Mock(return_value=dict(name='Old',comment='Digital input driver'))
        d.read_copy=Mock(side_effect=Review('wrong header'))
        with self.assertRaises(Review):d.rename()
        d.properties.assert_called_once()
        self.assertEqual(d.properties.call_args.args[-1],{'name':'Old'})
