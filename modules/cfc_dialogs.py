"""Match only owned CFC confirmations associated with the immediately preceding action."""
import re
import time

from .operations import require
from .windows import U, pid, cls, value, title, listing, send, one


def label(text):
    return re.sub(r'\s*\([a-z]\)$','',text.replace('&','').strip().casefold())


def delete_question(question,name,chart=None):
    """Accept one named block or a generic selection, never a different named object."""
    text=' '.join(question.split()).strip(' ?.！!。？')
    if chart:
        path=re.escape(chart+'\\'+name)
        text=re.sub(r'(?<![\w\\/])'+path+r'(?![\w\\/])',lambda _:name,text,flags=re.I)
    text=text.replace('“','"').replace('”','"').replace('‘',"'").replace('’',"'")
    item=r"""(?:["']?"""+re.escape(name)+r"""["']?)"""
    prefix=r'(?:(?:do you (?:really )?(?:want|wish) to|are you sure (?:that )?you want to|should (?:we|i)) )?delete '
    target=r'(?:the |this )?(?:(?:currently )?(?:selected|marked) )?(?:block|object|item|selection)'
    generic=r'(?:the )?(?:(?:currently )?(?:selected|marked) )(?:blocks?|objects?|items?|(?:block|object|item)\(s\))'
    named=r'(?:(?:'+target+r')\s*:?\s*)?'+item
    if re.fullmatch(prefix+'(?:'+target+'|'+generic+'|'+named+')',text,re.I):
        return True
    if re.fullmatch(r'(?:the )?(?:selected )?(?:block|object|item)\s+'+item+
                    r' (?:will|is to) be deleted[.!] (?:continue|do you want to continue)',text,re.I):
        return True
    return bool(re.fullmatch(r'(?:是否|确实要|是否确实要|确定要|确认|您是否要|是否要)?删除(?:当前)?(?:选中|所选|选定)?(?:的)?'
                             r'(?:(?:块|对象|模块)(?:\s*[:：]?\s*'+item+r')?|'+item+r')(?:吗)?',text,re.I))


class Confirmations:
    def dialog_info(self,h,action):
        require(h and cls(h)=='#32770' and pid(h)==pid(self.h)
                and U.GetAncestor(h,3)==U.GetAncestor(self.h,3),
                '前台弹窗不属于当前 CFC，未发送确认。')
        self.guard(h)
        controls=listing(h)
        buttons=[(k,label(value(k))) for k in controls if cls(k)=='Button' and U.IsWindowEnabled(k)]
        question=' '.join(value(k).strip() for k in controls if cls(k)=='Static').strip()
        self.observation={'dialog':h,'trace':dict(stage=action,dialogTitle=title(h),question=question[:500],
                                       buttons=[s for _,s in buttons])}
        self.guard(h)
        return question,buttons

    def wait_result(self,timeout):
        deadline=time.monotonic()+timeout
        while True:
            self.job.check()
            h=U.GetForegroundWindow()
            if h and h!=self.h:
                return h
            if h==self.h and U.IsWindowEnabled(h) and time.monotonic()>=deadline:
                self.guard()
                return self.h
            require(time.monotonic()<deadline+1,'没有等到 CFC 窗口或确认框，未发送额外输入。')
            self.wait(.05)

    def predecessor_enter(self):
        h=self.wait_result(.25)
        if h!=self.h:
            question,buttons=self.dialog_info(h,'前驱确认')
            message=title(h)+' '+question
            require(re.search(r'predecessor|insertion position|插入位置|前驱',message,re.I)
                    and not re.search(r'delet|remov|error|failed|cannot|删除|出错|失败|不能',message,re.I),
                    '弹窗与插入前驱不符，请人工核对。')
            ok=one((k for k,text in buttons if text in ('ok','yes','确定','是')),'前驱确认按钮不唯一。')
            default=send(h,0x400)
            require(default>>16==0x534b and (default&0xffff)==U.GetDlgCtrlID(ok),
                    '前驱对话框的默认按钮不是确认，请人工核对。')
        self.keys(13,h=h)
        # Some builds open the selected block's properties on Enter when
        # the predecessor command has completed without a modal dialog.
        after=self.wait_result(.20)
        if after!=self.h:
            self.dialog_info(after,'前驱回车后')
            suffix=self.template+'\\'+self.item['block']
            require(re.match(r'^Properties\s*-\s*Block\b',title(after),re.I)
                    and title(after).endswith(suffix)
                    and value(self.field(after,'Name'))==self.item['block'],
                    '前驱确认后仍有弹窗，请检查前驱及窗口内容。')
            self.button(after,{'cancel','取消'})
        self.guard()
        self.observation={}

    def delete_yes(self,selection):
        h=self.wait_result(1.2)
        if h==self.h:
            return
        question,buttons=self.dialog_info(h,'删除确认')
        caption=title(h).strip()
        require(selection.get('block')==self.item['block'] and selection.get('blockType')=='CH_'+self.io
                and min(selection.get('nameScore',0),selection.get('typeScore',0))>=.985,
                '缺少本次删除前的旧块截图核验，未确认。')
        # Packet 134112: CFC uses a custom text area for Delete (254:61034).
        # Only this exact owned prompt may lack readable Static text.
        field_prompt=(not question and caption=='Delete (254:61034)' and len(buttons)==2
                      and sorted(s for _,s in buttons)==['no','yes'])
        readable=bool(re.search(r'CFC|Delete|删除',caption,re.I)
                      and delete_question(question,self.item['block'],self.template))
        self.observation['trace'].update(selection=selection,knownDelete=field_prompt)
        require(field_prompt or readable,'删除提示与目标不符，请核对现场。未点击 Yes 或 No。')
        yes=one((k for k,text in buttons if text in ('yes','是')),'未找到唯一的 Yes 按钮。')
        one((k for k,text in buttons if text in ('no','否')),'未找到唯一的 No 按钮。')
        require(all(s in ('yes','是','no','否','help','帮助','cancel','取消') for _,s in buttons),
                '删除框还包含未识别的操作，未确认。')
        self.guard(h)
        require(U.GetAncestor(yes,2)==h and U.IsWindowEnabled(yes) and title(h).strip()==caption
                and label(value(yes)) in ('yes','是') and pid(h)==pid(self.h)
                and U.GetAncestor(h,3)==U.GetAncestor(self.h,3),'删除确认按钮或所属窗口已经变化。')
        self.keys(0x59,h=h)  # Original script: Delete followed by one Y.
        self.job.log('删除确认已按 Y · '+self.item['block'])
        for _ in range(20):
            if U.GetForegroundWindow()!=h:
                break
            self.wait(.05)
        require(U.GetForegroundWindow()!=h,'按 Y 后确认框仍在，请人工核对。不会改用鼠标或重复按键。')
        self.guard()
        self.observation={}
