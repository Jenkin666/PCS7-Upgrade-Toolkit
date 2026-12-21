'use strict';
const defaultTab=k=>['block','layout'].includes(k)?'execute':'pins';
const execApi=(action,data={})=>api('run',{module:'execution',action,...data});
const modeLabels={test:'独立测试',stage:'独立试拖',single:'单块',first:'首块确认后批量',auto:'全自动',detect:'仅检测',repair:'实际修复'};
const statusLabels={countdown:'倒计时',waiting:'等待前台窗口',ready:'准备接管',running:'正在运行',paused:'已暂停',stopped:'已停止',complete:'已完成',partial:'部分完成',failed:'已中断'};
const forms={};
let detected=null,hiddenProbe='';
let current=null,active=false,prepared=null,historyItems=[],recover=null,chartsData=[],refreshing=false;
function resetExecution(){prepared=null;for(const key of Object.keys(forms))delete forms[key]}
function executionForm(){
 return forms[route]??={project:'',cpu:'',chart:'',block:'',comment:'',io:config.tools.block.io==='DO'?'DO':'DI',part:'CURRENT',
   ...(route==='block'?catalog.lastProject:{}),source:'current',mode:route==='block'?config.tools.block.runMode:'detect',items:[]}
}
function xfield(label,k,placeholder='',choices=null){
 const v=executionForm()[k];
 const attr=' data-live="'+k+'" id="live-'+k+'"';
 return '<label class="field">'+label+(choices?'<select'+attr+'>'+Object.entries(choices).map(([val,name])=>'<option value="'+esc(val)+'" '+(v===val?'selected':'')+'>'+esc(name)+'</option>').join('')+'</select>':
 '<input autocomplete="off" maxlength="512" placeholder="'+esc(placeholder)+'" value="'+esc(v)+'"'+attr+'>')+'</label>'
}
function targetItems(f){
 if(f.source==='list')return f.items.map(r=>route==='block'?r:{chart:r.chart,part:f.part});
 return [route==='block'?{chart:f.chart,block:f.block,io:f.io,comment:f.comment||''}:{chart:f.chart,part:f.part}]
}
function renderExecution(){
 const f=executionForm(),b=route==='block',opts=config.tools[route],many=f.source==='list',rows=targetItems(f);
 const step=active?'运行中':'等待检查';
 const hints=[opts.showHud?'浮窗开启':'浮窗关闭',opts.showBorder?'边框开启':'边框关闭'];
 if(b)hints.unshift(catalog.fields.block['基本设置'].rowMethod.choices[opts.rowMethod]);
 const intro=card(heading('离线工程副本',b?btn('readProject','读取工程信息','pc','link',active?'disabled':''):tag('Windows 桌面 · 离线','gray'))+
 '<div class="pad stack"><div class="formgrid">'+xfield('Project','project','例如 AS02_test')+xfield('CPU / Station','cpu','例如 AS02')+'</div>'+
 (b?projectNote(f):'')+
 '<div class="live-choice">'+[['current',b?'当前选中块':'当前回路'],['list',b?'Block Types 清单':'Charts 回路清单']].map(([key,label])=>btn('liveSource',label,key==='current'?'focus':'list',f.source===key?'active':'','data-val="'+key+'"')).join('')+'</div>'+
 (many?'<div class="spread">'+tag('已选 '+rows.length+' 项',rows.length?'':'gray')+btn(b?'list':'chartsRead',b?'导入 CSV / 选择范围':'读取 Charts','list')+'</div>'+
 (b&&rows.length?'<div class="spread"><small>按现场排序执行 · 下表仅表示所选范围。<br>先单击起点。试走只按 ↓ 换行，不双击、不替换。试走后请重选起点。</small>'+
 btn('probeTest','顺序试走 · 最多 5 项','view','','data-probe="walk" '+(active?'disabled':''))+'</div>':'')+
 (rows.length?table(b?['Chart','Block','Block type','Block comment']:['回路名'],rows.slice(0,6).map(r=>b?[r.chart,r.block,'CH_'+r.io,r.comment??'缺少注释列']:[r.chart]))+(rows.length>6?'<small>显示前 6 项，共 '+rows.length+' 项</small>':''):note(b?'点「导入 CSV / 选择范围」，选择 Block Types 导出文件，勾选后点「用于执行」。':'在 SIMATIC Manager 选中对应 CPU 下的 Charts 文件夹，保留一个空白的 CFC 主窗口。','neutral')):
 '<div class="live-target '+(b?'':'one')+'">'+xfield('Chart','chart','例如 P03H37_MC75')+(b?xfield('Block','block',f.io==='DI'?'例如 I9_0':'例如 Q100_0')+xfield('Block type','io','',{DI:'CH_DI',DO:'CH_DO'}):'')+'</div>')+
 (b&&!many?xfield('Block comment（手动模式，留空保留模板注释）','comment','如需迁移完整原文，请用 Block Types 清单'):'')+
 (!b?xfield('处理分区','part','',{CURRENT:'当前分区',ALL:'回路全部分区',...Object.fromEntries('ABCDEFGHIJKLMNOPQRSTUVWXYZ'.split('').map(c=>[c,c+' 分区']))}):'')+
 '<small>'+(b?(many?'CFC 只保留模板。先在 Block Types 排好顺序，单击 Block type 列中要开始的第一行。按现场高亮行向下执行，仅处理已选范围，不自动回到顶部。':'在 CFC 中并排打开目标回路与模板，左侧蓝色选中一个旧块，右侧显示模板。'):'六格概览下识别候选。仅检测也会切换图纸及分区，保持块位置不变。')+'</small></div>');
 const choices=b?[['single','只处理一个明确选中的块'],['first','完成第一块后暂停，确认再继续'],['auto','按所选清单连续处理']]:[['detect','定位并记录候选，不拖动块'],['repair','核对轮廓，逐次移动并检查落点']];
 const batchMode=active&&current?.tool===route&&!current.probe&&modeLabels[current.mode]?current.mode:null;
 const selectedMode=batchMode||f.mode;
 const modes=card(heading(batchMode?'本批执行方式 · '+modeLabels[batchMode]:'执行方式')+'<div class="mode-list">'+choices.map(([key,text])=>'<label class="mode-option '+(selectedMode===key?'on':'')+'"><input type="radio" name="exec-mode" data-live="mode" value="'+key+'" '+(selectedMode===key?'checked':'')+(batchMode?' disabled':'')+'><span><b>'+modeLabels[key]+'</b><small>'+text+'</small></span></label>').join('')+'</div>');
 const template=b?card(heading('模板与标定',btn('params','修改参数','sliders','link'))+'<div class="pad stack">'+['DI','DO'].map(io=>'<div class="tmpl"><b>'+io+'</b><span>'+esc(opts['name'+io])+'<small>'+esc(opts.template)+' · '+esc(opts['part'+io])+' / Sheet '+opts['sheet'+io]+'</small></span>'+tag(io==='DI'?'Pcs7DiIn':'Pcs7DiOu','gray')+'</div>').join('')+
 '<div class="spread"><small>'+(opts.autoSheet?'自动切换 Sheet':'手动切换 Sheet')+' · '+(Object.keys(opts.regions).length+' 套标定')+'</small>'+btn('calibrate','画面标定','focus','link')+'</div></div>'):
 card(heading('移动规则',btn('params','修改参数','sliders','link'))+'<div class="pad stack"><p>常规间距 '+opts.gap+' px　异常间距 '+opts.anomalyGap+' px</p><small>每分区最多移动 '+opts.moveLimit+' 次，轮廓识别额外重试 '+opts.retries+' 次。</small></div>');
 return '<div class="stack"><div id="liveProgress"></div><div class="exec-grid"><div class="stack">'+intro+
 card('<div class="exec-footer"><div class="grow"><b id="checkStage">'+step+'</b><small>先检查窗口与范围，确认后才会操作桌面。</small></div>'+
 btn('liveCheck','现场预检','view','',active?'disabled':'')+btn('liveBegin',b?'开始替换':f.mode==='repair'?'开始修复':'开始检测','run','primary',active?'disabled':'')+'</div>')+
 '<small class="subline" id="displayState">'+esc(hints.join('　·　'))+'<br>Ctrl + Alt + F8 暂停　F9 继续　F10 急停（三组均需 Ctrl + Alt）。</small>'+(b?probePanel(f):'')+'</div><div class="stack">'+modes+template+
 btn('runs','查看运行记录与断点','clock','bare')+'</div></div></div>'
}
function showProgress(){
 const host=$('liveProgress');
 if(!host)return;
 const j=current;
 if(!j||j.id===hiddenProbe||!active&&j.tool!==route){host.innerHTML='';return}
 const buttons=active?btn(j.state==='paused'?'continueJob':'pauseJob',j.state==='paused'?'继续':'暂停')+btn('stopJob','停止','power','stop-live'):j.probe?btn('dismissProbe','收起测试结果'):btn('runs','查看结果','clock');
 const incident=j.incident&&['failed','paused','stopped'].includes(j.state)?diagnosticButton(j.incident):'';
 const content=heading((j.tool==='block'?'01':'04')+(j.probe?' · 独立测试':modeLabels[j.mode]?' · '+modeLabels[j.mode]:'')+' · '+statusLabels[j.state],'<div class="right">'+incident+buttons+'</div>')+
 '<div class="pad stack"><div class="spread"><b>'+esc(j.item)+'</b><span>'+j.done+' / '+j.total+' · '+j.elapsed+' 秒</span></div>'+
 '<progress max="'+j.total+'" value="'+j.done+'"></progress>'+note(j.message||'正在准备',j.state==='paused'||j.state==='failed'?'warn':'neutral')+
 (j.incidentError?note(j.incidentError,'warn'):'')+
 (j.targetWindow?'<small>目标　'+esc(j.targetWindow)+'<br>前台　'+esc(j.foreground||'未就绪')+'</small>':'')+
 (j.walk?.length?table(['顺序','Chart','Block','CSV 行'],j.walk.map((r,i)=>[i+1,r.chart,r.block,r.csvRow??'—'])):'')+
 '<div class="live-log">'+j.events.slice(-3).map(e=>'<div>'+esc(e.time.slice(11))+'　'+esc(e.message)+'</div>').join('')+'</div></div>';
 host.innerHTML=card(content);
}
async function refreshJob(booting=false){
 if(exited||!catalog||refreshing)return;
 refreshing=true;
 try{
   const data=await execApi('status'),was=active;
   current=data.job;active=data.active;
   if(booting&&active){route=current.tool;tab='execute'}
   if(!booting&&tab==='execute'&&was!==active)paint();else showProgress();
   if(route==='clock'&&was&&!active){historyLoad();incidentHistory()}
 }catch(e){if(active)error('控制连接中断。请检查工程窗口，使用 Ctrl + Alt + F10 急停。')}
 finally{refreshing=false}
}
async function polling(){
 await refreshJob();
 if(!exited)setTimeout(polling,active?350:1500)
}
setTimeout(polling,1200);
function invalidateLive(){
 prepared=null;
 if($('checkStage'))$('checkStage').textContent='等待检查';
}
document.addEventListener('input',e=>{
 const el=e.target,k=el.dataset.live;
 if(k){
   if(['io','chart','block'].includes(k)&&$('live-comment')){
     $('live-comment').value='';executionForm().comment=''
   }
   executionForm()[k]=el.value;invalidateLive();
   if(k==='io'&&jobs.block.demo){
     jobs.block.opts.io=el.value;dirty(jobs.block)
   }
   if(k==='mode'||k==='io')paint()
 }
 if(el.id==='chartSearch')filterCharts();
 if(el.id==='resumeSearch'){
   const q=el.value.toLowerCase();
   const idx=recover.items.findIndex(r=>r.status!=='已完成'&&Object.values(r.item).join(' ').toLowerCase().includes(q));
   if(idx>=0)$('resumeAt').value=idx+1
 }
});
function useQueue(){
 if(listState.source==='示例清单')return error('示例清单仅用于练习，不能执行。');
 try{
   const selected=part().filter(r=>r.supported&&!r.duplicate&&!listState.excluded.has(r.row));
   if(!selected.length||selected.some(r=>r.duplicate))throw new Error('请勾选至少一个无重复的对象。');
   const f=executionForm(); f.source='list';
   const toRow=({cpu,chart,block,io,s7,row,comment})=>({cpu,chart,block,io,s7,row,comment});
   f.items=selected.map(toRow);
   const chosen=new Set(selected);
   f.passRows=listState.rows.filter(r=>!chosen.has(r)&&['DI','DO'].includes(r.io)&&(!r.cpu||r.cpu===selected[0].cpu)).map(toRow);
   f.cpu=selected[0].cpu||f.cpu;
   if(listState.fromDesktop){
     const match=listState.source.match(/ -- ([^\\]+)\\([^\\\]]+)/);
     if(match){f.project=match[1];f.cpu=match[2]}
   }
   if(selected.length>1&&f.mode==='single')f.mode='first';
   invalidateLive();tab='execute';paint();window.scrollTo(0,0)
 }catch(e){error(e.message)}
}
function filterCharts(){
 const q=$('chartSearch').value.toLowerCase();
 $('chartsRows').querySelectorAll('label').forEach(l=>l.hidden=!l.textContent.toLowerCase().includes(q))
}
async function chartsRead(){
 const list=await api('run',{module:'charts'});
 if(list.lists.length!==1)throw new Error('请选择唯一的 SIMATIC Manager → CPU → Charts 列表。'+list.warnings.join(' '));
 const l=list.lists[0],f=executionForm();
 f.project=l.tree[0];f.cpu=l.tree[1];
 chartsData=l.rows.map(line=>line.split('\t')[0]);
 modal('选择回路','<div class="stack"><p>'+esc(l.tree.join(' / '))+'</p><input id="chartSearch" placeholder="按回路名筛选"><div class="right">'+btn('allCharts','选中可见项')+btn('noCharts','清空')+'</div><div id="chartsRows">'+chartsData.map((name,i)=>'<label><input type="checkbox" value="'+i+'">'+esc(name)+'</label>').join('')+'</div>'+btn('useCharts','使用所选回路','check','primary')+'</div>')
}
async function prepare(begin,resume=null,trial=false){
 const f=resume?null:executionForm();
 const req=resume||{tool:route,project:f.project,cpu:f.cpu,source:f.source,mode:trial?'stage':f.mode,items:targetItems(f)};
 if(!resume&&f.source==='list'&&!f.items.length)throw new Error('请先选择清单范围。');
 if(!resume&&route==='block'&&f.source==='list'&&(!f.project.trim()||!f.cpu.trim())){
   await readProject();
   if(!f.project.trim()||!f.cpu.trim())throw new Error('未能从窗口中读取 Project 与 CPU / Station，请核对工程。');
   req.project=f.project;req.cpu=f.cpu
 }
 if(!resume&&route==='block'&&f.source==='list')req.passRows=f.passRows||[];
 const p=await execApi('prepare',req);
 prepared=p;
 if(!begin){
   $('checkStage').textContent='窗口与范围通过 · '+p.count+' 项';
   return toast('已核对目标窗口。执行时逐行核对身份、模板和管脚。')
 }
 if(trial&&p.mode!=='stage')throw new Error('请检查软件版本，未确认独立试拖。');
 const verb=p.mode==='stage'?'试拖':['single','first','auto'].includes(p.mode)?'替换':p.mode==='repair'?'修复':'检测';
 modal('确认开始'+verb,'<div class="stack">'+
 table(['核对项目','本批设置'],[['Project / CPU',p.project+' / '+p.cpu],['目标窗口',p.window],['处理范围',p.count+' 项 · '+modeLabels[p.mode]],['起点',p.first],...(!resume&&route==='block'&&f.source==='current'&&!trial?[['Block comment',f.comment||'留空，保留模板注释，不读取旧块属性']]:[])])+
 note(p.mode==='stage'?'将真实移动一个旧块到右侧暂存区并停下。不会复制、接线、删除或自动拖回。请只用可还原的试验副本，结束后还原再正式执行。':p.mode==='first'?'第一块实际替换完成后暂停。停止不会撤销已经完成的修改。':p.mode==='detect'?'将切换窗口和图纸，只检测，不移动块。':'将修改所选离线副本。停止不会撤销已执行的修改。','warn')+
 '<label class="live-ack"><input type="checkbox" id="ack"> 我已核对工程和范围，正在使用可恢复的离线副本</label><small>确认后将按已保存的倒计时等待。请松开键鼠，核对浮窗提示的目标。Ctrl + Alt + F10 急停。</small><div class="right">'+btn('cancelLive','取消')+btn('confirmLive','确认'+verb,'run','primary','disabled')+'</div></div>');
 $('ack').onchange=()=>document.querySelector('[data-cmd="confirmLive"]').disabled=!$('ack').checked
}
async function startLive(){
 if(!$('ack')?.checked||!prepared)return;
 const payload={ticket:prepared.ticket,confirmed:true};
 $('dialog').close();prepared=null;
 current=await execApi('start',payload);active=true;
 route=current.tool;tab='execute';paint();window.scrollTo(0,0);
 await refreshJob()
}
async function historyLoad(){
 try{
   const {jobs}=await execApi('history');
   if(!$('runHistory'))return;
   historyItems=jobs;
   $('runHistory').innerHTML=card(heading('桌面批次',tag('本机持久保存','gray'))+(jobs.length?jobs.map((j,i)=>
   '<div class="spread pad"><div><b>'+esc(j.project+' / '+j.cpu)+' · '+modeLabels[j.mode]+'</b><p class="muted">'+j.created+' · '+j.done+' / '+j.total+' 项完成</p></div><div class="right">'+
   btn('jobDetails','查看结果','view','','data-i="'+i+'"')+btn('jobReport','下载明细','down','','data-i="'+i+'"')+(j.start!==null&&!active?btn('jobRecover','复核与续跑','clock','','data-i="'+i+'"'):'')+'</div></div>').join(''):empty('暂无实际任务','批次、截图和操作记录保存在 userdata/runs。')))
 }catch(e){error(e.message)}
}
async function showDetails(i){
 const j=await execApi('report',{id:historyItems[i].id});
 const events=j.events.split('\n').filter(Boolean).map(x=>JSON.parse(x));
 const clicks=events.filter(e=>e.action==='双击');
 const timing=new Map();
 const label=v=>(v.ob||'OB 未读出')+' · '+(v.position||'位置未读出');
 for(const e of events){
   const check=e.timingCheck;
   if(check){
     const state={match:'一致',warning:'警告',mismatch:'不一致'}[check.state];
     timing.set(e.index,state+' · '+label(check.old)+' → '+label(check.new))
   }else if(e.oldTiming){
     timing.set(e.index,(e.oldTiming.reason?'警告 · ':'')+'旧块 '+label(e.oldTiming))
   }
 }
 const rows=j.items.map((r,k)=>{
   const part=Object.entries(r.partitions).map(([letter,m])=>letter+' 分区 · '+m.candidates.length+' 项候选 / '+m.moves+' 次移动');
   return [k+1,Object.values(r.item).join(' / '),r.status,r.pending||r.last||'—',part.join(' · ')||(r.remote?'远端未逐一核实':'—'),...(timing.size?[timing.get(k)||'—']:[])]
 });
 modal('批次结果 · '+j.project+' / '+j.cpu,'<div class="stack">'+
   note(modeLabels[j.mode]+' · '+j.done+' / '+j.total+' 项完成。完整事件和分区数据在下载明细中。','neutral')+
   (clicks.length?'<details><summary>Block type 双击记录 · '+clicks.length+' 次</summary>'+table(['时间','Chart','Block','CSV 行'],clicks.map(e=>[e.time,e.chart,e.block,e.csvRow??'—']))+'</details>':'')+
   '<input id="detailSearch" placeholder="按回路、块名或状态筛选"><div id="detailTable"></div><div class="live-log">'+events.slice(-5).map(e=>'<div>'+esc(e.time)+'　'+esc(e.message)+'</div>').join('')+'</div>'+
   btn('jobReport','下载明细','down','primary','data-i="'+i+'"')+'</div>');
 const render=()=>{
   const q=$('detailSearch').value.toLowerCase(),found=rows.filter(row=>row.join(' ').toLowerCase().includes(q));
   $('detailTable').innerHTML=table(['序号','对象','结果','最近步骤','核验',...(timing.size?['时序 · 旧块 → 新块']:[])],found.slice(0,80))+'<small>共 '+found.length+' 项，最多展示前 80 项</small>'
 };
 $('detailSearch').oninput=render;render()
}
async function report(i,resume){
 const j=await execApi('report',{id:historyItems[i].id});
 if(!resume)return download('PCS7_'+j.id+'.json',JSON.stringify(j,null,2),'application/json');
 recover=j;
 if(j.sequential){
   const waiting=j.items.filter(r=>r.status!=='已完成').sort((a,b)=>Number(b.status==='待复核')-Number(a.status==='待复核'));
   modal('按现场顺序恢复','<div class="stack">'+note('先复核未完成的中断项。没有中断项时，单击 Block Types 中下一条待处理行再继续。已完成项不会重复处理。','warn')+
     table(['Chart','Block','状态'],waiting.slice(0,8).map(r=>[r.item.chart,r.item.block,r.status]))+
     '<input type="hidden" id="resumeAt" value="1">'+btn('prepareResume','重新核对并继续','run','primary')+'</div>');
   return
 }
 modal('从断点恢复','<div class="stack">'+note('使用创建批次时冻结的参数。核对现场后继续，跳过的未完成项仍保留。','warn')+
 '<input placeholder="搜索回路或块名定位起点" id="resumeSearch"><label class="field">从原清单第几项开始<input id="resumeAt" type="number" min="1" max="'+j.total+'" value="'+(j.start+1)+'"></label>'+
 '<div id="resumeRows"></div>'+btn('prepareResume','重新核对并继续','run','primary')+'</div>');
 const showRows=()=>{
   const start=Math.max(0,$('resumeAt').valueAsNumber-1||0);
   $('resumeRows').innerHTML=table(['序号','对象','状态','最后步骤'],j.items.slice(start,start+8).map((r,k)=>[start+k+1,Object.values(r.item).join(' / '),r.status,r.pending||r.last]))
 };
 $('resumeAt').oninput=showRows;$('resumeSearch').oninput=()=>setTimeout(showRows,0);showRows()
}
function executionCommand(cmd,el){
 const f=()=>executionForm();
 switch(cmd){
 case 'dismissProbe':hiddenProbe=current.id;showProgress();break;
 case 'readProject':work(readProject);break;
 case 'useSelection':applySelected();break;
 case 'trialStage':work(()=>prepare(true,null,true));break;
 case 'probeTest':work(()=>testDesktop(el.dataset.probe));break;
 case 'probeCSV':if(canLeave()){tab='list';paint();importList()}break;
 case 'liveSource':f().source=el.dataset.val;invalidateLive();paint();break;
 case 'liveBegin':case 'liveCheck':work(()=>prepare(cmd==='liveBegin'));break;
 case 'confirmLive':work(startLive);break;
 case 'cancelLive':prepared=null;$('dialog').close();break;
 case 'useQueue':useQueue();break;
 case 'chartsRead':work(chartsRead);break;
 case 'allCharts':case 'noCharts':document.querySelectorAll('#chartsRows input').forEach(k=>{if(!k.parentNode.hidden||cmd==='noCharts')k.checked=cmd==='allCharts'});break;
 case 'useCharts':f().items=Array.from(document.querySelectorAll('#chartsRows input:checked'),n=>({chart:chartsData[+n.value]}));$('dialog').close();invalidateLive();paint();break;
 case 'pauseJob':case 'continueJob':case 'stopJob':
   execApi(cmd.replace('Job',''),{id:current.id}).then(()=>refreshJob()).catch(e=>error(e.message));break;
 case 'runs':route='clock';tab='pins';paint();break;
 case 'jobDetails':work(()=>showDetails(+el.dataset.i));break;
 case 'jobReport':case 'jobRecover':work(()=>report(+el.dataset.i,cmd==='jobRecover'));break;
 case 'prepareResume':{
    const start=Number($('resumeAt').value)-1;
    $('dialog').close();work(()=>prepare(true,{id:recover.id,start}));break
 }
 default:return false
 }
 return true
}

