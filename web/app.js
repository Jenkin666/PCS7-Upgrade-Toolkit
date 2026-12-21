'use strict';
const $=id=>document.getElementById(id);
const paths={
 settings:'M3 8h5m5 0h8M3 16h9m5 0h4M8 5h5v6H8zM12 13h5v6h-5z',
 sliders:'M4 5h16M4 12h16M4 19h16M9 3v4M15 10v4M8 17v4',
 focus:'M4 9V4h5m6 0h5v5m0 6v5h-5m-6 0H4v-5M9 9h6v6H9z',
 next:'M4 12h16m-6-6 6 6-6 6',
 block:'M3 3h7v7H3z M14 14h7v7h-7z M10 6h7v5m-3-3 3 3 3-3 M14 18H7v-5m-3 3 3-3 3 3',
 tag:'M3 4h13v16H3z M3 9h13M8 9v11M3 14h8 M13 15h9m-3-3 3 3-3 3',
 layout:'M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z',
 sync:'M3 7h17l-4-4m4 14H3l4 4M3 7v4m17 6v-4',
 clock:'M3 12a9 9 0 1 0 3-6.7L3 8m0-5v5h5m4-1v5l4 2',
 info:'M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M12 11v5M12 7v.5',
 run:'M6 4l13 8-13 8z',
 up:'M12 16V3m-5 5 5-5 5 5M4 15v5h16v-5',
 down:'M12 3v13m-5-5 5 5 5-5M4 16v5h16v-5',
 check:'M3 12l6 6L21 6',
 list:'M9 5h12M9 12h12M9 19h12M3 5h1M3 12h1M3 19h1',
 view:'M2 12q10-16 20 0-10 16-20 0 M15 12a3 3 0 1 1-6 0 3 3 0 1 1 6 0',
 pc:'M3 4h18v12H3zM12 16v4m-5 0h10',
 shield:'M12 2 3 6v5q0 7 9 11 9-4 9-11V6z M8 12l3 3 5-6',
 spin:'M3 12a9 9 0 0 1 16-6l2 3m0-6v6h-6M21 12a9 9 0 0 1-16 6l-2-3m0 6v-6h6',
 power:'M12 2v10m-6-7a9 9 0 1 0 12 0'
};
const modules={
 settings:['','全局设置','选择要使用的工具，管理默认入口和本地设置。'],
 clock:['','运行记录','查看已保存的桌面任务、恢复断点，或下载本次预检报告。'],
 info:['','使用说明','PCS 7 Upgrade Toolkit · v1.0.12']
};
const icon=k=>k?'<svg class="ico" viewBox="0 0 24 24" aria-hidden="true"><path d="'+paths[k]+'"/></svg>':'';
const esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const btn=(cmd,text,ico='',cls='',extra='')=>'<button type="button" data-cmd="'+cmd+'" class="'+cls+'" '+extra+'>'+icon(ico)+esc(text)+'</button>';
const tag=(s,c='')=>'<span class="tag '+c+'">'+esc(s)+'</span>';
const note=(s,c='')=>'<div class="note '+c+'">'+esc(s)+'</div>';
const heading=(left,right='')=>'<div class="heading"><h2>'+left+'</h2>'+right+'</div>';
const card=(html,cls='')=>'<div class="card '+cls+'">'+html+'</div>';
const empty=(title,text)=>'<div class="empty">'+icon('info')+'<h2>'+esc(title)+'</h2>'+esc(text)+'</div>';
const metrics=(obj,gold=false)=>'<div class="summary">'+Object.entries(obj).map(([key,v],i)=>'<div class="metric '+(gold&&i===3&&v?'gold':'')+'"><strong>'+esc(v)+'</strong><span>'+esc(key)+'</span></div>').join('')+'</div>';
const table=(cols,rows)=>'<div class="scroll"><table><thead><tr>'+cols.map(c=>'<th>'+esc(c)+'</th>').join('')+'</tr></thead><tbody>'+rows.map(row=>'<tr>'+row.map(v=>'<td title="'+esc(v)+'">'+esc(v)+'</td>').join('')+'</tr>').join('')+'</tbody></table></div>';
const select=(name,pairs,v)=>'<select aria-label="'+name+'" data-opt="'+name+'">'+pairs.map(([id,t])=>'<option value="'+id+'" '+(id===v?'selected':'')+'>'+t+'</option>').join('')+'</select>';
const jobs={};
let route='block',tab='pins',busy=false,exited=false,records=[],probe=null,pasted='',timer;
const state=()=>jobs[route];
const token=location.hash.slice(1)||sessionStorage.getItem('session');
if(location.hash){sessionStorage.setItem('session',token);history.replaceState(null,'',location.pathname)}
function toast(s){
 $('toast').textContent=s;$('toast').hidden=false;clearTimeout(timer);timer=setTimeout(()=>$('toast').hidden=true,3100)
}
function error(s=''){
 $('notice').hidden=!s;$('notice').textContent=s;
 if(s)$('notice').scrollIntoView({block:'nearest'})
}
function modal(title,html){
 $('modalTitle').textContent=title;$('modalBody').innerHTML=html;$('dialog').showModal()
}
function status(b){
 busy=b;document.body.classList.toggle('busy',b);
 $('status').innerHTML=b?icon('spin')+' 正在本机处理':icon('shield')+' 仅本机访问';
}
async function api(path,payload={}){
 const resp=await fetch('/api/'+path,{method:'POST',headers:{'X-Session':token,'Content-Type':'application/json'},body:JSON.stringify(payload)});
 const result=await resp.json();
 if(!resp.ok) throw new Error(result.error||'本地请求失败。');
 return result
}
async function work(fn){
 if(busy||exited)return;
 error();status(true);
 try{await fn()}catch(e){error(e.message==='Failed to fetch'?'本地服务已断开，请重新启动程序。':e.message)}
 finally{if(!exited)status(false)}
}
function download(filename,content,type){
 const a=document.createElement('a'),url=URL.createObjectURL(new Blob([content],{type}));
 a.href=url;a.download=filename;a.click();setTimeout(()=>URL.revokeObjectURL(url),30000);
}
function reportFile(k,result,opts){
 const data=JSON.stringify({version:catalog.version,module:k,params:opts,result},(key,v)=>['image','targetImage','workbook','learned'].includes(key)?undefined:v,2);
 download('PCS7_'+k+'_'+Date.now()+'.json',data,'application/json')
}
const bytes=base64=>Uint8Array.from(atob(base64),c=>c.charCodeAt(0));
function read(file){
 return new Promise((ok,no)=>{
   const r=new FileReader();r.onload=()=>ok({name:file.name,content:r.result.split(',')[1]});
   r.onerror=()=>no(new Error('文件读取失败，请重新选择。'));r.readAsDataURL(file)
 })
}
function pick(accept,multiple,cb){
 const input=document.createElement('input');input.type='file';input.accept=accept;input.multiple=multiple;
 input.onchange=()=>{if(input.files.length)cb(Array.from(input.files))};input.click()
}
function dirty(s){
 s.result=null;s.index=0;s.page=0;
}
async function run(write=false,quiet=false){
 const k=route,s=state();
 if(!s||write&&!s.result)return;
 await work(async()=>{
   if(!s.demo){
      if(!s.files[0]||(k==='sync'&&!s.files[1]))throw new Error('请选择全部输入文件。');
      if(s.files.reduce((sum,f)=>sum+f.size,0)>25*1024*1024||s.files.length>20)throw new Error('每批最多 20 个文件，总大小不超过 25 MB。');
   }
   const files=s.demo?[]:await Promise.all(s.files.map(read));
   const report=await api('run',{module:k,options:s.opts,files,demo:s.demo,write});
   if(write){
     if(!report.workbook)throw new Error('没有符合条件的写入项，请检查预览及参数。');
     const out=(s.demo?'DEMO_'+k:s.files.at(-1).name.replace(/\.xlsx$/i,''))+'_Final_'+Date.now()+'.xlsx';
     download(out,bytes(report.workbook),'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet');
     delete report.workbook
   }
   s.result=report;s.index=0;s.page=0;
   const {workbook,...clean}=report;
   records.unshift({time:new Date().toLocaleTimeString('zh-CN'),k,write,opts:{...s.opts},result:clean});
   if(records.length>12)records.pop();
   paint();
   if(write)toast("已生成新工作簿，请查看浏览器下载。");
   else if(!quiet)toast('已完成本机检查。')
 })
}
function nav(){
 $('toast').hidden=true;
 for(const [id,keys] of [['tools',visible()],['more',['settings','clock','info']]]){
   $(id).innerHTML=keys.map(k=>'<button data-cmd="nav" data-key="'+k+'" class="'+(route===k?'active':'')+'">'+icon(k)+modules[k][1]+'<span class="num">'+modules[k][0]+'</span></button>').join('')
 }
}
function paint(){
 nav();
 const s=state(),m=modules[route],isCfc=['block','layout'].includes(route);
 $('title').textContent=m[1];$('desc').textContent=m[2];
 $('crumb').innerHTML=(s?'升级工具':'工作区')+'<span>/</span><b>'+m[1]+'</b>';
 const params=s&&tab==='params',calibrating=route==='block'&&tab==='calibrate';
 let controls='',html='';
 if(s){
   if(isCfc&&tab==='execute'){html=renderExecution()}
   else if(params){controls=editButtons();html=renderPrefs()}
   else if(calibrating){
     controls='<small id="editHint">'+(changed?'有未保存的修改':'')+'</small>'+btn('commit','保存设置','check','primary',cal?.result?'':'disabled');
     html=renderCalibration()
   }else if(route==='block'&&tab==='list'){
     controls=btn('execute','返回执行任务','run');html=renderList()
   }else{
     controls=(s.result?btn('export','导出报告','down'):'')+btn('run',isCfc?'运行预检':'预览差异','run','primary');
     html=({block:renderBlock,tag:renderExcel,sync:renderExcel,layout:renderLayout})[route]()
   }
 }else if(route==='settings'){controls=editButtons();html=renderGeneral()}
 else html=route==='clock'?'<div class="stack"><div id="incidentHistory"></div><div id="runHistory"></div>'+renderHistory()+'</div>':renderInfo();
 $('actions').innerHTML=controls;
 $('content').innerHTML=(s?toolTabs():'')+html;
 if(calibrating)bindScene();
 if(tab==='params')refreshTuning();
 if(route==='clock'){historyLoad();incidentHistory()}
 if(tab==='execute')showProgress();
}
function imageToolbar(){
 const s=state(),block=route==='block';
 const option=block?select('io',[['AUTO','自动识别'],['DI','仅 CH_DI'],['DO','仅 CH_DO']],s.opts.io):select('filter',[['all','全部候选'],['outside','仅越界'],['blue','仅蓝色块']],s.opts.filter);
 return card('<div class="toolbar">'+btn('image',block?'选择截图':'选择概览图','up')+'<div class="grow row">'+(s.demo?tag('示例数据','blue')+'<small>局部识别样本</small>':'<small>'+esc(s.files.length>1?s.files.length+' 张截图':s.files[0]?.name)+'</small>'+btn('demo','恢复示例','','link'))+'</div><label>'+(block?'块类型':'筛选')+option+'</label></div>')
}
function renderBlock(){
 const s=state();
 const items=s.result?.items||[],v=items[s.index];
 if(!v)return '<div class="stack">'+imageToolbar()+card(empty('等待预检','在原始缩放下选中旧块，保留两侧连线。每张截图仅放一个目标块，支持批量选择。'))+'</div>';
 const tasks=card(heading('预检清单',tag(items.length+' 项','gray'))+'<div class="tasklist">'+items.map((r,i)=>
   '<button data-cmd="item" data-i="'+i+'" class="task '+(s.index===i?'active':'')+'"><span class="num">'+String(i+1).padStart(2,'0')+'</span><span class="grow"><span class="code">'+(r.error?'未识别':'CH_'+r.kind)+'</span><small>'+esc(r.name)+'</small></span>'+(r.error?tag('异常','error'):(r.issues.length||r.targetIssues.length)?tag('待复核','warn'):tag('已匹配'))+'</button>').join('')+'</div>');
 const evidence=v.error?'':card(heading('识别区域',btn('shot','放大','view','link'))+'<div class="checklist"><button class="photo-preview" data-cmd="shot"><img alt="带管脚标记的选中块" src="'+v.image+'"></button><p>识别框 · '+v.rect.join(' / ')+'</p><p>源管脚按截图识别，落点见管脚明细。</p></div>','evidence');
 const dest=v.targetImage?card(heading('新块 · '+v.target.kind+' / '+(v.target.kind==='DI'?'Pcs7DiIn':'Pcs7DiOu'),btn('newShot','放大','view','link'))+
  '<div class="checklist"><button class="photo-preview" data-cmd="newShot"><img alt="新块目标位置" src="'+v.targetImage+'"></button><p>'+esc(v.target.state==='mismatch'?'类型不符，未分配目标坐标。':'已定位的转接点以绿色圆点标出。')+'</p></div>','evidence'):'';
 const panel=v.error?card(empty('本项未通过预检',v.error)):renderMapping(v);
 return '<div class="stack">'+imageToolbar()+'<div class="work"><div class="stack">'+tasks+evidence+dest+'</div><div class="stack">'+panel+'</div></div></div>'
}
const actions={move:'拟转接',constant:'复制常量',review:'待复核',idle:'不迁移'};
function renderMapping(v){
 const active=v.rows.filter(r=>r.action!=='idle');
 const nodes=active.map((r,i)=>{
   const last=(i===active.length-1?' last':'')+(r.targetPoint?' located':'');
   const missing=!r.targetPoint&&v.target.state!=='off'&&['move','constant'].includes(r.action);
   return '<div class="node'+last+'">'+esc(r.name)+'<small>'+r.side.toUpperCase()+'</small></div><div class="line '+(missing?'review':r.action)+'"><i></i>'+(missing?'未核实':r.targetPoint?'已定位':actions[r.action])+'<b></b></div><div class="node'+last+'">'+(r.target&&r.action!=='review'?esc(r.target):'<span class="no-target">—</span>')+'</div>'
 }).join('');
 const graph='<div class="map"><div class="map-grid"><div class="node top">CH_'+v.kind+'<small>原块</small></div><div></div><div class="node top new">'+v.kind+'<small>计划目标</small></div>'+nodes+'</div>'+(active.length?'':'<div class="empty">没有需要迁移的接线。</div>')+'</div>';
 const warnings=[...v.issues,...v.targetIssues];
 const detail=card('<details><summary>查看全部管脚明细 · '+v.rows.length+' 项</summary>'+table(['管脚','方向','连线','常量','匹配度','建议','目标名','源坐标','新块坐标','目标分数','线长 px','首选分差'],v.rows.map(r=>[r.name,r.side==='in'?'输入':'输出',r.connected?'已接线':'未接线',r.value||'—',(r.score*100).toFixed(1)+'%',actions[r.action],r.target||'—',r.sourcePoint.join(', '),r.targetPoint?.join(', ')||'—',r.targetScore?.toFixed(3)||'—',r.length,r.margin]))+'</details>');
 const hints=[];
 if(warnings.length)hints.push(note(warnings.map(w=>w.replace(/。$/,'')).join(' / ')+'。请核实后再处理。','warn'));
 if(v.target.state==='off')hints.push(note(v.target.message,'neutral'));
 const verified=v.target.state==='matched'||v.target.state==='incomplete';
 const summary='<div class="verify-strip">'+(verified?tag('新块 '+v.target.kind+' · 已定位 '+v.verified+' 个目标管脚'):tag(v.target.state==='off'?'仅检查旧块':'目标未核实','warn'))+
   '<small>'+v.screen+' · '+(Object.keys(v.zones).length?'按标定范围识别':'全图识别')+'</small></div>';
 return card(heading('管脚迁移预览',tag('只读预检','gray')+'<div class="right">'+btn('shot','查看原块','view','link')+(v.targetImage?btn('newShot','查看新块','view','link'):'')+'</div>')+
 metrics({'识别管脚':v.rows.length,'拟转接':v.moved,'已定位':v.verified,'待复核':warnings.length},true)+summary+graph+
 '<div class="pad stack">'+hints.join('')+'<div class="hint">坐标为截图像素。预检不操作 CFC，未核验连线远端或工程逻辑。</div></div>')+detail
}

