"""Recoverable operations on individual CFC objects. All coordinates belong to a desktop adapter."""
from dataclasses import dataclass

class Review(RuntimeError):
    """Desktop input must stop until the operator has reviewed the object."""

def require(value, message):
    if not value:
        raise Review(message)
    return value

@dataclass(frozen=True)
class Operation:
    block: str
    path: tuple
    method: str
    source: str
    value: str = ''
    after: tuple = ()

def operations(rows):
    actions=[]
    for row in rows:
        if row['action'] not in ('constant','move'):
            continue
        constant=row['action']=='constant'
        path=(row['target'],'Value') if constant else (row['target'],)
        dependencies=('SIM_I',) if row['name']=='SIM_ON' and constant else ()
        actions.append(Operation('copy',path,row['action'],row['name'],row['value'],dependencies))
    return sorted(actions,key=lambda op: (bool(op.after),op.method!='move'))

def comment_for(io,original,template,opts):
    require(isinstance(original,str) and isinstance(template,str),'无法读取实例 Comment。')
    norm=lambda s:s.replace('\r\n','\n').strip()
    default=norm(opts['comment'+io])
    if not norm(original):
        return template
    require(default,'请先核对并设置该类型的默认 Comment。')
    return template if norm(original)==default else original

def transfer(device,op,job,opts):
    name=op.source+' → '+'.'.join(op.path)
    key='pin:'+op.source
    for attempt in range(opts['retries']+1):
        job.step('核对 '+name+(' · 重试 '+str(attempt) if attempt else ''))
        src,dst=device.wire_state(op)
        if not src and dst:
            break
        require(src and not dst,'接线状态不明确，请检查 '+name)
        if job.data.get(key):
            raise Review('先前已转接的管脚状态发生变化，请人工核对 '+name)
        job.before('转接 '+name,attempt=attempt)
        device.transfer(op)
        src,dst=device.wire_state(op)
        if not src and dst:
            break
        require(src and not dst,'接线结果不明确，停止重试 '+name)
    else:
        raise Review('转接失败，保留旧块。请手动处理后继续 '+name)
    if not job.data.get(key):
        job.save('本端已转接，远端未逐一核实 · '+name,**{key:True},remoteUnchecked=True)

def stage_old(device,item,job,opts):
    """The independent drag test ends here, before the insertion command."""
    d=job.data
    job.step('定位回路及模板')
    device.bind(item,d)
    if not d.get('original'):
        original=device.read_original()
        require(original['name']==item['block'],'旧块实例名与任务不一致。')
        if 'comment' in item:
            require(original['comment']==item['comment'],'Block comment 与现场不符，请重新导出清单。')
        if 'templateComment' in original:
            original['desired']=comment_for(item['io'],original['comment'],original['templateComment'],opts)
        job.save('已核对实例、模板和工作区',original=original)
    if not d.get('staged'):
        job.once('staged','移动旧块到暂存区',device.stage)

def replace(device,item,job,opts):
    """A resumed action is always re-observed. Never replay an uncertain copy/delete."""
    d=job.data
    require(job.spec.get('mode')!='stage' and not job.spec.get('probe'),'独立测试不能进入替换流程。')
    if d.get('closing') and device.closed_after_verify(item):
        job.save('完成替换并复核')
        return
    stage_old(device,item,job,opts)
    if not d.get('plan'):
        rows=device.read_connections()
        require(rows and not any(p['action']=='review' for p in rows),'发现未确认的管脚或常量。')
        job.save('已核对接线与仿真常量',plan=rows)
    if not d.get('copy'):
        job.once('predecessor','设置插入前驱 · Shift + F11 → Enter',device.predecessor)
        job.once('copy','复制并重新定位模板副本',device.copy)
    if 'templateComment' not in d['original']:
        # A missing template comment means "leave that control untouched".
        # Never substitute the truncated comment visible on a CFC block.
        comment=d['copy'].get('comment')
        desired=comment_for(item['io'],d['original']['comment'],comment or '',opts)
        job.save('已核对名称与注释规则',original=dict(d['original'],templateComment=comment,
                 desired=desired if desired or comment is not None else None))
    actions=operations(d['plan'])
    if not d.get('deleted'):
        # find_copy has just read the temporary name. On a resume the
        # template, old block and copy identities must be acquired afresh.
        if not getattr(device,'fresh_copy',False):
            device.verify_pair()
            device.read_copy()
        for op in actions:
            if op.method=='move':
                transfer(device,op,job,opts)
            else:
                key='const:'+op.source
                job.step('回读 '+'.'.join(op.path))
                if device.constant(op)!=op.value:
                    job.before('写入 '+'.'.join(op.path))
                    device.constant(op,write=True)
                    require(device.constant(op)==op.value,'结构体 Value 回读失败。')
                job.save('已核实 '+'.'.join(op.path),**{key:True})
        job.step('删除前核对块头、名称、注释来源和接线')
        device.verify_pair()
        device.check_fields(d['original'])
        for op in actions:
            if op.method=='move':
                require(device.wire_state(op)==(False,True),'删除前发现转接不完整 '+op.source)
            else:
                require(device.constant(op)==op.value,'删除前常量复核失败。')
        device.check_remaining(actions)
        job.once('deleted','删除已核实的旧块',device.delete_old)
    if not d.get('renamed'):
        job.once('renamed','恢复 Name 与有效 Comment',device.rename)
    if not d.get('returned'):
        job.once('returned','将新块归位',device.return_block)
    job.step('核对归位与 SIM')
    device.verify_final(actions)
    device.finish()
    job.save('完成替换并复核')
