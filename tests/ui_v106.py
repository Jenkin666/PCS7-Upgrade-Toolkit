"""Exercise the real calibration API. The only desktop request is intercepted before launch."""
from tempfile import TemporaryDirectory
from zipfile import ZipFile
from playwright.sync_api import sync_playwright,expect
from ui_settings import APP,instance,click,ready
import sys
sys.path.insert(0,str(APP))
from field_fixture import field_archive

with sync_playwright() as engine, TemporaryDirectory() as tmp:
    browser=engine.chromium.launch(headless=True)
    with instance(browser,tmp) as p:
        click(p,'calibrate')
        expect(p.locator('#calStatus')).to_contain_text('旧块实测')
        with ZipFile(field_archive()) as z:
            with p.expect_file_chooser() as f:click(p,'calFile')
            f.value.set_files(dict(name='window.png',mimeType='image/png',buffer=z.read('window.png')))
        expect(p.locator('#calStatus')).to_contain_text('1569, 275')
        expect(p.locator('#calStatus')).to_contain_text('Pcs7DiIn')
        ready(p)
        p.locator('.calarea').screenshot(path=APP/'build'/'replay.png')
        with p.expect_file_chooser() as f:click(p,'calFile')
        f.value.set_files(APP.parent/'pictue'/'09_2.PNG')
        expect(p.locator('#calStatus')).to_contain_text('旧块预计')
        expect(p.locator('#calStatus')).to_contain_text('Pcs7DiOu')
        expect(p.locator('#calStatus')).to_contain_text('2.537')
        ready(p)
        p.locator('.calarea').screenshot(path=APP/'build'/'landing.png')
        for w in [1024,390,1400]:
            p.set_viewport_size({'width':w,'height':930})
            assert p.evaluate('document.documentElement.scrollWidth<=innerWidth')
        click(p,'execute')
        p.fill('#live-project','TEST')
        p.fill('#live-cpu','CPU1')
        p.fill('#live-chart','C1')
        p.fill('#live-block','B1')
        requests=[]
        def safe(route):
            req=route.request.post_data_json
            if req.get('module')!='execution' or req.get('action')=='status':return route.continue_()
            requests.append(req)
            if req.get('action')=='prepare':
                return route.fulfill(json=dict(project='TEST',cpu='CPU1',count=1,mode=req['mode'],first='C1 / B1',
                                               window='CFC - C1',ticket='local-test'))
            return route.abort()
        p.route('**/api/run',safe)
        click(p,'trialStage')
        expect(p.locator('#modalTitle')).to_contain_text('确认开始试拖')
        expect(p.locator('#modalBody')).to_contain_text('真实移动一个旧块')
        expect(p.locator('[data-cmd=confirmLive]')).to_be_disabled()
        p.locator('#dialog').screenshot(path=APP/'build'/'trial.png')
        click(p,'cancelLive')
        assert len(requests)==1 and requests[0]['mode']=='stage'
        click(p,'liveBegin')
        expect(p.locator('#modalTitle')).to_contain_text('确认开始替换')
        click(p,'cancelLive')
        assert len(requests)==2 and requests[-1]['mode']=='first'
        p.unroute('**/api/run',safe)
        print('Field preview, second zoom, trial/normal confirmation and layouts OK')
    browser.close()
