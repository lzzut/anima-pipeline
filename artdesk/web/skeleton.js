"use strict";
const poseEditor=(()=>{
 const routeId="moss_anima29";
 const joints={0:"头部",2:"右肩",3:"右肘",4:"右手",5:"左肩",6:"左肘",7:"左手",8:"右髋",9:"右膝",10:"右脚",11:"左髋",12:"左膝",13:"左脚"};
 const parent={0:1,2:1,3:2,4:3,5:1,6:5,7:6,8:1,9:8,10:9,11:1,12:11,13:12};
 const fields=["size","pose","framing","angle"];
 let choice="standing",rig=[],yaw=0,pitch=0,current=null,previous=null,drag=null,focus=null,limited=false;
 let seat=0,lastCount=1,slots=[],moveAll=false,chosenWeights={};
 const activeRoute=()=>$("route").value||routeId;
 const adapterInfo=(id=activeRoute())=>snapshot?.poseAdapters?.[id]||null;
 const weight=()=>typeof studioTools!=="undefined"&&studioTools.personal()?"":($("poseWeight")?.value||adapterInfo()?.default_weight||"");
 const count=()=>Number($("people").value);
 const pair=()=>count()>1;
 const identity=index=>String.fromCharCode(65+index);
 const names=()=>Array.from({length:count()},(_,index)=>isLocalMode()?$(index===0?"name":"name2").value:($("castName"+index)?.value||"").trim());
 const newSlot=index=>({preset:"standing",rig:config.skeleton.presets.standing.map(([left,top])=>[left*.75,top,0]),yaw:index? -20:0,x:50,y:50,scale:1,layer:index,link:"",target:""});
 function remember(){
  if(!slots[seat])slots[seat]=newSlot(seat);
  Object.assign(slots[seat],{preset:choice,rig,yaw});
 }
 function poseData(){
  remember();
  if(!pair())return {preset:choice,rig:structuredClone(rig),yaw,pitch};
  return {figures:slots.map((item,index)=>({...structuredClone(item),id:identity(index),pitch}))};
 }
 function focusSeat(index){
  if(drag||index===seat||!slots[index])return;
  remember();seat=index;
  ({preset:choice,rig,yaw}=slots[index]);
  focus=null;limited=false;
  refresh();paint();
 }
 function beforeCountChange(){
  if(current)disable();
  if(seat!==0)focusSeat(0);
 }
 function arrange(){
  const groups=[],placed=new Set();
  for(const [index,item] of slots.entries()){
   if(placed.has(item))continue;
   const partner=item.target&&slots[item.target.charCodeAt(0)-65];
   const group=partner&&partner.target===identity(index)?[item,partner]:[item];
   group.sort((first,last)=>first.x-last.x);
   groups.push(group);
   group.forEach(member=>placed.add(member));
  }
  const rows=[[]];
  for(const group of groups){
   const used=rows[0].reduce((total,part)=>total+part.length,0);
   if(slots.length>4&&rows.length===1&&used+group.length>3)rows.push([]);
   rows.at(-1).push(group);
  }
  for(const [row,parts] of rows.entries()){
   const size=parts.reduce((total,group)=>total+group.length,0);
   const scale=rows.length===1?Math.min(1,2.55/size):.58;
   let offset=0;
   for(const group of parts){
    const center=(offset+group.length/2)*100/size;
    const zoom=group.length===2?Math.min(.92,scale):scale;
    const patPair=group.length===2&&group.some(member=>member.link==="pat");
    if(patPair){
     const patter=group.find(member=>member.link==="pat");
     const patted=group.find(member=>member!==patter);
     const patterIndex=slots.indexOf(patter),pattedIndex=slots.indexOf(patted);
     const dir=patter===group[0]?1:-1;
     const wrist=dir>0?7:4;
     const gap=Math.abs(project(patter.rig[wrist],patter.yaw)[0]-288)*zoom/11.52;
     const rowY=rows.length===1?50:row?67:33;
     patter.scale=zoom;patted.scale=Math.max(.36,Number((zoom*.9).toFixed(2)));
     patter.x=center-dir*gap/2;patted.x=center+dir*gap/2;
     patter.y=patted.y=rowY;
     patted.y+=(footY(patterIndex)-footY(pattedIndex))/8.96;
     fitActor(patterIndex);fitActor(pattedIndex);
     offset+=group.length;
     continue;
    }
    const gap=group.length===2?Math.min(90/size,(group[1].x-group[0].x)*zoom/group[0].scale):0;
    for(const [order,item] of group.entries()){
     item.x=center+(order-.5)*gap;
     item.y=rows.length===1?50:row?67:33;
     item.scale=item.link==="show"?Math.min(.87,zoom):zoom;
     fitActor(slots.indexOf(item));
    }
    offset+=group.length;
   }
  }
 }
 function updateCount(){
  const total=count();
  if(total===lastCount)return;
  remember();
  while(slots.length<total)slots.push(newSlot(slots.length));
  slots.length=total;
  seat=Math.min(seat,total-1);
  for(const item of slots){
   if(item.target&&!slots.some((other,index)=>identity(index)===item.target)){
    item.link="";item.target="";
   }
  }
  stack().forEach((index,rank)=>slots[index].layer=rank);
  if(total>lastCount)arrange();
  ({preset:choice,rig,yaw}=slots[seat]);
  lastCount=total;drag=null;focus=null;limited=false;moveAll=false;paint();
 }
 function changeNumber(size){
  if(size<1||size>(isLocalMode()?2:6))return;
  wordBank.setCount(String(size));
  focusSeat(size-1);
 }
 const warnings={
  lexicon:"词库拼接可能造成服饰、动作或背景冲突。",
  web:"网页稿可能漏特征或误解构图，回填后请核对。",
  api:"API 可能计费，生成的提示词也可能偏离角色或构图。"
 };
 function hints(){
  const total=count(),multi=total>2,labels=names();
  $("writingRisk").textContent="出图风险："+warnings[currentMode]+(pair()?"多人可能串脸、漏人、换位或遮挡。":"请留意脸部和手脚。");
  $("poseRisk").textContent=pair()?"试用：人偶可相互靠近、遮挡，手部接触和人物身份不保证准确。":"骨架引导大致动作，手指和视角可能偏离。";
  if(total>=4)$("poseRisk").textContent+=" 4 人及以上区域条件在 8 GB 显存下较耗时且小脸易软化，建议先选「均衡 1.25 倍」或「原尺寸」试构图。";
  $("poseRisk").textContent+=isLocalMode()&&pair()?"骨架启用后由舞台互动替代原互动词。":!isLocalMode()?"调整后请重新写稿。":"";
  $("figureCount").hidden=total>=(isLocalMode()?2:6);
  $("figureCount").textContent="＋ 添加人偶";
  $("figureRemove").hidden=!pair();
  $("figureRemove").textContent="移除 "+identity(total-1);
  $("figureSlots").hidden=$("sceneTools").hidden=!pair();
  $("jointBody").classList.toggle("isPair",pair());
  $("groupCount").hidden=isLocalMode();
  $("groupCount").textContent=multi?total+" 人 · 群像":"群像 3+";
  $("groupCount").classList.toggle("active",multi);
  $("groupCast").hidden=isLocalMode()||!pair();
  const structured=multi||(!isLocalMode()&&pair()&&current&&labels.some(Boolean));
  $("webTemplate").parentElement.hidden=!!structured;
  $("groupTemplate").hidden=!structured;
  for(const field of all("[data-name-slot]"))field.hidden=Number(field.dataset.nameSlot)>=total;
  if(!pair())return;
  $("figureSlots").replaceChildren();
  for(const [index,label] of labels.entries()){
   const button=document.createElement("button");
   button.type="button";button.dataset.figure=String(index);
   button.setAttribute("aria-pressed",String(index===seat));
   button.textContent=identity(index)+(label?" "+label:"");button.title=label||"人偶 "+identity(index);
   button.onclick=()=>focusSeat(index);
   $("figureSlots").appendChild(button);
  }
  const item=slots[seat];
  $("actorScale").value=Math.round(item.scale*100);
  $("actorZoom").textContent=Math.round(item.scale*100)+"%";
  $("moveActor").setAttribute("aria-pressed",String(moveAll));
  $("moveActor").textContent=moveAll?"移动整人中":"移动整人";
  const peers=labels.flatMap((label,index)=>index===seat?[]:[[identity(index),identity(index)+" "+label]]);
  const selected=item.target||$("actorTarget").value;
  fill("actorTarget",peers,selected);
  $("frontActor").disabled=item.layer===total-1;
  $("backActor").disabled=item.layer===0;
  $("sceneStatus").textContent=identity(seat)+" · "+(labels[seat]||"未命名")+" · "+(item.layer+1)+"/"+total+" 层"+(item.link?" · "+linkLabels[item.link]+" "+item.target:"");
 }
 const linkLabels={pat:"摸头",patted:"被摸头",talk:"交谈",gaze:"对视",hands:"牵手",highfive:"击掌",show:"指星"};
 const movable=index=>index in joints&&(choice!=="turn"||index<9||index===11);
 const base=()=>config.skeleton.presets[choice].map(([left,top])=>[left*.75,top,0]);
 const settings=()=>{
  const info=adapterInfo();
  const size=pair()?"1152x896":(info?.sizes?.[0]||"768x1024");
  return {size,pose:pair()?"":choice==="wave_right"?"waving":choice,
     framing:!pair()&&choice==="turn"?"thighs":"full",angle:pitch>=12?"low":pitch<=-12?"high":"eye"};
 };
 const radians=degrees=>degrees*Math.PI/180;
 const clamp=(value,min,max)=>Math.max(min,Math.min(value,max));
 const subtract=(first,last)=>first.map((value,axis)=>value-last[axis]);
 const add=(first,last)=>first.map((value,axis)=>value+last[axis]);
 const scaled=(vector,factor)=>vector.map(value=>value*factor);
 const length=vector=>Math.hypot(...vector);
 const unit=vector=>scaled(vector,1/Math.max(.00001,length(vector)));
 function project([left,top,depth],rotation=yaw){
  const angle=radians(rotation),tilt=radians(pitch);
  const across=(left-37.5)*Math.cos(angle)+depth*Math.sin(angle);
  const forward=depth*Math.cos(angle)-(left-37.5)*Math.sin(angle);
  const vertical=(top-50)*Math.cos(tilt)-forward*Math.sin(tilt);
  const distance=forward*Math.cos(tilt)+(top-50)*Math.sin(tilt);
  const zoom=220/(220-distance);
  return [288+across*7.68*zoom,384+vertical*7.68*zoom,distance,zoom];
 }
 function facing(){
  const side=yaw>0?"右":"左",amount=Math.abs(yaw);
  return amount>=155?"背面":amount>=115?side+"后侧":amount>=65?side+"侧面":amount>=18?side+"前侧":"正面";
 }
 function inside(shape){
  return shape.slice(0,14).every((point,index)=>{
   if(choice==="turn"&&[9,10,12,13].includes(index))return true;
   const [left,top]=project(point);
   return left>=7&&left<=569&&top>=9&&top<=759;
  });
 }
 function moveLimb(index,target,source){
  const pivot=parent[index],basis=base(),previousPoint=source[index];
  const radius=length(subtract(basis[index],basis[pivot]));
  const axis=subtract(target,source[pivot]);
  if(length(axis)<.1){limited=true;return}
  let desired=add(source[pivot],scaled(unit(axis),radius));
  if([0,2,5,8,11].includes(index)){
   const offset=subtract(desired,basis[index]);
   if(length(offset)>4.4)desired=add(basis[index],scaled(unit(offset),4.4));
  }
  const offset=subtract(desired,previousPoint);
  const proposal=source.map((point,slot)=>{
   let ancestor=slot;
   while(ancestor!==undefined&&ancestor!==index)ancestor=parent[ancestor];
   return ancestor===index?add(point,offset):point.slice();
  });
  limited=!inside(proposal);
  if(!limited)rig=proposal;
 }
 function depthChange(value){
  if(focus===null)return;
  const origin=rig[parent[focus]],vector=subtract(rig[focus],origin);
  const depth=radians(value),horizontal=Math.hypot(vector[0],vector[1]);
  const direction=horizontal<.01?[0,1]:[vector[0]/horizontal,vector[1]/horizontal];
  moveLimb(focus,add(origin,scaled([direction[0]*Math.cos(depth),direction[1]*Math.cos(depth),Math.sin(depth)],length(vector))),rig);
  paint();
 }
 function refresh(){
  updateCount();hints();
  const inPersonal=typeof studioTools!=="undefined"&&studioTools.personal();
  const issue=blockReason();
  if(inPersonal){
   const bound=studioTools.poseSlot();
   $("poseLarge").dataset.active=String(!!bound);
   $("poseOpen").setAttribute("aria-pressed",String(!!bound));
   $("jointState").textContent=bound?"已绑定槽位":"仅预览";
   $("poseAdapterRow").hidden=!bound;
   if(bound){
    $("poseAdapterBadge").textContent="我的工作流槽位 · "+studioTools.poseSlotLabel();
    $("poseAdapterBadge").className="badge";
    $("poseWeightBox").hidden=true;
   }
   $("jointIssue").hidden=!issue;
   $("jointIssue").textContent=issue;
   $("poseEditor").disabled=busy||!bound;
   $("poseEditor").textContent=bound?"确认槽位姿势":"需先选槽位";
   $("poseEditor").setAttribute("aria-pressed",String(!!bound));
   $("export").textContent="导出 JSON";
   all("[data-shape]").forEach(button=>button.setAttribute("aria-pressed",String(choice===button.dataset.shape)));
   return;
  }
  const enabled=!!current,info=adapterInfo();
  $("poseAdapterRow").hidden=!info;
  if(info){
   $("poseAdapterBadge").textContent=info.title+(info.ready?" · 就绪":" · 缺文件");
   $("poseAdapterBadge").className="badge"+(info.ready?"":" weak");
   const weights=info.weights||[];
   $("poseWeightBox").hidden=!weights.length;
   if(weights.length){
    const keep=chosenWeights[info.adapter]&&weights.includes(chosenWeights[info.adapter])?chosenWeights[info.adapter]:info.default_weight;
    fill("poseWeight",weights.map(item=>[item,item]),keep);
   }
  }
  $("poseLarge").dataset.active=String(enabled);
  $("poseOpen").setAttribute("aria-pressed",String(enabled));
  $("jointState").textContent=enabled?"已启用":"仅预览";
  $("jointIssue").hidden=!issue;
  $("jointIssue").textContent=issue;
  $("poseEditor").disabled=busy||(!enabled&&!!issue);
  $("poseEditor").textContent=enabled?"关闭骨架":"应用骨架";
  $("poseEditor").setAttribute("aria-pressed",String(enabled));
  $("export").textContent=enabled?"导出控制包":"导出 JSON";
  all("[data-shape]").forEach(button=>button.setAttribute("aria-pressed",String(choice===button.dataset.shape)));
 }
 function reset(){
  previous=null;current=null;drag=null;seat=0;slots=[];lastCount=1;moveAll=false;
  all("[data-name-slot] input").forEach(field=>field.value="");
  choose("standing");
 }
 function disable(){
  if(previous){
   for(const field of fields){
    if($(field).value===current.applied[field])$(field).value=previous[field];
   }
  }
  previous=null;current=null;refresh();paint();
 }
 function sync(){
  if(current&&(current.route!==activeRoute()||blockReason()||fields.some(field=>$(field).value!==current.applied[field]))){
   disable();note("设置变化，已关闭骨架。其他选词仍可使用。");return true;
  }
  refresh();return false;
 }
 function commit(){
  if(typeof studioTools!=="undefined"&&studioTools.personal()){
   if(studioTools.poseSlot()){studioTools.refreshPoseHint();refresh();paint();}
   return;
  }
  if(blockReason()){if(current)disable();refresh();paint();return}
  if(!previous)previous=Object.fromEntries(fields.map(field=>[field,$(field).value]));
  const id=activeRoute();
  current={applied:settings(),data:poseData(),route:id};
  forced=id;
  for(const [field,value] of Object.entries(current.applied))$(field).value=value;
  changeForm();paint();
 }
 function choose(name){
  if(drag)return;
  if(pair())unlink(seat);
  choice=name;rig=base();yaw=choice==="turn"?147:0;if(!pair())pitch=choice==="turn"?15:0;
  remember();if(pair())fitActor(seat);
  focus=null;limited=false;
  if(current)commit();else{refresh();paint()}
 }
 function rotate(spin,tilt){
  const oldYaw=yaw,oldPitch=pitch;
  yaw=Math.round(clamp(spin,-180,180));pitch=Math.round(clamp(tilt,-40,40));
  limited=!inside(rig);
  if(limited){yaw=oldYaw;pitch=oldPitch}
  paint();refresh();
 }
 function help(){
  modal("3D 骨架 · 从姿势到成图",`<figure class="poseExample">
   <a href="/pose-wave.png" target="_blank" rel="noopener"><img src="/pose-wave.png" width="1156" height="504" alt="网页 3D 骨架（左手挥手）与原创角色成图对照。点击查看大图。"></a>
   <figcaption>单人示例（原创角色 · 左手挥手）：左侧为画笺网页 3D 人偶骨架，右侧为对应成图。人物左肘屈起、左手抬至脸侧挥手，右手自然垂下。图片仅供参考。</figcaption>
  </figure>
  <figure class="poseExample">
   <a href="/pose-duo.png" target="_blank" rel="noopener"><img src="/pose-duo.png" width="1156" height="504" alt="网页 3D 骨架（双人击掌）与两位原创角色成图对照。点击查看大图。"></a>
   <figcaption>双人示例（原创角色 · 击掌）：完整全身构图，两位原创角色站在同一水平地面，身高比例与掌心击掌接触对齐左侧网页 3D 骨架。图片仅供参考。</figcaption>
  </figure>
  <figure class="poseExample">
   <a href="/pose-pat.png" target="_blank" rel="noopener"><img src="/pose-pat.png" width="1156" height="504" alt="网页 3D 骨架（双人摸头）与两位原创角色成图对照。点击查看大图。"></a>
   <figcaption>双人示例（原创角色 · 轻抚头顶）：完整全身构图，较高角色轻抚较矮角色头顶，身高差、地面高度与手臂动作对齐左侧网页 3D 骨架。图片仅供参考。</figcaption>
  </figure>
  <figure class="poseExample">
   <a href="/pose-group.png" target="_blank" rel="noopener"><img src="/pose-group.png" width="1156" height="504" alt="网页 3D 骨架（三人共享舞台：交谈与指星）与三位原创角色成图对照。点击查看大图。"></a>
   <figcaption>三人示例（原创角色 · 共享舞台）：左侧与中央面对面交谈、右侧抬手指向星空。三人脚底落在同一地面，身份、服装与站位按骨架区域蒙版分别锁定。图片仅供参考。</figcaption>
  </figure>
  <p>选「画笺工作流」→ MOSS SFT → Anima 2.9B 普通场景。单人可选「左手挥手」或「右手挥手」，拖动肘、腕微调，点「应用骨架」，再写稿或点选词库生成。</p>
  <p class="hint">骨架引导大致姿势，人物、服装和场景由提示词等条件决定。手指和表情不会逐点复刻。</p>
  <details><summary>多人互动与操作提示</summary><ol class="poseSteps">
  <li>点选词库支持一至两人。网页/API 选「群像 3+」后可添加至六人。先填 A、B、C 等人偶对应的姓名或称呼，移动后编号不变。</li>
  <li>拖身体移动，拖关节摆姿势。选择互动对象后点交谈、击掌、牵手等；可以换位、前移、缩放。遮挡时点编号选中。转身独立，镜头俯仰共用。</li>
  <li>点姿势，拖背景转身，拖关节调整肢体。选中关节后用「远近」微调。空格切换关节，方向键微调。</li>
  <li>点「应用骨架」。单人 768 × 1024，多人 1152 × 896。增减人偶后需再次应用。多人不挂单人物权重，可叠加画风标签（仅第二段 Anima），不叠加画风 LoRA、迁移或复杂场景。</li>
  <li>词库双人启用骨架时，请在这里设置互动。网页/API 改姿态后须重新写稿。人偶只控制大致姿态，仍可能偏脸、手脚异常、左右互换或接触不准。</li>
  </ol></details><p class="hint">已支持多路线适配器：MOSS 双采（<code>MOSS 姿态 LoRA</code>，需 TextEncodeMOSSImageEdit 节点和 ${link("https://huggingface.co/thedeoxen/MOSS-Image-pose-control-lora","MOSS 姿态权重")}）、SDXL 路线（<code>SDXL OpenPose ControlNet</code>，如 <code>OpenPoseXL2.safetensors</code>）、Anima 2.9B 路线（<code>Anima LLLite</code> 补丁，放入 <code>models/model_patches</code>）。</p><p class="hint">任意第三方工作流也可在「我的工作流」选择 <code>LoadImage</code> 槽位直接注入，或点上方「导出骨架 PNG」输出标准 OpenPose-18 骨架图。</p>`);
 }
 function blockReason(){
  if(typeof studioTools!=="undefined"&&studioTools.personal()){
   return studioTools.poseSlot()?"":"当前在「我的工作流」：可预览或导出 JSON/PNG；要直接驱动生成，请在左侧「3D 骨架槽位」选择一个 LoadImage 节点。";
  }
  if($("complex").value==="yes")return "骨架只用于普通场景，请关闭复杂场景。";
  if(!snapshot)return "正在检查出图环境…";
  const id=activeRoute(),info=adapterInfo(id);
  if(!info)return "当前路线暂未配置内置骨架适配器；请切换 MOSS / SDXL / Anima 路线，或在「我的工作流」绑定 LoadImage 槽位。";
  if(pair()&&id!=="moss_anima29")return "多人骨架（含区域身份锁定）需先选 MOSS SFT → Anima 2.9B 双采。";
  const key=$("character").value;
  if(key){
   const actor=wordBank.compatibleActors(id).find(item=>item.key===key);
   const isRemap=snapshot.required.some(card=>card.installed===key&&card.layers===28);
   if(info.adapter==="controlnet_openpose"){
    if(!actor?.models.includes(id)||isRemap)return "请改用对应 XL 底模的人物权重。";
   }else if(info.adapter==="anima_lllite_pose"){
    if(!actor?.models.includes("anima29")||isRemap)return "请改用无需迁移的 2.9B 人物权重。";
   }else if(!actor?.models.some(m=>m!=="moss")||actor?.models.includes("moss")||isRemap){
    return "请改用无需迁移的二段人物权重。";
   }
  }
  if($("style").value||$("remapLora").value)return "请先关闭画风 LoRA 和 LoRA 迁移。";
  if(isLocalMode()&&pitch<12&&wordBank.selection().space==="low_view")return "请将俯仰调至 12° 以上，或取消仰视空间词。";
  const route=snapshot.choices.find(item=>item.id===id);
  return info.issue||route?.blocked||(!route?.ready?route?.issues[0]||"请检查当前路线模型是否齐全。":"");
 }
function drawFigure(ctx, rig, project, yaw, pitch, active, focus, available, variant) {
  if (!ctx || typeof project !== "function" || !Array.isArray(rig) || rig.length < 14) return;
  const apricot = Number(variant) === 1;
  const palette = apricot ? {
    ink: "#402c27", outline: "#5b3c31", skin: "#f7d7bd", skinLight: "#ffead6", skinShade: "#e0b094", earInner: "#e8ae95", blush: "rgba(240, 140, 118, 0.62)", main: "#f8c66f", mainLight: "#ffe3a8", mainShade: "#e4a052",
    bottom: "#eda65d", accent: "#d97f43", backpack: "#f0a05b", backpackLight: "#ffc98a", backpackShade: "#c97742", scarf: "#fff1d8", scarfShade: "#e8c99a", scarfAccent: "#5fa9a2", heart: "#5fa9a2",
    shoe: "#a56449", shoeLight: "#d08e6b", tuft: "#c98656", tuftLight: "#eab386", tuftShade: "#9e6440"
  } : {
    ink: "#233c3e", outline: "#294b4d", skin: "#f6d8c1", skinLight: "#ffebd9", skinShade: "#deb49c", earInner: "#e6b29c", blush: "rgba(239, 145, 134, 0.62)", main: "#a9dfd6", mainLight: "#d9f6f0", mainShade: "#7ec2ba",
    bottom: "#7fc4bc", accent: "#4f9690", backpack: "#7cc8c0", backpackLight: "#b9ece5", backpackShade: "#4d9792", scarf: "#fff1d8", scarfShade: "#e7cba0", scarfAccent: "#f2a074", heart: "#f2a074",
    shoe: "#5f8986", shoeLight: "#94bfba", tuft: "#5f9c98", tuftLight: "#8bc5be", tuftShade: "#427b79"
  };
  const yawRadians = yaw * Math.PI / 180, pitchRadians = pitch * Math.PI / 180;
  const facingForward = Math.cos(yawRadians), facingSide = Math.sin(yawRadians), facingWidth = Math.abs(facingForward);
  const cameraX = -facingSide * Math.cos(pitchRadians), cameraY = Math.sin(pitchRadians), cameraZ = facingForward * Math.cos(pitchRadians);
  const locate = worldPoint => project(worldPoint).slice(0, 4), coords = rig.map(locate);
  const mixPoint = (startPoint, endPoint, amount) => [startPoint[0] + (endPoint[0] - startPoint[0]) * amount, startPoint[1] + (endPoint[1] - startPoint[1]) * amount, startPoint[2] + (endPoint[2] - startPoint[2]) * amount];
  const circle = (pixelX, pixelY, radius, fillColor, strokeColor, strokeWidth) => {
    ctx.beginPath(); ctx.arc(pixelX, pixelY, Math.max(0.1, radius), 0, Math.PI * 2);
    if (fillColor) { ctx.fillStyle = fillColor; ctx.fill(); }
    if (strokeColor) { ctx.strokeStyle = strokeColor; ctx.lineWidth = strokeWidth; ctx.stroke(); }
  };
  const tube = (startPoint, endPoint, width, fillColor, edgeWidth, edgeColor) => {
    ctx.beginPath(); ctx.moveTo(startPoint[0], startPoint[1]); ctx.lineTo(endPoint[0], endPoint[1]); ctx.strokeStyle = edgeColor; ctx.lineWidth = width + edgeWidth; ctx.stroke();
    ctx.strokeStyle = fillColor; ctx.lineWidth = width; ctx.stroke();
  };
  const clayBall = (pixelX, pixelY, radius, lightColor, midColor, darkColor, edgeColor) => {
    const safeRadius = Math.max(0.5, radius), bloom = ctx.createRadialGradient(pixelX - safeRadius * 0.36, pixelY - safeRadius * 0.4, safeRadius * 0.12, pixelX, pixelY, safeRadius * 1.04);
    bloom.addColorStop(0, lightColor); bloom.addColorStop(0.56, midColor); bloom.addColorStop(1, darkColor); circle(pixelX, pixelY, safeRadius, bloom, edgeColor, Math.max(2, safeRadius * 0.062));
  };
  const cuffBand = (upperPoint, lowerPoint, limbWidth) => {
    const lineX = lowerPoint[0] - upperPoint[0], lineY = lowerPoint[1] - upperPoint[1], lineLength = Math.hypot(lineX, lineY);
    if (lineLength < 6) return;
    const bandZoom = lowerPoint[3] || 1, halfLength = limbWidth * 0.5 + bandZoom * 2.2, unitX = lineX / lineLength, unitY = lineY / lineLength;
    const centerX = lowerPoint[0] - unitX * limbWidth * 0.42, centerY = lowerPoint[1] - unitY * limbWidth * 0.42;
    tube([centerX + unitY * halfLength, centerY - unitX * halfLength], [centerX - unitY * halfLength, centerY + unitX * halfLength], bandZoom * 5.4, palette.scarf, bandZoom * 3.2, palette.outline);
  };
  ctx.save(); ctx.lineCap = "round"; ctx.lineJoin = "round";
  const parts = [], headWorld = rig[0], chestWorld = rig[1], headPoint = coords[0], chestPoint = coords[1], headRadius = 48 * headPoint[3];
  const shoulderCenterWorld = mixPoint(rig[2], rig[5], 0.5), hipsWorld = mixPoint(rig[8], rig[11], 0.5), torsoTopWorld = mixPoint(shoulderCenterWorld, hipsWorld, 0.05), torsoBottomWorld = mixPoint(shoulderCenterWorld, hipsWorld, 1.03), torsoCenterWorld = mixPoint(shoulderCenterWorld, hipsWorld, 0.52);
  const torsoTop = locate(torsoTopWorld), torsoBottom = locate(torsoBottomWorld), torsoCenter = locate(torsoCenterWorld), torsoZoom = (torsoTop[3] + torsoBottom[3]) * 0.5;
  const axisDeltaX = torsoBottom[0] - torsoTop[0], axisDeltaY = torsoBottom[1] - torsoTop[1], axisLength = Math.max(1, Math.hypot(axisDeltaX, axisDeltaY)), axisUnitX = axisDeltaX / axisLength, axisUnitY = axisDeltaY / axisLength;
  const shoulderSpan = Math.abs(coords[2][0] - coords[5][0]) * 0.5, sideUnitX = -axisUnitY, sideUnitY = axisUnitX, topHalf = Math.max((29 + 28 * facingWidth) * torsoZoom, shoulderSpan - 7 * torsoZoom), middleHalf = (32 + 27 * facingWidth) * torsoZoom, bottomHalf = (29 + 21 * facingWidth) * torsoZoom, torsoDepth = torsoCenter[2] + 0.4;
  const packPoint = locate([torsoCenterWorld[0], torsoCenterWorld[1] + 0.4, torsoCenterWorld[2] - 3.8]), packZoom = packPoint[3], packWidth = (34 + 34 * facingWidth) * packZoom, packHeight = 78 * packZoom, packHalfWidth = packWidth * 0.5, packHalfHeight = packHeight * 0.5;
  const badgePoint = locate([torsoCenterWorld[0], torsoCenterWorld[1] + 0.6, torsoCenterWorld[2] + 3.0]);
  parts.push({
    depth: torsoDepth, paint: () => {
      const torsoFill = ctx.createLinearGradient(torsoTop[0] - topHalf, torsoTop[1] - topHalf * 0.3, torsoBottom[0] + bottomHalf, torsoBottom[1] + bottomHalf * 0.4);
      torsoFill.addColorStop(0, palette.mainLight); torsoFill.addColorStop(0.55, palette.main); torsoFill.addColorStop(1, palette.mainShade); ctx.beginPath(); ctx.moveTo(torsoTop[0] + sideUnitX * topHalf, torsoTop[1] + sideUnitY * topHalf);
      ctx.bezierCurveTo(torsoTop[0] + sideUnitX * topHalf * 0.98 - axisUnitX * topHalf * 0.32, torsoTop[1] + sideUnitY * topHalf * 0.98 - axisUnitY * topHalf * 0.32, torsoTop[0] - sideUnitX * topHalf * 0.98 - axisUnitX * topHalf * 0.32, torsoTop[1] - sideUnitY * topHalf * 0.98 - axisUnitY * topHalf * 0.32, torsoTop[0] - sideUnitX * topHalf, torsoTop[1] - sideUnitY * topHalf);
      ctx.bezierCurveTo(torsoTop[0] - sideUnitX * middleHalf + axisUnitX * axisLength * 0.34, torsoTop[1] - sideUnitY * middleHalf + axisUnitY * axisLength * 0.34, torsoBottom[0] - sideUnitX * middleHalf - axisUnitX * axisLength * 0.34, torsoBottom[1] - sideUnitY * middleHalf - axisUnitY * axisLength * 0.34, torsoBottom[0] - sideUnitX * bottomHalf, torsoBottom[1] - sideUnitY * bottomHalf);
      ctx.bezierCurveTo(torsoBottom[0] - sideUnitX * bottomHalf * 1.16 + axisUnitX * bottomHalf * 0.95, torsoBottom[1] - sideUnitY * bottomHalf * 1.16 + axisUnitY * bottomHalf * 0.95, torsoBottom[0] + sideUnitX * bottomHalf * 1.16 + axisUnitX * bottomHalf * 0.95, torsoBottom[1] + sideUnitY * bottomHalf * 1.16 + axisUnitY * bottomHalf * 0.95, torsoBottom[0] + sideUnitX * bottomHalf, torsoBottom[1] + sideUnitY * bottomHalf);
      ctx.bezierCurveTo(torsoBottom[0] + sideUnitX * middleHalf - axisUnitX * axisLength * 0.34, torsoBottom[1] + sideUnitY * middleHalf - axisUnitY * axisLength * 0.34, torsoTop[0] + sideUnitX * middleHalf + axisUnitX * axisLength * 0.34, torsoTop[1] + sideUnitY * middleHalf + axisUnitY * axisLength * 0.34, torsoTop[0] + sideUnitX * topHalf, torsoTop[1] + sideUnitY * topHalf);
      ctx.closePath(); ctx.fillStyle = torsoFill; ctx.fill(); ctx.strokeStyle = palette.outline; ctx.lineWidth = 2.8 * torsoZoom; ctx.stroke();
    } });
  parts.push({
    depth: packPoint[2] - 0.8, paint: () => {
      const handleX = packPoint[0], handleY = packPoint[1] - packHalfHeight + 5 * packZoom;
      ctx.beginPath(); ctx.arc(handleX, handleY, 11 * packZoom, Math.PI * 1.06, Math.PI * 1.94); ctx.strokeStyle = palette.outline; ctx.lineWidth = 7 * packZoom; ctx.stroke(); ctx.strokeStyle = palette.backpackShade; ctx.lineWidth = 3.2 * packZoom; ctx.stroke();
      tube([packPoint[0], packPoint[1] - packHalfHeight + packHalfWidth], [packPoint[0], packPoint[1] + packHalfHeight - packHalfWidth], packWidth, palette.backpack, 4.4 * packZoom, palette.outline);
      ctx.beginPath(); ctx.moveTo(packPoint[0] - packHalfWidth * 0.4, packPoint[1] - packHalfHeight * 0.2); ctx.quadraticCurveTo(packPoint[0], packPoint[1] + packHalfHeight * 0.04, packPoint[0] + packHalfWidth * 0.4, packPoint[1] - packHalfHeight * 0.2); ctx.strokeStyle = palette.backpackShade; ctx.lineWidth = 2.8 * packZoom; ctx.stroke();
      ctx.beginPath(); ctx.ellipse(packPoint[0], packPoint[1] + packHalfHeight * 0.32, packHalfWidth * 0.32, packHalfHeight * 0.18, 0, 0, Math.PI * 2); ctx.fillStyle = palette.backpackLight; ctx.fill(); ctx.strokeStyle = palette.outline; ctx.lineWidth = 2.2 * packZoom; ctx.stroke(); circle(packPoint[0], packPoint[1] + packHalfHeight * 0.32, 3.1 * packZoom, palette.accent);
    } });
  parts.push({
    depth: badgePoint[2] + 0.45, paint: () => {
      if (facingForward > -0.02) {
        const badgeZoom = badgePoint[3], badgeHalfX = (6 + 12 * Math.max(0, facingForward)) * badgeZoom;
        ctx.beginPath(); ctx.ellipse(badgePoint[0], badgePoint[1], badgeHalfX, 15 * badgeZoom, 0, 0, Math.PI * 2); ctx.fillStyle = palette.scarf; ctx.fill(); ctx.strokeStyle = palette.outline; ctx.lineWidth = 2.4 * badgeZoom; ctx.stroke();
        const heartSize = 6.4 * badgeZoom, heartX = badgePoint[0], heartY = badgePoint[1] + 1 * badgeZoom;
        ctx.beginPath(); ctx.moveTo(heartX, heartY + heartSize); ctx.bezierCurveTo(heartX - heartSize * 1.65, heartY - heartSize * 0.1, heartX - heartSize * 0.85, heartY - heartSize * 1.35, heartX, heartY - heartSize * 0.35); ctx.bezierCurveTo(heartX + heartSize * 0.85, heartY - heartSize * 1.35, heartX + heartSize * 1.65, heartY - heartSize * 0.1, heartX, heartY + heartSize); ctx.closePath(); ctx.fillStyle = palette.heart; ctx.fill();
        if (facingForward > -0.06) {
          const knotPoint = locate([chestWorld[0] + 1.25, chestWorld[1] + 1.0, chestWorld[2] + 2.4]), tailPoint = locate([chestWorld[0] + 1.95, chestWorld[1] + 4.75, chestWorld[2] + 2.7]), tailZoom = (knotPoint[3] + tailPoint[3]) * 0.5;
          tube(knotPoint, tailPoint, 8.8 * tailZoom, palette.scarf, 4 * tailZoom, palette.outline); circle(knotPoint[0], knotPoint[1], 7 * knotPoint[3], palette.scarfAccent, palette.outline, 2.4 * knotPoint[3]);
        }
      }
    } });
  for (const earSide of [-1, 1]) {
    const earPoint = locate([headWorld[0] + earSide * 5.75, headWorld[1] + 0.6, headWorld[2] - 0.25]), earZoom = earPoint[3], earRadius = 9.4 * earZoom;
    parts.push({ depth: earPoint[2] + 0.15, paint: () => { circle(earPoint[0], earPoint[1], earRadius, palette.skin, palette.outline, 2.4 * earZoom); circle(earPoint[0] - earSide * 0.8 * earZoom, earPoint[1] + 0.8 * earZoom, earRadius * 0.43, palette.earInner); } });
  }
  for (const [shoulderIndex, elbowIndex, handIndex] of [[2, 3, 4], [5, 6, 7]]) {
    const shoulderPoint = coords[shoulderIndex], elbowPoint = coords[elbowIndex], handPoint = coords[handIndex], upperArmWidth = 24 * ((shoulderPoint[3] + elbowPoint[3]) * 0.5), lowerArmWidth = 22 * ((elbowPoint[3] + handPoint[3]) * 0.5);
    parts.push({ depth: (shoulderPoint[2] + elbowPoint[2]) * 0.5, paint: () => tube(shoulderPoint, elbowPoint, upperArmWidth, palette.main, upperArmWidth * 0.18, palette.outline) });
    parts.push({ depth: (elbowPoint[2] + handPoint[2]) * 0.5 + 0.05, paint: () => { tube(elbowPoint, handPoint, lowerArmWidth, palette.main, lowerArmWidth * 0.19, palette.outline); cuffBand(elbowPoint, handPoint, lowerArmWidth); clayBall(handPoint[0], handPoint[1], 12.2 * handPoint[3], palette.skinLight, palette.skin, palette.skinShade, palette.outline); } });
  }
  for (const [hipIndex, kneeIndex, footIndex] of [[8, 9, 10], [11, 12, 13]]) {
    const hipPoint = coords[hipIndex], kneePoint = coords[kneeIndex], footPoint = coords[footIndex], outward = footIndex === 10 ? -1 : 1;
    const thighWidth = 31 * ((hipPoint[3] + kneePoint[3]) * 0.5), shinWidth = 27 * ((kneePoint[3] + footPoint[3]) * 0.5);
    const toePoint = locate([rig[footIndex][0] + outward * 0.7, rig[footIndex][1] + 0.35, rig[footIndex][2] + 2.9]), heelPoint = locate([rig[footIndex][0] - outward * 0.15, rig[footIndex][1] + 0.15, rig[footIndex][2] - 0.7]), shoeWidth = 27 * ((toePoint[3] + heelPoint[3]) * 0.5);
    parts.push({ depth: (hipPoint[2] + kneePoint[2]) * 0.5 - 0.15, paint: () => tube(hipPoint, kneePoint, thighWidth, palette.bottom, thighWidth * 0.16, palette.outline) });
    parts.push({ depth: (kneePoint[2] + footPoint[2] + toePoint[2] + heelPoint[2]) * 0.25 - 0.05, paint: () => { tube(kneePoint, footPoint, shinWidth, palette.bottom, shinWidth * 0.17, palette.outline); cuffBand(kneePoint, footPoint, shinWidth); tube(heelPoint, toePoint, shoeWidth, palette.shoe, shoeWidth * 0.17, palette.outline); circle((heelPoint[0] + toePoint[0]) * 0.5, (heelPoint[1] + toePoint[1]) * 0.5 - shoeWidth * 0.16, shoeWidth * 0.09, palette.shoeLight); } });
  }
  parts.push({
    depth: headPoint[2] + 0.8, paint: () => {
      const scarfPoint = locate([chestWorld[0], chestWorld[1] + 0.45, chestWorld[2]]), scarfZoom = scarfPoint[3], scarfHalfWidth = (18 + 19 * Math.abs(facingForward)) * scarfZoom;
      tube(chestPoint, headPoint, 18 * torsoZoom, palette.skinShade, 4 * torsoZoom, palette.outline);
      ctx.beginPath(); ctx.ellipse(scarfPoint[0], scarfPoint[1], scarfHalfWidth, 10.5 * scarfZoom, 0, 0, Math.PI * 2); ctx.fillStyle = palette.scarf; ctx.fill(); ctx.strokeStyle = palette.outline; ctx.lineWidth = 2.5 * scarfZoom; ctx.stroke();
      ctx.beginPath(); ctx.ellipse(scarfPoint[0], scarfPoint[1] + 1.2 * scarfZoom, scarfHalfWidth * 0.7, 5.2 * scarfZoom, 0, 0.12 * Math.PI, 0.88 * Math.PI); ctx.strokeStyle = palette.scarfShade; ctx.lineWidth = 2.3 * scarfZoom; ctx.stroke();
      clayBall(headPoint[0], headPoint[1], headRadius, palette.skinLight, palette.skin, palette.skinShade, palette.outline);
      if (facingForward > 0.14) {
        const smilePoint = locate([headWorld[0], headWorld[1] + 2.05, headWorld[2] + 5.2]), smileZoom = smilePoint[3], smileHalf = 7.4 * smileZoom * (0.34 + 0.66 * facingForward), smileDip = 3.1 * smileZoom * (0.32 + 0.68 * facingForward);
        ctx.beginPath(); ctx.moveTo(smilePoint[0] - smileHalf, smilePoint[1]); ctx.quadraticCurveTo(smilePoint[0], smilePoint[1] + smileDip * 2, smilePoint[0] + smileHalf, smilePoint[1]); ctx.strokeStyle = palette.ink; ctx.lineWidth = 2.6 * smileZoom; ctx.stroke();
        for (const blushSide of [-1, 1]) {
          if ((blushSide * 3.55 * cameraX + 1.95 * cameraY + 4.55 * cameraZ) / 6.08 <= 0.12) continue;
          const blushPoint = locate([headWorld[0] + blushSide * 3.55, headWorld[1] + 1.95, headWorld[2] + 4.55]); ctx.beginPath(); ctx.ellipse(blushPoint[0], blushPoint[1], 6.9 * blushPoint[3], 4.1 * blushPoint[3], 0, 0, Math.PI * 2); ctx.fillStyle = palette.blush; ctx.fill();
        }
      }
      if (facingForward > -0.12) {
        for (const eyeSide of [-1, 1]) {
          const eyeFacing = (eyeSide * 2.15 * cameraX + 0.55 * cameraY + 5.3 * cameraZ) / 5.75; if (eyeFacing <= 0.08) continue;
          const eyePoint = locate([headWorld[0] + eyeSide * 2.15, headWorld[1] + 0.55, headWorld[2] + 5.3]), eyeZoom = eyePoint[3], eyeHalfWidth = (3 + 2.2 * Math.min(1, eyeFacing / 0.92)) * eyeZoom, eyeHalfHeight = 5.7 * eyeZoom;
          ctx.beginPath(); ctx.ellipse(eyePoint[0], eyePoint[1], eyeHalfWidth, eyeHalfHeight, 0, 0, Math.PI * 2); ctx.fillStyle = palette.ink; ctx.fill(); circle(eyePoint[0] - eyeHalfWidth * 0.3, eyePoint[1] - eyeHalfHeight * 0.34, 1.6 * eyeZoom, palette.scarf);
        }
      }
      const bunPoint = locate([headWorld[0] + 0.2, headWorld[1] - 5.85, headWorld[2] - 0.3]), bunZoom = bunPoint[3];
      clayBall(bunPoint[0], bunPoint[1], 10.6 * bunZoom, palette.tuftLight, palette.tuft, palette.tuftShade, palette.outline);
      ctx.beginPath(); ctx.arc(bunPoint[0] - 1 * bunZoom, bunPoint[1] + 0.5 * bunZoom, 4.6 * bunZoom, 0.12 * Math.PI, 0.88 * Math.PI); ctx.strokeStyle = palette.tuftShade; ctx.lineWidth = 2.2 * bunZoom; ctx.stroke();
      clayBall(bunPoint[0] + 8.2 * bunZoom, bunPoint[1] - 5.2 * bunZoom, 5.2 * bunZoom, palette.tuftLight, palette.tuft, palette.tuftShade, palette.outline);
    } });
  parts.sort((firstPart, secondPart) => firstPart.depth - secondPart.depth);
  for (const part of parts) part.paint();
  if (active && Array.isArray(available)) {
    const handleOrder = available.filter(handleIndex => Number.isInteger(handleIndex) && coords[handleIndex]).slice().sort((firstIndex, secondIndex) => coords[firstIndex][2] - coords[secondIndex][2]);
    for (const handleIndex of handleOrder) {
      const handlePoint = coords[handleIndex], handleSelected = handleIndex === focus, handlePrimary = handleIndex === 4 || handleIndex === 7 || handleIndex === 10 || handleIndex === 13;
      if (handleIndex === 0) { ctx.beginPath(); ctx.arc(handlePoint[0], handlePoint[1], headRadius + (handleSelected ? 15 : 12.5) * handlePoint[3], 0, Math.PI * 2); ctx.strokeStyle = palette.outline; ctx.lineWidth = handleSelected ? 10.5 : 8.5; ctx.stroke(); ctx.strokeStyle = handleSelected ? "#ffd166" : (apricot ? "#fff1c7" : "#d9fff6"); ctx.lineWidth = handleSelected ? 5.8 : 4.6; ctx.stroke(); continue; }
      const handleRadius = handlePrimary ? 10 : 8;
      if (handleSelected) circle(handlePoint[0], handlePoint[1], handleRadius + 9.4, "rgba(255, 214, 102, 0.36)");
      circle(handlePoint[0], handlePoint[1], handleRadius + 2.4, "#102a2c");
      circle(handlePoint[0], handlePoint[1], handleRadius, handleSelected ? "#ffd166" : handlePrimary ? (apricot ? "#fff3d2" : "#dcfff7") : (apricot ? "#ffe1a6" : "#a9e6dc"));
      circle(handlePoint[0], handlePoint[1], handlePrimary ? 3.8 : 2.9, "#174143");
    }
  }
  ctx.beginPath(); ctx.restore();
}
 function viewport(index,name){
  if(!pair())return [0,0,1];
  const item=slots[index],scale=item.scale*(name==="turn" ? .68 : 1);
  return [item.x*11.52-288*scale,item.y*8.96-item.scale*(name==="turn"?348:384),scale];
 }
 function screenPoint(index,point){
  const item=slots[index];
  const [left,top,scale]=viewport(index,item.preset);
  const coords=project(point,item.yaw);
  return [left+coords[0]*scale,top+coords[1]*scale];
 }
 function footY(index){
  const item=slots[index];
  return Math.max(screenPoint(index,item.rig[10])[1],screenPoint(index,item.rig[13])[1]);
 }
 function stack(){
  return slots.map((_,index)=>index).sort((first,last)=>slots[first].layer-slots[last].layer);
 }
 function fitActor(index){
  const item=slots[index];
  const allPoints=item.rig.slice(0,14).map(point=>screenPoint(index,point));
  const axis=(dimension,unit,center,min,max)=>clamp(item[center],
    Math.max(min,item[center]-Math.min(...allPoints.map(point=>point[dimension]))/unit+2),
    Math.min(max,item[center]+100-Math.max(...allPoints.map(point=>point[dimension]))/unit-2));
  item.x=axis(0,11.52,"x",5,95);item.y=axis(1,8.96,"y",8,92);
 }
 function paint(){
  if(!rig.length)return;
  remember();
  const board=$("jointBoard"),ctx=board.getContext("2d");
  const width=pair()?1152:576,height=pair()?896:768;
  if(board.width!==width||board.height!==height){board.width=width;board.height=height}
  ctx.clearRect(0,0,width,height);
  const order=stack();
  for(const index of order){
   const target=slots[index];
   const [left,top,scale]=viewport(index,target.preset);
   ctx.save();ctx.translate(left,top);ctx.scale(scale,scale);
   const projection=point=>project(point,target.yaw);
   const feet=[projection(target.rig[10]),projection(target.rig[13])];
   ctx.fillStyle="#0c252865";
   ctx.beginPath();ctx.ellipse(288,Math.max(feet[0][1],feet[1][1])+18,130,21,0,0,Math.PI*2);ctx.fill();
   drawFigure(ctx,target.rig,projection,target.yaw,pitch,index===seat&&!moveAll,focus,available(),index%2);
   ctx.restore();
  }
  if(pair()){
   ctx.font="bold 32px sans-serif";ctx.textAlign="center";ctx.textBaseline="middle";
   for(const index of order){
    const point=screenPoint(index,slots[index].rig[0]);
    const left=clamp(point[0]-76*slots[index].scale,30,1122),top=clamp(point[1]-48*slots[index].scale,26,865);
    ctx.fillStyle=index===seat?"#ffd284":"#ecfff6";
    ctx.beginPath();ctx.arc(left,top,23,0,Math.PI*2);ctx.fill();
    ctx.fillStyle="#153e38";ctx.fillText(identity(index),left,top+1);
   }
  }
  const status=facing()+" · "+(pitch>=12?"仰视":pitch<=-12?"俯视":"平视");
  $("jointFrame").textContent=(pair()?identity(seat)+" · ":"")+status+" · "+(!pair()&&choice==="turn"?"大腿以上":"全身");
  $("jointMessage").textContent=limited?"到达活动范围，请往回拖。":focus===null?
   (pair()?"拖身体移动，拖关节摆姿势，拖空白转身。":"拖圆点摆姿势，拖空白处转身。"):joints[focus]+" · 拖动调整，滑杆调远近";
  $("rigYaw").value=yaw;$("yawValue").textContent=yaw+"°";
  $("rigPitch").value=pitch;$("pitchValue").textContent=pitch+"°";
  $("rigDepth").disabled=focus===null;
  if(focus!==null){
   const vector=subtract(rig[focus],rig[parent[focus]]);
   const depth=Math.round(Math.asin(clamp(unit(vector)[2],-1,1))*180/Math.PI);
   $("rigDepth").value=depth;
   $("depthValue").textContent=depth>0?"前 "+depth+"°":depth<0?"后 "+(-depth)+"°":"居中";
  }else{$("rigDepth").value=0;$("depthValue").textContent="选关节"}
  all("[data-yaw]").forEach(button=>button.setAttribute("aria-pressed",String(Math.abs(yaw)===180?button.dataset.yaw==="180":Number(button.dataset.yaw)===yaw)));
 }
 const available=()=>Object.keys(joints).map(Number).filter(movable);
 function screenMove(index,dx,dy,source){
  const tilt=radians(pitch),angle=radians(yaw),factor=7.68*project(source[index])[3];
  const world=[dx*Math.cos(angle)+dy*Math.sin(tilt)*Math.sin(angle),dy*Math.cos(tilt),
               dx*Math.sin(angle)-dy*Math.sin(tilt)*Math.cos(angle)];
  moveLimb(index,add(source[index],scaled(world,1/factor)),source);
 }
 function stageChange(){
  remember();
  if(current)commit();
  else{refresh();paint()}
 }
 function unlink(index){
  const actor=slots[index];
  for(const other of slots){
   if(other.target===identity(index)){other.link="";other.target=""}
  }
  actor.link="";actor.target="";
 }
 function act(link){
  const otherIndex=$("actorTarget").value.charCodeAt(0)-65;
  const actor=slots[seat],partner=slots[otherIndex];
  if(!partner||otherIndex===seat)return;
  remember();
  if(link==="swap"){
   for(const key of ["x","y","layer","scale"]){
    [actor[key],partner[key]]=[partner[key],actor[key]];
   }
   if(actor.target===identity(otherIndex)){
    if(actor.link==="patted"){
     const original=seat;focusSeat(otherIndex);$("actorTarget").value=identity(original);
     act("pat");focusSeat(original);return;
    }
    return act(actor.link);
   }
   if(actor.target)unlink(seat);
   if(partner.target)unlink(otherIndex);
   slots.forEach((_,index)=>fitActor(index));stageChange();return;
  }
  unlink(seat);
  if(!link){stageChange();return}
  const pose=(item,dir,mode)=>{
   item.preset="standing";
   item.rig=newSlot(0).rig;
   item.yaw=dir*52;
   const elbow=dir>0?6:3,anchor=item.rig[elbow-1];
   if(mode==="pat"){
    item.rig[elbow]=[anchor[0]+dir*4.5,19,11.5];
    item.rig[elbow+1]=[anchor[0]+dir*9,14.5,20.5];
   }else if(mode==="talk"){
    item.rig[elbow]=[anchor[0]+dir*3,32,7];
    item.rig[elbow+1]=[anchor[0]+dir*3,25,16];
   }else if(mode==="highfive"){
    item.rig[elbow]=[anchor[0]+dir*4.5,25.5,12];
    item.rig[elbow+1]=[anchor[0]+dir*4.5,15.5,15.5];
   }else if(mode==="hands"){
    item.rig[elbow]=[anchor[0]+dir*3,32,8];
    item.rig[elbow+1]=[anchor[0]+dir*5,40,15];
   }
  };
  actor.link=link;
  if(link==="show"){
   actor.preset="standing";actor.yaw=13;actor.rig=newSlot(0).rig;
   actor.rig[6]=[53,12,1];actor.rig[7]=[60,3,2];
   actor.scale=Math.min(actor.scale,.87);actor.y=Math.max(actor.y,49);
  }else{
   unlink(otherIndex);
   actor.target=identity(otherIndex);partner.target=identity(seat);partner.link=link==="pat"?"patted":link;
   const direction=actor.x<=partner.x?1:-1;
   pose(actor,direction,link);pose(partner,-direction,partner.link);
   if(link==="pat"){
    const topScale=Math.min(Math.max(actor.scale,partner.scale),.92);
    const ratio=actor.scale>partner.scale*1.04?clamp(partner.scale/actor.scale,.72,.94):.9;
    actor.scale=topScale;
    partner.scale=Math.max(.36,Number((topScale*ratio).toFixed(2)));
    actor.y=partner.y=clamp((actor.y+partner.y)/2,43,56);
    partner.y+=(footY(seat)-footY(otherIndex))/8.96;
   }else if(Math.abs(actor.scale-partner.scale)>.04){
    const hi=Math.max(actor.scale,partner.scale);
    const shrink=Math.min(1,.92/hi);
    actor.scale=Math.max(.36,Number((actor.scale*shrink).toFixed(2)));
    partner.scale=Math.max(.36,Number((partner.scale*shrink).toFixed(2)));
    actor.y=partner.y=clamp((actor.y+partner.y)/2,43,56);
    partner.y+=(footY(seat)-footY(otherIndex))/8.96;
   }else{
    const scale=Math.min(actor.scale,partner.scale,.92);
    actor.scale=partner.scale=scale;
    actor.y=partner.y=clamp((actor.y+partner.y)/2,43,58);
   }
   const contact=link==="hands"||link==="highfive";
   let gap=link==="gaze"?31*Math.max(actor.scale,partner.scale):29*Math.max(actor.scale,partner.scale);
   if(link==="pat"){
    const wrist=direction>0?7:4;
    gap=Math.abs(project(actor.rig[wrist],actor.yaw)[0]-288)*actor.scale/11.52;
    if(actor.layer<partner.layer)[actor.layer,partner.layer]=[partner.layer,actor.layer];
   }else if(contact){
    const wrist=direction>0?7:4,opposite=direction>0?4:7;
    gap=(Math.abs(project(actor.rig[wrist],actor.yaw)[0]-288)*actor.scale+Math.abs(project(partner.rig[opposite],partner.yaw)[0]-288)*partner.scale)/11.52;
   }
   const middle=clamp((actor.x+partner.x)/2,gap/2+13,87-gap/2);
   actor.x=middle-direction*gap/2;
   partner.x=middle+direction*gap/2;
   fitActor(otherIndex);
  }
  fitActor(seat);
  ({preset:choice,rig,yaw}=actor);focus=null;limited=false;stageChange();
 }
 function layerChange(front){
  const order=stack().filter(index=>index!==seat);
  if(front)order.push(seat);else order.unshift(seat);
  order.forEach((index,rank)=>slots[index].layer=rank);
  stageChange();
 }
 function stageTools(){
  bind("figureCount",()=>changeNumber(count()+1));
  bind("figureRemove",()=>changeNumber(count()-1));
  bind("groupCount",()=>{if(!isLocalMode()&&count()<3)changeNumber(3)});
  bind("moveActor",()=>{moveAll=!moveAll;focus=null;refresh();paint()});
  bind("frontActor",()=>layerChange(true));
  bind("backActor",()=>layerChange(false));
  bind("resetStage",()=>{arrange();stageChange()});
  $("actorScale").oninput=event=>{
   const before=footY(seat);
   slots[seat].scale=Number(event.target.value)/100;
   slots[seat].y+=(before-footY(seat))/8.96;
   fitActor(seat);
   $("actorZoom").textContent=event.target.value+"%";paint();
  };
  $("actorScale").onchange=stageChange;
  all("[data-link-pose]").forEach(button=>button.onclick=()=>act(button.dataset.linkPose));
  all("[data-name-slot] input").forEach(field=>field.oninput=()=>{changeForm();paint()});
 }
 function attachControls(){
  const board=$("jointBoard");
  function locate(event){
   const rect=board.getBoundingClientRect();
   return [(event.clientX-rect.left)*board.width/rect.width,(event.clientY-rect.top)*board.height/rect.height];
  }
  function hit(point,index){
   const target=slots[index],scale=viewport(index,target.preset)[2];
   const limit=Math.min(55,Math.max(23*scale,10*board.width/board.getBoundingClientRect().width));
   const nearest=Object.keys(joints).map(Number).filter(key=>target.preset!=="turn"||key<9||key===11).map(key=>{
    const coords=screenPoint(index,target.rig[key]);
    return {key,dist:Math.hypot(point[0]-coords[0],point[1]-coords[1])-(key===0?17*scale:0)};
   }).sort((first,last)=>first.dist-last.dist);
   return nearest[0].dist<limit?nearest[0].key:null;
  }
  function pickActor(point){
   if(!pair())return seat;
   for(const index of stack().reverse()){
    const actor=slots[index],neck=screenPoint(index,actor.rig[1]);
    const hip=screenPoint(index,scaled(add(actor.rig[8],actor.rig[11]),.5));
    const width=72*actor.scale;
    if(Math.abs(point[0]-(neck[0]+hip[0])/2)<width&&point[1]>neck[1]-10&&point[1]<hip[1]+35)return index;
    if(hit(point,index)!==null)return index;
   }
   return -1;
  }
  board.onpointerdown=event=>{
   if(drag||event.button!==0)return;
   const point=locate(event),index=pickActor(point);
   if(index>=0)focusSeat(index);
   board.focus({preventScroll:true});
   focus=moveAll?null:hit(point,seat);limited=false;
   const moving=pair()&&(moveAll||index!==-1&&focus===null);
   drag={id:event.pointerId,point,yaw,pitch,rig:structuredClone(rig),moving,origin:[slots[seat].x,slots[seat].y]};
   board.setPointerCapture(event.pointerId);board.dataset.dragging="true";paint();
  };
  board.onpointermove=event=>{
   const point=locate(event);
   if(!drag){board.dataset.hover=String(pickActor(point)>=0);return}
   if(drag.id!==event.pointerId)return;
   const [dx,dy]=subtract(point,drag.point);
   if(drag.moving){
    const actor=slots[seat];
    actor.x=drag.origin[0]+dx/11.52;actor.y=drag.origin[1]+dy/8.96;
    fitActor(seat);paint();
   }else if(focus===null)rotate(((drag.yaw+dx*.55+540)%360)-180,drag.pitch-dy*.22);
   else{
    const scale=viewport(seat,choice)[2];
    screenMove(focus,dx/scale,dy/scale,drag.rig);paint();
   }
  };
  function finish(event){
   if(!drag||drag.id!==event.pointerId)return;
   if(event.type==="pointercancel"){rig=drag.rig;yaw=drag.yaw;pitch=drag.pitch;[slots[seat].x,slots[seat].y]=drag.origin}
   drag=null;board.dataset.dragging="false";
   if(current)commit();else paint();
  }
  board.onpointerup=board.onpointercancel=board.onlostpointercapture=finish;
  board.onkeydown=event=>{
   if(drag)return;
   const directions={ArrowLeft:[-5,0],ArrowRight:[5,0],ArrowUp:[0,-5],ArrowDown:[0,5]};
   if(!directions[event.key]&&event.key!==" ")return;
   event.preventDefault();
   const slots=available();
   if(event.key===" "){focus=slots[(slots.indexOf(focus)+1)%slots.length];limited=false;paint();return}
   focus??=slots[0];
   screenMove(focus,...directions[event.key],rig);paint();
   if(current)commit();
  };
  all("[data-yaw]").forEach(button=>button.onclick=()=>{
   rotate(Number(button.dataset.yaw),pitch);
   if(current)commit();
  });
  for(const id of ["rigYaw","rigPitch","rigDepth"]){
   $(id).oninput=()=>{
    if(id==="rigDepth")depthChange(Number($(id).value));
    else rotate(Number($("rigYaw").value),Number($("rigPitch").value));
   };
   $(id).onchange=()=>{if(current)commit()};
  }
 }
 function capture(){
  remember();
  return structuredClone({slots,seat,pitch,previous,current,moveAll});
 }
 function restore(state){
  ({slots,seat,pitch,previous,current,moveAll}=structuredClone(state));
  lastCount=slots.length;
  ({rig,preset:choice,yaw}=slots[seat]);focus=null;limited=false;
  refresh();paint();
 }
 function command(actions){
  if(drag)throw Error("请先松开正在拖动的关节。");
  updateCount();
  if(current)disable();
  for(const step of actions){
   const index=step.a.charCodeAt(0)-65;
   if(!slots[index])throw Error("请先添加人偶 "+step.a);
   focusSeat(index);
   if(step.op==="joint"){
    const joint=step.joint;
    if(!movable(joint))throw Error("该关节当前不可调整");
    const point=rig[joint];
    moveLimb(joint,add(point,[step.dx||0,step.dy||0,step.dz||0]),rig);
    if(limited)throw Error("关节调整超出活动范围");
    remember();
   }else if(step.op==="move"){
    const actor=slots[index];
    for(const key of ["x","y","scale"])if(key in step)actor[key]=step[key];
    if("yaw" in step||"pitch" in step)rotate(step.yaw??yaw,step.pitch??pitch);
    if(limited)throw Error("该视角超出活动范围");
    remember();fitActor(index);
    if(step.layer)layerChange(step.layer==="front");
   }else if(step.op==="pose"){
    choose(step.preset);
   }else if(step.op==="clear"){
    unlink(index);choose("standing");
   }else if(step.op==="show"&&!pair()){
    choice="standing";rig=base();yaw=13;
    rig[6]=[53,12,1];rig[7]=[60,3,2];remember();
   }else{
    if(step.b)$("actorTarget").value=step.b;
    if(step.b&&!$("actorTarget").value)throw Error("未找到互动对象");
    act(step.op);
   }
  }
  remember();paint();
  const issue=blockReason();
  if(issue)throw Error(issue);
  commit();
  if(!current)throw Error("骨架未启用，请检查工作流。");
 }
 function importPose(pose){
  const actors=pose.figures||[pose],total=actors.length;
  if(total>2&&isLocalMode())throw Error("三人以上请先选画笺工作流的网页或 API 写稿。");
  if(current)disable();
  if(total!==count())wordBank.setCount(String(total));
  seat=0;lastCount=total;pitch=actors[0].pitch;
  slots=actors.map((item,index)=>({...newSlot(index),...structuredClone(item)}));
  ({rig,preset:choice,yaw}=slots[0]);
  drag=null;focus=null;limited=false;moveAll=false;
  refresh();paint();changeForm();
 }
 function init(){
  const large=$("poseLarge");
  stageTools();
  bind("largeHelp",help);
  bind("closePose",()=>large.close());
  bind("poseOpen",()=>{
   large.append($("jointBody"));
   large.showModal();paint();
  });
  bind("poseEditor",()=>{
   if(current){disable();changeForm()}
   else commit();
   if(large.open)large.close();
  });
  bind("poseReset",()=>choose(choice));
  if($("poseWeight"))$("poseWeight").onchange=()=>{
   const info=adapterInfo();
   if(info)chosenWeights[info.adapter]=$("poseWeight").value;
   if(current)changeForm();
  };
  large.onclose=()=>{
   $("jointDock").append($("jointBody"));
   $("poseOpen").focus({preventScroll:true});
  };
  all("[data-shape]").forEach(button=>button.onclick=()=>choose(button.dataset.shape));
  attachControls();reset();
 }
 return {init,exportPose:poseData,importPose,reset,sync,refresh,capture,restore,command,disable,beforeCountChange,names,weight,selection:()=>current?.data};
})();
