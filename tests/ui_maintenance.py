"""Exercise failure downloads and USB update UI in a temporary unconnected copy."""
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile
import sys, shutil
import ui_settings as ui
from playwright.sync_api import sync_playwright,expect
sys.path.insert(0,str(ui.APP))
from test_v102 import fixture,incident,Image,SAMPLE,fake_package
from modules import diagnostics

def run():
    source=ui.APP
    with TemporaryDirectory() as tmp, sync_playwright() as engine:
        app=Path(tmp)/'test local'
        for group in ('runtime','modules','web','assets'):
            shutil.copytree(source/group,app/group)
        for f in ('server.py','README.md','现场验收清单.md','PCS7_Upgrade.exe'):
            shutil.copy2(source/f,app/f)
        profile=app/'userdata'
        image=Image.open(SAMPLE/'22.PNG').convert('RGB')
        job=incident(profile,image,fixture('Q100_0'))
        assert job.incident and job.state=='failed'
        browser=engine.chromium.launch(headless=True)
        original=diagnostics.read(profile,job.incident)
        # A small test-only manifest verifies the browser path without updating the real installation.
        patch=fake_package(app,old='1.0.12',new='1.0.13')
        ui.APP=app
        try:
            with ui.instance(browser,profile) as p:
                def download():
                    with p.expect_download() as dl: ui.click(p,'exportIncident')
                    assert dl.value.suggested_filename.startswith('PCS7_Debug_')
                    assert Path(dl.value.path()).read_bytes()==original
                def failed(route):
                    data=route.request.post_data_json
                    if data.get('action')=='status':return route.fulfill(json={'active':False,'job':job.status()})
                    route.continue_()
                p.route('**/api/run',failed)
                p.reload()
                expect(p.locator('#liveProgress')).to_contain_text('测试未通过')
                download()
                p.unroute('**/api/run',failed)
                ui.nav(p,'clock')
                expect(p.locator('#incidentHistory')).to_contain_text('核对高亮行')
                p.screenshot(path=source/'build'/'incident-history.png',full_page=True)
                download()
                ui.nav(p,'settings')
                p.locator('[data-cmd=inspectPatch]').scroll_into_view_if_needed()
                p.screenshot(path=source/'build'/'usb-settings.png',full_page=True)
                with p.expect_file_chooser() as fc:ui.click(p,'inspectPatch')
                fc.value.set_files(dict(name='update.zip',mimeType='application/zip',buffer=patch))
                expect(p.locator('#modalTitle')).to_contain_text('确认版本更新')
                expect(p.locator('#modalBody')).to_contain_text('1.0.12 → v1.0.13')
                dest=app.parent/'PCS7_Upgrade_Toolkit_v1.0.13'
                assert not dest.exists()
                ui.click(p,'installPatch')
                expect(p.locator('#modalTitle')).to_contain_text('已就绪')
                assert (dest/'web/added.js').exists() and not (app/'web/added.js').exists()
                p.locator('#dismiss').click()
                print('Diagnostics & USB browser checks passed')
        finally:
            ui.APP=source
            browser.close()
if __name__=='__main__':run()
