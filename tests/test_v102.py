"""No desktop input. Regression fixtures, captured failure evidence, and transactional USB updates."""
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch,Mock
from zipfile import ZipFile, ZIP_DEFLATED
import json
import numpy as np
from PIL import Image
from modules import diagnostics,row_vision as rv,taskfile,settings,upgrade,search
from modules.batches import Batch
from modules.operations import Review

ROOT=Path(__file__).resolve().parents[2]
SAMPLE=ROOT/'pictue'
NAME='20261219-194321-1234abcd'

def fixture(name='Q100_1'):
    data=taskfile.read('test.csv',(SAMPLE/'refrence data.csv').read_bytes())
    matches=[r for r in data['matrix'] if r[3]==name]
    assert len(matches)==1
    r=matches[0]
    return dict(io=r[0][3:],s7=r[1],chart=r[2],block=r[3],comment=r[4])

def incident(root,frame,task,probe=True):
    folder=root/('diagnostics' if probe else 'runs')/NAME
    folder.mkdir(parents=True,exist_ok=True)
    opts=settings.defaults()['tools']['block']
    opts['learned']={'private':'sample-not-for-export'}
    spec=dict(project='AS02_test',cpu='AS02',tool='block',mode='test' if probe else 'first',
              opts=opts,items=[task,dict(task,block='OTHER_DO_NOT_EXPORT')])
    if probe:
        spec['probe']='row'
    job=Batch(folder,spec)
    view={}
    class Fixture:
        def test_only(self,kind,item):
            job.step('核对高亮行')
            search.selected_line(123,item,view)
            raise AssertionError('Expected mismatch did not occur')
        def incident_view(self):
            return view
        def release(self):
            pass
    box=[0,0,frame.width,frame.height]
    dev=Fixture()
    with patch('modules.search.w.U') as u,patch('modules.search.w.rect',return_value=box),\
         patch('modules.search.w.bridge',return_value={'selected':[]}),\
         patch('modules.search.w.window_info',return_value={'rectangle':box,'dpi':120}),\
         patch('PIL.ImageGrab.grab',return_value=frame):
        u.GetForegroundWindow.return_value=123
        if probe:
            job.execute(dev,0)
        else:
            job.bind(0)
            try:dev.test_only('row',task)
            except Review as ex:job.record_failure(dev,ex)
    return job

class Borders(TestCase):
    def test_field_and_window_borders(self):
        for key,name in [('10','IE96_1'),('22','Q100_1')]:
            rgb=np.array(Image.open(SAMPLE/(key+'.PNG')).convert('RGB'))
            item=fixture(name)
            for border in (0,4,8,10,12):
                with self.subTest(frame=key,border=border):
                    a=np.pad(rgb,((border,0),(border,border),(0,0)),constant_values=0)
                    trace={}
                    x,y=rv.verify(a,item,trace)
                    self.assertEqual(y,(847 if key=='10' else 913)+border)
                    self.assertTrue(border<x<trace['columns'][1])
                    self.assertGreaterEqual(trace['textLeft'],border+4)
                    self.assertGreater(trace['font']['minimum'],.85)
                    self.assertTrue(min(trace['cellScores'].values())>=.98)
                    for change in (dict(block=name+'0'),dict(block=name[:-1]+'2'),
                                   dict(chart=item['chart'][:-1]+'8'),dict(comment='Digital Output'),dict(io='AI')):
                        with self.assertRaises(Review):rv.verify(a,dict(item,**change))
    def test_extra_border_and_bad_header_still_fails(self):
        a=np.pad(np.array(Image.open(SAMPLE/'22.PNG').convert('RGB')),((8,0),(8,8),(0,0)))
        a[94:112,15:115]=240
        trace={}
        with self.assertRaisesRegex(Review,'表头'):
            rv.verify(a,fixture(),trace)
        self.assertLess(trace['font']['headerScores']['Block type'],.85)
    def test_full_image_not_persisted_on_success(self):
        with TemporaryDirectory() as tmp:
            self.assertFalse(diagnostics.history(Path(tmp)))

