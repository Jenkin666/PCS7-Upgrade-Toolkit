"""v1.0.2 end-to-end checks with isolated user settings and two server runs."""
import json
from pathlib import Path
import subprocess
import tempfile
from contextlib import contextmanager
from playwright.sync_api import sync_playwright,expect

APP=Path(__file__).resolve().parents[1]

@contextmanager
def instance(browser,folder):
    proc=subprocess.Popen([str(APP/'runtime/python.exe'),'-X','utf8','-B','server.py','--headless',
                          '--settings-dir',str(folder)],stdout=subprocess.PIPE,text=True,cwd=APP,
                          creationflags=subprocess.CREATE_NO_WINDOW)
    page=browser.new_page(viewport={'width':1400,'height':940})
    page.set_default_timeout(7000)
    issues=[]
    page.on('pageerror',lambda e:issues.append(e.stack))
    page.on('console',lambda m:issues.append(m.text) if m.type=='error' and 'Failed to load resource' not in m.text else None)
    try:
        page.goto(proc.stdout.readline().strip())
        page.wait_for_selector('#tools button, .tool-settings')
        ready(page)
        yield page
        page.locator('#closeApp').click()
        page.locator('[data-cmd=quit]').click()
        expect(page.locator('body')).to_contain_text('工作台已退出')
        assert proc.wait(timeout=5)==0
        assert not issues, issues
    except Exception:
        print('Browser exceptions',issues)
        print('Visible text',page.locator('body').inner_text()[:500])
        raise
    finally:
        page.close()
        if proc.poll() is None:
            proc.terminate()
            proc.wait()

def ready(page):
    page.wait_for_selector('body:not(.busy)')
    if page.locator('#notice').is_visible():
        raise AssertionError(page.locator('#notice').inner_text())

def click(page,cmd):
    page.locator('[data-cmd="'+cmd+'"]').first.click()
    ready(page)

def nav(page,name):
    page.locator('[data-key="'+name+'"]').click()
    ready(page)

def shot(page,name):
    page.screenshot(path=APP/'build'/(name+'.png'),full_page=True)

