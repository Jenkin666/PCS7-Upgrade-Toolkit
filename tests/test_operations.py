"""Fault injection using a stateful fake desktop. No Windows input."""
import json
import threading
from tempfile import TemporaryDirectory
from pathlib import Path
import time
import unittest
from unittest.mock import patch
from modules import settings,desktop,planner
from modules.batches import Batch,Manager,normalize,put,summary
from modules.operations import Review,replace,comment_for
from modules.block import same_slot

class Editor:
    def __init__(self,fail=0):
        self.events=[]
        self.fail=fail
        self.wires=set()
        self.values={'SIM_I':'0','SIM_ON':'0'}
        self.comment='Digital input driver'
        self.deleted=False
        self.active=None

    def bind(self,item,data):
        if self.active!=item:
            self.active=item
            self.wires=set()
            self.deleted=False
            self.comment='Digital input driver'
    def read_original(self):
        return dict(name=self.active['block'],comment='泵 2\r\n反馈 ',templateComment=self.comment)
    def stage(self):self.events.append('stage');return [1,1]
    def predecessor(self):self.events.append('pred');return True
    def read_connections(self):
        return [dict(name=k,target=v,action='move',value='') for k,v in [('VALUE','PV_In'),('Q','PV_Out')]]+[
            dict(name=k,target=v,action='constant',value='1') for k,v in [('SIM_ON','SimOn'),('SIM_I','SimPV_In')]]
    def copy(self):self.events.append('copy');return {'name':'temp'}
    def verify_pair(self):assert not self.deleted
    def wire_state(self,op):return op.source not in self.wires,op.source in self.wires
    def transfer(self,op):
        self.events.append(op.source)
        if op.source=='Q' and self.fail:
            self.fail-=1
            return
        self.wires.add(op.source)
    def constant(self,op,write=False):
        if write:
            self.events.append(op.source)
            self.values[op.source]=op.value
        return self.values[op.source]
    def read_copy(self):return dict(comment=self.comment)
    def check_fields(self,original):
        self.events.append('check-fields')
        if self.comment!=original['templateComment']:
            raise Review('新副本 Comment 不符。')
        self.desired=original['desired']
    def check_remaining(self,actions):
        assert self.wires=={'VALUE','Q'} and set(self.values.values())=={'1'}
    def delete_old(self):
        assert self.comment=='Digital input driver' and 'check-fields' in self.events
        self.deleted=True;self.events.append('delete');return True
    def rename(self):
        assert self.deleted
        self.events.append('name+comment')
        self.comment=self.desired
        assert self.comment=='泵 2\r\n反馈 '
        return True
    def return_block(self):self.events.append('return');return True
    def verify_final(self,actions):self.events.append('verify')
    def finish(self):self.events.append('finish')
    def release(self):pass
    def evidence(self,label):pass

