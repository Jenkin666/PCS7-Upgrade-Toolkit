"""Exercise the HUD with an off-screen test window. No desktop input."""
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import ctypes as C
import time
import subprocess
from modules import windows as w

def visible(o):
    return [hwnd for hwnd in w.listing() if w.pid(hwnd)==o.p.pid]

def run():
    w.dpi()
    monitor=[-18000,-12000,-16080,-10800]
    # Leave the 40 px taskbar outside the usable monitor, even on a display
    # with a negative desktop origin.
    usable=[-18000,-12000,-16080,-10840]
    target=[-17184,-10944,-16896,-10850]
    state=dict(state='running',tool='block',done=3,total=11,item=r'Area\P03G55FS062 · I105_2 / DI',
               message='拖动后已单击旧块 · 等待蓝色选中',elapsed=36,events=[])
    for hud,border,prefs,target,alpha in [
            (True,True,{},target,127),
            (True,True,dict(hudPosition='TC'),[-17184,-11990,-16896,-11896],127),
            (True,False,dict(hudPosition='TL',hudOffsetX=15,hudOffsetY=12,hudTransparency=80),
             [-17975,-11978,-17687,-11884],51),
            (True,True,dict(hudPosition='MR',hudOffsetX=120,hudTransparency=0),
             [-16368,-11467,-16080,-11373],255),
            (False,True,{},None,None)]:
        job=SimpleNamespace(handover=None,spec={'opts':dict(showHud=hud,showBorder=border,**prefs)})
        with patch.object(w,'screen',side_effect=lambda h,work=False:usable if work else monitor),patch.object(w.Overlay,'hotkeys'):
            overlay=w.Overlay(job,0)
            try:
                for i in range(6):
                    overlay.avoid=[target]
                    overlay.protected=[monitor]
                    overlay.screen=monitor if not i else [-20000,-22000,-18400,-21000]
                    status=dict(state,done=i,state='paused' if i==5 else 'running')
                    overlay.show(status)
                    handles=visible(overlay)
                    assert len(handles)==int(hud)+4*int(border)
                    assert overlay.presentation['hud']==(target if hud else None)
                    assert overlay.presentation['workArea']==usable and overlay.presentation['monitor']==overlay.screen
                    if i==0:initial=set(handles)
                    assert set(handles)==initial
                    if hud:
                        win=[h for h in handles if w.rect(h)==target]
                        assert len(win)==1,[w.rect(h) for h in handles]
                        opacity=C.c_ubyte()
                        flags=C.c_ulong()
                        assert w.U.GetLayeredWindowAttributes(win[0],None,C.byref(opacity),C.byref(flags))
                        assert abs(opacity.value-alpha)<=1,opacity.value
                        assert w.U.GetForegroundWindow()!=win[0]
                    assert set(visible(overlay))==initial
                    if hud:assert target in [w.rect(h) for h in handles]
                print('anchored overlay, still visible during pause',hud,border,target,alpha)
            finally:overlay.close()
def capture_test():
    # Render only the test fixture's pixels. The fixture has no activation
    # and lives outside the desktop, so simulate its foreground check.
    p=subprocess.Popen(['build/CaptureFixture.exe'],stdout=subprocess.PIPE,creationflags=subprocess.CREATE_NO_WINDOW)
    try:
        h=int(p.stdout.readline())
        bounds=w.rect(h)
        job=SimpleNamespace(handover=None,spec={'opts':dict(showHud=True,showBorder=True)})
        with patch.object(w,'screen',return_value=bounds),patch.object(w.Overlay,'hotkeys'):
            overlay=w.Overlay(job,h)
            try:
                state=dict(tool='block',done=0,total=1,item='Fixture',message='Fixture',elapsed=1,events=[])
                handles=None
                for status in ['running','paused','running']:
                    overlay.show(dict(state,state=status))
                    shown=set(visible(overlay))
                    assert len(shown)==5
                    if handles is None:handles=shown
                    assert shown==handles
                    report=overlay.presentation
                    hud=report['hud']
                    assert hud==[-17824,-11744,-17536,-11650],hud
                    trace={}
                    with patch.object(w.U,'GetForegroundWindow',return_value=h),\
                         patch.object(overlay,'presentation',dict(report,excluded=False)),\
                         patch.object(overlay,'_send',side_effect=AssertionError('capture must not hide the HUD')):
                        frame=w.grab(bounds,overlay,trace,hwnd=h)
                        band=w.grab(hud,overlay,trace,hwnd=h)
                    assert trace['overlayCapture']=='window'
                    assert frame.size==(640,360) and frame.getpixel((50,60))==(31,115,163)
                    assert band.size==(288,94) and band.getpixel((140,20))==(195,108,31)
                    assert set(visible(overlay))==handles
                print('Window, band, under-HUD pixels and five persistent windows OK')
            finally:overlay.close()
    finally:
        if p.poll() is None:
            w.send(h,0x10)
            p.wait(timeout=3)

if __name__=='__main__':
    run()
    capture_test()