def run():
    with sync_playwright() as engine,tempfile.TemporaryDirectory() as tmp:
        browser=engine.chromium.launch(headless=True)
        settings=Path(tmp)/'settings.json'
        with instance(browser,tmp) as p:
            click(p,'pins')
            expect(p.locator('.task')).to_have_count(2)
            nav(p,'settings')
            shot(p,'settings')
            p.locator('[data-enable=layout]').uncheck()
            click(p,'commit')
            expect(p.locator('[data-key=layout]')).to_have_count(0)
            cfg=json.loads(settings.read_text(encoding='utf8'))
            assert not cfg['enabled']['layout']
            for key in ['block','tag','sync']:
                p.locator('[data-enable='+key+']').uncheck()
            click(p,'commit')
            expect(p.locator('#tools button')).to_have_count(0)
            p.reload()
            expect(p.locator('.tool-setting')).to_have_count(4)
            ready(p)
            click(p,'resetParams')
            click(p,'commit')
            expect(p.locator('#tools button')).to_have_count(4)
            nav(p,'block')
            click(p,'params')
            p.locator('details summary').filter(has_text='管脚与连线').click()
            shot(p,'preferences')
            p.locator('#p-wireMin').fill('31')
            p.locator('#p-template').fill('01Template')
            p.locator('details summary').last.click()
            p.locator('input[data-map=DI][data-pin=QSUBS]').fill('UnknownPin')
            click(p,'commit')
            click(p,'pins')
            p.locator('.task').first.click()
            expect(p.locator('.map')).to_contain_text('UnknownPin')
            expect(p.locator('.note.warn')).to_contain_text('目标管脚缺失')
            click(p,'params')
            click(p,'resetParams')
            click(p,'commit')
            click(p,'calibrate')
            expect(p.locator('#calStatus')).to_contain_text('CH_DI')
            click(p,'propose')
            ready(p)
            expect(p.locator('#zoneLabels')).not_to_contain_text('全图')
            shot(p,'calibration')
            # Draw a manual box in scaled canvas coordinates, including the full blue block.
            p.locator('#scene').scroll_into_view_if_needed()
            box=p.locator('#scene').bounding_box()
            p.mouse.move(box['x']+box['width']*1490/1920,box['y']+box['height']*205/1200)
            p.mouse.down()
            p.mouse.move(box['x']+box['width']*1800/1920,box['y']+box['height']*470/1200)
            p.mouse.up()
            expect(p.locator('#calStatus')).to_contain_text('范围已调整')
            click(p,'calTest')
            p.locator('#trainer summary').click()
            expect(p.locator('[data-sample]')).to_have_count(8)
            click(p,'learn')
            click(p,'commit')
            cfg=json.loads(settings.read_text(encoding='utf8'))
            assert set(cfg['tools']['block']['regions']['1920x1200'])=={'source','target'}
            assert len(cfg['tools']['block']['learned']['DI']['pins'])==8
            click(p,'pins')
            p.locator('.task').first.click()
            expect(p.locator('.verify-strip')).to_contain_text('已定位 5')
            shot(p,'targets')
            click(p,'newShot')
            expect(p.locator('#modalTitle')).to_contain_text('新块标记')
            p.locator('#dismiss').click()
            click(p,'list')
            def fixture(route):
                data=route.request.post_data_json
                if data.get('module')=='desktop':
                    route.fulfill(json={'windows':[{'title':'CFC','charts':['00Template','PUMP01']}],
                                        'lists':[{'title':'Fixture', 'headers':['CPU','Chart','Comment','Block','Type'],
                                                  'count':2,'rows':['CPU21\tPUMP01\t\tRUN\tCH_DI','CPU21\tPUMP02\tsample\tSTOP\tCH_DO']}],
                                        'warnings':[]})
                else:
                    route.continue_()
            p.route('**/api/run',fixture)
            click(p,'probe')
            expect(p.locator('#queue tbody tr')).to_have_count(2)
            expect(p.locator('#blockCol')).to_have_value('4')
            expect(p.locator('#queue')).to_contain_text('RUN')
            p.unroute('**/api/run',fixture)
            click(p,'sampleList')
            expect(p.locator('#queue tbody tr')).to_have_count(6)
            p.select_option('#taskType','DO')
            expect(p.locator('#queue tbody tr')).to_have_count(2)
            p.locator('#queue input[type=checkbox]').first.uncheck()
            expect(p.locator('#queue')).to_contain_text('已选 1 条')
            p.fill('#paste','块名\t类型\t回路\nDI_RUN\tCH_DI\tPUMP_101')
            expect(p.locator('#queue')).to_contain_text('PUMP_101')
            expect(p.locator('#cpuCol')).to_have_value('0')
            with p.expect_file_chooser() as fc:
                click(p,'importList')
            fc.value.set_files({'name':'test.csv','mimeType':'text/csv','buffer':b'Chart,CPU,Block,Type\nA,CPU01,B,DI'})
            expect(p.locator('#queue')).to_contain_text('CPU01')
            ready(p)
            click(p,'sampleList')
            shot(p,'tasks')
            for k,key,value in [('tag','prefix','++'),('layout','minW','45'),('sync','start','2')]:
                nav(p,k)
                click(p,'params')
                p.fill('#p-'+key,value)
                click(p,'commit')
                click(p,'pins')
                if k=='tag':
                    expect(p.locator('#diff')).to_contain_text('++RUN')
                if k=='layout':
                    expect(p.locator('.metric').nth(1)).not_to_contain_text('9')
                if k=='sync':
                    expect(p.locator('#diff tbody tr')).to_have_count(5)
            nav(p,'info')
            expect(p.locator('.help-menu button')).to_have_count(13)
            p.locator('[data-page="2"]').click()
            shot(p,'guide')
            nav(p,'settings')
            p.select_option('#home','tag')
            p.locator('[data-enable=layout]').uncheck()
            click(p,'commit')
            with p.expect_download() as download:
                click(p,'settingsOut')
            saved=Path(tmp)/'backup.json'
            download.value.save_as(saved)
            assert json.loads(saved.read_text(encoding='utf8'))==json.loads(settings.read_text(encoding='utf8'))
        with instance(browser,tmp) as p:
            expect(p.locator('#title')).to_contain_text('INP')
            expect(p.locator('#diff')).to_contain_text('++RUN')
            expect(p.locator('[data-key=layout]')).to_have_count(0)
            nav(p,'settings')
            click(p,'resetParams')
            click(p,'commit')
            with p.expect_file_chooser() as fc:
                click(p,'settingsIn')
            fc.value.set_files(saved)
            expect(p.locator('#content')).to_contain_text('设置预览')
            ready(p);click(p,'commit')
            expect(p.locator('[data-key=layout]')).to_have_count(0)
            for width in (1024,390):
                p.set_viewport_size({'width':width,'height':900})
                for key in ('settings','info','block','tag'):
                    nav(p,key)
                    if key in ('block','tag'):
                        click(p,'params')
                    assert p.evaluate('document.documentElement.scrollWidth<=innerWidth'),(width,key)
        browser.close()
        print('All settings, calibration, list and restart checks passed.')
if __name__=='__main__':
    run()