function projectNote(f){
 const info=detected;
 if(!info)return '<small class="project-note">可从 Block Types 标题读取。例　AS02_test ＼ AS02 ＼ CPU 410-5H　依次为工程、站名、硬件型号。'+(catalog.lastProject?.project?'已记住上次通过预检的工程，请核对。':'')+'</small>';
 const counts=[['Block Types',info.references.length],['CFC',info.editors.length],['Template Chart',info.templates.length]];
 const names=[...info.references,...info.editors,...info.templates];
 return '<div class="read-context"><div class="row">'+counts.map(([key,n])=>tag(key+' · '+n,n===1?'':'warn')).join('')+'</div>'+
 (info.warning?'<small class="subline">'+esc(info.warning)+'</small>':'')+
 (info.context?'<small class="subline">窗口读数　'+esc(info.context.project)+' / '+esc(info.context.cpu)+'</small>':'')+
 (names.length?'<details><summary>查看窗口标题</summary><div class="pad">'+names.map(n=>'<p>'+esc(n)+'</p>').join('')+'</div></details>':'<small>未发现目标窗口，请打开 CFC 和 Block Types。</small>')+
 (info.selection&&/^CH_D[IO]$/.test(info.selection[0])?btn('useSelection','使用选中行 · '+info.selection[3],'check','link'):'')+'</div>'
}
async function readProject(){
 const info=await execApi('inspect');
 detected=info;
 if(info.context){
   const f=executionForm();
   f.project=info.context.project;f.cpu=info.context.cpu;
   if(!f.chart&&info.charts.length===1)f.chart=info.charts[0].split(' -- ')[0].trim();
   invalidateLive()
 }
 paint()
}
function applySelected(){
 const [type,s7,chart,block,comment]=detected.selection;
 Object.assign(executionForm(),{items:[{io:type.slice(3),s7,chart,block,comment}],passRows:[],source:'list',mode:'single'});
 invalidateLive();paint()
}
function probePanel(f){
 const checks=[['listFocus','切换至 Block Types'],['cfcFocus','切换至 CFC'],['row','核对高亮行'],['open','双击打开回路'],['template','定位模板'],['find','旧版 Ctrl + F 测试']];
 return card(heading('旧块试拖',tag('实际移动 1 块','gray'))+'<div class="pad spread"><small>仅用于试验副本。选中旧块或在 Block Types 单击起点，拖入暂存区后停止。<br>不会复制、接线、删除或自动拖回。</small>'+btn('trialStage','独立试拖','focus','',active?'disabled':'')+'</div>')+
 card(heading('独立测试',tag('不执行替换','gray'))+'<div class="pad stack">'+
 '<small>顺序试走从当前蓝色行起，只移动选择，不双击或替换。试走后重新选起点。双击测试保留图纸。定位模板只核对截图。旧版查找只测清单首项，正式执行不用查找。'+
 '开始等待 '+config.tools.block.startDelay+' 秒，网页继续 '+config.tools.block.resumeDelay+' 秒。</small>'+
 '<div class="probe-grid">'+btn('probeCSV','CSV 解析测试','list','',active?'disabled':'')+
 checks.map(([id,title])=>btn('probeTest',title,'view','','data-probe="'+id+'" '+(active?'disabled':''))).join('')+'</div></div>')
}
async function testDesktop(probe){
 const f=executionForm(),item=targetItems(f)[0];
 if(probe==='walk'&&f.source!=='list')throw new Error('请先导入 CSV 并点「用于执行」。');
 if(['row','find','open','walk'].includes(probe)&&(!item?.block||!item.chart))throw new Error('请先选择一项任务，或填写 Chart、Block 和 Block type。');
 const ordered=f.source==='list'&&['walk','row','open'].includes(probe);
 if(ordered&&(!f.project.trim()||!f.cpu.trim()))throw new Error('请先点「读取工程信息」，核对 Project 和 CPU / Station。');
 current=await execApi('test',{probe,project:f.project,cpu:f.cpu,items:ordered?f.items:item?[item]:[],passRows:ordered?f.passRows||[]:[],io:item?.io||f.io});
 active=true;paint();window.scrollTo(0,0);
 await refreshJob()
}
