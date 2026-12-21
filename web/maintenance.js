'use strict';
let pendingUSB=null;
function updateCard(){
 return card(heading('版本更新',tag('当前版本 v'+catalog.version,'gray'))+
 '<div class="pad stack"><div class="spread"><div><b>U 盘离线补丁</b><small class="subline">先解压补丁外包，选择其中的 update.zip。校验通过后再确认安装。</small></div>'+
 btn('inspectPatch','选择补丁并校验','up','primary',active?'disabled':'')+'</div>'+
 '<small>在当前目录旁创建新版，复制已保存的参数和标定。历史任务保留在旧版，回退时直接启动旧版即可。</small></div>')
}
function diagnosticButton(id){
 return btn('exportIncident','导出诊断包','down','', 'data-id="'+esc(id)+'" title="包含窗口截图及当前任务，传出前请核对内容"')
}
async function incidentHistory(){
 try{
   const data=await api('run',{module:'diagnostics'});
   const host=$('incidentHistory');
   if(!host)return;
   const content=data.incidents.map(v=>{
      if(v.error)return note(v.error,'warn');
      const t=v.summary;
      return '<div class="spread pad incident-entry"><div class="grow"><b>'+esc(t.created.slice(0,19).replace('T',' '))+' · '+esc(t.step||'准备桌面')+'</b>'+
       '<p class="muted">'+esc(t.reason)+'</p><small>'+esc(t.hasImage?'含窗口画面':'仅诊断数据')+'　'+Math.ceil(v.size/1024)+' KB　v'+esc(t.version)+'</small></div>'+diagnosticButton(v.id)+'</div>'
   }).join('');
   host.innerHTML=card(heading('现场诊断包',btn('updateIncidents','刷新','spin','link'))+
     '<div class="pad hint">失败时自动保存在本机。最近 50 份可在这里下载。包内可能包含工程名称、注释和窗口原图，请核对后再带出。</div>'+
     (content?'<div class="scroll">'+content+'</div>':'<div class="pref-foot">暂无现场失败记录。</div>'))
 }catch(e){error(e.message)}
}
async function downloadIncident(id){
 const data=await api('run',{module:'diagnostics',id});
 const name='PCS7_Debug_'+id.split('/').at(-1).replace('incident-','');
 download(name,bytes(data.archive),'application/zip');
 toast('诊断包已交给浏览器下载。请核对文件后复制到 U 盘。')
}
function selectPatch(){
 if(active)return error('请先结束当前任务。');
 if(changed)return error('请先保存或放弃当前参数修改，再校验补丁。');
 pendingUSB=null;
 pick('.zip',false,files=>work(async()=>{
    const file=files[0];
    if(file.size>24*1024*1024)throw new Error('请选择补丁外包内的 update.zip，大小上限为 24 MB。');
    const {content}=await read(file);
    const summary=await api('run',{module:'upgrade',action:'inspect',archive:content});
    pendingUSB={digest:summary.digest,archive:content};
    modal('确认版本更新','<div class="stack">'+table(['项目','校验结果'],[
      ['版本','v'+summary.base+' → v'+summary.target],['更新文件',summary.count+' 个'],['新版目录',summary.directory]
    ])+'<div class="digest"><b>update.zip · SHA-256</b><p>'+esc(summary.digest)+'</p></div>'+
    '<details><summary>查看更新文件</summary><div class="pad scroll">'+summary.changed.map(esc).join('<br>')+'</div></details>'+
    note('请核对补丁来源和摘要。新版会创建在旧版旁，当前版本及历史记录保持不变。','neutral')+
    '<div class="right">'+btn('cancelPatch','取消')+btn('installPatch','创建新版目录','check','primary')+'</div></div>')
 }))
}
async function installPatch(){
 if(!pendingUSB)return;
 const file=pendingUSB;pendingUSB=null;$('dialog').close();
 const info=await api('run',{module:'upgrade',action:'install',confirm:true,...file});
 modal('v'+info.version+' 已就绪','<div class="stack">'+note('请先退出当前版本，再到以下目录双击 PCS7_Upgrade.exe。')+
   '<p class="digest">'+esc(info.directory)+'</p><small>原目录仍可使用。请先运行独立测试，再操作离线副本。</small></div>')
}
function maintenanceCommand(cmd,el){
 switch(cmd){
 case 'exportIncident':work(()=>downloadIncident(el.dataset.id));break;
 case 'updateIncidents':incidentHistory();break;
 case 'inspectPatch':selectPatch();break;
 case 'installPatch':work(installPatch);break;
 case 'cancelPatch':pendingUSB=null;$('dialog').close();break;
 default:return false
 }
 return true
}
$('dialog').addEventListener('close',()=>{pendingUSB=null});
