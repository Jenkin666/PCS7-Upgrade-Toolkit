"""Read CFC labels without opening the block Properties window."""
from .operations import require
from .reference import canonical_chart
from .row_vision import tight,render,compare


def caption(rgb,box,blue,outer=False,second=False):
    # Selected old rectangles exclude the black outline. target.inspect()
    # returns an outer rectangle including it.
    x,y,w,_=box
    if outer:
        x+=1
        y+=1
        w-=2
    if second:
        area=rgb[y+17:y+33,x:x+w//2-3]
    else:
        area=rgb[y:y+(18 if w>=153 else 13),x:x+w]
    return tight(area[:,:,0] if blue else 255-area[:,:,1])


def match(ink,text,blue):
    return max(compare(ink,render(text,'Courier New',size,blue)) for size in (12,11,13,10))


def verify_old(rgb,box,item,original,*,blue=True):
    name=item['block']
    kind='CH_'+item['io']
    require(original['name']==name and original['comment']==item.get('comment',''),
            '任务名称或注释已变化，请核对清单。')
    if original.get('binding'):
        require(original['binding']==binding(item),'回路、类型、块名或清单行已变化。')
    name_score=match(caption(rgb,box,blue),name,blue)
    type_score=match(caption(rgb,box,blue,second=True),kind,blue)
    require(name_score>=.985,'暂存旧块名称与任务 '+name+' 不一致或显示不完整。请核对选中行和缩放。')
    require(type_score>=.985,'暂存旧块类型与 '+kind+' 不匹配，请核对模板和回路。')
    return dict(block=name,blockType=kind,nameScore=name_score,typeScore=type_score)


def binding(item):
    return [canonical_chart(item['chart']),item['block'],item['io'],item.get('row')]


def copy_label(rgb,found,names):
    blue=found['selected']
    ink=caption(rgb,found['rect'],blue,outer=True)
    matches=[name for name in dict.fromkeys(names) if match(ink,name,blue)>=.985]
    require(len(matches)==1,'截图无法唯一核实副本实例名，请检查块头是否完整、缩放或遮挡。')
    return matches[0]


def temporary_name(rgb,found,template):
    # PCS 7 assigns a numeric suffix when the template is copied. Only use a
    # value after its complete rendered label has matched the screen uniquely.
    blue=found['selected']
    ink=caption(rgb,found['rect'],blue,outer=True)
    names=[]
    for prefix in (template,template+'_'):
        for n in range(1,100):
            name=prefix+str(n)
            if len(name)>16:
                break
            if compare(ink,render(name,'Courier New',12,blue))>=.985:
                names.append(name)
    require(len(names)==1,'新副本的临时名与模板编号不匹配，请检查右侧副本和缩放。')
    return names[0]
