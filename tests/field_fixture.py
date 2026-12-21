"""Rebuild unavailable historical fixtures from local field samples in test memory only."""
from pathlib import Path
from io import BytesIO
import json
from zipfile import ZipFile
from PIL import Image
import numpy as np
from modules.row_vision import render

ROOT=Path(__file__).resolve().parents[2]

def hover_archive():
    archive=ROOT/'PCS7_Debug_20261219-145506-3b02060b.zip'
    if archive.is_file():
        return archive
    # Recreate the historical 14:55 layout in memory from its recorded
    # dimensions and two independent field samples. Never write a debug ZIP.
    from modules import placement,settings
    rgb=np.pad(np.asarray(Image.open(ROOT/'pictue/02.PNG').convert('RGB')),((9,0),(9,9),(0,0)))[:1168]
    opts=settings.defaults()['tools']['block']
    opts.update(oldX=70,returnDragMs=1200,settle=700,dragMs=900)
    item=dict(chart=r'Pre Dryer Section\Pre Dryer Group 8-9\\P03H39_EM05',
              io='DI',block='I113_6',comment='Digital Input',s7='FC277',row=753)
    left,right=[20,134,960,1128],[978,134,1918,1128]
    box=[346,462,67,63]
    tpl=[1553,925,172,162]
    plan=placement.plan(rgb,right,tpl,'DI',opts,{},box)
    # Saved 33 x 10 glyph pattern, leftmost column blank on the original.
    slot=np.zeros((10,33),np.uint8)
    slot[3:6,32]=1
    slot[5,25]=1
    slot[6:9,[6,12,18]]=1
    original=dict(name=item['block'],comment=item['comment'],box=box,templateBox=tpl,
                  left=left,right=right,slot=slot.tolist(),placement=plan,fromList=True,
                  binding=[item['chart'],item['block'],'DI',753],templateComment='Digital input driver',
                  desired='Digital input driver')
    state=dict(original=original,staged=[1601,312,170,160],uncertain='returned',
               copy=dict(box=[1569,654,171,162],name='TPL_DI1'),deleted=True,
               renamed=True,fieldsVerified=True,returnAttempts=1,plan=[dict(action='idle')])
    task=dict(project='AS02_test',cpu='AS02',options=opts,item=item,state=state)
    rgb[180:560,210:570]=255
    rgb[201:266,421:490]=234
    rgb[461:526,352:420]=0
    rgb[462:525,353:419]=234
    rgb[471:481,386:418]=[157,206,206]
    rgb[471:481,386:418][slot[:,1:]>0]=[128,128,128]
    rgb[480:544,351:482]=100
    rgb[481:543,352:481]=[255,255,192]
    motion=dict(actual=[342,453],target=[342,453],step=32,steps=32,arrived=True)
    window=dict(title='CFC - AS02_test',rectangle=[-9,-9,1929,1159])
    buf,picture=BytesIO(),BytesIO()
    Image.fromarray(rgb).save(picture,'PNG')
    with ZipFile(buf,'w') as z:
        z.writestr('task.json',json.dumps(task))
        z.writestr('window.json',json.dumps(window))
        z.writestr('window.png',picture.getvalue())
        z.writestr('checks.json',json.dumps(dict(motion=motion)))
    buf.seek(0)
    return buf


def switch_archive():
    archive=ROOT/'PCS7_Debug_20261219-142954-8375d808.zip'
    if archive.is_file():
        return archive
    # No 14:29 packet left. Recreate a pre-drop layout using 14:55
    # geometry, the selected template in 04.PNG, and the recorded transition.
    with ZipFile(hover_archive()) as z:
        task=json.loads(z.read('task.json'))
        window=z.read('window.json')
        rgb=np.array(Image.open(BytesIO(z.read('window.png'))).convert('RGB'))
    fields=('moveMs','moveSettleMs','dragStartMs','dragEndMs','dragSteps','clickMs',
            'doubleGapMs','oldGrabX','oldGrabY','selectDx','selectDy','copyGrabX','copyGrabY')
    task['options']={k:v for k,v in task['options'].items() if k not in fields and not k.startswith(('hud','return'))}
    task['options'].update(dragMs=450,settle=350,oldX=70)
    item=task['item']
    item.update(chart=r'Pre Dryer Section\Pre Dryer Group 8-9\\P03H38_EM05',block='I113_0',row=752)
    state=task['state']
    state['original'].update(name=item['block'],box=[271,404,67,63],
                             binding=[item['chart'],item['block'],'DI',item['row']])
    state['copy']['box']=[1584,654,172,162]
    rgb[259:324,270:339]=rgb[201:266,421:490]
    rgb[200:335,390:540]=255
    rgb[380:470,245:342]=255
    source=np.asarray(Image.open(ROOT/'pictue/04.PNG').convert('RGB'))
    rgb[654:816,1564:1776]=source[916:1078,1524:1736]
    x,y,w,h=state['copy']['box']
    rgb[y+1:y+19,x+1:x+w-1]=[0,0,160]
    ink=render(item['block'],'Courier New',12,True)
    rgb[y+6:y+6+len(ink),x+4:x+4+ink.shape[1],0]=ink
    motion=dict(start=[1587,653],target=[267,395],sourceLocal=[1596,662],targetLocal=[276,404],
                step=16,steps=32,commanded=[927,524],waitMs=0,transitions=[
                dict(step=16,enabled=True,visible=False,foreground='main',windowClass='Afx:00030000:8:00010003:00000000:001204DD')])
    buf,picture=BytesIO(),BytesIO()
    Image.fromarray(rgb).save(picture,'PNG')
    with ZipFile(buf,'w') as z:
        z.writestr('task.json',json.dumps(task))
        z.writestr('window.json',window)
        z.writestr('window.png',picture.getvalue())
        z.writestr('checks.json',json.dumps(dict(motion=motion)))
    buf.seek(0)
    return buf


