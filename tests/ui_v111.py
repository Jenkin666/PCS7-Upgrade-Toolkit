"""Settings policy and per-item timing history. Read-only mocked report."""
import json
from tempfile import TemporaryDirectory
from playwright.sync_api import expect,sync_playwright
from ui_settings import APP,instance,click,ready

job=dict(id='case-11',project='TEST',cpu='CPU1',mode='auto',created='12:00',done=2,total=3,start=2)
old=dict(ob='OB1',position='284/1')
items=[]
events=[]
for i,(state,value) in enumerate([('match','284/1'),('warning',None),('mismatch','284/2')]):
    items.append(dict(item=dict(chart='Chart'+str(i),block='2'),status='已完成' if i<2 else '待复核',
                      last='Test',partitions={}))
    check=dict(old=old,new=dict(ob='OB1',position=value),state=state)
    events.append(json.dumps(dict(time='12:00',index=i,message=state,timingCheck=check)))
def fixture(route):
    action=route.request.post_data_json.get('action')
    if action=='history':
        return route.fulfill(json=dict(jobs=[job]))
    if action=='report':
        return route.fulfill(json=dict(job,items=items,events='\n'.join(events)))
    return route.continue_()

with sync_playwright() as engine,TemporaryDirectory() as tmp:
    browser=engine.chromium.launch(headless=True)
    with instance(browser,tmp) as p:
        click(p,'params')
        expect(p.locator('#timingPolicy')).to_contain_text('识别失败仅记录警告')
        p.locator('#timingPolicy').screenshot(path=APP/'build/timing-policy.png')
        p.route('**/api/run',fixture)
        click(p,'execute')
        click(p,'runs')
        click(p,'jobDetails')
        table=p.locator('#detailTable')
        expect(table).to_contain_text('OB1 · 284/1 → OB1 · 284/2')
        expect(table).to_contain_text('位置未读出')
        ready(p)
        table.screenshot(path=APP/'build/timing-report.png')
        for name,chart in [('警告','Chart1'),('不一致','Chart2')]:
            p.fill('#detailSearch',name)
            expect(table.locator('tbody tr')).to_have_count(1)
            expect(table).to_contain_text(chart)
        p.keyboard.press('Escape')
        expect(p.locator('#dialog')).not_to_be_visible()
    browser.close()
    print('Timing policy, matched / unreadable / different readings, filtering OK')
