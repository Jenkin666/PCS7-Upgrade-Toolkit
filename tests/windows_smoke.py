"""Exercise our own invisible/off-screen fixtures only. No mouse, keyboard or PLC actions."""
import subprocess
import time
from modules import windows as w
from modules.batches import Batch
from pathlib import Path
from tempfile import TemporaryDirectory

def test():
    proc=subprocess.Popen(['build/ListFixture.exe'],creationflags=subprocess.CREATE_NO_WINDOW)
    try:
        w.dpi()
        h=None
        for _ in range(70):
            h=next((k for k in w.windows() if w.pid(k)==proc.pid and w.title(k)=='CFC - ToolkitListFixture'),None)
            if h:break
            time.sleep(.05)
        assert h,'ListFixture not visible'
        time.sleep(.15)
        rows=w.bridge(h,'list')['lists']
        print(rows)
        assert len(rows)==1 and rows[0]['rows']==['CPU21\tPUMP01\t\tRUN\tCH_DI','CPU21\tPUMP02\tsample\tSTOP\tCH_DO']
        assert rows[0]['headers']==['CPU','Chart','Comment','Block','Type']
        selection=w.bridge(h,'selected')['selected']
        assert len(selection)==1,selection
        for row in selection:
            assert row['fields']==['CPU21','PUMP01','','RUN','CH_DI']
        print('UIA selected item count',len(selection),'offscreen',selection[0]['offscreen'])
        with TemporaryDirectory() as tmp:
            batch=Batch(Path(tmp),dict(tool='block',project='fixture',cpu='TEST',mode='single',
                          items=[dict(chart='C1',block='B1',io='DI')]))
            hint=w.Overlay(batch,h)
            try:
                hint.screen=[-8900,-8100,-7300,-7000]
                batch.state='countdown'
                batch.message='5 秒后核对窗口，请松开键鼠'
                batch.targetWindow='测试窗口'
                batch.foreground='测试工作台'
                hint.show(batch.status())
                batch.state='waiting'
                hint.show(batch.status())
                batch.state='running'
                batch.handover=None
                hint.show(batch.status())
                batch.state='paused'
                hint.show(batch.status())
                print('HUD acknowledged countdown, waiting, running and paused packets')
            finally:
                hint.close()
            assert hint.p.returncode==0
    finally:
        proc.wait(timeout=13)

if __name__=='__main__':
    test()
