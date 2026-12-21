"""Read a single Win32 window into a private bitmap, without toggling any overlays."""
import ctypes as C
from ctypes import wintypes as W
import threading
from PIL import Image
from .operations import Review,require

P=C.c_void_p
G=C.WinDLL('gdi32',use_last_error=True)
U=C.WinDLL('user32',use_last_error=True)
for name,args,result in [
        ('CreateCompatibleDC',[P],P),('CreateDIBSection',[P,P,W.UINT,C.POINTER(P),P,W.DWORD],P),
        ('SelectObject',[P,P],P),('DeleteObject',[P],W.BOOL),('DeleteDC',[P],W.BOOL)]:
    fn=getattr(G,name)
    fn.argtypes=args
    fn.restype=result
U.PrintWindow.argtypes=[W.HWND,P,W.UINT]
U.PrintWindow.restype=W.BOOL


def _render(hwnd,width,height):
    dc=G.CreateCompatibleDC(None)
    require(dc,'无法创建窗口取图设备。')
    bmp=previous=None
    try:
        bits=P()
        header=(C.c_int*10)(40,width,-height,1+(32<<16))
        bmp=G.CreateDIBSection(dc,header,0,C.byref(bits),None,0)
        require(bmp and bits.value,'无法创建窗口取图缓存。')
        previous=G.SelectObject(dc,bmp)
        require(previous and previous!=P(-1).value,'无法选择窗口取图缓存。')
        for flags in (0,2):
            if not U.PrintWindow(hwnd,dc,flags):
                continue
            G.GdiFlush()
            data=C.string_at(bits.value,4*width*height)
            img=Image.frombytes('RGB',(width,height),data,'raw','BGRX')
            if any(high-low>12 for low,high in img.getextrema()):
                return img
        raise Review('目标窗口返回空白画面，未继续操作。')
    finally:
        if previous:G.SelectObject(dc,previous)
        if bmp:G.DeleteObject(bmp)
        G.DeleteDC(dc)


_pending=threading.Lock()


def render(hwnd,width,height,timeout=2.0):
    # PrintWindow is synchronous. A stalled application must not block the
    # desktop worker indefinitely or accumulate outstanding render requests.
    require(0<width and 0<height and width*height<=16000000,'窗口尺寸无效，无法独立取图。')
    require(_pending.acquire(blocking=False),'上一次窗口取图尚未返回，请等待窗口恢复。')
    result=[]
    def paint():
        try:
            from .windows import dpi
            dpi()
            result.append(_render(hwnd,width,height))
        except Exception as exc:
            result.append(exc)
        finally:
            _pending.release()
    worker=threading.Thread(target=paint,daemon=True)
    try:
        worker.start()
    except Exception:
        _pending.release()
        raise
    worker.join(timeout)
    require(not worker.is_alive(),'目标窗口取图超时，请检查窗口响应。')
    if isinstance(result[0],Exception):
        raise Review(str(result[0])) from result[0]
    return result[0]
