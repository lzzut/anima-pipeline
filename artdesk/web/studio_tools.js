"use strict";
const studioTools=(()=>{
 const templateStore="artdesk.myTemplates.v1";
 let loaded=false,online=null,selection=null,samples={},custom={},counter=0,source=null,loading=false,baseImg=null;
 const personal=()=>$("builtEditor").hidden;
 const hasBaseImage=()=>!!(personal()&&selection&&baseImg&&$("flowImgSlot").value);
 function switchSource(local){
  $("builtEditor").hidden=local;$("customEditor").hidden=!local;
  $("mySource").setAttribute("aria-pressed",String(local));
  $("builtSource").setAttribute("aria-pressed",String(!local));
  $("chatRender").closest("label").hidden=local;
  $("aiText").placeholder=local?"输入 /customize 新增功能、/rollback 回滚，或咨询当前工作流…":"输入 /draw 出图、/customize 自定义拓展、/rollback 回滚，或直接说话…";
  if(local){refreshFlowSize()}
  else{
   $("dimension").hidden=false;
   if(typeof syncBuiltDimension==="function")syncBuiltDimension();
   poseEditor.refresh();
  }
  if(typeof builtImg2Img!=="undefined")builtImg2Img.syncBtn();
  if(typeof extensions!=="undefined")extensions.syncDock();
  if(typeof netSearch!=="undefined")netSearch.renderStudioDiag();
  requestAnimationFrame(fitCanvas);
 }
 function display(message,error=false){
  $("flowStatus").classList.toggle("bad",error);$("flowStatus").textContent=message;
 }
 function activeIssues(){
  if(!selection)return [];
  const slots=selection.image_slots||[];
  const boundSlots=[poseSlot(),imgSlot()].filter(Boolean);
  if(!boundSlots.length)return selection.issues;
  let filtered=selection.issues;
  for(const slot of boundSlots){
   const bound=slots.find(item=>item.id===slot);
   if(!bound||!bound.current)continue;
   const stillUsed=slots.some(item=>!boundSlots.includes(item.id)&&item.current===bound.current);
   if(stillUsed)continue;
   const suffix="：LoadImage.image · "+bound.current;
   filtered=filtered.filter(msg=>!msg.endsWith(suffix));
  }
  return filtered;
 }
 function imgSlot(){
  return personal()&&selection&&baseImg?($("flowImgSlot").value||""):"";
 }
 function syncFlowExportLabel(){
  const p=!!poseSlot(),i=!!imgSlot();
  $("exportFlow").textContent=p&&i?"导出控制包":p?"导出骨架包":i?"导出图生图包":"导出 JSON";
  if(typeof builtImg2Img!=="undefined")builtImg2Img.syncBtn();
 }
 function renderFlowStatus(){
  if(!selection)return;
  const issues=activeIssues();
  const slot=poseSlot(),iSlot=imgSlot();
  if(issues.length){
   let text=issues.slice(0,3).join("；");
   if(!slot&&!iSlot&&(selection.image_slots||[]).length&&issues.some(msg=>msg.includes("LoadImage.image · "))){
    text+="（若该节点用于底图或姿态控制，可在上方「图生图槽位 / 3D 骨架槽位」直接替换）";
   }
   display(text,true);
  }else{
   const extras=[];
   if(iSlot)extras.push("已绑定图生图底图");
   if(slot)extras.push("3D 骨架将替换所选 LoadImage 节点");
   display(selection.nodes+" 个节点 · "+(selection.models.join("、")||"沿用原图设置")+(selection.blocks.length?"":" · 未找到可直接编辑的文本，保留原参数")+(extras.length?" · "+extras.join(" · "):""),false);
  }
  buttons();
 }
 function flowSize(){
  if(!selection||!Array.isArray(selection.canvas_size))return {has:false,valid:true,invalid:false,keep:true,w:0,h:0,warn:""};
  const mode=$("flowSizeMode").value||"keep";
  let w,h;
  if(mode==="keep")[w,h]=selection.canvas_size;
  else if(mode==="custom")[w,h]=[Number($("flowWide").value),Number($("flowHigh").value)];
  else [w,h]=mode.split("x").map(Number);
  const valid=Number.isInteger(w)&&Number.isInteger(h)&&w>=384&&w<=2048&&h>=384&&h<=2048&&w%16===0&&h%16===0&&w*h<=3145728;
  const keep=mode==="keep";
  const warn=!valid?"请填写有效画幅：边长 384–2048，16 的倍数，总像素不超过 3,145,728。":(w*h>1100000?"高分辨率更占显存，如显存不足建议先选 768 × 1024 或 1152 × 896。":"");
  return {has:true,valid,invalid:!valid,keep,w,h,warn};
 }
 function currentSize(){
  const sz=flowSize();
  return sz.has&&sz.w>0&&sz.h>0?[sz.w,sz.h]:null;
 }
 function refreshFlowSize(){
  $("flowSizeCustom").hidden=$("flowSizeMode").value!=="custom";
  const sz=flowSize();
  if(sz.has){
   if(typeof paintRatioBox==="function"){
    paintRatioBox("flowRatioFrame","flowRatioText","flowRatioOrient",sz.w,sz.h,sz.keep?"沿用原工作流":sz.invalid?"需为 384–2048 且 16 的倍数":"将覆盖工作流画幅");
   }
   $("flowSizeWarn").hidden=!sz.warn;
   $("flowSizeWarn").className="notice"+(sz.invalid?" bad":"");
   $("flowSizeWarn").textContent=sz.warn;
   if(personal()){
    $("dimension").hidden=false;
    $("dimension").textContent=sz.w>0&&sz.h>0?Math.round(sz.w)+" × "+Math.round(sz.h)+(typeof formatRatio==="function"?" · "+formatRatio(sz.w,sz.h):""):"—";
   }
  }else if(personal()){
   $("dimension").hidden=true;
  }
  if(typeof fitCanvas==="function")fitCanvas();
  refreshPoseHint();
  buttons();
 }
 function buttons(){
  const invalidSize=flowSize().invalid;
  const partial=!!selection?.partial;
  $("exportFlow").disabled=busy||!selection||loading||invalidSize||partial;
  $("makeFlow").disabled=busy||!selection||loading||!online||invalidSize||partial||activeIssues().length>0;
  $("flowPick").disabled=busy||loading;
  $("addFlow").disabled=busy||loading;
  $("scaleGo").disabled=busy||!source||!$("scaleModel").value||!online;
 }
 function resetFlow(){
  counter++;selection=null;baseImg=null;
  $("flowFields").replaceChildren();$("customTemplate").disabled=false;
  $("customTemplate").value="";
  $("editTemplate").hidden=true;
  $("flowSeedRow").hidden=true;
  $("flowSizeRow").hidden=true;
  $("flowSizeNote").hidden=true;
  $("flowSizeMode").hidden=false;
  $("flowRatioLive").hidden=false;
  $("flowSizeCustom").hidden=true;
  $("flowSizeWarn").hidden=true;
  $("flowSizeMode").value="keep";
  if(personal())$("dimension").hidden=true;
  $("flowImgRow").hidden=true;
  $("flowImgCard").hidden=true;
  $("flowImgClear").hidden=true;
  $("flowImgHint").hidden=true;
  $("flowImgSlot").value="";
  $("flowImgThumb").removeAttribute("src");
  $("flowDenoiseRow").hidden=true;
  $("flowDenoiseMode").value="keep";
  $("flowDenoiseWrap").hidden=true;
  $("flowPoseRow").hidden=true;
  $("flowPoseHint").hidden=true;
  $("flowPoseSlot").value="";
  if($("flowSourceCredit")){$("flowSourceCredit").hidden=true;$("flowSourceCredit").replaceChildren()}
  syncFlowExportLabel();
  if(typeof netSearch!=="undefined")netSearch.setMissing("personal","","",[]);
  buttons();
 }
 function syncFlowImgUi(){
  const has=!!baseImg;
  const slot=$("flowImgSlot").value||"";
  $("flowImgClear").hidden=!has;
  $("flowImgCard").hidden=!has;
  if(has){
   $("flowImgThumb").src=baseImg.preview;
   $("flowImgName").textContent=baseImg.label||"底图";
   $("flowImgMeta").textContent=(baseImg.width&&baseImg.height?baseImg.width+" × "+baseImg.height:"");
   $("flowImgMatchRatio").hidden=!(selection&&Array.isArray(selection.canvas_size));
  }else{
   $("flowImgThumb").removeAttribute("src");
  }
  $("flowImgHint").hidden=!(has&&slot);
  if(has&&slot){
   const opt=$("flowImgSlot").selectedOptions?.[0];
   $("flowImgHint").textContent="已绑定底图到槽位："+(opt?opt.textContent:"#"+slot)+"。导出或出图时将自动剥离 EXIF 并传入 ComfyUI。";
  }
  syncFlowExportLabel();
  renderFlowStatus();
 }
 function pickDefaultImgSlot(){
  if(!selection)return "";
  const slots=selection.image_slots||[];
  const pose=$("flowPoseSlot").value||"";
  if(selection.default_img_slot&&selection.default_img_slot!==pose)return selection.default_img_slot;
  const candidate=slots.find(item=>item.id!==pose);
  return candidate?candidate.id:"";
 }
 function syncFlowDenoiseUi(){
  const override=$("flowDenoiseMode").value==="override";
  $("flowDenoiseWrap").hidden=!override;
  const val=Number($("flowDenoise").value||0.58).toFixed(2);
  $("flowDenoiseVal").textContent=val;
  all("[data-flow-denoise]").forEach(btn=>btn.setAttribute("aria-pressed",String(Math.abs(Number(btn.dataset.flowDenoise)-Number(val))<0.005)));
 }
 function applyFlowBase(next){
  baseImg=next;
  if(!$("flowImgSlot").value){
   const autoSlot=pickDefaultImgSlot();
   if(autoSlot)$("flowImgSlot").value=autoSlot;
  }
  if($("flowImgSlot").value&&$("flowImgSlot").value===$("flowPoseSlot").value){
   $("flowPoseSlot").value="";refreshPoseHint();
  }
  syncFlowImgUi();
  if(selection&&(selection.denoise_targets||[]).length&&$("flowDenoiseMode").value==="keep"){
   const first=selection.denoise_targets[0];
   if(first&&first.img2img&&first.value>=0.99){
    $("flowDenoise").value="0.58";
    $("flowDenoiseMode").value="override";
    syncFlowDenoiseUi();
   }
  }
 }
 function loadFlowBaseSrc(src,name,extra){
  const probe=new Image();
  probe.onload=()=>{
   if(probe.naturalWidth*probe.naturalHeight>12582912||Math.max(probe.naturalWidth,probe.naturalHeight)>4096){
    display("底图超过单边 4096 或 1200 万像素，请换用较小图片。",true);return;
   }
   applyFlowBase({...extra,preview:src,label:name,width:probe.naturalWidth,height:probe.naturalHeight});
   note("已为「我的工作流」载入底图："+name);
  };
  probe.onerror=()=>display("无法读取图片，请选择有效的 PNG、JPEG 或 WebP。",true);
  probe.src=src;
 }
 function useResultAsBase(){
  if(!selection)throw Error("请先选择一个包含 LoadImage 节点的本机工作流。");
  if(!(selection.image_slots||[]).length)throw Error("当前工作流没有 LoadImage 节点，可导入或选择 ArtDesk 图生图工作流。");
  if($("result").hidden)throw Error("当前画布还没有成图，请先出图或选择本机图片。");
  const url=$("result").getAttribute("src");
  if(!/^\/images\/[0-9a-f]{32}\/(base|final)\.png$/.test(url||""))throw Error("当前图片暂不支持作为本机图生图底图。");
  loadFlowBaseSrc(url,"当前成图",{source:url,image:""});
  $("flowImgRow").scrollIntoView({behavior:"smooth",block:"nearest"});
 }
 function openImg2Img(){
  if(selection&&(selection.image_slots||[]).length){
   $("flowImgRow").scrollIntoView({behavior:"smooth",block:"nearest"});
   note("可在「图生图 / 底图槽位」选择当前成图或上传本机图片。");
  }else if(selection){
   note("当前工作流没有 LoadImage 节点；可切换到 ArtDesk_*_Img2Img 工作流，或切至「画笺工作流」。",true);
  }else{
   note("请先选择一个含 LoadImage 的本机工作流（如 ArtDesk_Anima29B_Img2Img），或切换到「画笺工作流」使用图生图。");
  }
 }
 function poseSlot(){
  return personal()&&selection?($("flowPoseSlot").value||""):"";
 }
 function poseSlotLabel(){
  const opt=$("flowPoseSlot").selectedOptions?.[0];
  return opt?opt.textContent:"";
 }
 function refreshPoseHint(){
  const slot=poseSlot();
  if(slot&&slot===$("flowImgSlot").value){
   $("flowImgSlot").value="";syncFlowImgUi();
   note("底图槽位与 3D 骨架不能共用同一节点，已解除原底图绑定。");
  }
  $("flowPoseSlot").title=poseSlotLabel();
  $("flowPoseHint").hidden=!slot;
  if(slot){
   const sz=flowSize();
   const dims=sz.has&&sz.valid?[sz.w,sz.h].join(" × "):"按人偶人数默认";
   $("flowPoseHint").textContent="已绑定槽位："+poseSlotLabel()+"。导出或出图时会自动渲染 OpenPose-18 骨架图（"+dims+"）并注入该节点。";
  }
  syncFlowExportLabel();
  renderFlowStatus();
  poseEditor.refresh();
 }
 async function list(selected="",interactive=false){
  if(loading)return;
  loading=true;buttons();
  try{
   const result=await api("list_flows",{});
   samples=result.templates;
   const keep=selected||$("flowPick").value;
   const choices=result.choices;
   const count=choices.filter(item=>item.id.startsWith("comfy-")).length;
   fill("flowPick",[["","选择已保存的 ComfyUI 工作流…"],...choices.map(item=>[item.id,(item.id.startsWith("user-")?"已导入 · ":"")+item.label.replace(/\.json$/i,"")])],keep);
   $("flowCount").textContent=result.problem||("ComfyUI · "+count+" 份　/　已导入 "+(choices.length-count)+" 份");
   if(!selection||selection.id!==$("flowPick").value){resetFlow();templateList()}
   if($("flowPick").value)await load(interactive);
  }finally{loading=false;buttons()}
 }
 function connected(isOnline){
  if(!loaded||online!==isOnline){
   loaded=true;online=isOnline;
   list().catch(error=>display(error.message,true));
  }
  buttons();
 }
 function templateList(keep=""){
  const options=[["","不使用模板 · 手动填写"],...Object.entries(custom).map(([key,row])=>[key,"我的 · "+row.name]),
   ...Object.keys(samples).map(key=>[key,key==="cinema"?"画笺 · 镜头与空间":"画笺 · 插画光色"])];
  fill("customTemplate",options,keep);templateNote();
 }
 function pattern(){
  const key=$("customTemplate").value;
  return custom[key]?.body||samples[key]||"";
 }
 function templateNote(){
  $("editTemplate").hidden=!custom[$("customTemplate").value];
  $("templateInfo").hidden=!pattern();
  $("templateInfo").textContent=pattern()?"仅替换指定文本框，预览："+pattern():"";
  $("templateSlot").hidden=!pattern();
 }
 function editTemplate(edit=false){
  const record=edit?custom[$("customTemplate").value]:null;
  modal(record?"编辑我的模板":"添加提示词模板",'<p>用 <code>{{prompt}}</code> 标出你手填内容的位置。模板只保存在此浏览器，不会默认应用。</p><label>模板名称<input id="patternName" maxlength="50"></label><label>模板正文<textarea id="patternBody" rows="6" maxlength="6000" placeholder="{{prompt}}, soft evening light"></textarea></label><div class="line20"><button id="keepPattern" class="primary">保存模板</button>'+(record?'<button id="forgetPattern" class="link">移除此模板</button>':"")+'</div>');
  $("patternName").value=record?.name||"";$("patternBody").value=record?.body||"{{prompt}}";
  function save(items){
   localStorage.setItem(templateStore,JSON.stringify(items));custom=items;$("modal").close();templateList();
  }
  bind("keepPattern",()=>{
   const name=$("patternName").value.trim(),body=$("patternBody").value.trim();
   if(!name||body.split("{{prompt}}").length!==2)throw Error("请填写名称，并保留一个 {{prompt}} 占位符");
   const key=record?$("customTemplate").value:"user-"+crypto.randomUUID();
   save({...custom,[key]:{name,body}});
   note("已保存，请从模板列表主动选择。");
  });
  if(record)bind("forgetPattern",()=>{const items={...custom};delete items[$("customTemplate").value];save(items)});
 }
 async function load(interactive=false){
  resetFlow();templateList();
  const id=$("flowPick").value,token=counter;
  if(!id){display("选择一个工作流（或导入 JSON）后，可编辑提示词、画幅、3D 骨架槽位与种子。");return}
  display("正在核对节点和模型文件…");
  try{
   const current=await api("inspect_flow",{id});
   if(counter!==token)return;
   selection={...current,id};
   const fragment=document.createDocumentFragment(),targets=[];
   for(const block of current.blocks||[]){
    const label=document.createElement("label"),field=document.createElement("textarea");
    const title=block.role+" · "+block.id+" · "+block.type;
    label.textContent=title;
    field.value=block.value;field.dataset.flowText=block.id;
    field.rows=block.role==="反向"?2:4;field.maxLength=24000;field.placeholder="直接输入此节点的提示词";
    field.spellcheck=false;label.append(field);fragment.append(label);
    if(block.role!=="反向")targets.push([block.id,title]);
   }
   $("flowFields").replaceChildren(fragment);
   fill("templateSlot",targets);
   $("customTemplate").disabled=!targets.length;
   const hasSeeds=(current.seeds||[]).length>0;
   $("flowSeedRow").hidden=!hasSeeds;
   if(hasSeeds)$("flowSeed").value=String(current.seeds[0].value);
   $("flowSeedFixed").hidden=$("flowSeedMode").value!=="fixed";
   $("flowSizeRow").hidden=!!current.partial;
   if(Array.isArray(current.canvas_size)){
    $("flowSizeNote").hidden=true;
    $("flowSizeMode").hidden=false;
    $("flowRatioLive").hidden=false;
    $("flowSizeOrig").textContent="原画幅 "+current.canvas_size.join(" × ");
    $("flowSizeMode").value="keep";
    $("flowWide").value=String(current.canvas_size[0]);
    $("flowHigh").value=String(current.canvas_size[1]);
   }else{
    $("flowSizeOrig").textContent="";
    $("flowSizeNote").hidden=false;
    $("flowSizeNote").textContent=current.canvas_reason||"当前工作流不含可调画幅节点（将沿用原工作流参数）";
    $("flowSizeMode").hidden=true;
    $("flowSizeCustom").hidden=true;
    $("flowRatioLive").hidden=true;
    $("flowSizeWarn").hidden=true;
   }
   const imgSlots=current.image_slots||[];
   $("flowImgRow").hidden=!imgSlots.length;
   fill("flowImgSlot",[["","不替换底图（沿用原文件）"],...imgSlots.map(item=>[item.id,item.label])],current.default_img_slot||"");
   const dTargets=current.denoise_targets||[];
   $("flowDenoiseRow").hidden=!dTargets.length;
   if(dTargets.length){
    const first=dTargets[0];
    $("flowDenoiseOrig").textContent=(first.img2img?"图生图节点":"采样节点")+" #"+first.node+" · 原值 "+Number(first.value).toFixed(2);
    $("flowDenoise").value=String(first.value);
    $("flowDenoiseMode").value="keep";
    syncFlowDenoiseUi();
   }
   $("flowPoseRow").hidden=!imgSlots.length;
   fill("flowPoseSlot",[["","不绑定 3D 骨架"],...imgSlots.map(item=>[item.id,item.label])],"");
   syncFlowImgUi();
   refreshFlowSize();
   const creditEl=$("flowSourceCredit");
   if(creditEl){
    const credit=current.source_credit;
    if(credit&&credit.page_url&&/^https:\/\//.test(credit.page_url)){
     creditEl.replaceChildren();
     creditEl.append(document.createTextNode("源工作流出处："+(credit.repo||"上游开源项目")+" · "));
     const a=document.createElement("a");
     a.href=credit.page_url;a.target="_blank";a.rel="noopener noreferrer";
     a.textContent="查看源工作流主页 ↗";
     creditEl.append(a,document.createTextNode("（已开箱即用，仅供有兴趣时参考）"));
     creditEl.hidden=false;
    }else{
     creditEl.hidden=true;creditEl.replaceChildren();
    }
   }
   if(typeof netSearch!=="undefined"){
    netSearch.setMissing("personal",id,current.revision||"",current.missing_items||[],{autoTrigger:!!interactive});
   }
  }catch(error){if(counter===token)display(error.message,true)}
  finally{buttons()}
 }
 function packetForFlow(overrides={}){
  if(!selection)throw Error("请先选择工作流。");
  const mode=overrides.seed_mode||$("flowSeedMode").value||"random";
  const base={id:selection.id,revision:selection.revision,
   values:Object.fromEntries(all("[data-flow-text]").map(field=>[field.dataset.flowText,field.value])),
   template:pattern(),target:$("templateSlot").value,seed_mode:mode};
  if(mode==="fixed")base.seed=Number(overrides.seed??$("flowSeed").value);
  const sz=flowSize();
  if(sz.has&&!sz.keep)base.canvas_size=[sz.w,sz.h];
  const slot=poseSlot();
  if(slot){
   base.pose_slot=slot;
   base.pose=poseEditor.exportPose();
   if(sz.has&&sz.valid)base.pose_size=[sz.w,sz.h];
  }
  const iSlot=imgSlot();
  if(iSlot&&baseImg){
   base.img_slot=iSlot;
   base.img2img=baseImg.source?{enabled:true,source:baseImg.source}:{enabled:true,image:baseImg.image};
  }
  if($("flowDenoiseMode").value==="override"&&(selection.denoise_targets||[]).length){
   base.denoise=Number($("flowDenoise").value||0.58);
  }
  return base;
 }
 function reroll(){
  return run("run_flow",packetForFlow({seed_mode:"random"}));
 }
 function download(name,value){
  const link=document.createElement("a");
  link.download=name;link.href=URL.createObjectURL(new Blob([JSON.stringify(value,null,2)],{type:"application/json"}));
  link.click();setTimeout(()=>URL.revokeObjectURL(link.href),1500);
 }
 async function run(kind,body){
  if(busy)return;
  busy=true;buttons();renderCheck();director.updateDock();
  const job=$("job");job.hidden=false;job.className="job";job.textContent="正在核对本机任务…";
  if(typeof netSearch!=="undefined")netSearch.clearLastJobError();
  try{
   const result=await task(kind,body,message=>job.textContent=message);
   showImage(result);
   job.textContent="已保存至 "+result.folder;
   if($("scaleDialog").open)$("scaleDialog").close();
  }catch(error){
   job.className="job bad";job.textContent=error.message;
   if(typeof netSearch!=="undefined")netSearch.setLastJobError(error.message);
   if($("scaleDialog").open)$("scaleInfo").textContent=error.message;
   throw error;
  }finally{busy=false;buttons();renderCheck();director.updateDock();inspect(true)}
 }
 function chooseScale(src,data){
  source=null;buttons();
  const preview=$("scalePreview");
  preview.onload=()=>{
   if(preview.naturalWidth*preview.naturalHeight>3145728||Math.max(preview.naturalWidth,preview.naturalHeight)>4096){
    $("scaleInfo").textContent="输入图超过 315 万像素或单边 4096，请选较小的图片。";return;
   }
   source=data;scaleInfo();buttons();
  };
  preview.onerror=()=>{$("scaleInfo").textContent="无法读取图片。";source=null;buttons()};
  preview.hidden=false;preview.src=src;
 }
 function scaleInfo(){
  const preview=$("scalePreview"),model=$("scaleModel").value||"";
  const is2x=/(?:2x|x2)/i.test(model)&&!/(?:4x|x4)/i.test(model);
  const fourOpt=$("scaleRatio").querySelector('option[value="4"]');
  if(fourOpt)fourOpt.disabled=is2x;
  if(is2x&&$("scaleRatio").value==="4")$("scaleRatio").value="2";
  const ratio=Number($("scaleRatio").value);
  const dims=source?preview.naturalWidth+" × "+preview.naturalHeight+" → "+preview.naturalWidth*ratio+" × "+preview.naturalHeight*ratio:"先选择输入图。";
  if(!model){$("scaleInfo").textContent="请安装 2 倍或 4 倍权重到 ComfyUI/models/upscale_models 并刷新环境。";return}
  let tip=dims+(is2x?"　使用 2 倍模型直出。":"　4 倍推理占用更多显存和内存，2 倍输出会再缩小。");
  if(/realesrgan_x4plus(?!_anime)/i.test(model))tip+="　提示：当前为通用写实模型，二次元推荐另行安装 RealESRGAN_x4plus_anime_6B.pth / 4x-AnimeSharp / 2x-AnimeSharpV4。";
  $("scaleInfo").textContent=tip;
 }
 function resultForScale(){
  if($("result").hidden)throw Error("请先选择一张本机图片。");
  const url=$("result").getAttribute("src");
  chooseScale(url,{source:url});
 }
 async function scaleDialog(){
  source=null;$("scalePreview").hidden=true;$("scaleResult").disabled=$("result").hidden;
  $("scaleDialog").showModal();$("scaleInfo").textContent="正在检查超分模型…";buttons();
  try{
   const settings=await api("scale_models",{});
   fill("scaleModel",settings.models.map(name=>[name,name]));
   scaleInfo();if(!$("result").hidden)resultForScale();
  }catch(error){$("scaleInfo").textContent=error.message}
 }
 function fileInput(id,action,limit=5000000){
  $(id).onchange=async()=>{
   const file=$(id).files[0];$(id).value="";
   if(!file)return;
   try{
    if(file.size>limit)throw Error("文件过大，请提供小于 "+Math.round(limit/1000000)+" MB 的文件。");
    await action(file);
   }catch(error){
    if(id==="poseFile")$("poseReadStatus").textContent=error.message;
    else if(id==="scaleFile")$("scaleInfo").textContent=error.message;
    else display(error.message,true);
   }
  };
 }
 function init(){
  try{const items=JSON.parse(localStorage.getItem(templateStore)||"{}");if(items&&typeof items==="object")custom=items}catch{custom={}}
  templateList();
  bind("mySource",()=>switchSource(true));bind("builtSource",()=>switchSource(false));
  bind("reloadFlows",()=>list());bind("addFlow",()=>$("workflowFile").click());
  $("flowPick").onchange=()=>load(true);
  $("customTemplate").onchange=templateNote;
  bind("addTemplate",()=>editTemplate());bind("editTemplate",()=>editTemplate(true));
  fileInput("workflowFile",async file=>{
   const item=await api("import_flow",{name:file.name,content:await file.text()});
   await list(item.id,true);
  });
  bind("exportFlow",async()=>{
   const result=await api("export_flow",packetForFlow());
   if(result.pose_bundle){
    const blob=new Blob([Uint8Array.from(atob(result.pose_bundle),ch=>ch.charCodeAt(0))],{type:"application/zip"});
    const link=document.createElement("a");
    const suffix=poseSlot()&&imgSlot()?"controls":poseSlot()?"pose":"img2img";
    link.download="my_workflow_"+suffix+".zip";link.href=URL.createObjectURL(blob);link.click();
    setTimeout(()=>URL.revokeObjectURL(link.href),2000);
    note("解压后把 input 内底图/控制图放进 ComfyUI/input，再导入 workflow.json");
    return;
   }
   download("my_workflow_api.json",result.graph);
  });
  bind("makeFlow",()=>run("run_flow",packetForFlow()));
  bind("flowPoseOpen",()=>$("poseOpen").click());
  $("flowPoseSlot").onchange=refreshPoseHint;
  bind("flowImgResult",useResultAsBase);
  bind("flowImgPick",()=>$("flowImgFile").click());
  bind("flowImgClear",()=>{baseImg=null;$("flowImgSlot").value="";syncFlowImgUi();note("已清除底图替换，沿用原工作流输入图。")});
  bind("flowImgMatchRatio",()=>{
   if(!baseImg||!baseImg.width||!baseImg.height||!selection||!Array.isArray(selection.canvas_size))return;
   const fit=fitSizeForAspect(baseImg.width,baseImg.height,false);
   $("flowSizeMode").value=fit.preset;
   if(fit.preset==="custom"){$("flowWide").value=String(fit.w);$("flowHigh").value=String(fit.h)}
   refreshFlowSize();
   note("已按底图比例调整画幅为 "+fit.w+" × "+fit.h);
  });
  $("flowImgSlot").onchange=()=>{
   if($("flowImgSlot").value&&$("flowImgSlot").value===$("flowPoseSlot").value){
    $("flowPoseSlot").value="";refreshPoseHint();
    note("底图槽位与 3D 骨架不能共用同一节点，已解除原骨架绑定。");
   }
   syncFlowImgUi();
  };
  fileInput("flowImgFile",async file=>{
   if(!["image/png","image/jpeg","image/webp"].includes(file.type))throw Error("请选择 PNG、JPEG 或 WebP。");
   const reader=new FileReader();
   reader.onload=()=>loadFlowBaseSrc(reader.result,file.name,{source:"",image:String(reader.result).split(",")[1]||""});
   reader.readAsDataURL(file);
  },20000000);
  $("flowDenoiseMode").onchange=syncFlowDenoiseUi;
  $("flowDenoise").oninput=syncFlowDenoiseUi;
  all("[data-flow-denoise]").forEach(btn=>btn.onclick=()=>{$("flowDenoise").value=btn.dataset.flowDenoise;syncFlowDenoiseUi()});
  bind("scaleOpen",scaleDialog);
  bind("scaleClose",()=>$("scaleDialog").close());
  $("scaleDialog").onclose=()=>{source=null;$("scalePreview").removeAttribute("src")};
  bind("scaleResult",resultForScale);
  bind("scaleFileButton",()=>$("scaleFile").click());
  $("scaleModel").onchange=scaleInfo;
  $("scaleRatio").onchange=scaleInfo;
  $("flowSeedMode").onchange=()=>{$("flowSeedFixed").hidden=$("flowSeedMode").value!=="fixed"};
  $("flowSizeMode").onchange=refreshFlowSize;
  $("flowWide").oninput=$("flowHigh").oninput=refreshFlowSize;
  bind("flowDice",()=>{$("flowSeed").value=String(Math.floor(Math.random()*2147483646))});
  fileInput("scaleFile",async file=>{
   if(!["image/png","image/jpeg","image/webp"].includes(file.type))throw Error("请选择 PNG、JPEG 或 WebP。");
   const reader=new FileReader();
   reader.onload=()=>chooseScale(reader.result,{image:reader.result.split(",")[1]});
   reader.readAsDataURL(file);
  },20000000);
  bind("scaleGo",()=>run("upscale",{...source,ratio:Number($("scaleRatio").value),model:$("scaleModel").value}));
  bind("importPose",()=>$("poseFile").click());
  bind("exportPose",()=>download("artdesk_pose.json",{format:"artdesk-pose-v1",pose:poseEditor.exportPose()}));
  bind("exportPosePng",async()=>{
   let width,height;
   if(personal()){
    const sz=flowSize();
    if(sz.has&&sz.valid)[width,height]=[sz.w,sz.h];
    else [width,height]=Number($("people").value)>1?[1152,896]:[768,1024];
   }
   else if(Number($("people").value)>1){width=1152;height=896}
   else{[width,height]=selectedSize().split("x").map(Number);if(!(width>=256&&height>=256&&width<=2048&&height<=2048))[width,height]=[768,1024]}
   const result=await api("pose_png",{pose:poseEditor.exportPose(),width,height});
   const blob=new Blob([Uint8Array.from(atob(result.image),ch=>ch.charCodeAt(0))],{type:"image/png"});
   const link=document.createElement("a");
   link.download=result.filename;link.href=URL.createObjectURL(blob);link.click();
   setTimeout(()=>URL.revokeObjectURL(link.href),2000);
   note("已导出 OpenPose 骨架图："+result.filename);
  });
  fileInput("poseFile",async file=>{
   const raw=JSON.parse(await file.text());
   const result=await api("read_pose",{document:raw});
   poseEditor.importPose(result.pose);
   $("poseReadStatus").textContent=result.message;
  },500000);
  switchSource(true);
 }
 function reload(){
  if(loaded)return list().catch(error=>display(error.message,true));
 }
 function loadBaseDataUrl(dataUrl,name="拓展处理图"){
  if(!selection||!(selection.image_slots||[]).length)throw Error("当前工作流没有 LoadImage 节点。");
  loadFlowBaseSrc(String(dataUrl),name,{source:"",image:String(dataUrl).split(",")[1]||""});
 }
 function loadBaseUrl(url,name="当前成图"){
  if(!selection||!(selection.image_slots||[]).length)throw Error("当前工作流没有 LoadImage 节点。");
  loadFlowBaseSrc(String(url),name,{source:String(url),image:""});
 }
 function runCurrentFlow(){
  return run("run_flow",packetForFlow());
 }
 function loadById(id,interactive=true){
  loaded=true;
  return list(id,interactive).catch(error=>display(error.message,true));
 }
 return {init,connected,reload,loadById,reroll,switchSource,buttons,personal,poseSlot,poseSlotLabel,refreshPoseHint,currentSize,hasBaseImage,useResultAsBase,openImg2Img,loadBaseDataUrl,loadBaseUrl,runCurrentFlow};
})();