class Jobs(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path=Path(tmp.name)
        self.opts=settings.defaults()['tools']['block']
        self.req=dict(project='Project',cpu='AS02',mode='first',tool='block',source='list',
                      items=[dict(chart='Loop',io='DI' if i%2==0 else 'DO',block='I'+str(i)) for i in range(5)])
        self.spec=normalize(self.req,self.opts)
        put(self.path/'batch.json',self.spec)
        self.job=Batch(self.path,self.spec)
        self.job.bind(0)

    def step(self,editor):
        replace(editor,self.spec['items'][0],self.job,self.opts)

    def test_successful_retry_and_verification_order(self):
        e=Editor(3);self.step(e)
        self.assertEqual(e.events,['stage','pred','copy','VALUE','Q','Q','Q','Q','SIM_I','SIM_ON','check-fields','delete','name+comment','return','verify','finish'])
        self.assertTrue(self.job.data['remoteUnchecked'])

    def test_manual_repair_does_not_repeat_previous_connections(self):
        e=Editor(4)
        with self.assertRaisesRegex(Review,'保留旧块'):
            self.step(e)
        self.assertFalse(e.deleted)
        self.assertEqual(e.events.count('Q'),4)
        e.wires.add('Q')
        self.job=Batch(self.path,self.spec);self.job.bind(0)
        self.step(e)
        self.assertEqual(e.events.count('copy'),1)
        self.assertEqual(e.events.count('VALUE'),1)
        self.assertEqual(e.events.count('Q'),4)
        self.assertTrue(e.deleted)

    def test_ambiguous_transfer_never_deletes(self):
        e=Editor()
        e.wire_state=lambda op:(False,False)
        with self.assertRaisesRegex(Review,'不明确'):self.step(e)
        self.assertFalse(e.deleted)
        self.assertNotIn('VALUE',e.events)

    def test_uncertain_delete_cannot_replay(self):
        e=Editor()
        def uncertain():
            e.events.append('delete')
            raise Review('未确认')
        e.delete_old=uncertain
        with self.assertRaises(Review):self.step(e)
        self.job=Batch(self.path,self.spec);self.job.bind(0)
        with self.assertRaises(Review):self.step(e)
        self.assertEqual(e.events.count('delete'),1)
        self.assertFalse(self.job.data.get('done'))

    def test_comment_or_sim_mismatch_blocks_delete(self):
        e=Editor()
        with patch.object(e,'check_fields',side_effect=Review('Comment 不可写')):
            with self.assertRaisesRegex(Review,'Comment'):self.step(e)
        self.assertFalse(e.deleted)
        e.comment='不一致的模板注释'
        with self.assertRaisesRegex(Review,'Comment'):self.step(e)
        self.assertFalse(e.deleted)
        e.constant=lambda op,write=False:'0'
        with self.assertRaisesRegex(Review,'回读'):self.step(e)
        self.assertFalse(e.deleted)

    def test_modes_and_duplicate_boundaries(self):
        for extra in [dict(mode='single'),dict(items=self.req['items']*2),dict(items=[dict(chart='00Template',io='DI',block='X')]),
                      dict(items=[dict(chart='Loop',io='AI',block='X')]),dict(cpu=''),dict(mode='missing')]:
            with self.assertRaises(ValueError):normalize(dict(self.req,**extra),self.opts)
        self.assertEqual(len(normalize(dict(self.req,items=self.req['items'][:1],mode='single'),self.opts)['items']),1)

    def test_automatic_batch(self):
        self.spec['mode']='auto'
        e=Editor();self.job.execute(e,0)
        self.assertEqual(self.job.state,'complete')
        self.assertEqual(e.events.count('delete'),5)

    def test_pause_after_first_and_cancel(self):
        e=Editor()
        t=threading.Thread(target=self.job.execute,args=(e,0),daemon=True);t.start()
        for _ in range(300):
            if self.job.state=='paused':break
            time.sleep(.01)
        self.assertEqual(self.job.state,'paused')
        self.assertEqual(self.job.completed,1)
        self.job.control('stop');t.join(2)
        self.assertFalse(t.is_alive())
        self.assertEqual(e.events.count('stage'),1)
        self.assertEqual(summary(self.path,True)['start'],1)
        self.assertEqual(self.job.state,'stopped')

    def test_manual_start_keeps_review_items(self):
        self.job.save('需复核')
        self.spec['mode']='auto'
        self.job.execute(Editor(),2)
        self.assertEqual(self.job.completed,3)
        self.assertEqual([r['status'] for r in summary(self.path,True)['items']],['待复核','未开始']+['已完成']*3)

    def test_settings_legacy_and_comments(self):
        config=settings.defaults()
        old=config['tools']['block']
        del old['runMode']
        for k in ['QLAST','Q_LAST']:del old['targets']['DI'][k]
        del old['targets']['DO']['QMOD_ERR']
        old['targets']['DI']['QSUBS']=''
        restored=settings.validate(config)['tools']['block']
        self.assertEqual(restored['targets']['DI']['QSUBS'],'OosAct')
        for comment in ('','  ',' Digital Input '):
            self.assertEqual(comment_for('DI',comment,'tpl',restored),'tpl')
        self.assertEqual(comment_for('DO','Digital Output 001','tpl',restored),'Digital Output 001')
        restored['commentDO']=''
        with self.assertRaises(Review):comment_for('DO','xx','tpl',restored)
        with self.assertRaises(Review):comment_for('DO',None,'tpl',restored)

    def test_ticket_settings_and_protection(self):
        store=settings.Store(self.path)
        manager=Manager(store)
        with self.assertRaises(ValueError):manager.dispatch(dict(action='start',confirmed=True))
        with self.assertRaises(ValueError):manager.dispatch(dict(self.req,action='prepare',demo=True))
        with patch('modules.desktop.preflight',return_value=dict(title='fixture')):
            p=manager.dispatch(dict(self.req,action='prepare'))
        store.save(store.snapshot())
        with self.assertRaisesRegex(ValueError,'过期'):
            manager.dispatch(dict(action='start',ticket=p['ticket'],confirmed=True))
        with self.assertRaises(ValueError):
            manager.dispatch(dict(action='report',id='../batch.json'))

    def test_live_binding(self):
        a='CH_DI\tFC277\tArea\\Chart\tI1'
        b='CH_DO\tFC278\tArea\\Chart\tO1'
        table=dict(headers=['Block type','S7 name','Chart','Block'],count=2,rows=[b,a])
        self.assertEqual(desktop.table_index(table,'block')[('Area\\Chart','I1','CH_DI')],a)
        table['rows']=[a,a]
        self.assertIsNone(desktop.table_index(table,'block')[('Area\\Chart','I1','CH_DI')])
        self.assertTrue(desktop.path_matches('Chart -- Project\\Area','Area\\Chart'))
        self.assertFalse(desktop.path_matches('Chart1 -- Project\\Area','Area\\Chart'))
        self.assertFalse(desktop.context(self.spec,'Project2\\AS02'))
        self.assertFalse(same_slot([[1,1]],[[1,0]]))

    def test_layout_schedule(self):
        cell=[0,0,440,296]
        blocks=[dict(kind='selected',footprint=[5,50,76,100]),dict(kind='normal',footprint=[32,50,123,110])]
        for b in blocks:b['body']=b['footprint'][:]
        targets,_,_=planner.plan_sheet_global_layout(blocks,cell,{},must_move_indices={0})
        self.assertIsNotNone(targets)
        self.assertEqual(planner.intersection(targets[0],targets[1]),0)
        self.assertTrue(planner.schedule_safe_moves(blocks,targets,cell))

if __name__=='__main__':
    unittest.main()
