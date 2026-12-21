"""Install the actual USB kit into an isolated extracted v1.0.11, including saved calibration."""
from pathlib import Path
import json
import subprocess
from tempfile import TemporaryDirectory
from zipfile import ZipFile
from hashlib import sha256

ROOT=Path(__file__).resolve().parents[1]
OLD='PCS7_Upgrade_Toolkit_v1.0.11'
KIT='PCS7_Patch_v1.0.11_to_v1.0.12_win64.zip'

def exe(path,*args,success=True):
    cmd=[str(path),*map(str,args)]
    proc=subprocess.run(cmd,timeout=80,capture_output=True,creationflags=subprocess.CREATE_NO_WINDOW)
    if bool(proc.returncode)==success:
        raise AssertionError((path,proc.returncode,proc.stderr.decode('utf8','replace'),proc.stdout.decode('utf8','replace')))
    return proc.stdout

def compare(root):
    with ZipFile(ROOT.parent/(root.name+'_win64.zip')) as z:
        assert {k.relative_to(root.parent).as_posix() for k in root.rglob('*') if k.is_file() and 'userdata' not in k.parts}==set(z.namelist())
        for path in z.namelist():
            assert (root.parent/path).read_bytes()==z.read(path),path
        return len(z.namelist())

with TemporaryDirectory() as tmp:
    folder=Path(tmp)/'工程站 测试'
    old=folder/OLD
    new=folder/ROOT.name
    kit=Path(tmp)/'U 盘 升级包'
    with ZipFile(ROOT.parent/(OLD+'_win64.zip')) as z:
        z.extractall(folder)
    with ZipFile(ROOT.parent/KIT) as z:
        assert z.testzip() is None
        z.extractall(kit)
        assert sorted(z.namelist())==['PCS7_Update.exe','update.zip','升级说明.txt']
    # Simulate a user who saved tool switches, a region, an extra preference,
    # a last project and local execution history. Nothing is read from real userdata.
    (old/'userdata').mkdir()
    subprocess.run([str(old/'runtime/python.exe'),'-B','-X','utf8','-c',"""
from modules import settings
from pathlib import Path
store=settings.Store(Path('userdata'))
s=store.snapshot()
s['config']['enabled']['sync']=False
s['config']['tools']['block']['regions']={'1920x1200':{'source':[1420,110,1800,550]}}
s['config']['tools']['block']['startDelay']=9
s['config']['tools']['block']['oldX']=70
s['config']['tools']['block']['dragMs']=850
# 1.0.11 already has a separately saved return duration and HUD position.
s['config']['tools']['block']['returnDragMs']=950
s['config']['tools']['block']['hudPosition']='TC'
store.save(s)
"""],cwd=old,check=True)
    (old/'userdata/last-project.json').write_text('{"project":"临时测试","cpu":"TEST"}',encoding='utf8')
    (old/'userdata/runs').mkdir()
    (old/'userdata/runs/trace.txt').write_text('private',encoding='utf8')
    helper=kit/'PCS7_Update.exe'
    archive=kit/'update.zip'
    payload=archive.read_bytes()
    archive.write_bytes(payload[:-4])
    exe(helper,'--install',old,success=False)
    assert not new.exists()
    archive.write_bytes(payload)
    exe(helper,'--install',old)
    assert new.is_dir()
    for name in ['settings.json','last-project.json']:
        assert (old/'userdata'/name).read_bytes()==(new/'userdata'/name).read_bytes()
    assert not (new/'userdata/runs').exists()
    assert (old/'userdata/runs/trace.txt').read_text(encoding='utf8')=='private'
    exe(helper,'--install',old,success=False)
    assert not list(folder.glob('.pcs7-stage-*'))
    n=compare(new)
    m=compare(old)
    subprocess.run([str(new/'runtime/python.exe'),'-B','-X','utf8','-c',"""
from modules import settings
from pathlib import Path
s=settings.Store(Path('userdata')).snapshot()
assert s['version']=='1.0.12' and not s['config']['enabled']['sync']
assert s['config']['tools']['block']['startDelay']==9
assert s['config']['tools']['block']['oldX']==70
assert s['config']['tools']['block']['hudTransparency']==50
assert s['config']['tools']['layout']['hudTransparency']==50
assert s['config']['tools']['block']['dragMs']==850
assert s['config']['tools']['block']['returnDragMs']==950
assert s['config']['tools']['block']['hudPosition']=='TC'
assert s['config']['tools']['block']['returnSwitchMs']==1500
assert s['config']['tools']['block']['regions']['1920x1200']['source']==[1420,110,1800,550]
assert s['lastProject']['cpu']=='TEST'
"""],cwd=new,check=True)
    exe(new/'PCS7_Upgrade.exe','--self-test')
    print('USB OK',m,'old files unchanged;',n,'installed files exactly match full ZIP. Retention, corrupt ZIP and collision passed.')