def return_archive():
    archive=ROOT/'PCS7_Debug_20261219-140834-4ccb81cd.zip'
    if archive.is_file():
        return archive
    # The earlier packet is no longer present. Recreate its test coordinates
    # and caption in memory using the later same-chart capture.
    with ZipFile(switch_archive()) as z:
        task=json.loads(z.read('task.json'))
        window=z.read('window.json')
        rgb=np.array(Image.open(BytesIO(z.read('window.png'))).convert('RGB'))
    task['item'].update(block='I112_7',row=751)
    state=task['state']
    state.pop('returnAttempts',None)
    state['staged']=[1617,276,169,160]
    state['original'].update(name='I112_7',box=[422,238,66,63])
    state['original']['binding'][1]='I112_7'
    state['original']['binding'][3]=751
    x,y,w,h=state['copy']['box']
    rgb[y+1:y+19,x+1:x+w-1]=[0,0,160]
    ink=render('I112_7','Courier New',12,True)
    rgb[y+6:y+6+len(ink),x+4:x+4+ink.shape[1],0]=ink
    buf,picture=BytesIO(),BytesIO()
    Image.fromarray(rgb).save(picture,'PNG')
    with ZipFile(buf,'w') as z:
        z.writestr('task.json',json.dumps(task))
        z.writestr('window.json',window)
        z.writestr('window.png',picture.getvalue())
        z.writestr('summary.json',json.dumps(dict(hasImage=True,reason='目标窗口失焦、被遮挡或有弹窗，请恢复现场后继续。')))
    buf.seek(0)
    return buf


def delete_archive():
    archive=ROOT/'PCS7_Debug_20261219-134112-c33e7aab.zip'
    if archive.is_file():
        return archive
    # The previous ZIP has been removed from this workstation. Reconstruct
    # its recorded control values and geometry for the earlier regressions.
    with ZipFile(return_archive()) as z:
        task=json.loads(z.read('task.json'))
    task['item'].update(chart=r'Lubrication\PDS Lubrication Alarms\\P03G55FS062',block='I105_2',row=741)
    old=task['state']['original']
    old.update(name='I105_2',box=[252,151,67,78],templateComment='Digital input driver',
               desired='Digital input driver')
    old.pop('binding',None)
    task['state']=dict(uncertain='deleted',original=old,staged=[1601,276,170,196],
                       copy=dict(box=[1584,654,172,162],name='TPL_DI1',comment='Digital input driver'))
    buf=BytesIO()
    with ZipFile(buf,'w') as z:
        z.writestr('task.json',json.dumps(task))
        z.writestr('summary.json',json.dumps(dict(hasImage=False)))
        z.writestr('checks.json',json.dumps(dict(stage='删除确认',dialogTitle='Delete (254:61034)',
                                                question='',buttons=['yes','no'])))
    buf.seek(0)
    return buf


def field_archive():
    archive=ROOT/'PCS7_Debug_20261219-131252-5f786200.zip'
    if archive.is_file():
        return archive
    # The old regression had a compact DI with 6 visible inputs. Use actual
    # DI rows from 06.PNG and the gray DI template and client frames in 02.PNG.
    def image(n):
        return np.asarray(Image.open(ROOT/'pictue'/(n+'.PNG')).convert('RGB'))
    rgb=np.pad(image('02'),((9,0),(9,9),(0,0)))[:1168]
    sample=image('06')
    x,y=1570,276
    rgb[y-1:y+161,x-1:x+170]=0
    rgb[y:y+160,x:x+169]=[0,0,160]
    rgb[y:y+53,x:x+169]=sample[231:284,1592:1761]
    rgb[y:y+18,x:x+169]=[0,0,160]
    ink=render('I100_4','Courier New',12,True)
    rgb[y+6:y+6+len(ink),x+3:x+3+ink.shape[1],0]=ink
    for left,indices in [(True,[0,1,2,4,5,6]),(False,[0,1,4,5])]:
        for i,n in enumerate(indices):
            dst=y+53+18*i
            src=284+18*n
            if left:
                rgb[dst:dst+16,x-66:x+82]=sample[src:src+16,1592-66:1592+82]
            else:
                rgb[dst:dst+16,x+87:x+231]=sample[src:src+16,1592+88:1592+232]
    with ZipFile(delete_archive()) as z:
        task=json.loads(z.read('task.json'))
    task['item'].update(chart=r'Pre Dryer Section\Pre Dryer Group 4-5\\P03H35HS036',block='I100_4',row=736)
    old=task['state']['original']
    old.update(name='I100_4',box=[315,195,67,63])
    task['state']=dict(uncertain='staged',original=old)
    buf,picture=BytesIO(),BytesIO()
    Image.fromarray(rgb).save(picture,'PNG')
    with ZipFile(buf,'w') as z:
        z.writestr('task.json',json.dumps(task))
        z.writestr('window.png',picture.getvalue())
    buf.seek(0)
    return buf