class Evidence(TestCase):
    def setUp(self):
        temp=TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)
        self.image=Image.open(SAMPLE/'22.PNG').convert('RGB')
    def test_export_reproduces_fault_and_stays_scoped(self):
        for probe in (True,False):
            job=incident(self.root,self.image,fixture('Q100_0'),probe)
            if probe:self.assertEqual(job.state,'failed')
            self.assertFalse(job.incident_error,job.incident_error)
            blob=diagnostics.read(self.root,job.incident)
            with ZipFile(BytesIO(blob)) as z:
                self.assertIsNone(z.testzip())
                self.assertTrue({'checks.json','window.png','header.png','highlight.png','annotated.png',
                                 'task.json','events.json','summary.json','window.json'}<=set(z.namelist()))
                self.assertEqual(Image.open(BytesIO(z.read('window.png'))).tobytes(),self.image.tobytes())
                task=json.loads(z.read('task.json'))
                self.assertNotIn('learned',task['options'])
                self.assertNotIn(b'OTHER_DO_NOT_EXPORT',z.read('task.json'))
                self.assertEqual(json.loads(z.read('window.json'))['dpi'],120)
                self.assertLess(json.loads(z.read('checks.json'))['cellScores']['Chart'],.98)
                with self.assertRaises(Review):rv.verify(np.asarray(self.image),task['item'])
        self.assertEqual(len(diagnostics.history(self.root)),2)
    def test_no_row_retains_original(self):
        job=incident(self.root,Image.new('RGB',self.image.size,'white'),fixture())
        with ZipFile(BytesIO(diagnostics.read(self.root,job.incident))) as z:
            self.assertIn('window.png',z.namelist())
            self.assertIn('window-top.png',z.namelist())
            self.assertIn('高亮行',json.loads(z.read('summary.json'))['reason'])
    def test_no_foreground_metadata_only(self):
        job=incident(self.root,self.image,fixture('Q100_0'))
        dev=Mock()
        dev.incident_view.return_value={}
        job.record_failure(dev,Review('失焦'))
        with ZipFile(BytesIO(diagnostics.read(self.root,job.incident))) as z:
            self.assertNotIn('window.png',z.namelist())
            self.assertFalse(json.loads(z.read('summary.json'))['hasImage'])
    def test_cannot_export_unrelated_files(self):
        for name in ('../../settings.json',str(self.root),'runs/'+NAME+'/batch.json','diagnostics/x.zip'):
            with self.assertRaises(ValueError):diagnostics.read(self.root,name)
    def test_diagnostic_failure_preserves_processing_error(self):
        with patch('modules.diagnostics.save',side_effect=OSError('disk full')):
            job=incident(self.root,self.image,fixture('Q100_0'))
            self.assertIn('disk full',job.incident_error)
            self.assertIn('Chart',job.message)
            self.assertIsNone(job.incident)

def fake_package(root,old='1.0.1',new='1.0.2',extra=None,corrupt=False):
    before={}
    for name in upgrade.REQUIRED:
        p=root/name
        if not p.exists():
            p.parent.mkdir(parents=True,exist_ok=True)
            p.write_bytes(("VERSION = '"+old+"'\n" if name=='modules/settings.py' else name).encode())
        before[name]=upgrade.digest(p.read_bytes())
    files={'modules/settings.py':("VERSION = '"+new+"'\n").encode(),'web/added.js':b'example'}
    files.update(extra or {})
    after=dict(before,**{k:upgrade.digest(v) for k,v in files.items()})
    m=dict(format=upgrade.FORMAT,base=old,target=new,before=before,after=after)
    buf=BytesIO()
    with ZipFile(buf,'w',ZIP_DEFLATED) as z:
        z.writestr('manifest.json',json.dumps(m))
        for k,v in files.items():z.writestr('files/'+k,v if not corrupt else b'damaged')
    return buf.getvalue()

class Updates(TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)/'旧版 offline'
        self.raw=fake_package(self.root)
        self.target=self.root.parent/'PCS7_Upgrade_Toolkit_v1.0.2'
    def apply(self,data=None):
        data=data or self.raw
        return upgrade.install(self.root,data,upgrade.digest(data))
    def test_new_directory_and_retention(self):
        settings_file=self.root/'userdata/settings.json'
        settings_file.parent.mkdir()
        settings_file.write_text('{"regions": {"test":"原标定"}}',encoding='utf8')
        (settings_file.parent/'other.csv').write_bytes(b'private')
        self.assertEqual(upgrade.preview(self.root,self.raw)['count'],2)
        self.apply()
        self.assertEqual((self.target/'userdata/settings.json').read_bytes(),settings_file.read_bytes())
        self.assertFalse((self.target/'userdata/other.csv').exists())
        self.assertFalse((self.root/'web/added.js').exists())
        with self.assertRaisesRegex(ValueError,'同名'):self.apply()
    def test_hash_mismatch_and_wrong_base(self):
        with self.assertRaises(ValueError):upgrade.install(self.root,self.raw,'not confirmed')
        with self.assertRaises(ValueError):self.apply(fake_package(self.root,corrupt=True))
        with self.assertRaises(ValueError):self.apply(fake_package(self.root,old='1.0.0'))
        with self.assertRaises(ValueError):self.apply(fake_package(self.root,new='1.0.0'))
        (self.root/'server.py').write_bytes(b'local changes')
        with self.assertRaisesRegex(ValueError,'已变化'):self.apply()
        self.assertFalse(self.target.exists())
    def test_forbidden_paths(self):
        for key in ('../outside','userdata/settings.json','modules/../server.py','web/C:/bad',
                    'modules/b.py:malicious','runtime/new.dll','web/AUX.js','web/dir\\bad','/abs'):
            with self.assertRaises(ValueError):self.apply(fake_package(self.root,extra={key:b'x'}))
        self.assertFalse(self.target.exists())
    def test_failed_publish_keeps_original(self):
        with patch('pathlib.Path.rename',side_effect=OSError('test')):
            with self.assertRaises(OSError):self.apply()
        self.assertTrue((self.root/'server.py').exists())
        self.assertFalse(self.target.exists())
        self.assertEqual(list(self.root.parent.glob('.pcs7-stage-*')),[])
