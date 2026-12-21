'use strict';
let catalog,config,draft=null,changed=false,importPending=false;
const clone=obj=>JSON.parse(JSON.stringify(obj));
const toolKeys=()=>Object.keys(catalog.tools);
const visible=()=>toolKeys().filter(k=>config.enabled[k]);
function announceChange(){
 changed=true;
 const hint=$('editHint');
 if(hint)hint.textContent='有未保存的修改';
}
function canLeave(){
 if(changed&&!confirm('此页面有未保存的设置。放弃修改并离开？'))return false;
 draft=null;changed=false;importPending=false;return true
}
window.addEventListener('beforeunload',e=>{
 if(changed&&!exited){e.preventDefault();e.returnValue=''}
});
async function boot(){
 await work(async()=>{
   catalog=await api('run',{module:'settings'});
   config=catalog.config;
   Object.assign(modules,catalog.tools);
   for(const k of toolKeys())jobs[k]={files:[],demo:config.examples,result:null,opts:clone(config.tools[k]),index:0,page:0};
   route=config.home;tab=defaultTab(route);
   await refreshJob(true);
   $('version').textContent='Windows x64 · v'+catalog.version;
   paint()
 });
 if(catalog&&state()?.demo&&tab==='pins')await run(false,true)
}
function toolTabs(){
 const keys=route==='block'?[['pins','截图预检','view'],['list','Block Types 清单','list'],['calibrate','画面标定','focus']]:[['pins','工作台',route]];
 if(['block','layout'].includes(route))keys.unshift(['execute','执行任务','run']);
 if(route==='layout')keys[1][1]='截图预检';
 keys.push(['params','参数设置','sliders']);
 return '<div class="tabs">'+keys.map(([k,label,g])=>btn(k,label,g,tab===k?'active':'')).join('')+'</div>'
}
function editButtons(){
 return '<span id="editHint" class="muted">'+(changed?'有未保存的修改':'')+'</span>'+
 btn('resetParams','恢复默认','spin')+btn('commit','保存设置','check','primary')
}
function pageHeader(title,desc){
 return '<div class="pref-title"><h2>'+esc(title)+'</h2><p class="muted">'+esc(desc)+'</p></div>'
}
function toggle(name,label,value,attr){
 return '<label class="toggle"><input type="checkbox" aria-label="'+esc(label)+'" '+attr+'="'+name+'" '+(value?'checked':'')+'><span></span></label>'
}
function renderGeneral(){
 if(!draft)draft=clone(config);
 const enabled=toolKeys().filter(k=>draft.enabled[k]);
 const items=toolKeys().map(k=>{
    const [num,name,desc]=modules[k];
    return '<div class="tool-setting '+(draft.enabled[k]?'':'disabled')+'"><div class="tool-icon">'+icon(k)+'</div>'+
     '<div class="grow"><h3><i>'+num+'</i> '+name+'</h3><p class="muted">'+desc+'</p></div>'+
     btn('configure','参数设置','sliders','bare','data-tool="'+k+'" '+(config.enabled[k]&&draft.enabled[k]?'':'disabled'))+
     toggle(k,name,draft.enabled[k],'data-enable')+'</div>'
 }).join('');
 const homes=[...enabled,'settings'].map(k=>'<option value="'+k+'" '+(draft.home===k?'selected':'')+'>'+modules[k][1]+'</option>').join('');
 return '<div class="stack">'+
 (importPending?note('已载入一份设置预览。点击「保存设置」才会替换当前设置，返回其他页面可放弃。','warn'):'')+
 card(heading('工具管理',tag('已启用 '+enabled.length+' / '+toolKeys().length))+
 '<div class="tool-settings">'+items+'</div><div class="pref-foot">关闭后隐藏入口并停止该工具的新任务，保留已保存的参数。此开关不提供许可证保护。</div>')+
 card(heading('启动与显示')+'<div class="pad formgrid"><label class="field">启动时打开<select id="home">'+homes+'</select></label>'+
 '<div class="spread option-tile"><div>预检和表格页载入示例<p class="muted">下次启动或刷新后生效</p></div>'+toggle('examples','预检和表格页载入示例',draft.examples,'data-global')+'</div></div>')+
 card(heading('迁移与备份', '<div class="right">'+btn('settingsOut','导出设置','down')+btn('settingsIn','导入设置','up')+'</div>')+
 '<div class="pad hint">设置保存在软件目录的 userdata/settings.json。导出包含已保存的工具参数、标定区域和学习的管脚文字样本，不含整张截图、工作簿或任务清单。换电脑后请核对缩放与标定。</div>')+updateCard()+'</div>'
}
function parameterField(k,s){
 const example=({template:'00Template',nameDI:'TPL_DI',nameDO:'TPL_DO',partDI:'A',partDO:'A',commentDI:'Digital Input',commentDO:'Digital Output'})[k]??s.default;
 const v=draft[k], attr=' placeholder="例如 '+esc(example)+'" data-pref="'+k+'" id="p-'+k+'"';
 let input;
 if(s.choices)input='<select'+attr+'>'+Object.entries(s.choices).map(([val,label])=>'<option value="'+val+'" '+(val===v?'selected':'')+'>'+esc(label)+'</option>').join('')+'</select>';
 else if(s.bounds){
    const [lo,hi,step]=s.bounds;
    input='<input type="number" required min="'+lo+'" max="'+hi+'" step="'+step+'" value="'+esc(v)+'"'+attr+'>'
 }else if(typeof s.default==='boolean'){
    return '<div class="spread option-tile"><div class="grow">'+esc(s.label)+'<p class="muted">'+esc(s.hint)+'</p></div>'+toggle(k,s.label,v,'data-pref')+'</div>'
 }else if(k==='pairs')input='<textarea rows="8" maxlength="4096"'+attr+'>'+esc(v)+'</textarea>';
 else input='<input type="text" maxlength="128" value="'+esc(v)+'"'+attr+'>';
 if(k==='hudTransparency')input='<div class="hud-slider"><input id="hudRange" type="range" aria-label="调节浮窗透明度" min="0" max="95" step="1" value="'+v+'">'+input+'</div>';
 return '<label class="field '+(k==='pairs'?'wide':'')+'">'+esc(s.label)+input+'<small>'+esc(s.hint)+'</small></label>'
}
function mapEditor(kind){
 const rows=catalog.pins[kind].map((name,i)=>{
   const side=catalog.inputs[kind].includes(name)?'IN':'OUT';
   return '<div class="map-edit"><code>'+name+'</code><small>'+side+'</small>'+icon('next')+
     ('<input type="text" maxlength="40" aria-label="'+kind+' '+name+' 目标" data-map="'+kind+'" data-pin="'+name+'" value="'+esc(draft.targets[kind][name])+'" placeholder="未指定 · 复核">')+'</div>'
 }).join('');
 return '<div><h3>CH_'+kind+' → '+kind+'</h3>'+rows+'</div>'
}
const tuningGroups={'浮窗与边框':'hud','鼠标与拖动':'mouse','新块归位时间':'return','常用位置与偏移':'points'};
const slowTiming={
 mouse:{moveMs:300,moveSettleMs:80,clickMs:50,doubleGapMs:70,dragMs:900,dragStartMs:200,dragEndMs:200,settle:700},
 return:{returnApproachMs:800,returnHoldMs:250,returnDragMs:1200,returnEndMs:300,returnSettleMs:1000,returnSwitchMs:2500}
};
function tuningHeader(name){
 const id=tuningGroups[name];
 if(!id)return '';
 const tip={mouse:'时间越长，动作越慢。双击间隔需小于 Windows 的双击时间。',
 return:'仅影响新块从右图拖回左图。跨图纸切换等待只在窗口短暂无响应时生效。',
 points:'X 向右，Y 向下。百分比相对右侧图纸，像素偏移相对各自的参考点。已框选时以标定范围为准。',
 hud:'直接查看透明度和位置效果。浮窗固定在 CFC 所在屏幕的工作区，暂停时仍显示。'}[id];
 return '<div class="tune-heading"><small>'+tip+'</small><div class="row">'+
 (slowTiming[id]?btn('tunePreset','慢速调试','','','data-group="'+name+'" data-preset="slow"'):'')+
 btn('tunePreset','本组默认值','spin','link','data-group="'+name+'" data-preset="default"')+'</div></div>'
}
function tuningPreview(id){
 if(id==='hud')return '<div class="hud-preview"><div class="hud-caption"><b>浮窗预览</b><small id="hudReadout"></small></div>'+
 '<div class="hud-screen"><div id="hudSample"><b>01 块替换　运行中　8 / 36</b><span>CH_DI　·　I113_0</span><span>正在将新块拖回原位置</span><span>Ctrl+Alt+F10 急停</span></div></div></div>';
 if(id==='return')return '<div class="timing-readout" id="returnReadout"></div>';
 if(id==='mouse')return '<div class="timing-readout" id="mouseReadout"></div>';
 return ''
}
function refreshTuning(){
 if(!draft||!$('prefForm'))return;
 const ms=k=>Number.isFinite(draft[k])?draft[k]:0;
 if($('hudSample')){
   const el=$('hudSample'),pos=draft.hudPosition;
   const pct=Math.min(95,Math.max(0,ms('hudTransparency')));
   const dx=ms('hudOffsetX'),dy=ms('hudOffsetY');
   const x=({L:0,C:.5,R:1})[pos[1]],y=({T:0,M:.5,B:1})[pos[0]];
   const percent=n=>Math.min(100,Math.max(0,100*n))+'%';
   const a=percent(x+dx/Math.max(1,screen.availWidth-288)),b=percent(y+dy/Math.max(1,screen.availHeight-94));
   el.style.left=a;el.style.top=b;el.style.transform='translate(-'+a+',-'+b+')';
   el.style.opacity=String(1-pct/100);
   el.hidden=!draft.showHud;
   $('hudReadout').textContent=draft.showHud?$('p-hudPosition').selectedOptions[0].text+'　透明度 '+pct+'%':'浮窗已关闭';
   $('hudRange').value=pct;
 }
 if($('returnReadout'))$('returnReadout').textContent='归位按住左键约 '+(ms('returnHoldMs')+ms('returnDragMs')+ms('returnEndMs'))+' 毫秒　·　另计跨图纸等待，上限 '+ms('returnSwitchMs')+' 毫秒 / 次';
 if($('mouseReadout'))$('mouseReadout').textContent='普通拖动按住左键约 '+(ms('dragStartMs')+ms('dragMs')+ms('dragEndMs'))+' 毫秒'+(route==='block'?'　·　归位动作在「新块归位时间」中单独调整。':'')
}
function tunePreset(name,slow){
 const id=tuningGroups[name];
 for(const [key,s] of Object.entries(catalog.fields[route][name])){
   const el=document.querySelector('[data-pref="'+key+'"]');
   const v=slow?(slowTiming[id][key]??s.default):s.default;
   if(el.type==='checkbox')el.checked=v;else el.value=v;
   draft[key]=v;
 }
 announceChange();refreshTuning();toast('已载入「'+name+'」'+(slow?'慢速预设':'默认值')+'，保存后生效。')
}
function renderPrefs(){
 if(!draft)draft=clone(state().opts);
 const groups=Object.entries(catalog.fields[route]);
 let html=groups.map(([name,items],i)=>{
   const id=tuningGroups[name];
   const inputs=Object.entries(items).map(([k,s])=>parameterField(k,s)).join('');
   const timing=route==='block'&&i===0?
     '<div id="timingPolicy" class="pad hint"><b>运行时序核验 · 识别失败仅记录警告</b><br>旧块暂存选蓝后读取，新块归位前比对 OB 和组号/位置。确认不一致时暂停。此规则自动生效。</div>':'';
   const body=tuningHeader(name)+'<div class="pad param-grid">'+inputs+'</div>'+tuningPreview(id)+timing;
   return card(i===0?heading(esc(name),tag('当前工具','gray'))+body:
      '<details '+(id?'id="group-'+id+'" ':'')+(route==='block'&&name!=='浮窗与边框'?'':'open')+'><summary>'+esc(name)+' <span class="muted"> · '+Object.keys(items).length+' 项</span></summary>'+body+'</details>')
 }).join('');
 if(route==='block'){
    html+=card('<details><summary>DI / DO 管脚映射</summary><div class="pad stack">'+
      note('填入新块上的准确管脚名。留空的已接线管脚将进入复核。自动生成的连线已从映射和报告中排除。','neutral')+
      '<div class="map-cols">'+mapEditor('DI')+mapEditor('DO')+'</div></div></details>');
    html+=card(heading('画面标定与目标模板',btn('calibrate','打开画面标定','focus','link'))+
      '<div class="pad hint">已保存的截图尺寸 · '+esc(Object.keys(draft.regions).join('、')||'使用全图')+
      '<br>已学习的新块类型 · '+esc(Object.keys(draft.learned).join('、')||'内置 DI、DO 模板')+'</div>')
 }
 const jump=groups.filter(([name])=>tuningGroups[name]).map(([name])=>btn('tuneJump',name,'','','data-panel="'+tuningGroups[name]+'"')).join('');
 return '<div class="stack">'+(jump?'<div class="row tune-jump">'+jump+'</div>':'')+note('工作台的临时参数会一起显示。保存后用于此工具以后的任务，当前旧结果会失效。','neutral')+
    '<form id="prefForm" class="stack">'+html+'</form><div class="right">'+btn('revert','放弃本页修改')+btn('commit','保存设置','check','primary')+'</div></div>'
}
function resetDraft(){
 if(route==='settings'){
   draft=clone(config);
   Object.assign(draft,{enabled:clone(catalog.factory.enabled),home:catalog.factory.home,examples:catalog.factory.examples});
   importPending=false
 }else{
   const original=clone(catalog.factory.tools[route]);
   if(route==='block')Object.assign(original,{regions:draft.regions,learned:draft.learned});
   draft=original
 }
 announceChange();paint();toast('默认值已载入，保存后生效。标定与模板保持不变。')
}
async function persist(next,resetKey){
 await work(async()=>{
   const previous=config;
   catalog=await api('run',{module:'settings',save:true,config:next,revision:catalog.revision});
   config=catalog.config;
   for(const k of toolKeys()){
     if(k===resetKey||JSON.stringify(previous.tools[k])!==JSON.stringify(config.tools[k])){
       jobs[k].opts=clone(config.tools[k]);dirty(jobs[k]);
       if(k==='block')resetTaskSettings()
     }
     if(!config.enabled[k])dirty(jobs[k])
   }
   draft=null;importPending=false;changed=false;resetExecution();
   if(route==='block'&&tab==='calibrate')afterCalibrationSave();
   paint();toast('设置已保存在本机。')
 })
}
function commit(){
 if(route==='settings')return persist(draft);
 if(tab==='calibrate')return saveCalibration();
 if(!$('prefForm').reportValidity())return;
 const next=clone(config);next.tools[route]=clone(draft);
 return persist(next,route)
}
function changePref(el){
 if(el.id==='hudRange'){
   el=$('p-hudTransparency');
   el.value=$('hudRange').value
 }
 const data=el.dataset;
 if(data.enable){
   draft.enabled[data.enable]=el.checked;
   const active=toolKeys().filter(k=>draft.enabled[k]);
   if(draft.home!=='settings'&&!active.includes(draft.home))draft.home=active[0]||'settings';
   announceChange();paint();return true
 }
 if(data.global)draft[data.global]=el.checked;
 else if(el.id==='home')draft.home=el.value;
 else if(data.pref)draft[data.pref]=el.type==='checkbox'?el.checked:el.type==='number'?el.valueAsNumber:el.value;
 else if(data.map)draft.targets[data.map][data.pin]=el.value.trim();
 else return false;
 announceChange();refreshTuning();return true
}
function importSettings(){
 pick('.json',false,files=>work(async()=>{
   if(files[0].size>1024*1024)throw new Error('请选择小于 1 MB 的设置文件。');
   let data;
   try{data=JSON.parse(await files[0].text())}catch{throw new Error('设置文件无法解析。')}
   const preview=await api('run',{module:'settings',validate:true,config:data});
   draft=preview.config;importPending=true;announceChange();paint()
 }))
}