function renderLayout(){
 const s=state(),v=s.result?.items[0];
 let html=imageToolbar();
 if(!v||v.error)html+=card(empty(v?'未确认概览':'等待预检',v?.error||'请选择完整的 CFC 六格概览截图。'));
 else html+=card(heading('概览标记 · '+esc(v.name),btn('shot','查看大图','view','link'))+
 metrics({'已定位图格':Object.keys(v.cells).length,'识别块':v.total,'当前候选':v.alerts.length,'越界候选':v.alerts.filter(a=>a.reasons.includes('outside_sheet')).length},true)+
 '<button class="photo-preview" data-cmd="shot"><img class="shot" src="'+v.image+'" alt="布局标记图"></button><div class="pad">'+note('红框标出可疑块，蓝色选中只能作为重叠线索。未拖动或修改图纸。','neutral')+'</div>'+
 (v.alerts.length?table(['编号','Sheet','发现','位置 (x1, y1, x2, y2)'],v.alerts.map((a,i)=>[i+1,a.sheet,a.reasons.map(r=>r==='outside_sheet'?'越界':'蓝色候选').join('、'),a.box.join(', ')])):empty('没有符合筛选的候选','请结合实际 CFC 画面复核。')));
 return '<div class="stack">'+html+'</div>'
}
function field(key,title,fallback='',type='text'){
 const v=state().opts[key]??fallback;
 return '<label class="field">'+title+'<input data-opt="'+key+'" type="'+type+'" value="'+esc(v)+'"></label>'
}
function checkbox(key,title,defaultValue){
 return '<label><input data-opt="'+key+'" type="checkbox" '+((state().opts[key]??defaultValue)?'checked':'')+'> '+title+'</label>'
}
function renderExcel(){
 const s=state(),isTag=route==='tag',r=s.result;
 const picks=(isTag?['选择原表']:['选择旧表','选择新表']).map((label,i)=>'<button class="filebox" data-cmd="file" data-i="'+i+'">'+icon('up')+'<span><strong>'+label+'</strong><small>'+esc(s.demo?(isTag?'示例 · LOCK.xlsx':i?'示例 · NEW.xlsx':'示例 · OLD.xlsx'):s.files[i]?.name||'点击选择 .xlsx 文件')+'</small></span></button>').join('');
 const inputs=(isTag?'':field('oldSheet','旧表工作表'))+field('sheet',isTag?'工作表':'新表工作表')+(isTag?
 field('columns','校验、类型、内容列','B,F,L')+field('marker','允许写入的 TAG 原值',"'@'")+field('prefix','前缀','&'):
 field('start','数据起始行','1','number')+field('keys','层级、回路、块、管脚列','A,B,D,F'));
 const extra=isTag?'<div class="formgrid">'+field('skip','INP 含此字符时跳过','@')+'</div><div class="row">'+checkbox('protect','仅写入允许的 TAG 原值',true)+checkbox('protectHash','保护 #',false)+'</div><label class="field">映射规则 · 每行一对<textarea rows="4" data-opt="pairs">'+esc(s.opts.pairs??[1,2].flatMap(j=>[1,2,3,4].map(i=>'INP'+i+'_'+j+'=TAG'+i+'_'+j)).join('\n'))+'</textarea></label>':
 '<div class="formgrid">'+field('copy','全部匹配行同步列','L,O')+field('special','仅 IN0 至 IN15 同步列','N')+'</div><div class="row">'+checkbox('fallback','允许唯一的层级变更匹配',true)+checkbox('style','同步样式',true)+'</div>';
 const form=card(heading('工作簿与参数',s.demo?tag('内置示例','blue'):btn('demo','恢复示例','','link'))+
 '<div class="pad stack"><div class="formgrid">'+picks+'</div><div class="formgrid">'+inputs+'</div><small>工作表留空时使用当前活动表。'+(isTag?'原值 @ 与含单引号的 &#39;@&#39; 分开处理。同组多行按顺序配对。':'精确匹配优先，重复或冲突的行留待复核。')+'</small></div><details><summary>高级规则</summary><div class="pad stack">'+extra+'</div></details>');
 return '<div class="stack">'+form+'<div id="diff">'+(r?diff(r):card(empty('准备预览','选择文件并设置参数，点击「预览差异」。原始文件保持不变。')))+'</div></div>'
}
function diff(r){
 const s=state(),page=s.page,rows=r.rows.slice(page*50,(page+1)*50),count=r.rows.length;
 const canWrite=route==='tag'?r.stats['写入副本']:r.stats['精确匹配']+r.stats['层级变更'];
 return card(heading('差异预览 · '+esc(r.sheet),btn('save','另存 Excel 副本','down','primary',canWrite?'':'disabled'))+
 metrics(r.stats,true)+table(r.headers,rows)+'<div class="spread pager"><small>共 '+count+' 行 · 第 '+(page+1)+' / '+Math.max(1,Math.ceil(count/50))+' 页</small><div class="right">'+btn('prev','上一页','','',page?'':'disabled')+btn('next','下一页','','',(page+1)*50<count?'':'disabled')+'</div></div>')
}
function renderHistory(){
 return card(heading('本次会话',tag('最近 12 次','gray'))+(records.length?records.map((r,i)=>'<div class="spread pad"><div><b>'+modules[r.k][1]+'</b> '+(r.result.demo?tag('示例','blue'):'')+'<p class="muted">'+r.time+' · '+(r.write?'已生成副本':r.result.items?r.result.items.length+' 项检查，'+r.result.items.filter(x=>x.error).length+' 项未识别':'已预览 '+r.result.rows.length+' 行')+'</p></div>'+btn('record','下载报告','down','','data-i="'+i+'"')+'</div>').join(''):empty('暂无记录','运行检查或预览后，可在这里下载报告。')))
}
function openShot(target=false){
 const s=state(),v=s.result.items[s.index];
 modal((target?'新块标记 · ':'标注截图 · ')+v.name,'<div class="stack"><img class="zoom" title="点击按原始尺寸显示" src="'+(target?v.targetImage:v.image)+'" alt="识别标记">'+btn('png','保存标注图','down')+'</div>')
}
function clearOutput(){
 const s=state();dirty(s);
 if($('diff'))$('diff').innerHTML=card(empty('参数已更改','请重新预览差异。'));
 $('actions').querySelector('[data-cmd="export"]')?.remove()
}
document.addEventListener('input',e=>{
 const el=e.target,key=el.dataset.opt;
 if(busy||exited)return;
 if(route==='block'&&tab==='list'&&taskUpdate(el))return;
 if((route==='settings'||tab==='params')&&changePref(el))return;
 if(!key)return;
 state().opts[key]=el.type==='checkbox'?el.checked:el.type==='number'?el.valueAsNumber:el.value;
 clearOutput();
 if(el.tagName==='SELECT'){paint();run(false,true)}
});
document.addEventListener('click',e=>{
 if(e.target.matches('img.zoom')){e.target.classList.toggle('full');return}
 const el=e.target.closest('button[data-cmd]');
 if(!el||busy||exited)return;
 const s=state(),cmd=el.dataset.cmd,i=Number(el.dataset.i);
 error();
 if(maintenanceCommand(cmd,el))return;
 if(executionCommand(cmd,el))return;
 if(route==='block'&&tab==='list'&&taskCommand(cmd,i))return;
 if(route==='block'&&tab==='calibrate'&&calibrationCommand(cmd,el))return;
 switch(cmd){
 case 'execute':case 'nav':case 'configure':case 'pins':case 'list':case 'params':case 'calibrate':{
   if(!canLeave())return;
   route=el.dataset.key||el.dataset.tool||route;
   tab=cmd==='configure'?'params':cmd==='nav'?defaultTab(route):cmd;
   cal=null;paint();window.scrollTo(0,0);
   if(tab==='calibrate')testCalibration(true);
   else if(state()?.demo&&!state().result&&tab==='pins')run(false,true);
   break
 }
 case 'commit':commit();break;
 case 'tuneJump':{
   const group=$('group-'+el.dataset.panel);
   group.open=true;group.scrollIntoView({block:'start'});break
 }
 case 'tunePreset':tunePreset(el.dataset.group,el.dataset.preset==='slow');break;
 case 'resetParams':resetDraft();break;
 case 'revert':draft=clone(config.tools[route]);changed=false;paint();break;
 case 'settingsOut':download('PCS7_settings.json',JSON.stringify(config,null,2),'application/json');break;
 case 'settingsIn':importSettings();break;
 case 'guide':guidePage=el.dataset.page;paint();window.scrollTo(0,0);break;
 case 'item':s.index=i;paint();break;
 case 'image':pick('.png,.bmp,.jpg,.jpeg',route==='block',f=>{s.files=f;s.demo=false;dirty(s);paint()});break;
 case 'file':pick('.xlsx',false,f=>{s.files[i]=f[0];s.demo=false;dirty(s);paint()});break;
 case 'demo':s.files=[];s.demo=true;dirty(s);paint();run(false,true);break;
 case 'run':run();break;
 case 'save':run(true);break;
 case 'shot':case 'newShot':openShot(cmd==='newShot');break;
 case 'png':download('PCS7_'+route+'_'+Date.now()+'.png',bytes($('modalBody').querySelector('img').src.split(',')[1]),'image/png');break;
 case 'export':reportFile(route,s.result,s.opts);break;
 case 'record':{const r=records[i];reportFile(r.k,r.result,r.opts);break}
 case 'prev':case 'next':s.page+=cmd==='prev'?-1:1;$('diff').innerHTML=diff(s.result);break;
 case 'quit':
   $('dialog').close();
   work(async()=>{await api('exit');exited=true;sessionStorage.removeItem('session');document.body.innerHTML='<div class="container">'+card(empty('工作台已退出','本地服务已停止，可以关闭此页面。'))+'</div>'});
   break;
 }
});
$('dismiss').onclick=()=>$('dialog').close();
$('closeApp').innerHTML=icon('power')+' 退出';
$('closeApp').onclick=()=>{if(!busy)modal('退出工作台','<div class="stack"><p>退出后清除预检会话，本机执行记录和已下载的文件保留。</p>'+btn('quit','退出并停止本地服务','power','primary')+'</div>')};
setInterval(()=>{if(!exited)api('ping').catch(()=>{if(!exited)error('本地服务未响应，请重新启动工作台。')})},20000);
window.addEventListener('DOMContentLoaded',()=>boot());
