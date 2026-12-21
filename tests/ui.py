"""Browser test. Requires Playwright on the development machine only."""
from pathlib import Path
import subprocess
import json
import tempfile
from zipfile import ZipFile
from playwright.sync_api import sync_playwright, expect

APP=Path(__file__).resolve().parents[1]
OUT=APP/'build'
def run():
    profile=tempfile.TemporaryDirectory()
    p=subprocess.Popen([str(APP/'runtime/python.exe'),'-B','-X','utf8','server.py','--headless','--settings-dir',profile.name],
                       stdout=subprocess.PIPE,cwd=APP,text=True,creationflags=subprocess.CREATE_NO_WINDOW)
    try:
        url=p.stdout.readline().strip()
        with sync_playwright() as engine, tempfile.TemporaryDirectory() as tmp:
            browser=engine.chromium.launch(headless=True)
            page=browser.new_page(viewport={'width':1400,'height':900},accept_downloads=True)
            page.set_default_timeout(10000)
            errors=[]
            page.on('pageerror',lambda e:errors.append(str(e)))
            page.on('console',lambda m:errors.append(m.text) if m.type=='error' else None)
            def click(cmd):
                page.locator('[data-cmd="'+cmd+'"]').first.click()
            def nav(key):
                page.locator('[data-key="'+key+'"]').click()
                ready()
            def ready():
                page.wait_for_selector('body:not(.busy)')
                assert not page.locator('#notice').is_visible(),page.locator('#notice').text_content()
            def shot(name):
                page.screenshot(path=OUT/(name+'.png'),full_page=True)
            def download(cmd,filename):
                with page.expect_download() as dl:
                    click(cmd)
                file=Path(tmp)/filename
                dl.value.save_as(file)
                assert file.stat().st_size>100
                ready()
                return file
            def upload(cmd,path,idx=0):
                with page.expect_file_chooser() as fc:
                    page.locator('[data-cmd="'+cmd+'"]').nth(idx).click()
                fc.value.set_files(path)
            page.goto(url)
            ready()
            print('Loaded',page.title(),flush=True)
            shot('execution')
            click('pins');ready()
            expect(page.locator('.task')).to_have_count(2)
            expect(page.locator('.map')).not_to_contain_text('MODE')
            expect(page.locator('.map')).to_contain_text('OosAct')
            shot('01')
            page.locator('.task').nth(1).click()
            expect(page.locator('.map')).to_contain_text('VALUE')
            expect(page.locator('.evidence').last).to_contain_text('Pcs7DiOu')
            click('shot');download('png','chip.png')
            page.locator('#dismiss').click()
            download('export','report.json')
            upload('image',APP/'assets/do.png')
            click('run');ready()
            expect(page.locator('.task')).to_have_count(1)
            page.select_option('select[data-opt=io]','DI');ready()
            expect(page.locator('#content')).to_contain_text('与指定类型不符')
            page.select_option('select[data-opt=io]','AUTO');ready()
            click('list')
            page.fill('#paste','CPU21\tChart1\tBlock1\nCPU21\tChart1\tBlock1')
            click('parse')
            expect(page.locator('#queue')).to_contain_text('重复待核')
            page.fill('#end','1')
            tasks=json.loads(download('queue','tasks.json').read_text(encoding='utf8'))
            assert len(tasks['result']['rows'])==1
            click('all')
            expect(page.locator('#rangeView tbody tr')).to_have_count(2)
            click('pins')
            nav('tag')
            shot('02')
            out=download('save','demo.xlsx')
            with ZipFile(out) as z:
                assert 'xl/workbook.xml' in z.namelist()
            upload('file',out)
            page.fill('input[data-opt="prefix"]','&New')
            click('run');ready()
            expect(page.locator('#diff')).to_contain_text('保留旧 TAG')
            nav('layout');shot('layout-execution');click('pins');ready()
            expect(page.locator('#content')).to_contain_text('越界')
            shot('04')
            click('shot')
            page.locator('img.zoom').click()
            expect(page.locator('img.zoom.full')).to_have_count(1)
            page.locator('#dismiss').click()
            page.select_option('select[data-opt="filter"]','outside');ready()
            expect(page.locator('tbody tr')).to_have_count(1)
            nav('sync')
            expect(page.locator('#content')).to_contain_text('层级变更')
            if (APP.parent/'99old/VP_DUMMY').exists():
                for i,kind in enumerate(['OLD','NEW']):
                    upload('file',APP.parent/'99old/VP_DUMMY'/('CPU21_16BO_'+kind+'.xlsx'),i)
                click('run');ready()
                expect(page.locator('#diff')).to_contain_text('6480')
                click('next');click('prev')
                out=download('save','sync.xlsx')
                with ZipFile(out) as z:
                    assert z.testzip() is None
            nav('clock')
            download('record','record.json')
            nav('info')
            nav('block')
            for w in (1024,390):
                page.set_viewport_size({'width':w,'height':900})
                assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
                if w==390:shot('mobile')
            page.locator('#closeApp').click()
            click('quit')
            expect(page.locator('body')).to_contain_text('工作台已退出')
            assert p.wait(timeout=8)==0
            assert not errors,errors
            print('Browser checks passed',flush=True)
            browser.close()
    finally:
        if p.poll() is None:
            p.terminate()
            p.wait()
        profile.cleanup()
if __name__=='__main__':
    run()
