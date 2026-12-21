'use strict';
let cal=null;
function newCalibration(){
 const j=jobs.block;
 return {file:j.demo?null:j.files[j.index],sample:(j.opts.io==='AUTO'?j.result?.items[j.index]?.kind||'DI':j.opts.io).toLowerCase(),selected:false,zones:clone(config.tools.block.regions),
   learned:clone(config.tools.block.learned),tool:'source',img:null,result:null,zoom:false,verified:false}
}
function calOptions(){
 return {...config.tools.block,regions:cal.zones,learned:cal.learned}
}
function calBoxes(){
 const z=cal.zones[cal.result.size]||{};
 return ['source','target','copy'].map((k,i)=>'<div class="region '+k+'">'+
  '<div class="spread"><b>'+(['旧块暂存区','新块搜索区','副本空白区'][i])+'</b>'+btn('clearRect','清除','','link','data-zone="'+k+'" '+(z[k]?'':'disabled'))+'</div>'+
  '<code>'+(z[k]?z[k].join(' , '):k==='target'?'全图':'自动寻找空白区')+'</code></div>').join('')
}
function landingStatus(p){
 if(!p||!cal.verified)return '';
 if(p.error)return note('落点预览 · '+p.error,'warn');
 const label=p.staged?'旧块实测':'旧块预计';
 const pos=k=>p[k].rect.slice(0,2).join(', ');
 const hint=p.staged?'旧块已在右图，勿重复拖动':p.estimated?'未选旧块，按类型估算':'按左右块宽换算 × '+p.scale;
 return '<div class="verify"><h3>落点预览</h3><span>'+label+'</span><p>'+pos('old')+'</p><span>副本预计</span><p>'+pos('new')+'</p></div><small>'+hint+'。坐标为块框左上角。执行前按现场窗口重新核对。</small>'
}
function calStatus(){
 const r=cal.result;
 if(!cal.verified)return note('范围已调整。点击「试识别」核对，再保存。','warn');
 const leftSmall=r.placement?.scale>1.25&&!r.placement.staged&&r.sources.length===1;
 const first=r.check?'CH_'+r.check.kind+' · '+r.check.rows.length+' 个管脚':leftSmall?'左图已定位，暂存放大后核对管脚':esc(r.error);
 const second=r.target.state==='found'?({DI:'Pcs7DiIn',DO:'Pcs7DiOu'}[r.target.kind]||'类型未学习')+' · '+r.target.pins.filter(p=>p.name).length+' 个具名管脚':esc(r.target.message);
 const info=r.check?[...r.check.issues,...r.check.targetIssues]:[];
 return '<div class="verify"><h3>试识别结果</h3><span>旧块</span><p>'+first+'</p><span>新块</span><p>'+second+'</p></div>'+
  (info.length?note(info.join(' / '),'warn'):'')+landingStatus(r.placement)
}
function learner(){
 const r=cal.result.target;
 if(!cal.verified||r.state!=='found'||!r.pins.length)return '';
 const list=r.pins.map((p,i)=>'<label class="sample-row"><span>'+p.side.toUpperCase()+' · Y '+p.point[1]+'</span><canvas width="60" height="12" data-sample="'+i+'"></canvas>'+
  '<input data-label="'+i+'" value="'+esc(p.name)+'" maxlength="40" aria-label="目标管脚 '+(i+1)+'" placeholder="空白不学习"></label>').join('');
 return card('<details id="trainer"><summary>学习新块管脚 · '+r.pins.length+' 个文字样本</summary><div class="pad stack">'+
   note('核对新块的类型和管脚名称。只录入确知的名称，空白项不学习。每种类型保存一套样本，更新后会替代该类型原先学习的样本。','neutral')+
   '<div class="row"><label>新块类型 <select id="teachKind"><option value="">请选择</option><option '+(r.kind==='DI'?'selected':'')+'>DI</option><option '+(r.kind==='DO'?'selected':'')+'>DO</option></select></label><small>块类型文字</small><canvas id="typeLabel" width="60" height="12"></canvas></div>'+
   '<div class="sample-grid">'+list+'</div><div class="row">'+btn('learn','录入样本并试识别','focus','primary')+'<small>确认结果后再点击顶部「保存设置」。只存文字小图，不保存整张截图。</small></div></div></details>')
}
function renderCalibration(){
 if(!cal)cal=newCalibration();
 const r=cal.result;
 const top=card('<div class="toolbar">'+btn('calCapture','现场取图 · 3 秒','pc','primary')+btn('calFile','选择标定截图','up')+btn('calDI','DI 示例','',cal.sample==='di'&&!cal.file?'active':'link')+btn('calDO','DO 示例','',cal.sample==='do'&&!cal.file?'active':'link')+btn('calBlue',cal.selected?'查看灰色模板':'查看选中模板','','link',cal.file?'disabled':'')+
   (jobs.block.files.length?btn('calTask','使用当前预检图','','link'):'')+'<div class="grow"></div>'+
   tag(cal.file?cal.file.name:cal.sample.toUpperCase()+' 示例','gray')+(r?tag(r.size,'blue'):'')+'</div>');
 if(!r)return '<div class="stack">'+top+card(empty('正在准备标定画面','可换用原始分辨率的完整 CFC 截图。'))+'</div>';
 const zones=Object.keys(cal.zones).map(k=>btn('clearSize',k+' ×','','','data-size="'+k+'"')).join('');
 return '<div class="stack">'+top+
  card('<details><summary>首次标定 · 截图、框选、试识别和换屏</summary><div class="pad stack"><p>1　CFC 最大化。目标回路放左侧，00Template 放右侧。点「现场取图」后 3 秒内切回 CFC，保持不动。取图完成后返回浏览器。也可上传同尺寸的完整 CFC 窗口截图。</p><p>2　先在左图选中旧块，右图显示模板。点击「试识别」，蓝框是旧块落位，紫框是新副本落位。若旧块已在右图，则显示它的实测位置。可用「旧块区域」「副本空白区」限制右侧落位范围，预留足够边距。</p><p>3　点「试识别」，逐项核对类型和管脚后保存。模板尚未进入画面时先切换 Sheet。演示图仅供练习，不能用于现场定位。</p><p>4　换屏或改变缩放后重新截图，复查旧块、模板和临时落点。框选时只在该区域内寻找空白，未框选时优先靠近参数页中设置的位置。DI 和 DO 共用区域时请按较高的 DI 块预留空间。</p></div></details>')+
  card(heading('框选搜索区域','<div class="row">'+btn('zoneSource','旧块区域','focus',cal.tool==='source'?'primary':'')+
     btn('zoneTarget','新块区域','focus',cal.tool==='target'?'primary':'')+btn('zoneCopy','副本空白区','focus',cal.tool==='copy'?'primary':'')+btn('propose','自动框选','view')+btn('zoomCal',cal.zoom?'适应宽度':'原始尺寸')+'</div>')+
  '<div class="calarea"><div class="board '+(cal.zoom?'zoomed':'')+'"><canvas id="scene" aria-label="拖动框选旧块或新块"></canvas></div>'+
  '<div class="inspector"><p class="muted">框住完整的块，四周留少量空白。坐标依次为左、上、右、下。</p><div id="zoneLabels">'+calBoxes()+'</div>'+
  '<div id="calStatus">'+calStatus()+'</div>'+btn('calTest','试识别','run','primary')+'</div></div>')+
  learner()+card(heading('已配置的范围与样本',tag('按截图宽高匹配','gray'))+
  '<div class="pad stack"><div class="row">截图尺寸 '+(zones||'<small>未限定范围，使用全图。</small>')+'</div>'+
  '<div class="row">学习样本 '+(Object.keys(cal.learned).map(k=>btn('forget',k+' ×','','','data-kind="'+k+'"')).join('')||'<small>内置 DI、DO 模板</small>')+'</div>'+
  '<small>点击 × 后需保存才会移除。相同尺寸只保留一套范围。布局或缩放变化后，请重新试识别。</small></div>')+'</div>'
}
function drawSample(canvas,data){
 const ctx=canvas.getContext('2d'),frame=ctx.createImageData(60,12);
 bytes(data).forEach((v,i)=>frame.data.set([v,v,v,255],i*4));ctx.putImageData(frame,0,0)
}
function drawScene(temp){
 const canvas=$('scene'),r=cal.result;
 if(!canvas||!r||!cal.img)return;
 const ctx=canvas.getContext('2d'),factor=canvas.width/Math.max(1,canvas.clientWidth);
 ctx.drawImage(cal.img,0,0);
 const paintBox=(a,c,label,thin=false)=>{
   const [x,y,x2,y2]=a;
   ctx.lineWidth=(thin?1:2)*factor;
   ctx.strokeStyle=c;ctx.strokeRect(x,y,x2-x,y2-y);
   if(!label)return;
   const h=20*factor;
   ctx.font='bold '+12*factor+'px Microsoft YaHei';
   ctx.fillStyle=c;ctx.fillRect(x,Math.max(0,y-h),ctx.measureText(label).width+12*factor,h);
   ctx.fillStyle='white';ctx.fillText(label,x+6*factor,Math.max(0,y-h)+14*factor)
 };
 if(cal.verified){
   for(const rect of [...r.sources,r.target.rect].filter(Boolean)){
     const [x,y,w,h]=rect;paintBox([x,y,x+w,y+h],'#e88916','',true)
   }
 }
 const z={...cal.zones[r.size]};
 if(temp)z[cal.tool]=temp;
 if(z.source)paintBox(z.source,'#3262d2','旧块');
 if(z.target)paintBox(z.target,'#008471','新块');
 if(z.copy)paintBox(z.copy,'#8651ba','副本空白区');
 const p=r.placement;
 if(cal.verified&&!temp&&p&&!p.error){
   for(const [k,c,name] of [['old','#2452b5',p.staged?'旧块实测':'旧块预计'],['new','#733da7','副本预计']]){
     const box=p[k].rect;
     ctx.save();ctx.setLineDash([5*factor,4*factor]);paintBox(p[k].area,c,'',true);ctx.restore();
     paintBox(box,c,name);
     if(k==='old'&&p.staged)continue;
     const [x,y]=p[k].point;
     ctx.beginPath();ctx.arc(x,y,4*factor,0,Math.PI*2);ctx.fillStyle=c;ctx.fill();
   }
 }
}
function setRegion(key,box){
 const size=cal.result.size,z={...cal.zones[size]};
 if(box)z[key]=box;else delete z[key];
 if(Object.keys(z).length)cal.zones[size]=z;else delete cal.zones[size];
 cal.verified=false;announceChange()
}
function bindScene(){
 const canvas=$('scene'),r=cal.result;
 if(!canvas||!cal.img)return;
 canvas.width=cal.img.naturalWidth;canvas.height=cal.img.naturalHeight;
 const point=e=>{
   const b=canvas.getBoundingClientRect();
   return [Math.round(Math.min(1,Math.max(0,(e.clientX-b.left)/b.width))*canvas.width),
           Math.round(Math.min(1,Math.max(0,(e.clientY-b.top)/b.height))*canvas.height)]
 };
 let start;
 function area(e){
   const [l,t]=start,[x,y]=point(e);return [Math.min(l,x),Math.min(t,y),Math.max(l,x),Math.max(t,y)]
 }
 canvas.onpointerdown=e=>{
   if(!busy&&e.button===0){canvas.setPointerCapture(e.pointerId);start=point(e)}
 };
 canvas.onpointermove=e=>{if(start)drawScene(area(e))};
 canvas.onpointercancel=()=>{start=null;drawScene()};
 canvas.onpointerup=e=>{
   if(!start)return;
   const rect=area(e);start=null;
   if(rect[2]-rect[0]<40||rect[3]-rect[1]<35){toast('范围太小，请拖动框住整个块。');drawScene();return}
   setRegion(cal.tool,rect);error();$('zoneLabels').innerHTML=calBoxes();$('calStatus').innerHTML=calStatus();
   $('trainer')?.parentElement.remove();drawScene()
 };
 drawScene();
 if($('typeLabel')){
   drawSample($('typeLabel'),r.target.header);
   document.querySelectorAll('[data-sample]').forEach(c=>drawSample(c,r.target.pins[+c.dataset.sample].sample))
 }
}
function testCalibration(reload=false){
 return work(async()=>{
   if(cal.file?.size>25*1024*1024)throw new Error('标定截图须小于 25 MB。');
   const needs=reload||!cal.img;
   const res=await api('run',{module:'calibrate',files:cal.file?[await read(cal.file)]:[],demo:!cal.file,
                              options:{...calOptions(),io:cal.file?config.tools.block.io:cal.sample.toUpperCase()},sample:cal.sample,selected:cal.selected,wantImage:needs});
   if(needs){
     const img=new Image();img.src=res.image;await img.decode();cal.img=img;delete res.image
   }
   cal.result=res;cal.verified=true;paint()
 })
}
function saveCalibration(){
 if(!cal.verified)return error('保存前请点击「试识别」，核对标定范围。');
 const r=cal.result,z=cal.zones[r.size];
 if((z?.source||z?.copy)&&r.placement?.error)return error(r.placement.error);
 if(z?.source&&r.placement?.staged&&(!r.check||r.count!==1))return error('暂存区应只有一个可识别的蓝色旧块。');
 if(z?.target&&r.target.state!=='found')return error('新块范围应仅含一个模板块。请调整或清除新块范围。');
 if(z?.copy){
   const [l,t,x,y]=z.copy;
   if(!r.target.rect||x-l<r.target.rect[2]||y-t<r.target.rect[3])return error('副本区域须能完整放下识别到的新块。');
   if([z.source,z.target].some(b=>b&&l<b[2]&&x>b[0]&&t<b[3]&&y>b[1]))return error('副本空白区不能与旧块或模板区域重叠。')
 }
 const next=clone(config);next.tools.block=calOptions();return persist(next,'block')
}
function afterCalibrationSave(){
 cal.learned=clone(config.tools.block.learned);cal.zones=clone(config.tools.block.regions)
}
function stageLearning(){
 const r=cal.result.target,kind=$('teachKind').value;
 if(!kind)return error('请先选择新块类型。');
 if((r.knownDI&&kind!=='DI')||(r.kind&&r.kind!==kind))return error('截图上识别的类型与选择不符，未录入。');
 const samples={};
 for(const input of document.querySelectorAll('[data-label]')){
   const name=input.value.trim(),p=r.pins[+input.dataset.label];
   if(!name)continue;
   if(!/^[A-Za-z_][A-Za-z0-9_]{0,39}$/.test(name))return error('管脚名应由字母、数字或下划线组成。');
   const key=p.side+':'+name;
   if(Object.keys(samples).some(k=>k.toLowerCase()===key.toLowerCase()))return error('同侧管脚名重复，请核对。');
   samples[key]=p.sample
 }
 if(!Object.keys(samples).length)return error('至少填写一个已知管脚名。');
 cal.learned[kind]={header:r.header,pins:samples};cal.verified=false;announceChange();testCalibration()
}
function chooseCalibration(file){
 if(!cal.verified&&changed)return error('先试识别当前标定，再切换截图。');
 cal.file=file;cal.result=null;cal.img=null;cal.verified=false;paint();testCalibration(true)
}
function calibrationCommand(cmd,el){
 switch(cmd){
 case 'calCapture':
   if(!cal.verified&&changed)return error('请先试识别，再切换标定图。');
   work(async()=>{
     toast('请在 3 秒内切回 CFC，保持窗口不动。');
     const photo=await api('run',{module:'capture'});
     cal.file=new File([bytes(photo.image.split(',')[1])],'现场窗口.png',{type:'image/png'});
     cal.result=null;cal.img=null;cal.verified=false;
     setTimeout(()=>testCalibration(true),0)
   });
   break;
 case 'calFile':pick('.png,.jpg,.jpeg,.bmp',false,f=>chooseCalibration(f[0]));break;
 case 'calDI':case 'calDO':cal.sample=cmd.slice(3).toLowerCase();chooseCalibration(null);break;
 case 'calBlue':cal.selected=!cal.selected;chooseCalibration(null);break;
 case 'calTask':chooseCalibration(jobs.block.files[jobs.block.index]);break;
 case 'zoneSource':case 'zoneTarget':case 'zoneCopy':cal.tool=cmd.slice(4).toLowerCase();paint();break;
 case 'clearRect':setRegion(el.dataset.zone,null);paint();break;
 case 'clearSize':delete cal.zones[el.dataset.size];announceChange();cal.verified=false;paint();break;
 case 'forget':delete cal.learned[el.dataset.kind];announceChange();cal.verified=false;paint();break;
 case 'zoomCal':cal.zoom=!cal.zoom;paint();break;
 case 'calTest':testCalibration();break;
 case 'learn':stageLearning();break;
 case 'propose':{
   if(!cal.verified)return error('请先试识别当前范围。');
   const r=cal.result;
   const expand=([x,y,w,h])=>[Math.max(0,x-14),Math.max(0,y-14),Math.min(cal.img.width,x+w+14),Math.min(cal.img.height,y+h+14)];
   if(r.count===1&&r.placement?.staged)setRegion('source',expand(r.sources[0]));
   if(r.target.rect)setRegion('target',expand(r.target.rect));
   if(cal.verified)return error('没有唯一候选，请手动框选。');
   paint();testCalibration();break
 }
 default:return false
 }
 return true
}
