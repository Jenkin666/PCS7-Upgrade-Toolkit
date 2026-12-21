"""Verify the shipping ZIP from a new independent folder without engineering access."""
from pathlib import Path
import json
import hashlib
import time
from tempfile import TemporaryDirectory
from zipfile import ZipFile
import subprocess
import statistics
from playwright.sync_api import sync_playwright

ROOT=Path(__file__).resolve().parents[1]
archive=ROOT.with_name(ROOT.name+'_win64.zip')
with TemporaryDirectory() as tmp, ZipFile(archive) as z:
    assert z.testzip() is None
    assert not any(n.lower().endswith(('.csv','.xlsx')) or '/diagnostics/' in n for n in z.namelist())
    names=z.namelist()
    assert len(names)==len(set(names))
    for n in names:
        p=Path(n)
        assert p.parts[0]==ROOT.name and '..' not in p.parts and not p.is_absolute()
        assert not {'userdata','build','tests','pictue','__pycache__'}.intersection(p.parts)
        assert p.name not in ['di.png','do.png','layout.png','CfcReader.exe']
        assert (ROOT.parent/p).read_bytes()==z.read(n)
    size=sum(i.file_size for i in z.infolist())
    z.extractall(tmp)
    app=Path(tmp)/ROOT.name
    print('ZIP',len(names),archive.stat().st_size,size,hashlib.sha256(archive.read_bytes()).hexdigest())
    subprocess.run([str(app/'runtime/python.exe'),'-B','-X','utf8','-c',
                    "from modules import row_vision, reference; assert row_vision.render('Block','Tahoma',17,False).size"],cwd=app,check=True)
    start=time.perf_counter()
    subprocess.run([str(app/'PCS7_Upgrade.exe'),'--self-test'],cwd=tmp,timeout=45,check=True)
    print('EXE self-test time',round(time.perf_counter()-start,3))
    with sync_playwright() as engine:
        browser=engine.chromium.launch(headless=True)
        times=[]
        preview=[]
        for i in range(3):
            page=browser.new_page(viewport={'width':1440,'height':900})
            t=time.perf_counter()
            proc=subprocess.Popen([str(app/'runtime/python.exe'),'-B','-X','utf8','server.py','--headless'],
                                  stdout=subprocess.PIPE,text=True,cwd=app,creationflags=subprocess.CREATE_NO_WINDOW)
            try:
                url=proc.stdout.readline().strip()
                page.goto(url)
                page.locator('[data-cmd=liveBegin]').wait_for()
                times.append(round(time.perf_counter()-t,3))
                t=time.perf_counter()
                page.locator('[data-cmd=pins]').first.click()
                page.locator('.task').first.wait_for()
                preview.append(round(time.perf_counter()-t,3))
                assert page.locator('.task').count()==2
                assert 'OosAct' in page.locator('.map').inner_text()
                if i==0:
                    page.locator('[data-cmd=list]').first.click()
                    with page.expect_file_chooser() as fc:
                        page.locator('[data-cmd=importList]').click()
                    fc.value.set_files(ROOT.parent/'pictue'/'refrence data.csv')
                    page.locator('#queue .metric').first.wait_for()
                    assert page.locator('#queue .metric strong').all_text_contents()==['3946','213','180','11']
                page.locator('#closeApp').click()
                page.locator('[data-cmd=quit]').click()
                assert proc.wait(timeout=5)==0
            finally:
                if proc.poll() is None:
                    proc.terminate()
                    proc.wait()
                page.close()
        print('time to first ready control',times,'preview',preview)
        browser.close()
