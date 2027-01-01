"use strict";
const wordBank=(()=>{
 const mix={}, chosen={person:"",second:""};
 let interaction="";
 const actorFields=["name","series","traits","name_en","series_en","traits_en"];
 const titles={person:"人物",second:"人物 B",place:"场景",pose:"动作",interaction:"互动",mood:"氛围",
  theme:"服装",expression:"神态",framing:"景别",angle:"视角",light:"光线",weather:"天气"};
 const top={interaction:["read","listen","follow","tea"],place:["clocktower","bookstore","seaside","station","garden","observatory"],pose:["turn","walking","seated","waving","leaning","standing"],mood:["twilight","dreamy","romantic","healing","lonely","mysterious"]};
 const basics=["person","second","place","pose","interaction","mood"];
 let groups={},actors={},expanded="",detail="",stage="",live=null;
 const actorKey=(name,side)=>side==="person"?name:name.replace(/^(name|series|traits)/,key=>key+"2");
 function active(group){
  if(group==="interaction")return interaction;
  if(group in chosen)return chosen[group];
  return group in config.options?$(group).value:mix[group]||"";
 }
 function term(group,id){
  const row=groups[group][id];
  return typeof row==="string"?row:row?.[0]||"";
 }
 function setActor(side,id){
  const actor=actors[id]||{};
  for(const field of actorFields){
   $(actorKey(field,side)).value=actor[field]||"";
  }
  $(side==="person"?"gender":"gender2").value=actor.gender||"female";
  chosen[side]=id;
  if(side==="person"&&$("character").value){$("character").value=""}
 }
 function rosterKeys(){
  return Object.fromEntries([["name",chosen.person],["name2",chosen.second]].filter(([,id])=>id in config.featured));
 }
 function rosterFor(route){
  const profile=config.routes.find(entry=>entry.id===route);
  const allowed=config.cast_routes[route]||{};
  const selectedNames={};
  const candidates=Object.keys(allowed).sort((left,right)=>Number(!actors[left].source)-Number(!actors[right].source));
  if(profile?.xl){
   for(const file of compatibleActors(route)){
    const id="lora:"+file.key;
    actors[id]={name:file.name,gender:file.gender,series:file.series,weight:file.key,source:"已安装人物 LoRA"};
    selectedNames[id]=file.name;
   }
  }else{
   for(const id of candidates){
    if($("people").value==="2"&&actors[id].native_variant)continue;
    selectedNames[id]=actors[id].label;
   }
   if($("people").value==="1"&&profile?.stages.some(name=>["anima29","flow"].includes(name))){
    for(const card of snapshot?.required||[]){
     if(card.native_base_name&&!card.installed)continue;
     if(card.community&&!card.direct29&&route!=="moss_anima29"&&card.layers!==40)continue;
     const id="lora:"+(card.installed||card.key);
     actors[id]={...card,name_en:card.alias,weight:card.installed,requires:true,source:"必须挂人物 LoRA"};
     selectedNames[id]=card.name+(card.community?" · "+card.series:"")+(card.installed?" · LoRA":" · 缺 LoRA");
    }
   }
  }
  if(!profile?.xl&&$("people").value==="1"){
   for(const file of compatibleActors(route)){
    const id="lora:"+file.key;
    if(id in selectedNames||snapshot?.required.some(card=>card.installed===file.key))continue;
    actors[id]={name:file.name,gender:file.gender,series:file.series,weight:file.key,source:"手动登记的人物 LoRA"};
    selectedNames[id]=file.name+" · LoRA";
   }
  }
  const missing=$("missingCard");
  if(missing&&$("modal").open&&snapshot?.required.some(card=>card.key===missing.dataset.card&&card.installed)){
   $("modal").close();note("已识别对应人物 LoRA，可以点选了");
  }
  let removed=false;
  for(const side of ["person","second"]){
   const original={};
   const edited="edited_"+side;
   if(!profile?.xl&&actors[edited]&&chosen[side]===edited)original[edited]=actors[edited].name||actors[edited].name_en||"自填外观";
   groups[side]={...selectedNames,...original};
   if(chosen[side]&&!(chosen[side] in groups[side])){
    setActor(side,"");removed=true;
   }
  }
  const count=Object.values(selectedNames).filter(name=>!name.endsWith("缺 LoRA")).length;
  $("wordSearch").placeholder=profile?.xl?"筛选已安装的 "+count+" 个人物 LoRA":(count?"本路线 "+count+" 名角色 · 搜角色、作品或画面词":"本路线暂无适用角色卡 · 可自填人物");
  $("wordSearch").title=profile?.xl?"只列已安装且适配该底模的人物权重":"包含预制外观引导，悬停可看来源与适用依据";
  if(removed){$("reply").value="";note("已清除新路线不支持的人物，请重新点选")}
  paint();
  return removed;
 }
 function compatibleActors(route){
  const profile=config.routes.find(entry=>entry.id===route);
  if(!profile)return [];
  return (inventory||[]).filter(file=>{
   if(file.role!=="character")return false;
   if(file.file===$("remapLora").value)return route==="moss_anima38"||route==="moss_anima29"&&$("remapSource").value==="28";
   return file.models.some(name=>profile.stages.includes(name)||name==="anima29"&&profile.stages.includes("flow"));
  });
 }
 function pick(group,id){
  if(group in chosen&&actors[id]?.requires&&!actors[id].weight){
   modal("需要人物 LoRA",`<p id="missingCard" data-card="${esc(actors[id].key)}">${esc(actors[id].name)} 需要下方指定版本的人物 LoRA。将对应文件存入 ComfyUI 的 models/loras/characters 目录，下载完成后会自动核验文件并更新状态。</p><p>${esc(actors[id].series)} · ${esc(actors[id].traits)}</p><p>${actors[id].community&&!actors[id].direct29?"按文件层数识别。Base 权重请使用 MOSS → Anima 2.9B 并安装 Anima-Remap。":"适用 Anima 2.9B。"}C 站可能要求登录。</p><p class="hint">${esc(actors[id].file)}</p>${link(actors[id].ref,"查看权重来源")}`);return;
  }
  if(group in chosen&&actors[id]?.weight){
   $("character").value=active(group)===id?"":actors[id].weight;
   if($("character").value){$("wordSearch").value="";expanded="";chooseAsset("character");chosen.person=id}
   else{setActor("person","");changeForm()}
   paint();return;
  }
  const next=active(group)===id?"":id;
  if(group in chosen)forced=$("route").value;
  if(group in chosen)setActor(group,next);
  else if(group==="interaction")interaction=next;
  else if(group in config.options)$(group).value=next;
  else if(next)mix[group]=next;
  else delete mix[group];
  if(group==="theme"&&next==="kimono"&&$("place").value==="market")$("place").value="temple";
  if(group==="space"&&next==="low_view")$("angle").value="low";
  if(group==="angle"&&next!=="low"&&mix.space==="low_view")delete mix.space;
  $("wordSearch").value="";expanded="";
  if(!basics.includes(group)&&detail!=="details")detail="";
  changeForm();
 }
 function row(group,ids,canExpand=false){
  const selected=active(group);
  const paired=$("people").value==="2";
  const title=group==="person"&&paired?"人物 A":titles[group];
  const buttons=ids.map(id=>{
   const tip=group in chosen?[actors[id].series,actors[id].traits,config.cast_routes[$("route").value]?.[id],actors[id].posts?"社区投稿 "+actors[id].posts:"",actors[id].source].filter(Boolean).join(" · "):groups[group][id][1];
   const disabled=group==="place"&&id==="market"&&$("theme").value==="kimono";
   return `<button data-word="${esc(group)}" data-term="${esc(id)}" aria-pressed="${id===selected}" title="${esc(disabled?"和服不能搭配摊位":tip)}" ${disabled?"disabled":""}>${esc(term(group,id))}</button>`;
  }).join("");
  return `<div class="wordrow" role="group" aria-label="${title}"><strong>${title}</strong><div class="wordlist">${buttons||"可自填人物或登记匹配的 LoRA"}</div>${canExpand?'<button class="link moreWords" data-more="'+group+'" aria-expanded="'+(expanded===group)+'">'+(expanded===group?"收起":"全部")+'</button>':""}</div>`;
 }
 function paint(){
  const chosenActor=actors[chosen.person];
  $("requiredHint").hidden=!isLocalMode()||!chosenActor?.requires;
  $("requiredHint").textContent=chosenActor?.requires?chosenActor.name+" 必须挂人物 LoRA，已自动选择。":"";
  const search=$("wordSearch").value.trim().toLowerCase();
  const double=$("people").value==="2";
  const rows=[];
  for(const [group,choices] of Object.entries(groups)){
   if(!double&&["second","interaction"].includes(group)||double&&group==="pose"||
      group==="interaction"&&poseEditor.selection())continue;
   const ids=Object.keys(choices);
   if(search){
    const matched=ids.filter(id=>{
     const data=group in chosen?[actors[id].name_en,actors[id].series,actors[id].series_en,...(actors[id].aliases||[])]:choices[id];
     return [titles[group],term(group,id),id,...data].join(" ").toLowerCase().includes(search);
    });
    if(matched.length)rows.push(row(group,matched));
   }else if(basics.includes(group)){
    const ranked=[...new Set([...(top[group]||[]),...ids])].filter(id=>id in choices);
    const visible=expanded===group?ranked:ranked.slice(0,4);
    const selected=active(group);
    if(selected&&choices[selected]&&!visible.includes(selected))visible[visible.length-1]=selected;
    rows.push(row(group,visible,ids.length>4));
   }
  }
  $("wordRows").innerHTML=rows.join("")||'<p class="hint">没有找到这个词。可用「自填人物或描述」。</p>';
  const tools=["theme","expression","framing","angle","light","weather","details"];
  $("wordTools").innerHTML=tools.map(group=>{
   let label=group==="details"?"细节":titles[group];
   const value=group==="details"?Object.keys(mix).filter(name=>name!=="mood").length:term(group,active(group));
   return `<button data-detail="${group}" class="${detail===group?"open":""}" aria-expanded="${detail===group}">${label}${value?'<b>'+esc(value)+'</b>':""}</button>`;
  }).join("");
  $("detailTerms").hidden=!detail||!!search;
  if(detail==="details"){
   $("detailTerms").innerHTML=Object.keys(config.groups).map(group=>row(group,Object.keys(groups[group]))).join("")+
    '<div class="wordrow"><strong>搭配</strong><div class="wordlist">'+Object.entries(config.bundles).map(([id,item])=>'<button data-bundle="'+id+'">'+esc(item.label)+'</button>').join("")+'<button class="link" data-bundle="">清除细节</button></div></div>';
  }else $("detailTerms").innerHTML=detail?row(detail,Object.keys(groups[detail])):"";
  all("[data-count]").forEach(btn=>btn.classList.toggle("active",btn.dataset.count===$("people").value));
 }
 function reset(){
  interaction="";
  $("gender").value=$("gender2").value="female";
  for(const group in mix)delete mix[group];
  for(const field of [...actorFields,"notes","notes_en","name2","name2_en","series2","series2_en","traits2","traits2_en",...Object.keys(config.options)])$(field).value="";
  for(const side in chosen){chosen[side]="";delete groups[side]["edited_"+side];delete actors["edited_"+side]}
  $("wordSearch").value="";detail=expanded=stage="";
  $("complex").value="no";$("complexCheck").checked=false;$("people").value="1";
  $("size").value="768x1024";$("seed").value=42;$("look").value="off";
  $("style").value=$("character").value="";
 }
 function custom(){
  const fieldsToShow={name:"人物名称",name_en:"英文名",series:"所属作品",series_en:"作品英文名",traits:"外观特征",traits_en:"英文特征"};
  if($("people").value==="2")Object.assign(fieldsToShow,{name2:"人物 B",name2_en:"B 英文名",series2:"B 作品",series2_en:"B 作品英文名",traits2:"B 特征",traits2_en:"B 英文特征"});
  Object.assign(fieldsToShow,{notes:"补充描述",notes_en:"英文补充"});
  modal("自填人物或描述",'<p class="hint">使用含英文阶段的本地词库时，请为自填内容补上英文。也可选网页或 API 写稿。</p><div class="pair">'+Object.entries(fieldsToShow).map(([key,title])=>'<label>'+title+'<input id="edit_'+key+'" value="'+esc($(key).value)+'"></label>').join("")+'</div><button class="primary block" id="useCustom">应用</button>');
  bind("useCustom",()=>{
   if($("name").value!==$("edit_name").value||$("series").value!==$("edit_series").value)$("character").value="";
   for(const key in fieldsToShow)$(key).value=$("edit_"+key).value.trim();
   syncCustom("person");if($("people").value==="2")syncCustom("second");
   $("modal").close();changeForm();
  });
 }
 function syncCustom(side){
  const fields=actorFields;
  const actor=Object.fromEntries(fields.map(field=>[field,$(actorKey(field,side)).value]));
  const id="edited_"+side;
  const known=Object.values(config.featured).find(card=>
   (actor.name&&actor.name===card.name||actor.name_en&&actor.name_en.toLowerCase()===card.name_en?.toLowerCase())&&
   (!actor.series||actor.series===card.series||actor.series===card.series_en));
  const hints=[actor.traits,actor.traits_en].join(" ");
  actor.gender=known?.gender||(/男性|男士|男子|男人|\b(?:1boy|man|male)\b/i.test(hints)?"male":"female");
  $(side==="person"?"gender":"gender2").value=actor.gender;
  const found=Object.keys(actors).find(key=>!key.startsWith("edited_")&&key in groups[side]&&(actors[key].gender||"female")===actor.gender&&fields.every(field=>(actors[key][field]||"")===actor[field]));
  delete groups[side][id];
  if(found||!fields.some(field=>actor[field])){chosen[side]=found||"";return}
  actors[id]=actor;groups[side][id]=actor.name||actor.name_en||"自填外观";chosen[side]=id;
 }
 function show(){
  const names=Object.keys(live||{});
  if(names.length&&!names.includes(stage))stage=names[0];
  $("stageTabs").innerHTML=names.map(key=>'<button data-stage="'+esc(key)+'" class="'+(key===stage?"active":"")+'">'+esc(config.models[key]||key)+'</button>').join("");
  $("liveText").textContent=live?.[stage]?.positive||"";
  $("copyPositive").disabled=!live?.[stage];
 }
 function pending(){
  $("pairHint").hidden=true;live=null;show();$("liveText").classList.remove("warn");
  $("liveText").textContent=Object.keys(groups).map(group=>term(group,active(group))).filter(Boolean).join(" · ")||"选好词后，这里会显示每段提示词";
 }
 async function update(requestId){
  const form=stateForm();
  if(form.writing!=="lexicon")return;
  const row=snapshot?.choices.find(item=>item.id===form.route);
  if(row?.awaitingActor){pending();$("liveText").textContent="选择一位人物后自动加载匹配的 LoRA。";return}
  if(!row||row.blocked){pending();$("liveText").textContent=row?.blocked||"请检查所选工作流和人物 LoRA";return}
  try{
   const previewForm={...form};
   delete previewForm.img2img;
   const result=await api("preview",{form:previewForm});
   if(requestId!==snapshotId)return;
   live=result.prompts;
   $("pairHint").hidden=!result.recipe.interaction;
   if(result.recipe.interaction)$("pairHint").textContent=(interaction?"当前互动：":"按场景搭配：")+config.interactions[result.recipe.interaction][0]+" · 左右人物分别执行动作";
   if(result.recipe.adjustments?.length){
    for(const [field,value] of Object.entries(result.recipe.options))$(field).value=value;
    if(!result.recipe.mix.motion)delete mix.motion;
    paint();note(result.recipe.adjustments.join("；"));
   }
   $("liveText").classList.remove("warn");show();
  }catch(error){
   if(requestId!==snapshotId)return;
   pending();$("liveText").textContent=error.message;$("liveText").classList.add("warn");
  }
  if(requestId===snapshotId)renderCheck();
 }
 function setCount(value){
  if(value===$("people").value||Number(value)>(isLocalMode()?2:6))return;
  poseEditor.beforeCountChange();
  $("people").value=value;
  if(Number(value)>1){
   if($("character").value)setActor("person","");
   if($("size").value!=="custom")$("size").value="1152x896";
  }else{
   setActor("second","");
   if($("size").value!=="custom")$("size").value="768x1024";
  }
  if(Number(value)>2){
   $("complex").value="no";$("complexCheck").checked=false;
   $("style").value=$("remapLora").value="";
   $("size").value="1152x896";
   forced=$("route").value="moss_anima29";
  }else forced="";
  changeForm();
 }
 function init(){
  actors={...config.featured};
  const names={};
  groups={person:{...names},second:{...names},place:config.options.place,pose:config.options.pose,interaction:config.interactions,mood:config.moods,...config.options};
  for(const [id,group] of Object.entries(config.groups)){titles[id]=group.label;groups[id]=group.choices}
  for(const name in config.options){
   const input=document.createElement("input");input.type="hidden";input.id=name;$("baseFields").append(input);
  }
  $("wordSearch").oninput=()=>{expanded="";paint()};
  $("complexCheck").onchange=()=>{$("complex").value=$("complexCheck").checked?"yes":"no";forced="";changeForm()};
  bind("manual",custom);
  bind("copyPositive",()=>copy(live[stage].positive));
  document.querySelector(".editor").addEventListener("click",event=>{
   const button=event.target.closest("button");
   if(!button)return;
   const data=button.dataset;
   if(data.word)pick(data.word,data.term);
   else if(data.more){expanded=expanded===data.more?"":data.more;detail="";paint()}
   else if(data.detail){detail=detail===data.detail?"":data.detail;expanded="";$("wordSearch").value="";paint()}
   else if(data.stage){stage=data.stage;show()}
   else if(data.bundle!==undefined){
    for(const field in config.groups)delete mix[field];
    if(data.bundle)Object.assign(mix,config.bundles[data.bundle].choices);
    changeForm();
   }else if(data.count)setCount(data.count);
  });
 }
 return {init,setCount,paint,pending,update,reset,clearPerson:()=>setActor("person",""),syncCustom,interaction:()=>interaction,linkWeight:key=>{if(compatibleActors($("route").value).some(file=>file.key===key))chosen.person="lora:"+key},rosterFor,rosterKeys,compatibleActors,selection:()=>({...mix}),ready:()=>!!live};
})();
