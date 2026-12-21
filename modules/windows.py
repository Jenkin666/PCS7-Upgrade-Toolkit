"""Win32 desktop transport. All points in physical pixels, including negative monitor origins."""
import ctypes as C
import sys
from ctypes import wintypes as W
import json
import re
import subprocess
import threading
import time
import queue
import winsound
import math
from .reference import parse_title
from .operations import Review,require
from .settings import ASSETS

U=C.WinDLL('user32',use_last_error=True)
K=C.WinDLL('kernel32',use_last_error=True)
if hasattr(U,'SetThreadDpiAwarenessContext'):
    U.SetThreadDpiAwarenessContext.argtypes=[C.c_void_p]
    U.SetThreadDpiAwarenessContext.restype=C.c_void_p

def dpi():
    if hasattr(U,'SetThreadDpiAwarenessContext'):
        U.SetThreadDpiAwarenessContext(C.c_void_p(-4))
    else:
        U.SetProcessDPIAware()

for fn in ('GetForegroundWindow','GetParent','GetAncestor','WindowFromPoint','MonitorFromWindow','GetWindow'):
    getattr(U,fn).restype=W.HWND
U.WindowFromPoint.argtypes=[W.POINT]
U.MonitorFromWindow.argtypes=[W.HWND,W.DWORD]
U.GetMonitorInfoW.argtypes=[W.HANDLE,C.c_void_p]
U.GetAsyncKeyState.restype=C.c_short
U.SendMessageTimeoutW.argtypes=[W.HWND,W.UINT,W.WPARAM,W.LPARAM,W.UINT,W.UINT,C.POINTER(C.c_size_t)]
K.CreateMutexW.restype=W.HANDLE
K.CloseHandle.argtypes=[W.HANDLE]

def send(h,msg,w=0,l=0):
    result=C.c_size_t()
    require(U.SendMessageTimeoutW(h,msg,w,l,2,1200,C.byref(result)),'CFC 控件没有响应，请检查权限与窗口。')
    return result.value

def title(h):
    buf=C.create_unicode_buffer(2048)
    U.GetWindowTextW(h,buf,len(buf))
    return buf.value

def value(h):
    n=send(h,14)
    require(n<32768,'字段过长，已停止读取。')
    buf=C.create_unicode_buffer(n+1)
    require(send(h,13,n+1,C.addressof(buf))==n,'读取字段不完整。')
    return buf.value

def cls(h):
    buf=C.create_unicode_buffer(256)
    U.GetClassNameW(h,buf,256)
    return buf.value

def pid(h):
    n=W.DWORD()
    U.GetWindowThreadProcessId(h,C.byref(n))
    return n.value

def listing(parent=None):
    found=[]
    @C.WINFUNCTYPE(W.BOOL,W.HWND,W.LPARAM)
    def add(h,_):
        if U.IsWindowVisible(h):
            found.append(h)
        return True
    if parent:
        U.EnumChildWindows(parent,add,0)
    else:
        U.EnumWindows(add,0)
    return found

def rect(h,client=False):
    r=W.RECT()
    require((U.GetClientRect if client else U.GetWindowRect)(h,C.byref(r)),'窗口位置无效。')
    p=W.POINT()
    if client:
        require(U.ClientToScreen(h,C.byref(p)),'无法换算绘图区。')
    return [r.left+p.x,r.top+p.y,r.right+p.x,r.bottom+p.y]

def screen(h,work=False):
    class Info(C.Structure):
        _fields_=[('size',W.DWORD),('monitor',W.RECT),('work',W.RECT),('flags',W.DWORD)]
    info=Info()
    info.size=C.sizeof(info)
    require(U.GetMonitorInfoW(U.MonitorFromWindow(h,2),C.byref(info)),'无法读取显示器。')
    r=info.work if work else info.monitor
    return [r.left,r.top,r.right,r.bottom]

def window_info(h,box):
    return dict(title=title(h),windowClass=cls(h),rectangle=list(box),monitor=screen(h),
                dpi=U.GetDpiForWindow(h) if hasattr(U,'GetDpiForWindow') else 96,
                origin='screen pixels',width=box[2]-box[0],height=box[3]-box[1])


def inside(r,p):
    return r[0]<=p[0]<r[2] and r[1]<=p[1]<r[3]

