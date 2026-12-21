"""Use the original export through the production HTTP service. Desktop starts are intercepted."""
from ui_settings import instance,click,nav,ready,shot,APP
from playwright.sync_api import sync_playwright,expect
from tempfile import TemporaryDirectory
from time import perf_counter
with sync_playwright() as engine,TemporaryDirectory() as tmp:
    browser=engine.chromium.launch(headless=True)
    with instance(browser,tmp) as page:
        sent=[]
        def guard(route):
            data=route.request.post_data_json
            if data.get('module')!='execution' or data['action']=='status':
                return route.continue_()
            sent.append(data)
            if data['action']=='inspect':
                return route.fulfill(json=dict(context=dict(project='AS02_test',cpu='AS02'),editors=['CFC - 00Template'],
                       references=['Display Chart Reference Data - [PreDryer (Block Types) -- AS02_test\\AS02\\CPU 410-5H]'],
                       templates=['00Template -- AS02_test\\AS02\\CPU 410-5H'],charts=[],warning='',selection=None))
            if data['action']=='test':
                return route.fulfill(json={'tool':'block','probe':data['probe'],'state':'running','events':[],'id':'probe'})
            if data['action']=='prepare':
                return route.fulfill(json={'count':len(data['items']),'mode':'first','ticket':'unused'})
            raise AssertionError('No task may start')
        page.route('**/api/run',guard)
        assert page.input_value('#live-project')==page.input_value('#live-cpu')==''
        expect(page.locator('#live-project')).to_have_attribute('placeholder','例如 AS02_test')
        click(page,'readProject')
        assert page.input_value('#live-project')=='AS02_test' and page.input_value('#live-cpu')=='AS02'
        with page.expect_file_chooser() as chooser:
            click(page,'probeCSV')
        start=perf_counter()
        chooser.value.set_files(APP.parent/'pictue'/'refrence data.csv')
        expect(page.locator('#queue')).to_contain_text('393 个可选')
        ready(page)
        print('Import (s)',round(perf_counter()-start,3))
        assert page.locator('#queue .metric strong').all_text_contents()==['3946','213','180','11']
        assert page.locator('#queue th').all_text_contents()[2:7]==['Block type','S7 name','Chart','Block','Block comment']
        shot(page,'csv')
        assert page.locator('#queue input[data-include]').count()==50
        click(page,'none')
        expect(page.locator('#rangeView')).to_contain_text('已选 0 条')
        click(page,'invert')
        expect(page.locator('#rangeView')).to_contain_text('已选 393 条')
        click(page,'useQueue')
        click(page,'liveCheck')
        assert len(sent[-1]['items'])==393
        assert not any(i['chart'].startswith('00Template') for i in sent[-1]['items'])
        assert sum(i['comment'] not in ('Digital Input','Digital Output') for i in sent[-1]['items'])==11
        click(page,'list')
        page.select_option('#taskType','AI')
        assert page.locator('#queue input[data-include]:disabled').count()==48
        page.select_option('#taskType','all')
        page.fill('#taskFind','I97_1')
        expect(page.locator('#queue')).to_contain_text('模板 · 排除')
        page.select_option('#taskType','ready')
        page.fill('#taskFind','Knock-off DS')
        expect(page.locator('#rangeView')).to_contain_text('Q100_1')
        click(page,'useQueue')
        click(page,'liveCheck')
        assert sent[-1]['items']==[dict(cpu='',chart=r'Pre Dryer Section\Pre Dryer Group 8-9\\P03H39_MC75',
             block='Q100_1',io='DO',row=948,comment='Knock-off DS',s7='FC278')]
        page.locator('[data-probe=find]').click()
        ready(page)
        assert sent[-1]['probe']=='find' and sent[-1]['items'][0]['block']=='Q100_1'
        click(page,'list')
        page.fill('#taskFind','')
        page.select_option('#taskType','DO')
        click(page,'first')
        expect(page.locator('#rangeView')).to_contain_text('已选 5 条')
        for width in (1000,390):
            page.set_viewport_size({'width':width,'height':850})
            assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
        page.unroute('**/api/run',guard)
        print('CSV UI OK')
    browser.close()
