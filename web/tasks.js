'use strict';
const labels={
 s7Col:['s7name','s7名称'],
 commentCol:['blockcomment','块注释','comment'],
 cpuCol:['cpu','cpuname','cpu名称','控制器','cpu名字'],
 chartCol:['chart','chartname','cfc','cfcchart','回路','回路名','回路名称','图表','图表名','图表名称','图纸名称','cfc图表','loop','loopname'],
 blockCol:['block','blockname','块','块名','块名称','功能块名称','功能块','块实例名','instancename'],
 typeCol:['type','blocktype','块类型','类型','块类型名称','功能块类型']
};
const demoTasks='CPU\tChart\tBlock\tBlock type\nCPU21\tPUMP_101\tDI_RUN\tCH_DI\nCPU21\tPUMP_101\tDI_FAULT\tCH_DI\nCPU21\tVALVE_202\tDO_OPEN\tCH_DO\nCPU21\tVALVE_202\tDO_CLOSE\tCH_DO\nCPU21\tMOTOR_303\tDI_TRIP\tCH_DI\nCPU21\tPUMP_102\tDI_RUN\tCH_DI';
const listState={source:'粘贴文本',cols:null,rows:[],warning:'',begin:1,end:1,kind:'all',search:'',auto:false,excluded:new Set()};
const colKeys=['typeCol','s7Col','chartCol','blockCol','commentCol','cpuCol','startRow'];
function defaultCols(){
 return Object.fromEntries(colKeys.map(k=>[k,jobs.block.opts[k]??0]))
}
function resetTaskSettings(){
 listState.cols=defaultCols();
 if(pasted)buildTasks(true)
}
const originalColumns={typeCol:1,s7Col:2,chartCol:3,blockCol:4,commentCol:5,cpuCol:0,startRow:1};
const columnLabels={typeCol:'Block type',s7Col:'S7 name',chartCol:'Chart',blockCol:'Block',commentCol:'Block comment',cpuCol:'CPU / Station',startRow:'First data row'};
function renderList(){
 const s=listState;
 if(!s.cols)s.cols=defaultCols();
 const source=card(heading('Display Chart Reference Data',tag('Block Types','blue'))+
 '<div class="pad stack"><div class="spread"><div><b>Reference Data → Create Export File…</b><small class="subline">直接选择西门子导出的 CSV。自动识别英文表头、分号和原始路径。</small></div><div class="right">'+
 btn('importList','导入 CSV 清单','up','primary')+(s.file?btn('reloadList','重新加载','spin'):'')+btn('probe','读取 Block Types','pc')+'</div></div>'+
 (probe?probe.windows.map(w=>'<small class="subline">'+esc(w.title)+'　'+esc(w.charts.join(' · '))+'</small>').join('')+
 probe.lists.map((l,i)=>btn('listUse',l.title+' · '+l.rows.length+' / '+l.count,'list','','data-i="'+i+'"')).join('')+
 probe.warnings.map(w=>note(w,'warn')).join('')+(!probe.lists.length?note('没有可读取的 Block Types 表格。可直接导入 CSV，再在 Block type 列单击起点。','warn'):''):'')+
 '<div class="spread"><small id="taskSource">'+sourceLabel()+'</small>'+btn('sampleList','使用示例','','link')+'</div>'+
 '<textarea id="paste" rows="2" spellcheck="false" placeholder="也可在此粘贴带表头的 Tab 分列数据，或导入 XLSX / TSV / TXT。">'+esc(pasted)+'</textarea>'+
 '<details class="column-editor" '+(pasted&&!s.matrix&&!s.auto?'open':'')+'><summary>Custom · 自定义列号</summary><div class="pad stack"><small>列号从 1 起算。无此列填 0。导出文件有表头时首条数据通常在第 2 行。</small><div class="formgrid">'+
 colKeys.map(id=>'<label class="field">'+columnLabels[id]+'<input id="'+id+'" type="number" placeholder="例如 '+originalColumns[id]+'" min="'+(['chartCol','blockCol','startRow'].includes(id)?1:0)+'" value="'+s.cols[id]+'"></label>').join('')+
 '</div><div class="right">'+btn('presetCols','Block Types 列顺序')+btn('parse','生成清单','list')+'</div></div></details></div>');
 return '<div class="stack">'+source+'<div id="queue">'+queueCard()+'</div></div>'
}
function sourceLabel(){
 const s=listState;
 return esc(s.source)+(s.format?' · '+esc(s.format):'')+' · '+(s.auto?'已识别表头':'按指定列读取')
}
function loadText(text,source,warning='',extra={}){
 if(forms.block?.source==='list')forms.block.items=[];
 pasted=text;Object.assign(listState,{source,warning,kind:'all',search:'',matrix:null,format:'',file:null},extra);
 buildTasks(true);paint()
}
async function readDesktop(){
 await work(async()=>{
   probe=await api('run',{module:'desktop'});
   if(probe.lists.length===1)useList(0);else paint()
 })
}
function useList(index){
 const l=probe.lists[index];
 const rows=(l.headers?.length?[l.headers.join('\t')]:[]).concat(l.rows);
 listState.fromDesktop=true;
 loadText(rows.join('\n'),'CFC · '+l.title,(l.rows.length!==l.count?'读取行数不一致。':'')+'请核对完整范围，虚拟列表可能只包含可见行。')
}
async function readTaskFile(file){
 if(file.size>25*1024*1024)throw new Error('请选择小于 25 MB 的清单。');
 const data=await api('run',{module:'taskfile',files:[await read(file)]});
 listState.fromDesktop=false;
 const fmt=({';':'分号',',':'逗号','\t':'Tab'})[data.delimiter]||'';
 loadText(data.text,file.name,'',{matrix:data.matrix,file,format:[fmt,data.encoding].filter(Boolean).join(' · ')})
}
function importList(){
 pick('.csv,.tsv,.txt,.xlsx',false,files=>work(()=>readTaskFile(files[0])))
}
function detectColumns(lines){
 const normalize=s=>s.trim().toLowerCase().replace(/[\s_./-]/g,'');
 for(let i=0;i<Math.min(5,lines.length);i++){
   const names=lines[i].split('\t').map(normalize);
   const cols={startRow:i+2};
   for(const [key,aliases] of Object.entries(labels)){
      const matches=names.map((n,index)=>aliases.includes(n)?index+1:0).filter(Boolean);
      if(matches.length>1)throw new Error('表头包含多个同类字段，请手动指定列号。');
      cols[key]=matches[0]||0
   }
   if(cols.chartCol&&cols.blockCol)return cols
 }
 return null
}
function buildTasks(auto){
 const s=listState;
 if(forms.block?.source==='list')forms.block.items=[];
 s.rows=[];s.problem='';s.auto=false;s.excluded.clear();s.page=0;
 try{
   const lines=pasted.replace(/^\uFEFF/,'').split(/\r?\n/);
   if(!pasted.trim())return;
   if(lines.length>10002)throw new Error('清单过长，请每批导入不超过 10,000 条。');
   if(auto){
     const detected=jobs.block.opts.detectHeader&&detectColumns(lines);
     const first=lines[0].split('\t');
     const raw=!detected&&first.length>=5&&/^CH_(DI|DO|AI|AO)$/.test(first[0])&&/^F[BC]\d+$/.test(first[1]);
     s.cols=detected||(raw?{...originalColumns}:defaultCols());s.auto=!!detected;
     if(s.cols.commentCol&&s.cols.s7Col&&s.cols.typeCol)s.kind='ready'
   }
   const {cpuCol:a,chartCol:b,blockCol:c,typeCol:t,startRow:n}=s.cols;
   const cols=[a,b,c,t,s.cols.s7Col,s.cols.commentCol].filter(Boolean);
   if(!Object.values(s.cols).every(v=>Number.isInteger(v)&&v>=0)||Math.min(b,c,n)<1||a<0||t<0||Math.max(...cols)>128||new Set(cols).size!==cols.length)throw new Error('请检查列号，列不能重复。');
   const seen=new Map(),rows=[];
   lines.slice(n-1).forEach((line,i)=>{
     if(!line.trim())return;
     const f=line.split('\t').map(v=>v.trim());
     const cpu=a?f[a-1]||'':'',chart=f[b-1]||'',block=f[c-1]||'',type=t?f[t-1]||'':'';
     if(!chart||!block||a&&!cpu||t&&!type)throw new Error('源清单第 '+(n+i)+' 行缺少指定字段，请检查列号。');
     const id=JSON.stringify([cpu,chart.split('\\').filter(Boolean).join('\\'),block]).toLowerCase();
     const item={row:i+n,cpu,chart,block,type,id,duplicate:false,io:type.toUpperCase().replace(/^CH_/,'')};
     if(s.cols.s7Col)item.s7=f[s.cols.s7Col-1]||'';
     if(s.cols.commentCol){
       if(s.cols.commentCol>f.length)throw new Error('第 '+(n+i)+' 行缺少 Block comment 列。');
       item.comment=(s.matrix?.[i+n-1]||f)[s.cols.commentCol-1];
     }
     const temp=chart.split('\\').at(-1).trim().toLowerCase(),tpl=config.tools.block.template.trim().toLowerCase();
     item.template=temp===tpl||temp.replace(/\(\d+\)$/,'')===tpl;
     item.supported=['DI','DO'].includes(item.io)&&!item.template;
     item.custom=!!item.comment?.trim()&&item.comment.trim()!==config.tools.block['comment'+item.io]?.trim();
     item.short=chart.split('\\').at(-1);
     if(seen.has(id)){seen.get(id).duplicate=true;item.duplicate=true}
     seen.set(id,item); rows.push(item)
   });
   if(!rows.length||rows.length>10000)throw new Error('有效任务应为 1 至 10,000 条。');
   s.rows=rows;s.unique=seen.size;resetRange()
 }catch(e){s.problem=e.message}
}
function taskUpdate(el){
 const s=listState;
 if(el.id==='paste'){
   pasted=el.value;s.file=null;s.matrix=null;s.format='';s.warning='';s.source='粘贴文本';s.fromDesktop=false;s.search='';s.kind='all';buildTasks(true);
   colKeys.forEach(k=>$(k).value=s.cols[k])
 }else if(colKeys.includes(el.id)||el.id==='parse'){
   s.cols=Object.fromEntries(colKeys.map(k=>[k,$(k).valueAsNumber]));s.kind='all';buildTasks(false)
 }else if(['begin','end'].includes(el.id)){
   s[el.id]=el.valueAsNumber;s.page=0;return refreshRange()
 }else if(el.id==='taskType'||el.id==='taskFind'){
   s.search=$('taskFind').value;s.kind=$('taskType').value;resetRange();
   $('begin').value=1;$('end').value=s.end;return refreshRange()
 }else if(el.dataset.include){
   if(el.checked)s.excluded.delete(+el.dataset.include);else s.excluded.add(+el.dataset.include);
   return refreshRange()
 }else return false;
 document.querySelector('.column-editor').open=!s.auto;
 $('taskSource').innerHTML=sourceLabel();$('queue').innerHTML=queueCard();return true
}
function filtered(){
 const s=listState,q=s.search.trim().toLowerCase();
 return s.rows.filter(r=>(s.kind==='all'||(s.kind==='ready'?r.supported&&!r.duplicate:r.io===s.kind))&&(!q||[r.cpu,r.chart,r.block,r.s7||'',r.comment||''].some(v=>v.toLowerCase().includes(q))))
}
function resetRange(){
 const s=listState,n=filtered().length;
 s.begin=1;s.end=Math.min(jobs.block.opts.batch||n,n);s.page=0
}
function itemStatus(r){
 if(r.template)return '模板 · 排除';
 if(r.duplicate)return '重复待核';
 if(!r.supported&&r.io)return '只读';
 if('comment' in r)return r.custom?'迁移注释':'保留模板注释';
 const items=jobs.block.result?.items||[];
 const expected=(r.cpu?r.cpu+'__':'')+r.chart+'__'+r.block;
 const match=items.filter(i=>i.name.replace(/\.[^.]+$/,'')===expected);
 if(match.length>1)return '多图待核';
 if(!match.length)return '待预检';
 const v=match[0];
 if(v.error||v.issues.length||v.targetIssues.length)return '截图待复核';
 if(r.type&&r.type.toUpperCase().replace(/^CH_/,'')!==v.kind)return '类型不符';
 return v.target.state==='matched'?'图像已核对':'仅旧块已查'
}
function queueCard(){
 const s=listState;
 if(!s.rows.length)return s.problem?note(s.problem,'warn'):'';
 const eligible=s.rows.filter(r=>r.supported&&!r.duplicate);
 const summary=metrics({'原始记录':s.rows.length,'可选 CH_DI':eligible.filter(r=>r.io==='DI').length,'可选 CH_DO':eligible.filter(r=>r.io==='DO').length,'迁移注释':eligible.filter(r=>r.custom).length});
 return card(heading('Block Types · '+eligible.length+' 个可选','<div class="right">'+btn('queue','导出所选清单','down')+btn('useQueue','用于执行','run','primary')+'</div>')+
 summary+(s.warning?note(s.warning,'warn'):'')+'<div class="range"><input id="taskFind" placeholder="搜索 Chart / Block / 注释" value="'+esc(s.search)+'">'+
 '<select id="taskType" aria-label="筛选类型">'+[['ready','可替换 DI / DO'],['all','全部类型'],['DI','CH_DI'],['DO','CH_DO'],['AI','CH_AI · 只读'],['AO','CH_AO · 只读']].map(([k,label])=>'<option value="'+k+'" '+(s.kind===k?'selected':'')+'>'+label+'</option>').join('')+'</select>'+
 '<label>从第 <input id="begin" type="number" min="1" value="'+s.begin+'"></label><label>到第 <input id="end" type="number" min="1" value="'+s.end+'"> 条</label>'+
 btn('onlyFirst','仅首项')+btn('first','前 5 条')+btn('all','全选')+btn('none','取消全选')+btn('invert','反选')+'</div><div id="rangeView">'+rangeHTML()+'</div>')
}
function part(){
 const s=listState,items=filtered();
 if(!items.length)throw new Error('没有符合筛选条件的条目。');
 if(!Number.isInteger(s.begin)||!Number.isInteger(s.end)||s.begin<1||s.begin>s.end||s.end>items.length)throw new Error('范围应在第 1 条到第 '+items.length+' 条之间。');
 return items.slice(s.begin-1,s.end)
}
function selectable(r){return !r.template&&(!r.io||r.supported)&&!r.duplicate}
function rangeHTML(){
 const s=listState;
 try{
   const items=part(),page=items.slice(s.page*50,(s.page+1)*50);
   const rows=page.map(r=>'<tr><td><input type="checkbox" data-include="'+r.row+'" aria-label="包含第 '+r.row+' 行" '+(!selectable(r)?'disabled':s.excluded.has(r.row)?'':'checked')+'></td>'+
    [r.row,r.type,r.s7,r.short,r.block,r.comment,r.cpu,itemStatus(r)].map((v,j)=>'<td title="'+esc(j===3?r.chart:v)+'">'+esc(v)+'</td>').join('')+'</tr>').join('');
   return '<div class="scroll"><table><thead><tr>'+['选用','#','Block type','S7 name','Chart','Block','Block comment','CPU / Station','处理'].map(v=>'<th>'+v+'</th>').join('')+'</tr></thead><tbody>'+rows+'</tbody></table></div>'+
   '<div class="pager spread"><small>已选 '+items.filter(r=>selectable(r)&&!s.excluded.has(r.row)).length+' 条 · 第 '+(1+s.page)+' / '+Math.ceil(items.length/50)+' 页</small><div class="right">'+btn('taskPrev','上一页','','',s.page?'':'disabled')+btn('taskNext','下一页','','',items.length>(s.page+1)*50?'':'disabled')+'</div></div>'+
   '<div class="pref-foot">悬停 Chart 可查看完整路径。模板、重复项和不支持的类型不参与执行。选择范围仅针对当前筛选。</div>'
 }catch(e){return note(e.message,'warn')}
}
function refreshRange(){
 if(forms.block?.source==='list')forms.block.items=[];
 $('rangeView').innerHTML=rangeHTML();return true
}
function taskCommand(cmd,i){
 const s=listState;
 switch(cmd){
 case 'probe':readDesktop();break;
 case 'presetCols':{
   const h=detectColumns(pasted.split(/\r?\n/));
   s.cols={...originalColumns,startRow:h?.startRow||1};s.kind='ready';
   buildTasks(false);paint();break
 }
 case 'reloadList':importList();break;
 case 'none':case 'invert':
   try{for(const r of part())if(selectable(r)){
     if(cmd==='invert'&&s.excluded.has(r.row))s.excluded.delete(r.row);else s.excluded.add(r.row)
   }refreshRange()}catch(e){error(e.message)}
   break;
 case 'sampleList':s.fromDesktop=false;loadText(demoTasks,'示例清单');break;
 case 'importList':importList();break;
 case 'listUse':useList(i);break;
 case 'parse':taskUpdate({id:'parse'});break;
 case 'onlyFirst':case 'first':case 'all':
   s.begin=1;s.end=Math.min(cmd==='onlyFirst'?1:cmd==='first'?5:Infinity,filtered().length);s.page=0;s.excluded.clear();
   $('begin').value=1;$('end').value=s.end;refreshRange();break;
 case 'taskNext':case 'taskPrev':s.page+=cmd==='taskNext'?1:-1;refreshRange();break;
 case 'queue':
   try{
     const rows=part().filter(r=>!s.excluded.has(r.row)).map(r=>[r.row,r.cpu,r.type,r.s7,r.chart,r.block,r.comment,itemStatus(r)]);
     if(!rows.length)throw new Error('请至少选择一条记录。');
     reportFile('list',{headers:['源行','CPU','回路','块名称','类型','状态'],rows,source:s.source,warning:s.warning},
                {columns:s.cols,begin:s.begin,end:s.end,search:s.search,type:s.kind})
   }catch(e){error(e.message)}
   break;
 default:return false
 }
 return true
}
