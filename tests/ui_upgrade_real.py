"""Verify the delivered patch via the unmodified 1.0.11 local settings UI."""
from tempfile import TemporaryDirectory
from pathlib import Path
from zipfile import ZipFile
from playwright.sync_api import sync_playwright,expect
import ui_settings as ui

app=ui.APP
old='PCS7_Upgrade_Toolkit_v1.0.11'
with TemporaryDirectory() as tmp,sync_playwright() as engine:
    root=Path(tmp)/'工程测试'
    with ZipFile(app.parent/(old+'_win64.zip')) as z:
        z.extractall(root)
    payload=app/'build/patch-1.0.11/update.zip'
    with ZipFile(app.parent/'PCS7_Patch_v1.0.11_to_v1.0.12_win64.zip') as z:
        assert z.read('update.zip')==payload.read_bytes()
    ui.APP=root/old
    browser=engine.chromium.launch(headless=True)
    with ui.instance(browser,ui.APP/'userdata') as p:
        p.set_default_timeout(30000)
        p.set_default_timeout(45000)
        ui.nav(p,'settings')
        with p.expect_file_chooser() as fc:ui.click(p,'inspectPatch')
        fc.value.set_files(payload)
        expect(p.locator('#modalBody')).to_contain_text('v1.0.11 → v1.0.12',timeout=45000)
        ui.click(p,'installPatch')
        expect(p.locator('#modalTitle')).to_contain_text('已就绪',timeout=45000)
        p.locator('#dismiss').click()
    ui.APP=root/app.name
    with ZipFile(app.parent/(app.name+'_win64.zip')) as z:
        for n in z.namelist():assert (root/n).read_bytes()==z.read(n),n
    with ui.instance(browser,ui.APP/'userdata') as p:
        expect(p.locator('#version')).to_contain_text('v1.0.12')
        expect(p.locator('[data-cmd=trialStage]')).to_have_count(1)
        ui.click(p,'calibrate')
        expect(p.locator('#calStatus')).to_contain_text('落点预览')
    print('Original 1.0.11 Settings installation, full byte comparison and upgraded interface OK')
    browser.close()
