"use strict";
const $ = id => document.getElementById(id);
const all = selector => Array.from(document.querySelectorAll(selector));
const esc = value => String(value??"").replace(/[&<>"']/g,ch=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[ch]));
const icons = {
 brush:"M15 4l5-2 2 2-2 5-9 9-5-5zM6 13c-5 1-1 5-5 8 7 1 10-1 10-4",
 shelf:"M4 4v16m5-16v16m4-14 4-1 5 14-4 1z",
 down:"M12 3v12m-5-5 5 5 5-5M3 15v5h18v-5",
 pulse:"M2 13h5l3-9 5 16 2-7h5",
 gear:"M12 2l3 1 .5 2 2 1 2-.5 2 3-1 2v3l1 2-2 3-2-.5-2 1-.5 2-3 1-3-1-.5-2-2-1-2 .5-2-3 1-2v-3l-1-2 2-3 2 .5 2-1 .5-2z M15 12a3 3 0 1 1-6 0 3 3 0 1 1 6 0",
 reset:"M3 4v6h6M3 10A9 9 0 1 1 5 18",
 refresh:"M3 4v6h6M3 10a9 9 0 0 1 16-4M21 20v-6h-6m6 0a9 9 0 0 1-16 4",
 sliders:"M3 6h5m4 0h9M3 18h10m4 0h4M10 4v4m5 8v4M3 12h12m4 0h2m-4-2v4",
 frame:"M3 9V3h6m6 0h6v6m0 6v6h-6m-6 0H3v-6M9 9h6v6H9z",
 image:"M3 4h18v16H3zM3 16l5-6 5 6 3-3 5 5M15 8h1",
 layers:"m2 7 10-5 10 5-10 5zM2 12l10 5 10-5M2 17l10 5 10-5",
 dice:"M4 3h16a1 1 0 0 1 1 1v16a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1M7 7h.6m4 5h.8m4 5h.6",
 copy:"M8 8h12v13H8zM5 16H3V3h12v2",
 file:"M5 2h10l5 5v15H5ZM14 2v6h6M9 12h7m-7 4h5",
 spark:"m10 3 2.5 7.5L20 13l-7.5 2.5L10 23l-2.5-7.5L0 13l7.5-2.5zM19 2v6m-3-3h6",
 close:"m5 5 14 14M5 19 19 5"
};
function icon(key){return `<svg class="ico" aria-hidden="true" viewBox="0 0 24 24"><path d="${icons[key]||icons.file}"/></svg>`}
all("[data-i]").forEach(el=>el.insertAdjacentHTML("afterbegin",icon(el.dataset.i)));
for(let i=0;i<46;i++){
 const x=i<23?i*8:480-(i-23)*6.7, depth=Math.min(x,480-x);
 const scale=.28+Math.abs(Math.cos(i*8))*.9;
 $("trees").insertAdjacentHTML("beforeend",`<use href="#pine" fill="#366b68" transform="translate(${x} ${380+depth*.35-48*scale}) scale(${scale})"/>`);
}
for(let i=0;i<29;i++){
 const x=i*18,scale=.35+Math.abs(Math.cos(i*3.85))*(.5+Math.pow(Math.abs(x-220)/200,2)*2);
 $("front").insertAdjacentHTML("beforeend",`<use href="#pine" fill="${i%3?'#123a40':'#102f36'}" transform="translate(${x} ${565+20*Math.sin(i)-48*scale}) scale(${scale})"/>`);
}
let config, inventory, currentMode="lexicon", snapshotId=0, timer, key="", busy=false, notices=[], probes={}, currentTab="character", refreshTimer;
const kinds={diffusion_models:"扩散模型",checkpoints:"整合模型",text_encoders:"文本编码器",vae:"VAE",character:"人物 LoRA",style:"画风 LoRA",unknown:"待分类",pose:"姿态控制",clip_vision:"视觉编码器",controlnet:"ControlNet",model_patches:"模型补丁",loras:"LoRA"};
const fields=["people","gender","gender2","complex","size","seed","name","series","traits","name_en","series_en","traits_en","name2","name2_en","series2","series2_en","traits2","traits2_en","notes","notes_en","character","style","theme","place","pose","angle","expression","framing","weather","light"];

function fill(id,rows,selected){
 const field=$(id);field.replaceChildren();
 for(const [value,name,disabled] of rows){const opt=new Option(name,value); opt.disabled=!!disabled;field.add(opt)}
 if(selected!==undefined && rows.some(row=>row[0]===selected&&!row[2]))field.value=selected;
}
function isLocalMode(){return currentMode==="lexicon"}
let writerJob=null, previewing=false;
function selectedSize(){
 return $("size").value==="custom"?$("pixelsWide").value+"x"+$("pixelsHigh").value:$("size").value;
}
function stateForm(){
 const model=Object.fromEntries([...fields,"route"].map(name=>[name,$(name).value]));
 model.people=Number(model.people);
 model.group_detail=$("groupDetail").value==="auto"?"auto":Number($("groupDetail").value);
 model.look=$("look").value||"off";
 model.writing=currentMode;
 if(currentMode==="web"){model.compact=$("webTemplate").value==="short";model.writer_label=$("webWriter").value.trim()}
 model.size=selectedSize();
 model.remap_lora=$("remapLora").value;
 model.remap_source_blocks=Number($("remapSource").value);
 model.remap_save=$("remapSave").checked;
 model.complex=model.complex==="yes";
 if(poseEditor.selection()){
  model.skeleton=poseEditor.selection();
  const pw=poseEditor.weight();
  if(pw)model.pose_weight=pw;
 }
 if(typeof builtImg2Img!=="undefined"&&builtImg2Img.active()){
  model.img2img=builtImg2Img.meta();
 }
 if(!isLocalMode()){
  const free={idea:$("idea").value.trim()};
  if(model.people>1)free.cast_names=poseEditor.names();
  for(const key of ["route","size","seed","people","complex","writing","compact","writer_label","style","look","character","skeleton","pose_weight","group_detail","img2img"])if(model[key]!==undefined)free[key]=model[key];
  return free;
 }
 model.mix=wordBank.selection();
 model.word_selection=true;
 model.cast_keys=wordBank.rosterKeys();
 if(model.people===2){model.interaction=model.skeleton?"":wordBank.interaction();model.pose=""}
 return model;
}
async function api(path,packet){
 const r=await fetch("/api/"+path,packet===undefined?{}:{method:"POST",headers:{"Content-Type":"application/json","X-ArtDesk":config.nonce},body:JSON.stringify(packet)});
 let result;
 try{result=await r.json()}catch{throw Error("本机服务未返回数据，请检查控制台进程")}
 if(!r.ok) throw Error(result.error||"操作失败");
 return result;
}
function note(message,bad=false){
 const el=$("toast");el.textContent=message;el.className=bad?"error":"";el.hidden=false;
 clearTimeout(timer);timer=setTimeout(()=>el.hidden=true,bad?8000:3600);
 if(bad){notices.unshift({message,id:new Date().toLocaleTimeString()});notices.length=Math.min(notices.length,20);showEvents()}
}
function failed(error){
 const message=error.message||"操作未完成";
 if($("modal").open){$("dialogError").textContent=message;$("dialogError").hidden=false}
 note(message,true);
}
function bind(id,callback){$(id).onclick=event=>Promise.resolve().then(()=>callback(event)).catch(failed)}
function modal(title,html){
 $("modalTitle").textContent=title;
 $("dialogBody").innerHTML=html+'<div id="dialogError" class="notice bad" hidden></div>';
 if(!$("modal").open)$("modal").showModal();
}
function link(url,label){return `<a href="${esc(url)}" target="_blank" rel="noopener noreferrer">${esc(label)} ↗</a>`}
function badge(text,style=""){return `<span class="badge ${style}">${esc(text)}</span>`}
function item(main,detail,extra="",type="file"){
 return `<div class="asset"><span class="mark">${icon(type)}</span><div class="grow"><div class="value">${esc(main)}</div><div class="hint">${esc(detail)}</div></div><div class="actions">${extra}</div></div>`;
}
bind("close",()=>$("modal").close());
$("modal").addEventListener("close",()=>{if($("newKey"))$("newKey").value=""});
function view(name){
 all(".view").forEach(el=>el.hidden=el.id!==name);
 all("nav button").forEach(el=>el.classList.toggle("active",el.dataset.view===name));
 window.scrollTo(0,0);
 if(name==="monitor"||name==="library")inspect(true);
 if(name==="studio")requestAnimationFrame(fitCanvas);
 if(name==="album")photoShelf.load();
 director.updateDock();
}
all("[data-view]").forEach(el=>el.onclick=()=>view(el.dataset.view));
bind("connect",()=>view("monitor"));bind("inventoryLink",()=>view("library"));
function syncRemap(){
 const selected=$("remapLora").value;
 if(selected){
  const actor=inventory?.find(row=>row.role==="character"&&row.key===$("character").value);
  if(!isLocalMode()||$("people").value!=="1"||actor?.file!==selected)$("remapLora").value="";
 }
 const active=!!$("remapLora").value;
 if(!active){$("remapSource").value="28";$("remapSave").checked=false}
 $("remapSourceBox").hidden=$("remapSaveBox").hidden=!active;
 $("remapLora").disabled=!isLocalMode()||$("people").value!=="1";
}
function applyXL(){
 $("size").value="896x1152";
 $("complex").value="no";
 $("complexCheck").checked=false;
}
function detailSize(width,height){
 const total=Number($("people").value),multi=total>1;
 const routeObj=config?.routes?.find(item=>item.id===$("route").value);
 const twoStage=!routeObj||routeObj.stages.length>1;
 $("groupDetailRow").hidden=!twoStage;
 const choice=$("groupDetail").value;
 const factor=!twoStage?1:choice==="auto"?((multi?width===1152&&height===896:width===768&&height===1024)?1.5:1):Number(choice);
 const result=[width,height].map(side=>16*Math.round(side*factor/16));
 const skel=!!poseEditor.selection();
 let tip=factor===1?"按当前画幅生成。":"第二段输出 "+result.join(" × ")+"，需要更多显存和时间。";
 if(factor>1&&total>=4)tip+=" 4 人及以上细化耗时较长（叠加骨架在 8 GB 显存约 9–10 分钟）且小脸细节易软化，建议先试「均衡 1.25 倍」或「原尺寸」。";
 else if(factor>1&&skel&&total>=3)tip+=" 3 人骨架区域细化耗时较长（8 GB 显存约 8 分钟），试构图可先选「均衡 1.25 倍」或「原尺寸」。";
 else if(factor>1&&!multi)tip+=" 首段保持原尺寸定构图，第二段高清精修五官、发丝与手部。";
 $("groupDetailHint").textContent=tip;
 return result;
}
function formatRatio(w,h){
 if(!(w>0&&h>0))return "";
 const a=Math.round(w),b=Math.round(h);
 const gcd=(x,y)=>y?gcd(y,x%y):x;
 const g=gcd(a,b),rw=a/g,rh=b/g;
 if(rw<=21&&rh<=21)return rw+":"+rh;
 return w>=h?(w/h).toFixed(2).replace(/\.?0+$/,"")+":1":"1:"+(h/w).toFixed(2).replace(/\.?0+$/,"");
}
function orientLabel(w,h){
 if(!(w>0&&h>0))return "请输入有效宽高";
 return w===h?"方形画幅":w>h?"横向画幅":"竖向画幅";
}
function paintRatioBox(frameId,textId,orientId,w,h,extra=""){
 const frame=$(frameId),text=$(textId),orient=$(orientId);
 if(!frame||!text||!orient)return;
 if(!(w>0&&h>0)){
  frame.style.width="24px";frame.style.height="24px";
  text.textContent="待输入有效尺寸";orient.textContent=extra||"边长 384–2048，16 的倍数";return;
 }
 const ratio=Math.max(0.2,Math.min(5,w/h));
 const max=38,fw=ratio>=1?max:Math.max(8,Math.round(max*ratio)),fh=ratio>=1?Math.max(8,Math.round(max/ratio)):max;
 frame.style.width=fw+"px";frame.style.height=fh+"px";
 text.textContent=formatRatio(w,h)+" · "+Math.round(w)+" × "+Math.round(h);
 orient.textContent=orientLabel(w,h)+(extra?" · "+extra:"");
}
function syncBuiltDimension(){
 const resolution=selectedSize(),[width,height]=resolution.split("x").map(Number);
 const fail=![width,height].every(side=>Number.isInteger(side)&&side>=384&&side<=2048&&side%16===0)||width*height>3145728;
 const output=fail?[width||0,height||0]:detailSize(width,height);
 if($("size").value==="custom"){
  paintRatioBox("customRatioFrame","customRatioText","customRatioOrient",width,height,
   fail?"需为 384–2048 且 16 的倍数":(output[0]!==width||output[1]!==height?"二段细化输出 "+output.join(" × "):""));
 }
 if(typeof studioTools==="undefined"||!studioTools.personal()){
  $("dimension").textContent=!fail?output.join(" × ")+" · "+formatRatio(output[0],output[1]):(width>0&&height>0?Math.round(width)+" × "+Math.round(height)+" · "+formatRatio(width,height):"—");
 }
 return {width,height,fail,output};
}
function changeForm(){
 syncRemap();
 poseEditor.sync();
 invalid=true;
 $("character").disabled=Number($("people").value)>1;
 $("reply").value="";
 const {width,height,fail,output}=syncBuiltDimension();
 if(fail)$("groupDetailRow").hidden=Number($("people").value)<=1;
 $("customDimensions").hidden=$("size").value!=="custom";
 const tooLarge=!fail&&output[0]*output[1]>3145728;
 const warning=$("resolutionWarning");
 warning.hidden=!fail&&!tooLarge&&width*height<=1100000;
 warning.textContent=tooLarge&&!fail?"细化后超过 315 万像素，请缩小画幅或选择原尺寸。":fail?"请填写有效画幅：边长 384–2048，16 的倍数，总像素不超过 3,145,728。":"高分辨率需要更多显存。显存不足时，建议先用 768 × 1024 或 1152 × 896。";
 if(isLocalMode()){wordBank.paint();wordBank.pending()}
 if(width>0&&height>0)fitCanvas();
 $("make").disabled=$("preview").disabled=$("export").disabled=$("apiWrite").disabled=true;
 $("copyFrame").disabled=true;
 clearTimeout(refreshTimer);snapshotId++;
 if(typeof extensions!=="undefined")extensions.notifyState();
 if(fail||tooLarge){notice("请调整画幅或细化倍率。",true);return}
 refreshTimer=setTimeout(()=>inspect(false),140);
}
let snapshot, forced="", invalid=false, locked=false, polling=false;
function notice(message,bad=false){
 $("precheck").className="notice"+(bad?" bad":"");$("precheck").textContent=message;
}
function connection(state){
 $("connect").classList.toggle("ok",!!state.online);
 $("connect").querySelector("span").textContent=state.online?"ComfyUI 已连接":"未连接";
 $("health").textContent=state.online?config.settings.url+"　·　运行 "+state.running+"　等待 "+state.pending+"　"+state.gpu+(state.total?"　显存可用 "+state.vram+" / "+state.total+" GiB":""):state.error;
 showEvents(state);
}
function showEvents(state=snapshot?.state){
 const errors=[...notices,...(state?.errors||[]),...(snapshot?.errors||[]).map(message=>({message,id:"本机日志"}))];
 $("events").innerHTML=errors.map(row=>item(row.id,row.message,"","pulse")).join("")||'<div class="empty">近期没有发现异常</div>';
 if(typeof netSearch!=="undefined")netSearch.renderStudioDiag();
}
const LOOK_LABELS=[
 "柔光薄涂 · 暖色赛璐璐","通透彩绘 · 霓虹高光","光影厚涂 · 电影质感","淡雅水彩 · 星雾柔边",
 "细腻线稿 · 清冷珠光","清澈平涂 · 青春透明感","锐利线条 · 高反差潮绘","糖果荧光 · 轻盈赛璐璐",
 "明快插画 · 轻复古色调","洁净细线 · 柔焦空气感","高饱和潮绘 · 街头光影","暖润厚涂 · 柔光体积感",
 "雾感水彩 · 柔雅半厚涂","清透笔触 · 柔和日系光","鲜亮平涂 · 灵动线条","暖调半厚涂 · 轻绘本感",
 "轻透彩铅 · 柔和光晕","清甜赛璐璐 · 柔粉光感","高光漆感 · 华丽细节","柔和渐变 · 梦幻光斑",
 "冷调厚涂 · 质感阴影","轻雾淡彩 · 细腻层次","元气明彩 · 干净赛璐璐","通透光影 · 轻油画笔触",
 "明亮动画风 · 柔和轮廓","爽朗细线 · 阳光透色","柔光轻彩 · 朦胧水雾"
];
let shiftHeld=false,hoveredLook=null;
function updateLookTip(){
 const tip=$("lookShiftTip");
 if(!tip)return;
 const combo=hoveredLook?.dataset.combo||"";
 if(!shiftHeld||!combo){tip.hidden=true;return}
 tip.textContent="画风组合："+combo;
 tip.hidden=false;
 const rect=hoveredLook.getBoundingClientRect();
 const w=tip.offsetWidth||280,h=tip.offsetHeight||36;
 let left=rect.right+10;
 if(left+w>window.innerWidth-10)left=Math.max(10,rect.left-w-10);
 if(left+w>window.innerWidth-10)left=Math.max(10,window.innerWidth-w-10);
 let top=rect.top+rect.height/2-h/2;
 top=Math.max(10,Math.min(top,window.innerHeight-h-10));
 tip.style.left=Math.round(left)+"px";
 tip.style.top=Math.round(top)+"px";
}
function closeLookMenu(){
 const menu=$("lookMenu"),trigger=$("lookTrigger");
 if(menu)menu.hidden=true;
 if(trigger)trigger.setAttribute("aria-expanded","false");
 if(hoveredLook&&hoveredLook!==trigger){hoveredLook=null;updateLookTip()}
}
function syncLookUI(){
 const sel=$("look"),trigger=$("lookTrigger"),label=$("lookLabel"),opts=$("lookOptions");
 if(!sel||!trigger||!label)return;
 trigger.disabled=sel.disabled;
 const current=sel.value||"off";
 const match=[...sel.options].find(opt=>opt.value===current);
 label.textContent=match?match.textContent:"不添加";
 const idx=Number(current);
 trigger.dataset.combo=(/^\d+$/.test(current)&&config?.looks?.[idx-1])?config.looks[idx-1]:"";
 if(opts){
  for(const btn of opts.children){
   btn.setAttribute("aria-selected",String(btn.dataset.value===current));
  }
 }
 if(sel.disabled)closeLookMenu();
 updateLookTip();
}
function buildLookMenu(){
 const sel=$("look"),opts=$("lookOptions"),trigger=$("lookTrigger"),menu=$("lookMenu"),picker=$("lookPicker");
 if(!sel||!opts||!trigger||!menu)return;
 opts.replaceChildren();
 for(const option of sel.options){
  const btn=document.createElement("button");
  btn.type="button";btn.className="lookOption";btn.setAttribute("role","option");
  btn.dataset.value=option.value;
  const idx=Number(option.value);
  btn.dataset.combo=(/^\d+$/.test(option.value)&&config?.looks?.[idx-1])?config.looks[idx-1]:"";
  btn.textContent=option.textContent;
  btn.onmouseenter=btn.onmousemove=e=>{hoveredLook=btn;shiftHeld=!!e.shiftKey;updateLookTip()};
  btn.onmouseleave=()=>{if(hoveredLook===btn){hoveredLook=null;updateLookTip()}};
  btn.onclick=()=>{
   sel.value=option.value;
   closeLookMenu();
   syncLookUI();
   if(sel.onchange)sel.onchange();
  };
  opts.append(btn);
 }
 trigger.onmouseenter=trigger.onmousemove=e=>{hoveredLook=trigger;shiftHeld=!!e.shiftKey;updateLookTip()};
 trigger.onmouseleave=()=>{if(hoveredLook===trigger){hoveredLook=null;updateLookTip()}};
 trigger.onclick=()=>{
  if(trigger.disabled)return;
  const open=menu.hidden;
  menu.hidden=!open;
  trigger.setAttribute("aria-expanded",String(open));
  if(open){
   const active=opts.querySelector('[aria-selected="true"]');
   if(active)active.scrollIntoView({block:"nearest"});
  }else{updateLookTip()}
 };
 if(!picker.dataset.wired){
  picker.dataset.wired="1";
  document.addEventListener("click",e=>{if(!picker.contains(e.target))closeLookMenu()});
  window.addEventListener("keydown",e=>{
   if(e.key==="Shift"){shiftHeld=true;updateLookTip()}
   else if(e.key==="Escape"&&!menu.hidden)closeLookMenu();
  });
  window.addEventListener("keyup",e=>{if(e.key==="Shift"){shiftHeld=false;updateLookTip()}});
  window.addEventListener("blur",()=>{shiftHeld=false;hoveredLook=null;updateLookTip()});
 }
 syncLookUI();
}
function renderCheck(){
 poseEditor.refresh();
 if(invalid)return;
 const row=snapshot?.choices.find(c=>c.id===$("route").value);
 const pending=snapshot?.state.running||snapshot?.state.pending;
 const needsIdea=!isLocalMode()&&!$("idea").value.trim();
 const miss=needsIdea||row?.awaitingActor||(isLocalMode()?!wordBank.ready():!$("reply").value.trim());
 $("make").disabled=busy||!row?.ready||!!pending||miss;
 $("preview").disabled=$("export").disabled=busy||previewing||!row||!!row.blocked||miss;
 $("apiWrite").disabled=needsIdea||busy||!row||!!row.blocked||row.awaitingActor;
 $("copyFrame").disabled=needsIdea||!row||!!row.blocked||row.awaitingActor;
 if(!row){$("look").disabled=false;$("lookHint").hidden=true;syncLookUI();$("routeDesc").textContent="当前没有匹配路线";notice("没有兼容路线。请检查 LoRA 与底模是否匹配；XL 需要单人、基础场景及适合的画幅。",true);return}
 const targets=row.stages.filter(stage=>config.lookStages.includes(stage));
 $("look").disabled=!targets.length||!!$("style").value;
 syncLookUI();
 $("lookHint").hidden=false;
 $("lookHint").textContent=$("style").value?"已选画风 LoRA，画风标签暂停。":targets.length?"仅影响 "+targets.map(stage=>config.models[stage]).join("、")+"（可与 3D 骨架叠加）· 按住 Shift 滑过技法词可看画风组合":"本路线不使用 Anima 画风语法。";
 $("rerollArt").hidden=$("result").hidden;
 $("rerollArt").disabled=busy;
 if($("useAsImg2Img")){$("useAsImg2Img").hidden=$("result").hidden;$("useAsImg2Img").disabled=busy}
 if(typeof builtImg2Img!=="undefined")builtImg2Img.syncBtn();
 $("routeDesc").textContent=(row.id===snapshot.recommended?"推荐 · ":"")+row.stages.map(stage=>config.models[stage]).join(" → ");
 const routeSrcEl=$("routeSources");
 if(routeSrcEl){
  const routeObj=config?.routes?.find(item=>item.id===row.id);
  const srcs=routeObj?.sources||[];
  if(srcs.length){
   routeSrcEl.innerHTML="源工作流参考："+srcs.map(s=>link(s.url,s.label)).join(" · ")+"（已开箱即用，仅供感兴趣时查看）";
   routeSrcEl.hidden=false;
  }else{routeSrcEl.hidden=true;routeSrcEl.innerHTML=""}
 }
 if(typeof netSearch!=="undefined")netSearch.setMissing("built",row.id,"",row.missing_items||[],{autoTrigger:false});
 notice(row.issues[0]||(pending?"ComfyUI 队列有任务，请稍后刷新":miss?(isLocalMode()?"请核对提示词":"等待分段 JSON 草稿"):"环境就绪 · "+(row.stages.length>1?"双阶段出图":"单阶段出图")),!!row.issues.length);
}
async function inspect(refresh=false){
 const requestId=++snapshotId;
 try{
  const form=stateForm();
  const result=await api("inspect",{form,refresh});
  if(requestId!==snapshotId)return;
  invalid=false;snapshot=result;inventory=result.files;connection(result.state);
  const remapSelected=$("remapLora").value;
  fill("remapLora",[["","不启用"],...inventory.filter(row=>row.role==="character"&&row.models.some(name=>["base","anima29"].includes(name))&&!result.required.some(card=>card.installed===row.key)).map(row=>[row.file,row.name+" · "+row.models.join("/")])],remapSelected);
  for(const [field,role] of [["character","character"],["style","style"]]){
   const registered=inventory.filter(r=>r.role===role);
   fill(field,[["",registered.length?"不使用":"未登记可用文件"],...registered.map(r=>[r.key,r.name+" · "+r.models.map(m=>config.models[m]).join("/")])],form[field]);
  }
  const lostCharacter=form.character&&!$("character").value;
  if(lostCharacter||form.style&&!$("style").value||remapSelected&&!$("remapLora").value){
   if(lostCharacter){
    wordBank.clearPerson();
    $("remapLora").value="";
   }
   note("选中的 LoRA 已移除或校验未通过，请重新选择",true);
   changeForm();
   return;
  }
  for(const entry of result.choices){
   if(entry.xl&&!form.character&&form.people===1&&!form.complex&&wordBank.compatibleActors(entry.id).length){
    entry.awaitingActor=true;entry.blocked="";entry.ready=false;
    entry.issues=["请点选上方人物，自动装载对应 LoRA"];
   }
  }
  const preferred=result.choices.find(r=>r.id===forced&&!r.blocked&&(r.ready||r.awaitingActor||!result.state.online));
  if(!preferred)forced="";
  fill("route",result.choices.map(row=>[row.id,(row.ready||row.awaitingActor?"":"缺条件 · ")+row.title+"（"+row.tier+"）",!!row.blocked||result.state.online&&!row.ready&&!row.awaitingActor]),preferred?.id||result.recommended);
  if(!$("route").value&&result.recommended)$("route").value=result.recommended;
  if(form.route&&form.route!==$("route").value)$("reply").value="";
  if(!result.recommended){
    $("route").selectedIndex=-1;
    notice("条件冲突，请调整画面人数、LoRA 或画幅",true);
  }
  if(poseEditor.sync()){changeForm();return}
  if(isLocalMode()&&wordBank.rosterFor($("route").value)){changeForm();return}
  renderCheck();renderLibrary();resources();
  if(isLocalMode())wordBank.update(requestId);
  studioTools.connected(result.state.online);
  $("diagnostics").innerHTML=result.choices.map(r=>item(r.title,r.issues.join("；")||"节点、权重及选项已就绪",badge(r.ready?"可用":"不可用",r.ready?"":"weak"),"layers")).join("");
 }catch(e){
  if(requestId!==snapshotId)return;
  invalid=true;notice(e.message,true);$("make").disabled=$("preview").disabled=$("export").disabled=$("apiWrite").disabled=true;failed(e);
 }
}
function routeList(){
 if(!snapshot)return;
 const srcMap=Object.fromEntries((config?.routes||[]).map(item=>[item.id,item.sources||[]]));
 const official=config?.officialTemplatesUrl?link(config.officialTemplatesUrl,"ComfyUI 官方工作流模板库"):"";
 modal("工作流检查",'<p class="hint">分级参考本机小样，非通用质量排名。双人仅列通过实图抽测的路线，XL 需人物 LoRA。所有内置路线均已适配开箱即用，以下源链接仅供感兴趣时查阅原作者说明。</p>'+snapshot.choices.map(r=>{
  const srcLinks=(srcMap[r.id]||[]).map(s=>link(s.url,s.label)).join(" ");
  return item(r.title+"（"+r.tier+"）",r.issues.join("；")||r.id,
   srcLinks+(r.ready?'<button data-use="'+esc(r.id)+'" class="plain">使用</button>':badge("缺条件","weak")),"layers");
 }).join("")+'<div class="row wrap"><button id="openFiles" class="plain">查看配套文件</button>'+official+'</div>');
 all("[data-use]").forEach(el=>el.onclick=()=>{forced=el.dataset.use;$("route").value=forced;$("modal").close();changeForm()});
 bind("openFiles",()=>{$("modal").close();view("downloads")});
}
function mode(value){
 if(value==="lexicon"&&Number($("people").value)>2){
  wordBank.setCount("2");note("点选词库最多两人，已切回双人。");
 }
 if(currentMode!==value){
  if($("character").value)wordBank.clearPerson();
  $("character").value="";$("style").value="";$("look").value="off";
  writerJob=null;
 }
 currentMode=value;
 for(const id of ["wordRows","wordSearch","wordTools","manual"])$(id).hidden=!isLocalMode();
 $("detailTerms").hidden=true;
 $("requiredHint").hidden=true;
 $("pairHint").hidden=true;
 $("freeIdea").hidden=$("ideaHeading").hidden=isLocalMode();
 all("[data-count]").forEach(button=>button.classList.toggle("active",button.dataset.count===$("people").value));
 all("[data-mode]").forEach(el=>el.classList.toggle("active",el.dataset.mode===value));
 $("webHelp").hidden=value!=="web";$("apiHelp").hidden=value!=="api";$("pasteField").hidden=isLocalMode();
 $("liveText").hidden=$("copyPositive").hidden=$("stageTabs").hidden=!isLocalMode();
 $("writingTitle").textContent=isLocalMode()?"提示词":"写稿设置";
 $("llmExtra").hidden=isLocalMode();
 if(isLocalMode()){$("complexCheck").checked=false;$("complex").value="no"}
 $("apiStatus").textContent=(key||config?.apiKey?"有密钥 · ":"未设置密钥 · ")+(config?.settings?.model||"")+"。点击写稿会产生 API 费用。";
 $("reply").value="";if(snapshot)changeForm();
}
const setupStore="artdesk.onboarding.v1";
const setupWizard=(()=>{
 const steps=[
  {id:"comfy",short:"ComfyUI 地址",title:"第 1 步 · 连接本机 ComfyUI 服务"},
  {id:"dir",short:"模型目录",title:"第 2 步 · 指定 ComfyUI 安装目录"},
  {id:"api",short:"写稿 API",title:"第 3 步 · DeepSeek 官方 API 写稿（可选）"},
  {id:"assist",short:"AI 助手与语音",title:"第 4 步 · AI 助手与语音输入（可选）"}
 ];
 let step=0,viewMode="guide",firstRun=false,pulseTimer=null;
 const dlg=()=>$("setupWizard");
 function readFlag(){try{return localStorage.getItem(setupStore)||""}catch{return ""}}
 function writeFlag(val){try{localStorage.setItem(setupStore,val)}catch{}}
 function spotlightGear(){
  const btn=$("prefs");
  btn.classList.remove("gearPulse");
  void btn.offsetWidth;
  btn.classList.add("gearPulse");
  clearTimeout(pulseTimer);
  pulseTimer=setTimeout(()=>btn.classList.remove("gearPulse"),3600);
 }
 function showErr(msg){$("setupError").textContent=msg||"";$("setupError").hidden=!msg}
 function showFeed(msg,bad=false){
  const el=$("setupFeedback");
  el.textContent=msg||"";el.className="notice"+(bad?" bad":"");el.hidden=!msg;
 }
 function clearSecrets(){
  if($("wizKey"))$("wizKey").value="";
  if($("newKey"))$("newKey").value="";
 }
 function stepState(){
  const s=config.settings,st=snapshot?.state;
  const ai=director.statusSummary();
  return [
   !!st?.online,
   !!(s.directory&&inventory?.length),
   !!(key||config.apiKey),
   !!(ai.harness||ai.api)
  ];
 }
 async function persist(partial){
  const prevUrl=config.settings.url;
  const next={url:config.settings.url,directory:config.settings.directory,model:config.settings.model,...partial};
  const cfg=await api("settings",next);
  config.settings=cfg;
  mode(currentMode);
  await inspect(true);
  if(cfg.url!==prevUrl)await studioTools.reload();
  return cfg;
 }
 function renderStep(){
  showErr("");showFeed("");
  const done=stepState(),s=config.settings,st=snapshot?.state,ai=director.statusSummary();
  $("setupSteps").innerHTML=steps.map((item,i)=>`<button type="button" role="tab" aria-selected="${i===step}" class="setupPill${i===step?" current":""}${done[i]?" ok":""}" data-step-jump="${i}"><b>${i+1}</b><span>${esc(item.short)}</span></button>`).join("");
  all("[data-step-jump]").forEach(b=>b.onclick=()=>{step=Number(b.dataset.stepJump);renderStep()});
  const body=$("setupStepBody");
  if(step===0){
   body.innerHTML=`<h3>${steps[0].title}</h3>
    <p class="hint">填写本机 ComfyUI 服务地址（如 <code>http://127.0.0.1:8188</code>）。用于读取已保存的工作流、核验节点与显存，并提交文生图、图生图和超分任务。暂未启动也可跳过，离线选词和导出不受影响。</p>
    <label>本机 ComfyUI 服务地址<input id="wizUrl" placeholder="http://127.0.0.1:8188" value="${esc(s.url)}"></label>
    <p class="hint">当前状态：${st?.online?badge("已连接")+" "+esc(st.gpu||"本机 ComfyUI")+(st.total?` · 显存可用 ${st.vram} / ${st.total} GiB`:""):badge("未连接","weak")+" "+esc(st?.error||"尚未连接本机 ComfyUI")}</p>`;
   $("setupNext").textContent="保存并下一步";
  }else if(step===1){
   body.innerHTML=`<h3>${steps[1].title}</h3>
    <p class="hint">填写包含 <code>models</code> 的 ComfyUI 安装目录，或直接填写 <code>models</code> 目录（例如 <code>D:/ComfyUI</code>）。用于扫描本地模型与 LoRA、拖入模型、下载 LoRA、图库浏览 ComfyUI 输出和读取日志。</p>
    <label>ComfyUI 安装目录（或 models 目录）<input id="wizDir" placeholder="例如 D:/ComfyUI 或 D:/ComfyUI/models" value="${esc(s.directory)}"></label>
    <p class="hint">当前状态：${s.directory?badge("已填写")+" 已检出 "+(inventory?.length||0)+" 个模型文件，其中 "+(inventory?.filter(r=>r.role==="character"||r.role==="style").length||0)+" 个已登记 LoRA":badge("未填写","gray")+" 暂未配置目录，仍可先写稿或稍后再填"}</p>`;
   $("setupNext").textContent="保存并下一步";
  }else if(step===2){
   body.innerHTML=`<h3>${steps[2].title}</h3>
    <p class="hint">可选。不配置也能直接使用「我的工作流」「点选词库」和「网页写稿」。仅当在「画笺工作流 → API 写稿」显式点击写稿时，才会向官方 <code>https://api.deepseek.com</code> 发送请求（可能计费）。${link("https://platform.deepseek.com/api_keys","管理 API Key")}</p>
    <label>DeepSeek 模型 ID<input id="wizModel" value="${esc(s.model)}"></label>
    <label>临时 API Key（仅保留在当前页面内存，刷新清除）<input type="password" id="wizKey" autocomplete="new-password" placeholder="${key?"已设置临时密钥，留空保留":config.apiKey?"已检测到环境变量 DEEPSEEK_API_KEY，可留空":"留空可跳过，改用点选词库或网页写稿"}"></label>
    <div class="row"><span class="hint">密钥绝不写入设置文件。</span><button type="button" class="light" id="wizClearKey">清除临时密钥</button></div>`;
   bind("wizClearKey",()=>{key="";$("wizKey").value="";$("wizKey").placeholder="已清除临时密钥";mode(currentMode);showFeed("临时密钥已清除")});
   $("setupNext").textContent="保存并下一步";
  }else{
   body.innerHTML=`<h3>${steps[3].title}</h3>
    <p class="hint">可选扩展。开启后可在工作台底栏用自然语言调动作、改节点或附图修改，也支持本机 Handy Voice 语音输入。网页指令模式无需任何密钥。以下项目都可先跳过，稍后随时配置。</p>
    <div class="setupCards">
     <div class="setupCard"><div><strong>本机 DeepSeek Harness</strong><p class="hint">沿用客户端自己的账户与模型，连接后直接在底栏对话。</p></div><div class="actions">${badge(ai.harness?"已连接":"未连接",ai.harness?"":"gray")}<button type="button" class="plain" id="wizGoDsh">去配置 Harness</button></div></div>
     <div class="setupCard"><div><strong>API 对话（千问 / DeepSeek / OpenAI）</strong><p class="hint">填写独立对话密钥，支持附参考图或当前成图修改，费用自付。</p></div><div class="actions">${badge(ai.api?"已开启 · "+ai.apiModel:"未开启",ai.api?"":"gray")}<button type="button" class="plain" id="wizGoApi">去配置 API 对话</button></div></div>
     <div class="setupCard"><div><strong>本机语音输入（Handy Voice）</strong><p class="hint">需本机安装 Handy 桌面端、中文模型、Node.js 22+ 与 Handy Voice 2.0。</p></div><div class="actions"><button type="button" class="plain" id="wizCheckVoice">检测语音环境</button></div></div>
    </div>`;
   bind("wizGoDsh",()=>{finish(false);director.open("bridge")});
   bind("wizGoApi",()=>{finish(false);director.open("chat")});
   bind("wizCheckVoice",async()=>{
    showFeed("正在检测 Handy Voice…");
    const res=await api("voice_status",{});
    showFeed(res.message,!res.ready);
   });
   $("setupNext").textContent="完成配置";
  }
  $("setupPrev").hidden=step===0;
  $("setupSkipStep").hidden=step===steps.length-1;
 }
 function renderAll(){
  const s=config.settings,st=snapshot?.state,ai=director.statusSummary();
  $("setupAllPane").innerHTML=`<div class="setupSummary">
   ${badge(st?.online?"ComfyUI 已连接":"ComfyUI 未连接",st?.online?"":"weak")}
   ${badge(s.directory?"模型目录已配置":"模型目录未填",s.directory?"":"gray")}
   ${badge(key||config.apiKey?"写稿 API 可用":"写稿 API 未填",key||config.apiKey?"":"gray")}
   ${badge(ai.harness||ai.api?"AI 助手已连":"AI 助手未连",ai.harness||ai.api?"":"gray")}
  </div>
  <h3>本机 ComfyUI</h3>
  <label>服务地址<input id="newUrl" placeholder="http://127.0.0.1:8188" value="${esc(s.url)}"></label>
  <label>ComfyUI 安装目录<input id="newDir" placeholder="例如 D:/ComfyUI 或其 models 目录" value="${esc(s.directory)}"></label>
  <p class="hint">服务地址用于出图和读取本机工作流；目录用于模型库、图库和下载 LoRA。未填目录也能先写稿。</p>
  <div class="separator"></div><h3>DeepSeek 官方 API 写稿 · 可选</h3>
  <p class="hint">https://api.deepseek.com　·　${link("https://platform.deepseek.com/api_keys","管理 API Key")}</p>
  <label>模型 ID<input id="newModel" value="${esc(s.model)}"></label>
  <label>API Key（仅当前页面）<input type="password" id="newKey" autocomplete="new-password" placeholder="${key?"已设置，留空保留":config.apiKey?"已检测到环境变量，可留空":"未填可用点选词库或网页写稿"}"></label>
  <p class="hint">只有点击 API 写稿才会把简报发给 DeepSeek。密钥不写入设置文件。</p>
  <div class="separator"></div><h3>AI 助手与语音 · 可选</h3>
  <div class="row wrap"><span class="hint">在底栏自然语言调图、附图修改或使用 Handy Voice 语音输入。</span><div class="actions"><button type="button" class="plain" id="allGoDsh">Harness ↗</button><button type="button" class="plain" id="allGoApi">API 对话 ↗</button></div></div>
  <div id="allError" class="notice bad" hidden role="alert"></div>
  <div class="row setupFoot"><button type="button" class="light" id="clearKey">清除临时密钥</button><div class="actions"><button type="button" class="plain" id="restartGuide">逐项重新配置</button><button type="button" id="apply" class="primary">保存并检查</button></div></div>`;
  bind("clearKey",()=>{key="";$("newKey").value="";$("newKey").placeholder="已清除临时密钥";mode(currentMode);note("临时密钥已清除")});
  bind("allGoDsh",()=>{dlg().close();director.open("bridge")});
  bind("allGoApi",()=>{dlg().close();director.open("chat")});
  bind("restartGuide",()=>setMode("guide",0));
  bind("apply",async()=>{
   try{
    await persist({url:$("newUrl").value,directory:$("newDir").value,model:$("newModel").value});
    key=$("newKey").value.trim()||key;clearSecrets();
    writeFlag("done");dlg().close();mode(currentMode);note("连接设置已保存");
   }catch(err){$("allError").textContent=err.message||"保存失败";$("allError").hidden=false}
  });
 }
 function setMode(nextMode,targetStep){
  viewMode=nextMode;
  if(targetStep!==undefined)step=targetStep;
  all("[data-setup-mode]").forEach(b=>b.classList.toggle("active",b.dataset.setupMode===viewMode));
  $("setupGuidePane").hidden=viewMode!=="guide";
  $("setupAllPane").hidden=viewMode!=="all";
  $("setupTitle").textContent=firstRun?"初次配置向导":viewMode==="guide"?"逐项配置向导":"连接与配置设置";
  $("setupLead").hidden=viewMode!=="guide";
  if(viewMode==="guide")renderStep();else renderAll();
 }
 function finish(skipped){
  firstRun=false;
  clearSecrets();
  if(skipped){
   if(readFlag()!=="done")writeFlag("skipped");
   dlg().close();
   note("已跳过初始配置。随时可点击右上角小齿轮（⚙）重新逐项配置。");
   spotlightGear();
  }else{
   writeFlag("done");
   dlg().close();
   note("配置已完成，随时可点右上角小齿轮调整。");
  }
 }
 async function saveAndNext(){
  showErr("");
  const btn=$("setupNext");btn.disabled=true;
  try{
   if(step===0){
    await persist({url:$("wizUrl").value});
    step=1;renderStep();
    showFeed(snapshot?.state?.online?"ComfyUI 连接成功，请继续配置模型目录。":"已保存地址（当前暂未连上 ComfyUI，可先继续配置目录或稍后启动）。",!snapshot?.state?.online);
   }else if(step===1){
    await persist({directory:$("wizDir").value});
    step=2;renderStep();
    showFeed(config.settings.directory?"模型目录已保存并扫描完成。":"已保留空白目录，稍后可在右上角小齿轮补填。");
   }else if(step===2){
    await persist({model:$("wizModel").value});
    key=$("wizKey").value.trim()||key;clearSecrets();mode(currentMode);
    step=3;renderStep();
    showFeed("写稿 API 设置已更新。");
   }else{
    finish(false);
   }
  }catch(err){showErr(err.message||"保存失败，请核对输入")}
  finally{btn.disabled=false}
 }
 function firstMissingStep(){
  const done=stepState();
  const idx=done.indexOf(false);
  return idx===-1?0:idx;
 }
 function open({mode:requestedMode,step:requestedStep,initial=false}={}){
  if($("modal").open)$("modal").close();
  firstRun=!!initial;
  const flag=readFlag();
  const targetMode=requestedMode||(initial||flag==="skipped"?"guide":"all");
  const targetStep=requestedStep!==undefined?requestedStep:(initial?0:firstMissingStep());
  setMode(targetMode,targetStep);
  if(!dlg().open)dlg().showModal();
 }
 function maybeLaunch(){
  if(!readFlag())open({mode:"guide",step:0,initial:true});
 }
 function init(){
  all("[data-setup-mode]").forEach(b=>b.onclick=()=>setMode(b.dataset.setupMode));
  bind("setupPrev",()=>{if(step>0){step--;renderStep()}});
  bind("setupSkipStep",()=>{if(step<steps.length-1){step++;renderStep()}else finish(true)});
  bind("setupSkipAll",()=>finish(true));
  bind("setupNext",saveAndNext);
  bind("setupClose",()=>{if(firstRun||readFlag()!=="done")finish(true);else{clearSecrets();dlg().close()}});
  dlg().addEventListener("cancel",event=>{
   if(firstRun||readFlag()!=="done"){event.preventDefault();finish(true)}
  });
  dlg().addEventListener("close",clearSecrets);
 }
 return {init,open,maybeLaunch};
})();
function settings(opts){setupWizard.open(opts)}


async function copy(value){
 try{await navigator.clipboard.writeText(value);note("已复制")}catch{const area=$("dialogBody").querySelector("textarea");if(area){area.select();note("请按 Ctrl+C 复制")}else note("浏览器未授权剪贴板，可在文本框中手动复制")}
}
async function instruction(){
 const form=stateForm();
 const result=await api("instruction",{form});
 if(JSON.stringify(form)!==JSON.stringify(stateForm()))throw Error("设定已变更，请重新生成框架");
 modal("网页写稿",`<p class="hint">你写的「画面想法」已经放入框架。整段一次发给网页模型，不用再写一遍。把返回的 JSON 粘到工作台「分段 JSON」，再检查并出图。</p>
 <textarea readonly id="frameText" rows="12">${esc(result.instruction)}</textarea>
 <div class="row">${link("https://www.qianwen.com/","千问")}${link("https://chat.deepseek.com/","DeepSeek")}<button id="copyNow" class="primary">复制当前框架</button></div>`);
 bind("copyNow",()=>copy(result.instruction));
}
function fitSizeForAspect(natW,natH,xlOnly=false){
 const presets=(config?.sizes||["768x1024","896x1152","1024x1024","1152x896","1024x1536","1344x768"]);
 const aspect=natW/natH;
 let matched="";
 for(const item of presets){
  const [pw,ph]=item.split("x").map(Number);
  if(xlOnly&&(Math.min(pw,ph)<640||Math.max(pw,ph)>1536||pw*ph>1572864))continue;
  if(Math.abs(pw/ph-aspect)/aspect<=0.02){matched=item;break}
 }
 if(matched)return {preset:matched,w:Number(matched.split("x")[0]),h:Number(matched.split("x")[1])};
 const area=xlOnly?1000000:1048576;
 let w=Math.sqrt(area*aspect),h=w/aspect;
 const maxSide=xlOnly?1536:2048,minSide=xlOnly?640:384,cap=xlOnly?1572864:3145728;
 if(Math.max(w,h)>maxSide){const s=maxSide/Math.max(w,h);w*=s;h*=s}
 if(Math.min(w,h)<minSide){const s=minSide/Math.min(w,h);w*=s;h*=s}
 w=Math.max(minSide,Math.min(maxSide,16*Math.round(w/16)));
 h=Math.max(minSide,Math.min(maxSide,16*Math.round(h/16)));
 while(w*h>cap){if(w>=h)w-=16;else h-=16}
 return {preset:"custom",w,h};
}
const builtImg2Img=(()=>{
 let expanded=false,source="",image="",preview="",label="",width=0,height=0;
 const active=()=>!!(source||image);
 function meta(){
  if(!active())return undefined;
  const out={enabled:true,denoise:Number($("img2imgDenoise").value||0.58),crop:$("img2imgCrop").value||"center"};
  if(width>0&&height>0)out.input_size=[width,height];
  return out;
 }
 function payload(){
  if(!active())return undefined;
  const out=meta();
  if(source)out.source=source;
  else out.image=image;
  return out;
 }
 function syncBtn(){
  const btn=$("img2imgOpen");
  if(!btn)return;
  const on=(typeof studioTools!=="undefined"&&studioTools.personal())?studioTools.hasBaseImage():active();
  btn.setAttribute("aria-pressed",String(!!on));
 }
 function syncUi(){
  const has=active();
  const panel=$("builtImgPanel");
  const dVal=Number($("img2imgDenoise").value||0.58).toFixed(2);
  $("img2imgDenoiseVal").textContent=dVal;
  panel.classList.toggle("active",has);
  const badgeEl=$("builtImgState");
  badgeEl.textContent=has?"已启用 · 重绘 "+dVal:"未启用（文生图）";
  badgeEl.className="badge"+(has?"":" gray");
  $("builtImgResult").disabled=$("result").hidden;
  $("builtImgPreviewRow").hidden=!has;
  if(has){
   $("builtImgThumb").src=preview;
   $("builtImgName").textContent=label||"图生图底图";
   $("builtImgMeta").textContent=(width&&height?width+" × "+height+" · ":"")+($("img2imgCrop").value==="center"?"居中裁切":"拉伸适配");
  }else{
   $("builtImgThumb").removeAttribute("src");
  }
  const open=expanded||has;
  $("builtImgCard").hidden=!open;
  $("builtImgToggle").textContent=open?"收起":"展开";
  $("builtImgToggle").setAttribute("aria-expanded",String(open));
  all("[data-i2i-denoise]").forEach(btn=>btn.setAttribute("aria-pressed",String(Math.abs(Number(btn.dataset.i2iDenoise)-Number(dVal))<0.005)));
  const routeObj=config?.routes?.find(item=>item.id===$("route").value);
  const twoStage=!routeObj||routeObj.stages.length>1;
  $("builtImgHint").textContent=has&&twoStage?"双采路线会在首段重绘（"+dVal+"），并在第二段自动封顶防漂移，保持原构图与细节。":"支持 PNG、JPEG、WebP（20 MB 内，单边 ≤ 4096），本机自动剥离 EXIF 后传入 ComfyUI。";
  syncBtn();
 }
 function apply(next){
  source=next.source||"";image=next.image||"";preview=next.preview||"";
  label=next.label||"";width=next.width||0;height=next.height||0;
  expanded=true;
  syncUi();
  const draft=$("reply").value;
  changeForm();
  $("reply").value=draft;
 }
 function readSrc(src,name,extra){
  const probe=new Image();
  probe.onload=()=>{
   if(probe.naturalWidth*probe.naturalHeight>12582912||Math.max(probe.naturalWidth,probe.naturalHeight)>4096){
    note("底图超过单边 4096 或 1200 万像素，请换用较小图片。",true);return;
   }
   apply({...extra,preview:src,label:name,width:probe.naturalWidth,height:probe.naturalHeight});
   note("已载入图生图底图："+name);
  };
  probe.onerror=()=>note("无法读取底图，请选择有效的 PNG、JPEG 或 WebP。",true);
  probe.src=src;
 }
 function useResult(){
  if($("result").hidden)throw Error("当前画布还没有成图，请先出图或选择本机图片。");
  const url=$("result").getAttribute("src");
  if(!/^\/images\/[0-9a-f]{32}\/(base|final)\.png$/.test(url||""))throw Error("当前图片暂不支持作为本机图生图底图。");
  readSrc(url,"当前成图",{source:url,image:""});
  $("builtImgPanel").scrollIntoView({behavior:"smooth",block:"nearest"});
 }
 function matchRatio(){
  if(!width||!height)return;
  const routeObj=config?.routes?.find(item=>item.id===$("route").value);
  const fit=fitSizeForAspect(width,height,!!routeObj?.xl);
  $("size").value=fit.preset;
  if(fit.preset==="custom"){$("pixelsWide").value=String(fit.w);$("pixelsHigh").value=String(fit.h)}
  const draft=$("reply").value;
  changeForm();
  $("reply").value=draft;
  note("已按底图比例调整画幅为 "+fit.w+" × "+fit.h);
 }
 function reset(){
  source="";image="";preview="";label="";width=0;height=0;expanded=false;
  $("img2imgDenoise").value="0.58";$("img2imgCrop").value="center";
  syncUi();
 }
 function open(){
  expanded=true;syncUi();
  $("builtImgPanel").scrollIntoView({behavior:"smooth",block:"nearest"});
 }
 function init(){
  bind("builtImgToggle",()=>{expanded=!expanded;syncUi()});
  bind("builtImgResult",useResult);
  bind("builtImgPick",()=>$("builtImgFile").click());
  bind("builtImgClear",()=>{
   source="";image="";preview="";label="";width=0;height=0;syncUi();
   const draft=$("reply").value;changeForm();$("reply").value=draft;
   note("已清除图生图底图，恢复文生图。");
  });
  bind("builtImgMatchRatio",matchRatio);
  $("builtImgFile").onchange=()=>{
   const file=$("builtImgFile").files[0];$("builtImgFile").value="";
   if(!file)return;
   if(file.size>20*1024*1024){note("底图文件请控制在 20 MB 以内。",true);return}
   if(!["image/png","image/jpeg","image/webp"].includes(file.type)){note("仅支持 PNG、JPEG 或 WebP 图片。",true);return}
   const reader=new FileReader();
   reader.onload=()=>readSrc(reader.result,file.name,{source:"",image:String(reader.result).split(",")[1]||""});
   reader.readAsDataURL(file);
  };
  $("img2imgDenoise").oninput=syncUi;
  $("img2imgDenoise").onchange=()=>{syncUi();if(active()){const draft=$("reply").value;changeForm();$("reply").value=draft}};
  $("img2imgCrop").onchange=()=>{syncUi();if(active()){const draft=$("reply").value;changeForm();$("reply").value=draft}};
  all("[data-i2i-denoise]").forEach(btn=>btn.onclick=()=>{
   $("img2imgDenoise").value=btn.dataset.i2iDenoise;syncUi();
   if(active()){const draft=$("reply").value;changeForm();$("reply").value=draft}
  });
  syncUi();
 }
 function loadDataUrl(dataUrl,name="拓展处理图",opts={}){
  if(opts.denoise!==undefined)$("img2imgDenoise").value=String(Math.max(0.10,Math.min(0.98,Number(opts.denoise)||0.58)));
  if(opts.crop&&["center","disabled"].includes(opts.crop))$("img2imgCrop").value=opts.crop;
  readSrc(String(dataUrl),name,{source:"",image:String(dataUrl).split(",")[1]||""});
  $("builtImgPanel").scrollIntoView({behavior:"smooth",block:"nearest"});
 }
 function loadJobUrl(url,name="当前成图",opts={}){
  if(!/^\/images\/[0-9a-f]{32}\/(base|final)\.png$/.test(url||""))throw Error("当前图片暂不支持作为本机图生图底图。");
  if(opts.denoise!==undefined)$("img2imgDenoise").value=String(Math.max(0.10,Math.min(0.98,Number(opts.denoise)||0.58)));
  if(opts.crop&&["center","disabled"].includes(opts.crop))$("img2imgCrop").value=opts.crop;
  readSrc(url,name,{source:url,image:""});
  $("builtImgPanel").scrollIntoView({behavior:"smooth",block:"nearest"});
 }
 return {init,meta,payload,active,useResult,loadDataUrl,loadJobUrl,reset,open,syncUi,syncBtn};
})();
function packet(){
 const form=stateForm();
 const i2i=builtImg2Img.payload();
 if(i2i)form.img2img=i2i;
 const data={form,...director.tune()};
 if(currentMode==="api"&&writerJob)data.writer_job=writerJob;
 if(!isLocalMode())data.draft=$("reply").value;
 return data;
}
function recipeLabel(row){
 const labels={lexicon:"点选词库",offline:"本地预设",bundle:"预设拼接",panel:"面板拼接",web:"网页回填",api:"API 写稿","manual-or-edited":"手填或已修改"};
 const templates={"ensemble-v1":"群像 · 分角色写稿","free-short-v1":"自由写稿 · 精简","free-full-v1":"自由写稿 · 完整","wordbank-q4-v2":"千问四 Max 预制 · 本地拼接","wordbank-v1":"分段选词","web-short-v1":"精简模板","full-v1":"完整模板","offline-v1":"本地模板"};
 const source=labels[row.writer]||"来源未记录";
 const writer=row.writer==="web"||row.writer==="api"?source+" · "+(row.model||"模型未记录"):source;
 return [writer, templates[row.template]||row.template, row.stages.map(s=>config.models[s]||s).join(" → "), "种子 "+row.seed,...(row.base_size?[row.base_size.join(" × ")+" → "+row.size.join(" × ")]:[])].join("　/　");
}
async function preview(save=false){
 if(busy||previewing||invalid)return;
 previewing=true;
 renderCheck();
 try{await showPreview(save)}
 finally{previewing=false;renderCheck()}
}
async function showPreview(save){
 const report=packet();
 const result=await api("preview",{...report,export:save===true});
 if(JSON.stringify(report)!==JSON.stringify(packet()))throw Error("设定已变更，请重新检查草稿");
 if(save){
  const blob=result.pose_bundle?new Blob([Uint8Array.from(atob(result.pose_bundle),letter=>letter.charCodeAt(0))],{type:"application/zip"}):new Blob([JSON.stringify(result.graph,null,2)],{type:"application/json"});
  const a=document.createElement("a");a.download="artdesk_"+$("route").value+(result.pose_bundle?".zip":".json");a.href=URL.createObjectURL(blob);a.click();setTimeout(()=>URL.revokeObjectURL(a.href),2000);note(result.pose_bundle?"解压后把 input 内底图/控制图放进 ComfyUI/input，再使用 workflow.json":"已导出 ComfyUI API 工作流");return;
 }
 modal("提示词检查通过",'<p><strong>'+esc(recipeLabel(result.recipe))+'</strong></p><p class="hint">'+esc(result.brief)+'</p>'+Object.entries(result.prompts).map(([stage,part])=>'<h3>'+esc(config.models[stage])+'</h3><pre>'+esc(part.positive)+(part.negative?'\n\n负向：'+esc(part.negative):"")+'</pre>').join("")+'<button class="plain" id="copyDraft">复制分段 JSON</button><button class="plain" id="saveRecipe">下载复刻记录</button>');
 bind("saveRecipe",()=>{
  const payload={...result.recipe,draft:result.draft,prompts:result.prompts};
  const blob=new Blob([JSON.stringify(payload,null,2)],{type:"application/json"});
  const anchor=document.createElement("a");anchor.download="recipe_"+result.recipe.route+".json";
  anchor.href=URL.createObjectURL(blob);anchor.click();setTimeout(()=>URL.revokeObjectURL(anchor.href),1500);
 });
 bind("copyDraft",()=>copy(JSON.stringify(result.draft,null,2)));
}
async function task(kind,body,progress){
 const job=await api(kind,body);
 let state;
 do{
   await new Promise(accept=>setTimeout(accept,1000));
   state=await api("task",{id:job.task});progress(state.status);
 }while(state.state==="running");
 if(state.state==="error")throw Error(state.status);
 if(kind==="write")writerJob=job.task;
 return state.result;
}
let previewingRatio=false;
function targetCanvasSize(){
 if(typeof studioTools!=="undefined"&&studioTools.personal()&&studioTools.currentSize()){
  return studioTools.currentSize();
 }
 return selectedSize().split("x").map(Number);
}
function syncRatioToggle(){
 const pic=$("result"),btn=$("toggleRatioPreview"),paper=$("paper");
 if(!btn||!paper)return;
 if(pic.hidden||!pic.naturalWidth||!pic.naturalHeight){
  previewingRatio=false;paper.classList.remove("ratioPreviewing");btn.hidden=true;return;
 }
 const t=targetCanvasSize();
 const valid=Array.isArray(t)&&t[0]>0&&t[1]>0;
 const diff=valid&&Math.abs(t[0]/t[1]-pic.naturalWidth/pic.naturalHeight)>0.015;
 if(!diff&&!previewingRatio){btn.hidden=true;paper.classList.remove("ratioPreviewing");return}
 btn.hidden=false;btn.textContent=previewingRatio?"回看成图":"预览新画幅";
 paper.classList.toggle("ratioPreviewing",previewingRatio);
}
function fitCanvas(){
 const mat=$("mat"),paper=$("paper"),pic=$("result");
 if(!mat||!mat.clientWidth||!mat.clientHeight)return;
 syncRatioToggle();
 let w,h;
 if(!pic.hidden&&!previewingRatio&&pic.naturalWidth&&pic.naturalHeight){
  [w,h]=[pic.naturalWidth,pic.naturalHeight];
 }else{
  [w,h]=targetCanvasSize();
 }
 if(!(w>0&&h>0))[w,h]=[768,1024];
 const ratio=Math.max(0.2,Math.min(5,w/h));
 const cs=getComputedStyle(mat);
 const availW=Math.max(80,mat.clientWidth-(parseFloat(cs.paddingLeft)||0)-(parseFloat(cs.paddingRight)||0));
 const availH=Math.max(80,mat.clientHeight-(parseFloat(cs.paddingTop)||0)-(parseFloat(cs.paddingBottom)||0));
 let fitW=availW,fitH=availW/ratio;
 if(fitH>availH){fitH=availH;fitW=availH*ratio}
 paper.style.aspectRatio="";
 paper.style.width=Math.max(24,Math.floor(fitW))+"px";
 paper.style.height=Math.max(24,Math.floor(fitH))+"px";
 if(pic.hidden||previewingRatio){
  $("illustration").textContent="画幅示意 · "+formatRatio(w,h);
 }
}
function showImage(row){
 previewingRatio=false;
 $("result").onload=fitCanvas;
 $("result").src=row.image;$("result").hidden=false;$("rerollArt").hidden=false;$("rerollArt").disabled=busy;if($("useAsImg2Img")){$("useAsImg2Img").hidden=false;$("useAsImg2Img").disabled=busy}if(typeof builtImg2Img!=="undefined")builtImg2Img.syncUi();$("sketch").style.display="none";$("illustration").hidden=true;$("saveImage").hidden=false;$("saveImage").href=row.image;$("caption").textContent="已生成 · 点击放大";$("caption").title=row.folder;director.updateDock();if(typeof extensions!=="undefined")extensions.notifyState();
}
async function submit(kind){
 if(busy||invalid)return;
 const captured=JSON.stringify(stateForm());
 const body=kind==="write"?{form:stateForm(),secret:key}:packet();
 busy=true;studioTools.buttons();director.updateDock();renderCheck();
 const progress=$("job");progress.hidden=false;progress.className="job";progress.textContent="正在检查…";
 if(typeof netSearch!=="undefined")netSearch.clearLastJobError();
 try{
  const result=await task(kind,body,status=>progress.textContent=status);
  if(kind==="render"){showImage(result);progress.textContent="图片及复刻记录已保存到 "+result.folder}
  else if(JSON.stringify(stateForm())===captured&&currentMode==="api"){
   $("reply").value=JSON.stringify(result.draft,null,2);progress.textContent="草稿已通过本机检查，确认后可出图。";
  }else{progress.textContent="设定已变更，草稿未自动覆盖。";modal("上一次 API 草稿",'<pre>'+esc(JSON.stringify(result.draft,null,2))+'</pre>')}
 }catch(err){progress.className="job bad";progress.textContent=err.message;if(typeof netSearch!=="undefined")netSearch.setLastJobError(err.message);throw err}
 finally{busy=false;studioTools.buttons();director.updateDock();renderCheck();if(kind==="render")inspect(true)}
}
function mapping(row){
 modal("登记本机 LoRA",`<p class="hint">${esc(row.file)}<br>按原作者的说明填写。未确认底模时请保持待分类。</p>
 <div class="pair"><label>类型<select id="regRole"><option value="character">人物</option><option value="style">画风</option></select></label>
 <label>适配底模<select id="regModel"></select></label></div>
 <label>显示名 / 角色名<input id="regName"></label><div id="regActor"><label>作品英文标签<input id="regSeries"></label><label>人物别名（用英文逗号分隔）<input id="regAlias"></label></div>
 <label id="regLook" hidden>画风描述<input id="regDirection" placeholder="如：淡彩，纸面颗粒，柔和明暗"></label>
 <div class="pair"><label>触发词<input id="regTrigger" placeholder="人物必填"></label><label>推荐权重<input id="regWeight" type="number" value="0.8" min=".01" max="2" step=".05"></label></div>
 <div class="row"><span class="hint">仅用于本机控制台，不修改权重文件。</span><button class="primary" id="regSave">保存登记</button></div>`);
 const roles=()=>{
  const actor=$("regRole").value==="character";
  $("regActor").hidden=!actor;$("regLook").hidden=actor;
  fill("regModel",Object.entries(config.models).filter(([id])=>actor?!["flow","raw","moss_turbo"].includes(id):["turbo","moss","nova_xl","animagine_xl"].includes(id)));
 };
 $("regRole").onchange=roles;roles();
 bind("regSave",async()=>{
  const role=$("regRole").value;
  await api("register",{role,file:row.file,model:$("regModel").value,name:$("regName").value,series:$("regSeries").value,aliases:$("regAlias").value,trigger:$("regTrigger").value,weight:$("regWeight").value,direction:$("regDirection").value});
  currentTab=role;$("modal").close();note("登记完成");await inspect(true);
 });
}
function renderLibrary(){
 const files=inventory||[], byKind=r=>r.role||r.kind;
 const tabs=["character","style",...(files.some(row=>row.role==="pose")?["pose"]:[]),"unknown","diffusion_models","checkpoints","text_encoders","vae","controlnet","model_patches","clip_vision"];
 $("libraryTabs").innerHTML=tabs.map(k=>`<button data-tab="${k}" class="${k===currentTab?"active":""}">${kinds[k]}　${files.filter(r=>byKind(r)===k).length}</button>`).join("");
 all("[data-tab]").forEach(el=>el.onclick=()=>{currentTab=el.dataset.tab;renderLibrary()});
 $("folder").textContent=(config.settings.directory||"尚未填写 ComfyUI 安装目录")+"　·　未确认用途的文件留在待分类，不会自动挂载。";
 const query=$("query").value.toLowerCase();
 const rows=files.filter(row=>byKind(row)===currentTab&&[row.file,row.name,row.series,...(row.models||[]).map(m=>config.models[m])].join(" ").toLowerCase().includes(query));
 $("fileList").innerHTML=rows.map((row,index)=>{
  const weight=row.size>=1073741824?(row.size/1073741824).toFixed(2)+" GiB":(row.size/1048576).toFixed(1)+" MiB";
  let ops=badge(weight,"gray");
  if(row.role==="unknown"&&row.file.endsWith(".safetensors"))ops+=`<button data-map="${index}" class="plain">登记</button>`;
  if(row.key){ops+=`<button data-pick="${index}" class="plain">使用</button>`;
    if(row.key.startsWith("user_"))ops+=`<button data-remove="${index}" class="light">解除登记</button>`;}
  return item(row.name||row.file,[...(row.models||[]).map(m=>config.models[m]),row.folder+"/"+row.file].join("　·　"),ops,"shelf");
 }).join("")||'<div class="empty">没有匹配的文件</div>';
 all("[data-map]").forEach(el=>el.onclick=()=>mapping(rows[el.dataset.map]));
 all("#fileList [data-pick]").forEach(el=>el.onclick=()=>{const row=rows[el.dataset.pick];$(row.role).value=row.key;chooseAsset(row.role);view("studio")});
 all("[data-remove]").forEach(el=>el.onclick=async()=>{try{const row=rows[el.dataset.remove];await api("unregister",{role:row.role,key:row.key});$(row.role).value="";changeForm();await inspect(true);note("已解除登记，保留原文件")}catch(err){failed(err)}});
}


const sites={
 hf:{label:"Hugging Face",home:"https://huggingface.co",mirror:"https://hf-mirror.com",login:"/login",tokens:"/settings/tokens",browse:"/models?search=LoRA"},
 civitai:{label:"Civitai",home:"https://civitai.com",mirror:"https://civitai.red",login:"/login",tokens:"/user/account",browse:"/models?types=LORA"},
 github:{label:"GitHub 开源检索",home:"https://github.com",mirror:"",login:"",tokens:"",browse:"/search?q=comfyui+workflow&type=repositories"}
};
function renderSites(){
 $("sites").innerHTML=Object.entries(sites).map(([id,site])=>{
  const probe=probes[id];
  const isGh=id==="github";
  const user=isGh?"":probe?.origin_ok?link(site.home+site.login,"登录官网")+link(site.home+site.tokens,"获取访问令牌"):'<span class="hint">原站检测成功后可登录</span>';
  const links=isGh?link(site.home+site.browse,"开源工作流"):link(site.mirror+site.browse,"镜像入口")+link(site.home+site.browse,"原站入口")+user;
  return `<div class="box"><div class="row"><b>${site.label}</b>${badge(!probe?"未检测":probe.origin_ok?"原站可用":probe.mirror_ok?"镜像可用":"未连接",probe?.origin_ok?"":"weak")}</div><p class="hint">${esc(probe?.message||(isGh?"用于检索开源工作流与自定义节点仓库。":"公开资源可先尝试国内镜像入口。"))}</p><div class="actions wrap">${links}</div></div>`;
 }).join("");
 const site=$("site").value;
 const probed=probes[site];
 $("access").disabled=!probed?.origin_ok||locked;
 if(!probed?.origin_ok)$("access").value="";
 $("target").placeholder=site==="hf"?"https://huggingface.co/作者/仓库/blob/main/名称.safetensors":"版本号或含 modelVersionId 的原站链接";
 $("getLora").disabled=!probed||(!probed.origin_ok&&!probed.mirror_ok)||locked;
 $("accessHint").textContent="支持 SafeTensors / GGUF 权重（LoRA ≤ 2 GiB，其他底模/编码器 ≤ 64 GiB）。"+(!probed?"请先点击右上角「检测原站与镜像」。":"下载后自动校验文件头与 SHA-256。")+"访问令牌仅发往所选原站，绝不交给镜像。";
}
async function probe(){
 $("net").disabled=true;$("net").textContent="检测中…";
 $("access").value="";
 try{
 probes={};renderSites();
 probes=await api("net_probe",{});
 renderSites();resources();
 }finally{$("net").disabled=false;$("net").innerHTML=icon("pulse")+"重新检测"}
}
async function download(){
 const kind=$("dlCategory").value||"character";
 const packet={site:$("site").value,kind,target:$("target").value.trim(),token:$("access").value,prefer:$("netSourcePref").value||"auto"};
 $("access").value="";
 if(!packet.target)throw Error("请填写文件地址或版本号");
 const progress=$("transfer");progress.className="notice";progress.hidden=false;progress.textContent="准备下载";
 locked=true;renderSites();
 try{
  const data=await task("download_asset",packet,status=>progress.textContent=status);
  progress.textContent="下载完成："+data.file+" · "+data.source+" · SHA-256 "+data.sha256.slice(0,16)+"…";
  if(kind==="character"||kind==="style")currentTab="unknown";
  await inspect(true);
  if(kind==="character"||kind==="style"){
   const row=inventory.find(r=>r.file.split("/").pop()===data.filename&&r.role==="unknown");
   if(row){mapping(row);$("regRole").value=kind;$("regRole").onchange()}
  }
 }catch(error){progress.className="notice bad";progress.textContent=error.message;throw error}
 finally{locked=false;renderSites()}
}
function resources(){
 const route=$("filterRoute").value;
 $("resources").innerHTML=config.resources.filter(row=>!route||row.routes.includes(route)).map(row=>{
   const site=sites[row.site];
   const preferred=probes[row.site]?.origin_ok;
   const choices=site?[link(site.mirror+row.path,"镜像"),link(site.home+row.path,"原站")]:[];
   if(preferred)choices.reverse();
   const found=inventory?.some(asset=>asset.kind===row.kind&&asset.file.split("/").pop()===row.file);
   return item(row.file,[kinds[row.kind],"models/"+row.kind,(row.optional?"画风分支可选":"标签 "+row.routes.join(" / ")),row.note].filter(Boolean).join("　·　"),
               badge(found?"已在磁盘":"未检出",found?"":"gray")+choices.join("　"),"down");
 }).join("");
 const plugin=snapshot?.plugins||{};
 const links={};
 for(const [node,url] of Object.entries(plugin))(links[url]??=[]).push(node);
 $("plugins").innerHTML=Object.entries(links).map(([url,nodes])=>item(nodes.join(" / "),"安装到 custom_nodes，按作者说明安装依赖后重启 ComfyUI",link(url,"作者仓库"),"layers")).join("")+
 item("MOSS 布局、Krea 及内置加载节点","请使用包含对应原生节点的新版 ComfyUI。GitHub 与原站有时需代理。",link("https://github.com/Comfy-Org/ComfyUI","ComfyUI"),"layers");
}
function chooseAsset(field){
 if(field==="style"&&$("style").value)$("look").value="off";
 if(field==="character"&&!$("character").value)wordBank.clearPerson();
 const row=inventory.find(r=>r.key&&r.role===field&&r.key===$(field).value);
 if(row&&field==="character"){
   if(Number($("people").value)>1)poseEditor.beforeCountChange();
   $("people").value="1";$("gender").value=row.gender||"female";$("name").value=row.name;$("series").value=row.series||"";
   $("traits").value=$("traits_en").value="";
   $("name_en").value=(row.aliases||[]).find(alias=>/^[\x20-\x7E]+$/.test(alias))||"";
   $("series_en").value=row.series||"";
   wordBank.syncCustom("person");
   wordBank.linkWeight(row.key);
   if(row.models.some(model=>model.endsWith("_xl")))applyXL();
 }
 forced=field==="character"&&wordBank.compatibleActors($("route").value).some(entry=>entry.key===$("character").value)?$("route").value:"";
 changeForm();
}
async function historyView(){
 const entries=await api("history");
 modal("最近出图",entries.length?'<div class="gallery">'+entries.map((row,index)=>`<button data-img="${index}"><img src="${esc(row.image)}" alt="最近作品 ${index+1}"></button>`).join("")+'</div>':'<div class="empty">本机控制台还没有生成记录</div>');
 all("[data-img]").forEach(el=>el.onclick=()=>{showImage(entries[el.dataset.img]);$("modal").close()});
}
let checkingLoras=false;
async function refreshLoras(){
 if(checkingLoras||document.hidden||!snapshot||invalid||locked||busy||!config.settings.directory)return;
 checkingLoras=true;
 const current=snapshotId;
 try{
  const result=await api("lora_revision",{});
  if(current===snapshotId&&result.lora_revision!==snapshot.lora_revision)await inspect(true);
 }catch(error){
  if(current===snapshotId)failed(error);
 }finally{checkingLoras=false}
}
async function init(){
 config=await api("options");
 photoShelf.init();
 modelDrop.init();
 wordBank.init();
 poseEditor.init();
 director.init();
 builtImg2Img.init();
 studioTools.init();
 if(typeof extensions!=="undefined")extensions.init(config.customizations);
 setupWizard.init();
 if(typeof netSearch!=="undefined")netSearch.init();
 fill("look",[["off","不添加"],["auto","原池自动策略"],["random","固定种子随机选组"],...config.looks.map((_,index)=>[String(index+1),String(index+1).padStart(2,"0")+" · "+(LOOK_LABELS[index]||("自定义技法组 "+String(index+1).padStart(2,"0")))])],"off");
 buildLookMenu();
 $("look").onchange=()=>{forced=$("route").value;syncLookUI();changeForm()};
 fill("size",[...config.sizes.map(size=>[size,size.replace("x"," × ")]),["custom","自定义…"]]);
 for(const id of ["idea","pixelsWide","pixelsHigh"])$(id).oninput=changeForm;
 fill("filterRoute",[["","全部工作流"],...config.routes.map(r=>[r.id,r.title])]);
 fill("route",config.routes.map(r=>[r.id,r.title]));
 fill("character",[["","不使用"]]);fill("style",[["","不使用"]]);
 for(const name of fields){
  const element=$(name);
  const handle=()=>{if(name==="character"||name==="style")chooseAsset(name);else{if(["people","complex"].includes(name))forced="";changeForm()}};
  if(element.tagName==="SELECT")element.onchange=handle;else element.oninput=handle;
 }
 $("remapLora").onchange=()=>{
  const actor=inventory.find(row=>row.role==="character"&&row.file===$("remapLora").value);
  $("remapSave").checked=false;
  if(!actor){changeForm();return}
  $("remapSource").value=actor.models.includes("base")?"28":"40";
  $("character").value=actor.key;
  chooseAsset("character");
 };
 $("remapSource").onchange=$("remapSave").onchange=changeForm;
 $("route").onchange=()=>{
  forced=$("route").value;
  if($("character").value&&!wordBank.compatibleActors(forced).some(item=>item.key===$("character").value))$("character").value="";
  const profile=config.routes.find(row=>row.id===forced);
  if(profile?.xl)applyXL();
  if(isLocalMode())wordBank.rosterFor(forced);
  changeForm();
 };
 $("reply").oninput=renderCheck;
 $("webTemplate").onchange=changeForm;
 $("groupDetail").onchange=()=>{
  const draft=$("reply").value;
  changeForm();
  $("reply").value=draft;
 };
 window.addEventListener("resize",fitCanvas);
 new ResizeObserver(fitCanvas).observe($("mat"));
 bind("toggleRatioPreview",()=>{previewingRatio=!previewingRatio;fitCanvas()});
 $("query").oninput=renderLibrary;
 $("filterRoute").onchange=resources;
 $("site").onchange=()=>{$("access").value="";$("target").value="";renderSites()};

 all("[data-mode]").forEach(btn=>btn.onclick=()=>mode(btn.dataset.mode));
 bind("prefs",()=>settings());
 bind("setAgain",()=>settings({mode:"guide",step:0}));
 bind("apiPrefs",()=>settings({mode:"guide",step:2}));
 for(const id of ["refresh","rescan","checkAgain"])bind(id,async()=>{await inspect(true);note("已重新扫描")});
 bind("reset",()=>{director.reset();builtImg2Img.reset();$("groupDetail").value="auto";forced="";poseEditor.reset();wordBank.reset();$("idea").value="";mode("lexicon");$("result").hidden=true;$("rerollArt").hidden=true;if($("useAsImg2Img"))$("useAsImg2Img").hidden=true;$("sketch").style.display="";$("illustration").hidden=false;$("saveImage").hidden=true;$("caption").textContent="生成后在这里查看图片";director.updateDock()});
 bind("img2imgOpen",()=>{if(studioTools.personal())studioTools.openImg2Img();else builtImg2Img.open()});
 bind("useAsImg2Img",()=>{if(studioTools.personal())studioTools.useResultAsBase();else builtImg2Img.useResult()});
 bind("dice",()=>{$("seed").value=Math.floor(Math.random()*2147483646);changeForm()});
 bind("rerollArt",async()=>{
  if(busy)return;
  if(studioTools.personal()){await studioTools.reroll();return}
  $("seed").value=Math.floor(Math.random()*2147483646);
  const draft=$("reply").value;
  changeForm();$("reply").value=draft;
  clearTimeout(refreshTimer);await inspect(false);
  if($("make").disabled)throw Error($("precheck").textContent||"当前状态暂不可生成");
  await submit("render");
 });
 bind("copyFrame",instruction);bind("net",probe);bind("getLora",download);
 bind("routeList",routeList);bind("preview",()=>preview(false));bind("export",()=>preview(true));
 bind("apiWrite",()=>submit("write"));bind("make",()=>submit("render"));
 bind("history",historyView);bind("result",()=>window.open($("result").src,"_blank","noopener"));
 renderSites();wordBank.reset();mode("lexicon");changeForm();clearTimeout(refreshTimer);
 await inspect(true);
 setupWizard.maybeLaunch();

 setInterval(refreshLoras,4000);
 document.addEventListener("visibilitychange",refreshLoras);
 window.addEventListener("focus",refreshLoras);
 setInterval(async()=>{
   if(polling||!snapshot||document.hidden)return;
   polling=true;
   try{
     const live=await api("status",{});
     if(live.online!==snapshot.state.online){await inspect(true);return}
     snapshot.state=live;connection(live);renderCheck();
   }catch(error){$("connect").classList.remove("ok");$("connect").querySelector("span").textContent="服务不可用"}
   finally{polling=false}
 },15000);
}
init().catch(failed);
