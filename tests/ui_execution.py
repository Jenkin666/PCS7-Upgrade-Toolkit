"""Browser workflow using intercepted control responses; never starts desktop tasks."""
from ui_settings import instance,click,nav,ready,shot
from playwright.sync_api import expect,sync_playwright
from tempfile import TemporaryDirectory
import time

with sync_playwright() as engine,TemporaryDirectory() as tmp:
    browser=engine.chromium.launch(headless=True)
    with instance(browser,tmp) as p:
        start=time.perf_counter()
        expect(p.locator('[data-cmd=liveBegin]')).to_contain_text('开始替换')
        assert p.locator('[data-live=mode]:checked').input_value()=='first'
        p.select_option('#live-io','DO')
        click(p,'calibrate')
        expect(p.locator('#calStatus')).to_contain_text('CH_DO')
        click(p,'calBlue')
        expect(p.locator('#calStatus')).to_contain_text('CH_DO')
        click(p,'pins')
        expect(p.locator('.task')).to_have_count(1)
        expect(p.locator('.evidence').last).to_contain_text('Pcs7DiOu')
        shot(p,'do')
        p.select_option('[data-opt=io]','DI');ready(p)
        expect(p.locator('.evidence').last).to_contain_text('Pcs7DiIn')
        click(p,'params')
        expect(p.locator('[data-map=DI][data-pin=MODE]')).to_have_count(0)
        assert p.locator('[data-pin=QSUBS]').input_value()=='OosAct'
        click(p,'list')
        p.fill('#paste','Block type\tS7 name\tChart\tBlock\nCH_DI\tFC277\tArea\\C1\tB1\nCH_DO\tFC278\tArea\\C2\tB2')
        click(p,'useQueue')
        expect(p.locator('#content')).to_contain_text('已选 2 项')
        p.fill('#live-project','FIXTURE')
        p.fill('#live-cpu','CPU1')
        starts=[]
        def fake(route):
            data=route.request.post_data_json
            if data.get('module')!='execution':return route.continue_()
            if data['action']=='prepare':
                assert data['source']=='list' and len(data['items'])==2
                return route.fulfill(json={'ticket':'test','project':'FIXTURE','cpu':'CPU1','count':2,'first':'C1','window':'Fixture window','mode':'first'})
            if data['action']=='start':
                starts.append(data)
                return route.fulfill(json={'tool':'block','mode':'first','state':'paused','id':'fake','done':1,'total':2,'events':[]})
            if data['action']=='status':
                return route.fulfill(json={'active':bool(starts),'job':{'tool':'block','mode':'first','state':'paused','id':'fake','done':1,'total':2,'elapsed':8,'events':[],'message':'首块完成'} if starts else None})
            return route.fulfill(json={'ok':True})
        p.route('**/api/run',fake)
        click(p,'liveCheck');assert not starts
        click(p,'liveBegin')
        expect(p.locator('[data-cmd=confirmLive]')).to_be_disabled()
        shot(p,'confirm')
        p.check('#ack')
        click(p,'confirmLive')
        expect(p.locator('#liveProgress')).to_contain_text('首块完成')
        expect(p.locator('#liveProgress')).to_contain_text('首块确认后批量')
        expect(p.locator('[data-live=mode][value=auto]')).to_be_disabled()
        assert len(starts)==1 and starts[0]['confirmed']
        p.reload()
        expect(p.locator('#liveProgress')).to_contain_text('首块完成')
        expect(p.locator('[data-cmd=liveBegin]')).to_be_disabled()
        assert len(starts)==1
        p.unroute('**/api/run',fake)
        p.reload()
        expect(p.locator('[data-cmd=liveBegin]')).to_be_enabled()
        nav(p,'layout')
        expect(p.locator('[data-cmd=liveBegin]')).to_contain_text('开始检测')
        p.locator('[data-live=mode][value=repair]').check()
        expect(p.locator('[data-cmd=liveBegin]')).to_contain_text('开始修复')
        for w in (1024,390):
            p.set_viewport_size({'width':w,'height':850})
            assert p.evaluate('document.documentElement.scrollWidth<=innerWidth')
        print('Execution browser workflow passed',round(time.perf_counter()-start,2))
    browser.close()