def center(r):
    return ((r[0]+r[2])//2,(r[1]+r[3])//2)

def bridge(h,command,index=0,line='',tree=''):
    try:
        run=subprocess.run([str(ASSETS/'Bridge.exe'),str(h),command,str(index)],
             input=('\n'.join([title(h),line,tree])+'\n').encode('utf8'),
             capture_output=True,timeout=35 if command in ('list','locate') else (1.5 if command=='selected' else 5),
             creationflags=subprocess.CREATE_NO_WINDOW)
    except subprocess.TimeoutExpired as ex:
        raise Review('控件读取超时，请检查窗口或改用当前对象。') from ex
    require(not run.returncode,run.stderr.decode('utf8','replace')[:250] or 'Windows 控件读取失败。')
    return json.loads(run.stdout.decode('utf-8-sig'))

def one(items,why):
    items=list(items)
    require(len(items)==1,why)
    return items[0]

def charts(h):
    return {k:title(k) for k in listing(h) if cls(U.GetParent(k)).lower()=='mdiclient' and title(k)}

def windows():
    return [h for h in listing() if re.match(r'^CFC(?:$|\s*[-–])',title(h),re.I)]

def sources(layout):
    pattern=r'^SIMATIC Manager\b' if layout else r'^(?:Display Chart Reference Data|CFC.*(?:Reference|Cross.Reference|Find|Search)|显示图表参考数据|交叉引用|查找)'
    return [h for h in listing() if re.match(pattern,title(h),re.I)]

def _overlap(a,b):
    return a and b and a[0]<b[2] and a[2]>b[0] and a[1]<b[3] and a[3]>b[1]


def grab(box,overlay=None,trace=None,*,hwnd=None):
    """Read one complete frame. Never toggle topmost windows to take a screenshot."""
    from PIL import ImageGrab
    info=trace if trace is not None else {}
    shown=overlay.presentation if isinstance(overlay,Overlay) else None
    if shown:
        info['overlay']=shown
    layers=[shown.get('hud'),*shown['bars']] if shown else []
    if not any(_overlap(box,r) for r in layers):
        info['overlayCapture']='clear'
        return ImageGrab.grab(bbox=tuple(box),all_screens=True)
    require(hwnd and U.GetForegroundWindow()==hwnd,'取图时目标失焦。')
    bounds=rect(hwnd)
    info['overlayCapture']='exclude'
    # Early builds can turn an excluded overlay into a black rectangle.
    # On those machines request an independent rendering from the owner.
    if shown['excluded'] and sys.getwindowsversion().build>=19041:
        frame=ImageGrab.grab(bbox=tuple(box),all_screens=True,include_layered_windows=False)
        hud=shown.get('hud')
        if not _overlap(hud,box):
            return frame
        l,t,r,b=box
        patch=frame.crop((max(l,hud[0])-l,max(t,hud[1])-t,min(r,hud[2])-l,min(b,hud[3])-t))
        if any(hi>10 for _,hi in patch.getextrema()):
            return frame
    from .window_capture import render
    info['overlayCapture']='window'
    l,t,r,b=bounds
    require(l<=box[0]<box[2]<=r and t<=box[1]<box[3]<=b,'截图超出目标窗口。')
    frame=render(hwnd,r-l,b-t)
    require(U.GetForegroundWindow()==hwnd and rect(hwnd)==bounds,'独立取图时窗口失焦或移动。')
    if list(box)==bounds:
        return frame
    return frame.crop((box[0]-l,box[1]-t,box[2]-l,box[3]-t))


def capture():
    dpi()
    time.sleep(3)
    h=one(windows(),'请保留唯一的 CFC 主窗口。')
    require(U.GetForegroundWindow()==h and U.IsWindowEnabled(h) and not U.IsIconic(h),
            '取图前请在 3 秒内切回 CFC，并关闭遮挡图纸的对话框。')
    box=rect(h)
    require((box[2]-box[0])*(box[3]-box[1])<=10_000_000,'CFC 窗口超过 1000 万像素，请调整窗口。')
    frame=grab(box)
    require(U.GetForegroundWindow()==h and rect(h)==box,'取图时窗口发生变化，请重试。')
    return frame

def discover(layout=False):
    dpi()
    result={'windows':[],'lists':[],'warnings':[]}
    candidates=sources(layout) if layout else [h for h in sources(False) if parse_title(title(h))]
    for h in dict.fromkeys(candidates+windows()):
        result['windows'].append(dict(title=title(h),charts=list(charts(h).values())))
        if h not in candidates:
            continue
        try:
            for table in bridge(h,'list')['lists']:
                if layout and (not table['tree'] or table['tree'][-1].lower() not in ('charts','图表')):
                    continue
                result['lists'].append(table)
        except Review as exc:
            result['warnings'].append(str(exc))
    return result

class Overlay:
    def __init__(self,job,h):
        self.job=job
        self.screen=screen(h)
        self.anchor=screen(h,work=True)
        self.avoid=[]
        self.protected=[]
        self.last=None
        self.presentation=None
        self.lock=threading.Lock()
        opts=job.spec.get('opts',{})
        self.hud=opts.get('showHud',True)
        self.hudPrefs=dict(transparency=opts.get('hudTransparency',50),position=opts.get('hudPosition','BC'),
                           offsetX=opts.get('hudOffsetX',0),offsetY=opts.get('hudOffsetY',0))
        self.border=opts.get('showBorder',True)
        self.ready=queue.Queue()
        self.ended=threading.Event()
        self.p=None
        if self.hud or self.border:
            self.p=subprocess.Popen([str(ASSETS/'Overlay.exe')],stdin=subprocess.PIPE,stdout=subprocess.PIPE,
                                    creationflags=subprocess.CREATE_NO_WINDOW)
            threading.Thread(target=self.listen,daemon=True).start()
        # Emergency hotkeys are independent of both visual settings.
        threading.Thread(target=self.hotkeys,daemon=True).start()

    def listen(self):
        for line in self.p.stdout:
            self.ready.put(line.strip())

    def hotkeys(self):
        held=set()
        down=lambda vk:U.GetAsyncKeyState(vk)<0
        while not self.ended.wait(.035):
            current={vk for vk in (0x77,0x78,0x79) if down(vk)} if down(17) and down(18) else set()
            for k in current-held:
                if k==0x79:
                    self.job.cancel.set()
                elif k==0x77:
                    self.job.hold.set()
                elif self.job.state=='paused':
                    self.job.resume('keyDelay')
            held=current

    def _send(self,packet):
        if self.p.poll() is not None:
            raise RuntimeError('桌面提示进程已退出，已停止自动输入。')
        self.p.stdin.write((packet+'\n').encode())
        self.p.stdin.flush()
        try:
            return self.ready.get(timeout=3)
        except queue.Empty as ex:
            raise RuntimeError('浮窗未响应，已中止桌面操作。') from ex

    def _display(self,packet):
        report=json.loads(self._send(packet))
        if self.hud:
            area=self.anchor
            hud=report['hud']
            require(hud and area[0]<=hud[0]<hud[2]<=area[2] and area[1]<=hud[1]<hud[3]<=area[3],
                    '浮窗实际位置超出工作区，请核对显示器和缩放。')
        if self.border:
            require(len(report['bars'])==4 and all(report['bars']),'提示边框没有完整显示。')
        self.presentation=report
        self.last=packet

    def show(self,s):
        if self.p is None:
            return
        paused=s['state']!='running' or self.job.handover is not None
        eta=round(s['elapsed']*(s['total']-s['done'])/s['done']) if s['done'] else None
        state=s['state']
        tool='01 块替换' if s['tool']=='block' else '04 布局'
        title={'paused':'已暂停','countdown':'倒计时','waiting':'等待切换','running':'运行中',
               'ready':'准备中','complete':'完成','failed':'已中断','stopped':'已停止'}.get(state,'准备中')
        timing=f"用时 {s['elapsed']}s"+(f'  余约 {eta}s' if eta is not None else '')
        lines=[f"{tool}   {title}   {s['done']} / {s['total']}",
               s['item'].split('\\')[-1],s['message'],'Ctrl+Alt+F10 急停    '+timing]
        if state in ('countdown','waiting'):
            lines[1]='目标  '+s.get('targetWindow','')
            lines[3]='前台  '+s.get('foreground','')
        if state=='paused':
            lines[3]='Ctrl+Alt+F9 继续    Ctrl+Alt+F10 急停'
        packet=json.dumps(dict(lines=lines,paused=paused,screen=self.screen,anchor=self.anchor,
                               showHud=self.hud,showBorder=self.border,**self.hudPrefs))
        with self.lock:
            if packet!=self.last:
                self._display(packet)

    def close(self):
        self.ended.set()
        if self.p is None:
            return
        self.p.stdin.close()
        try:
            self.p.wait(timeout=2)
        except subprocess.TimeoutExpired:
            self.p.terminate()
            self.p.wait()
        self.p.stdout.close()

class Transport:
    def __init__(self,job,live):
        self.job=job
        self.spec=job.spec
        self.opts=job.spec['opts']
        self.live=live
        self.h=live['h']
        self.down=set()
        self.held=False
        self.last_click=(0,())
        self.fixed=None
        self.active_title=None
        self.observation={}
        self.mutex=None
        self.overlay=None

    def __enter__(self):
        dpi()
        C.set_last_error(0)
        self.mutex=K.CreateMutexW(None,False,'Local\\PCS7UpgradeToolkitDesktop')
        if not self.mutex or C.get_last_error()==183:
            if self.mutex:
                K.CloseHandle(self.mutex)
            raise Review('另一套工具箱正在操作桌面。')
        try:
            initial=self.live.get('listH',self.h)
            # Pin the HUD to the CFC monitor, even when the list is on another screen.
            self.job.overlay=self.overlay=Overlay(self.job,self.h)
            self.overlay.screen=screen(initial)
            self.protect_header(initial)
            self.overlay.show(self.job.status())
            return self
        except Exception:
            self.__exit__(None,None,None)
            raise

    def __exit__(self,*args):
        self.release()
        self.job.overlay=None
        try:
            if self.overlay:
                self.overlay.close()
        finally:
            K.CloseHandle(self.mutex)

    def release(self):
        if self.held:
            U.mouse_event(4,0,0,0,0)
            self.held=False
        for k in list(self.down):
            U.keybd_event(k,0,2,0)
            self.down.discard(k)

    def wait(self,delay=None):
        end=time.monotonic()+(self.opts['settle']/1000 if delay is None else delay)
        while time.monotonic()<end:
            self.job.check()
            time.sleep(min(.035,max(0,end-time.monotonic())))

    def guard(self,h=None,*,returning=None):
        self.job.check()
        h=h or self.h
        if returning is not None:
            self._wait_for_chart_switch(returning)
        else:
            require(U.IsWindowVisible(h) and U.GetForegroundWindow()==h and U.IsWindowEnabled(h),
                    '目标窗口失焦、被遮挡或有弹窗，请恢复现场后继续。')
        if h==self.live.get('listH'):
            self.verify_window(h)
        elif h==self.h:
            require(pid(h)==self.live['pid'] and re.match(r'^CFC(?:$|\s*[-–])',title(h),re.I),'CFC 实例发生变化，请重新预检。')
            if self.fixed:
                require(self.fixed==self.geometry(),'工作区、屏幕或缩放变化，请恢复原布局并核对。')
        if self.overlay.p is not None and self.overlay.p.poll() is not None:
            raise RuntimeError('桌面提示进程已退出。')

    def geometry(self):
        return [rect(self.h),screen(self.h),U.GetDpiForWindow(self.h) if hasattr(U,'GetDpiForWindow') else 96,
                sorted((k,rect(k,True),title(k)) for k in [self.chart]+([self.tpl] if 'tpl' in self.live else []))]

    def protect_header(self,h):
        self.overlay.protected=[]
        if self.spec['tool']=='block' and h==self.live.get('listH') and not U.IsIconic(h):
            l,t,r,b=rect(h)
            self.overlay.protected=[[l,t,r,min(t+240,b)]]

    def focus(self,h):
        # Only the initial handover or a resume consumes a countdown.
        job=self.job
        job.check()
        self.verify_window(h)
        opts=self.opts
        delay=opts[job.handover] if job.handover else 0
        self.overlay.screen=screen(h)
        if opts['autoFocus']:
            if U.IsIconic(h):
                U.ShowWindowAsync(h,9)
                self.wait(.1)
            if U.GetForegroundWindow()!=h:
                U.SetForegroundWindow(h)
        self.overlay.avoid=[]
        self.protect_header(h)
        begin=time.monotonic()
        limit=begin+delay+opts['focusTimeout']
        last=None
        sounded=set()
        ready_since=None
        while True:
            job.check()
            self.verify_window(h)
            now=time.monotonic()
            left=max(0,math.ceil(begin+delay-now))
            fg=U.GetForegroundWindow()
            free=not any(U.GetAsyncKeyState(k)<0 for k in (1,2,16,17,18,91,92,0x78))
            if job.handover=='keyDelay' and not free:
                begin=now
                left=delay
            ready=fg==h and not U.IsIconic(h) and U.IsWindowEnabled(h) and free
            if ready and ready_since is None:
                ready_since=now
            if not ready:
                ready_since=None
            if not left and ready and now-ready_since>=.18:
                break
            remain=max(0,math.ceil(limit-now))
            if last!=(left,remain,fg,free):
                last=(left,remain,fg,free)
                job.state='countdown' if left else 'waiting'
                job.targetWindow=title(h)
                job.foreground=title(fg)[:140] if fg else ''
                job.message=(f'{left} 秒后核对窗口，请松开键鼠' if left else
                             f'请切回目标并松开键鼠 · 等待 {remain} 秒')
                self.overlay.show(job.status())
                if opts['chime'] and 0<left<=3 and left not in sounded:
                    sounded.add(left)
                    winsound.PlaySound('SystemAsterisk',winsound.SND_ALIAS|winsound.SND_ASYNC|winsound.SND_NODEFAULT)
            require(now<limit,'等待超时，请切回 '+title(h)+'，松开键鼠后按 Ctrl + Alt + F9。')
            self.wait(.06)
        self.guard(h)
        self.protect_header(h)
        job.handover=None
        job.state='running'
        job.targetWindow=job.foreground=''
        job.log('窗口已核对 · '+title(h))

    def verify_window(self,h):
        require(U.IsWindowVisible(h),'目标窗口已经关闭。')
        if h==self.live.get('listH'):
            require(pid(h)==self.live['listPid'] and title(h)==self.live['listTitle'],'清单窗口或所属工程已变化。')
        else:
            require(h==self.h and pid(h)==self.live['pid'] and re.match(r'^CFC(?:$|\s*[-–])',title(h),re.I),'CFC 主窗口身份变化。')

    def approach(self,p,h,milliseconds):
        pos=W.POINT()
        require(U.GetCursorPos(C.byref(pos)),'无法读取鼠标位置。')
        start=(pos.x,pos.y)
        if start==tuple(p):
            return
        steps=max(1,min(60,round(milliseconds/20)))
        for i in range(1,steps+1):
            self.guard(h)
            require(not any(U.GetAsyncKeyState(k)<0 for k in (1,2,4)),'请松开鼠标再继续。')
            pt=[round(start[j]+(p[j]-start[j])*i/steps) for j in (0,1)]
            require(U.SetCursorPos(*pt),'鼠标定位失败。')
            if milliseconds:self.wait(milliseconds/(1000*steps))

    def move(self,p,h=None):
        h=h or self.h
        self.guard(h)
        require(inside(rect(h),p),'操作点在窗口外。')
        self.overlay.avoid=[*self.overlay.avoid[-3:],[int(p[0])-16,int(p[1])-16,int(p[0])+16,int(p[1])+16]]
        self.overlay.show(self.job.status())
        self.approach(p,h,self.opts.get('moveMs',100))
        self.wait(self.opts.get('moveSettleMs',40)/1000)
        self.guard(h)
        require(U.GetAncestor(U.WindowFromPoint(W.POINT(*map(int,p))),2)==h,'目标被其他窗口遮挡。')
        pos=W.POINT()
        require(U.GetCursorPos(C.byref(pos)),'无法读取鼠标位置。')
        if (pos.x,pos.y)!=tuple(p):
            self.observation.setdefault('trace',{})['pointer']=dict(expected=list(p),actual=[pos.x,pos.y])
            raise Review(f'鼠标位置变化，目标 {tuple(p)}，实际 {(pos.x,pos.y)}，未点击。')

    def press(self,p,h=None,ctrl=False,second=False):
        last,where=self.last_click
        if not second and where and max(abs(a-b) for a,b in zip(where,p))<6:
            self.wait(max(0,U.GetDoubleClickTime()/1000+.06-time.monotonic()+last))
        self.move(p,h)
        require(not any(U.GetAsyncKeyState(k)<0 for k in (1,2,16,17,18,91,92)),'请松开鼠标和修饰键。')
        if h and h==self.live.get('listH') and self.spec['tool']=='block' and not second:
            self.confirm_highlight(h,p)
            self.guard(h)
        if ctrl:
            self.down.add(17)
            U.keybd_event(17,0,0,0)
            self.guard(h)
        self.last_click=(time.monotonic(),tuple(p))
        U.mouse_event(2,0,0,0,0)
        self.held=True

    def click(self,p,h=None,double=False):
        hold=self.opts.get('clickMs',35)
        gap=self.opts.get('doubleGapMs',40)
        if double:
            require(hold+gap+self.opts.get('moveSettleMs',40)<U.GetDoubleClickTime(),
                    '点击按住、双击间隔和到达等待之和超过系统双击时间，请调小后重试。')
        try:
            for n in range(2 if double else 1):
                self.press(p,h,second=bool(n))
                self.wait(hold/1000)
                self.release()
                if double and not n:
                    self.wait(gap/1000)
            self.wait()
        finally:
            self.release()

    def _wait_for_chart_switch(self,trace):
        # CFC changes the active MDI child at the split. Hold still while
        # Windows temporarily reports no foreground or a busy owner.
        start=time.monotonic()
        limit=self.opts.get('returnSwitchMs',1500)
        elapsedBefore=trace['waitMs']
        waited=False
        while True:
            self.job.check()
            fg=U.GetForegroundWindow()
            visible=bool(U.IsWindowVisible(self.h))
            enabled=bool(U.IsWindowEnabled(self.h))
            minimized=bool(U.IsIconic(self.h))
            elapsed=round((time.monotonic()-start)*1000)
            if waited:
                trace['waitMs']=elapsedBefore+elapsed
                trace['transitions'][-1]['waitMs']=elapsed
            if visible and enabled and fg==self.h and not minimized:
                return
            same=bool(fg and pid(fg)==self.live['pid'])
            kind=cls(fg) if same else ''
            if not waited:
                trace['transitions'].append(dict(step=trace['step'],enabled=enabled,visible=visible,minimized=minimized,
                    foreground='none' if not fg else 'main' if fg==self.h else 'CFC' if same else 'external',
                    windowClass=kind))
                waited=True
            require(not minimized,'归位时 CFC 已最小化。')
            # The active CFC HWND can briefly report invisible during an MDI
            # switch. Wait without sending input, only for the same process.
            require(visible or (fg==self.h and same),'归位时 CFC 已隐藏且前台窗口不符。')
            require(not fg or fg==self.h or (same and kind!='#32770' and U.GetAncestor(fg,3)==self.h),
                    '归位时前台出现其他窗口或对话框，已中止。请核对新块所在位置。')
            require(elapsed<limit,f'归位时 CFC 在 {limit} 毫秒内未恢复，已中止。请检查新块位置。')
            self.wait(min(.015,(limit-elapsed)/1000))

    def _drag_cursor(self,point,trace):
        cursor=W.POINT()
        require(U.GetCursorPos(C.byref(cursor)),'无法读取归位鼠标位置。')
        trace['actual']=[cursor.x,cursor.y]
        require(trace['actual']==list(point),'归位途中鼠标发生外部移动。')
        require(self.held and U.GetAsyncKeyState(1)<0,'归位途中左键已释放，停止移动。')

    def _check_chart_point(self,point,child):
        hit=U.WindowFromPoint(W.POINT(*point))
        require(inside(rect(child,True),point) and U.GetAncestor(hit,2)==self.h
                and (hit==child or U.IsChild(child,hit)),
                '归位的抓取点或落点未落在对应图纸内，请检查遮挡和图纸位置。')

    def drag_return(self,a,b,trace):
        # In older batches the regular drag setting also applied to step 11.
        duration=self.opts.get('returnDragMs',max(600,self.opts['dragMs']))/1000
        steps=self.opts.get('returnSteps',32)
        approach=self.opts.get('returnApproachMs',500)
        hold=self.opts.get('returnHoldMs',150)
        dwell=self.opts.get('returnEndMs',150)
        settle=self.opts.get('returnSettleMs',max(600,self.opts['settle']))
        trace.update(start=list(a),target=list(b),phase='approach',step=0,steps=steps,
                     durationMs=round(duration*1000),transitions=[],waitMs=0,arrived=False,
                     approachMs=approach,holdMs=hold,dwellMs=dwell,settleMs=settle,
                     switchLimitMs=self.opts.get('returnSwitchMs',1500))
        self.guard()
        self._check_chart_point(a,self.tpl)
        self._check_chart_point(b,self.chart)
        self.approach(a,self.h,approach)
        self._check_chart_point(a,self.tpl)
        try:
            self.press(a)
            trace['phase']='hold'
            self.wait(hold/1000)
            point=a
            for i in range(1,steps+1):
                self.guard(returning=trace)
                self._drag_cursor(point,trace)
                point=[round(a[j]+(b[j]-a[j])*i/steps) for j in (0,1)]
                require(U.SetCursorPos(*point),'新块归位途中无法移动鼠标。')
                trace.update(phase='crossing',step=i,commanded=point)
                self.wait(duration/steps)
            trace['phase']='settle'
            self.guard(returning=trace)
            self._drag_cursor(b,trace)
            self.wait(dwell/1000)
            self.guard(returning=trace)
            self._check_chart_point(b,self.chart)
            self._drag_cursor(b,trace)
            trace.update(phase='release',arrived=True)
        finally:
            self.release()
        self.wait(settle/1000)
        self.guard(returning=trace)
        trace['phase']='released'

    def drag(self,a,b,ctrl=False,held=False):
        try:
            if not held:
                self.press(a,ctrl=ctrl)
            self.guard()
            require(self.held and inside(rect(self.h),b),'拖动范围无效。')
            self.wait(self.opts.get('dragStartMs',100)/1000)
            steps=self.opts.get('dragSteps',16)
            for n in range(1,steps+1):
                self.guard()
                if n>1:
                    cursor=W.POINT()
                    require(U.GetCursorPos(C.byref(cursor)) and (cursor.x,cursor.y)==tuple(p),'检测到外部鼠标操作。')
                p=[round(a[i]+(b[i]-a[i])*n/steps) for i in (0,1)]
                require(U.SetCursorPos(*p),'拖动被打断。')
                self.wait(self.opts['dragMs']/(1000*steps))
            self.wait(self.opts.get('dragEndMs',80)/1000)
            self.guard()
        finally:
            self.release()
        self.wait()

    def keys(self,*keys,h=None):
        self.guard(h)
        require(not any(U.GetAsyncKeyState(k)<0 for k in (16,17,18,91,92)),'请松开修饰键。')
        try:
            for k in keys:
                self.guard(h)
                self.down.add(k)
                U.keybd_event(k,0,0,0)
                self.wait(.035)
        finally:
            for k in reversed(keys):
                if k in self.down:
                    U.keybd_event(k,0,2,0)
                    self.down.remove(k)
        self.wait()

    def photo(self):
        import numpy as np
        self.guard()
        box=rect(self.h)
        a=np.array(grab(box,self.overlay,hwnd=self.h).convert('RGB'))
        self.guard()
        return a

    def incident_view(self):
        # Preserve the exact input to the failing recognizer when available.
        # Otherwise only capture an identified, still foreground engineering window.
        evidence=self.observation
        self.observation={}
        if 'image' in evidence:
            return evidence
        h=U.GetForegroundWindow()
        if not h:
            return evidence
        if h==evidence.get('dialog'):
            if not (cls(h)=='#32770' and pid(h)==self.live['pid'] and
                    U.GetAncestor(h,3)==U.GetAncestor(self.h,3) and
                    title(h)==evidence['trace'].get('dialogTitle')):
                return evidence
        elif h==self.live.get('listH'):
            if pid(h)!=self.live['listPid'] or title(h)!=self.live['listTitle']:
                return evidence
        elif h!=self.h or pid(h)!=self.live['pid'] or not re.match(r'^CFC(?:$|\s*[-–])',title(h),re.I):
            return evidence
        if U.IsIconic(h) or not U.IsWindowVisible(h):
            return evidence
        box=rect(h)
        info=window_info(h,box)
        frame=grab(box,self.overlay,evidence.setdefault('trace',{}),hwnd=h).convert('RGB')
        if U.GetForegroundWindow()==h and rect(h)==box:
            evidence.update(image=frame,window=info)
        return evidence

    def evidence(self,what):
        if U.GetForegroundWindow()==self.h and pid(self.h)==self.live['pid']:
            box=rect(self.h)
            image=grab(box,self.overlay,hwnd=self.h)
            if U.GetForegroundWindow()!=self.h or rect(self.h)!=box:
                return
            image.save(self.job.folder/f'{self.job.index+1:05d}-{what}-{time.time_ns()}.png',compress_level=1)

    def point(self,p):
        l,t,_,_=rect(self.h)
        return [int(p[0]+l),int(p[1]+t)]

    def local(self,box):
        l,t,_,_=rect(self.h)
        return [box[0]-l,box[1]-t,box[2]-l,box[3]-t]
