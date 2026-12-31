"use strict";
const photoShelf=(()=>{
 let items=[],list=[],version=0,pointer=0,renderTicket=0,displayTicket=0,batchMode=false,pendingDelete=[],msgTimer=0;
 const selected=new Set(),warmed=new Map();
 const grid=document.getElementById("photoGrid"),tiles=document.getElementById("photoTiles"),viewer=document.getElementById("photoViewer"),confirmDialog=document.getElementById("photoConfirm");
 const sortNames=new Intl.Collator("zh-CN",{numeric:true,sensitivity:"base"});
 const time=value=>new Date(value).toLocaleString("zh-CN",{hour12:false});
 const size=value=>value<1048576?Math.ceil(value/1024)+" KB":(value/1048576).toFixed(1)+" MB";
 const folder=row=>row[2]+(row[3]?"/"+row[3]:"");
 const url=(row,kind)=>"/gallery/"+row[0]+"/"+kind;
 function setStatus(text){
  $("photoInfo").textContent=text;
  if(viewer.open){
   $("photoActionMsg").textContent=text;
   clearTimeout(msgTimer);
   msgTimer=setTimeout(()=>{$("photoActionMsg").textContent=""},2400);
  }
 }
 function flashButton(button,label){
  if(!button)return;
  if(!button.dataset.origLabel)button.dataset.origLabel=button.textContent;
  button.textContent=label;
  clearTimeout(button._flashTimer);
  button._flashTimer=setTimeout(()=>{button.textContent=button.dataset.origLabel},1800);
 }
 async function toPngBlob(row){
  const response=await fetch(url(row,"full"),{credentials:"same-origin"});
  if(!response.ok)throw new Error("读取原图失败");
  const blob=await response.blob();
  if(blob.type==="image/png")return blob;
  const drawToPng=async source=>{
   const canvas=document.createElement("canvas");
   canvas.width=source.width;canvas.height=source.height;
   const ctx=canvas.getContext("2d");
   ctx.drawImage(source,0,0);
   const png=await new Promise(resolve=>canvas.toBlob(resolve,"image/png"));
   if(!png)throw new Error("转换 PNG 失败");
   return png;
  };
  try{
   const bitmap=await createImageBitmap(blob);
   try{return await drawToPng(bitmap)}finally{bitmap.close()}
  }catch{
   const dataUrl=await new Promise((resolve,reject)=>{
    const reader=new FileReader();
    reader.onload=()=>resolve(reader.result);
    reader.onerror=()=>reject(new Error("读取图片数据失败"));
    reader.readAsDataURL(blob);
   });
   const img=await new Promise((resolve,reject)=>{
    const el=new Image();
    el.onload=()=>resolve(el);
    el.onerror=()=>reject(new Error("解码图片失败"));
    el.src=dataUrl;
   });
   return drawToPng(img);
  }
 }
 async function copyImage(row,triggerBtn){
  if(!row)return;
  if(!navigator.clipboard?.write||typeof ClipboardItem==="undefined"){
   setStatus("当前浏览器不支持直接复制图片，请点击「原图 ↗」右键复制。");
   return;
  }
  try{
   await navigator.clipboard.write([new ClipboardItem({"image/png":toPngBlob(row)})]);
   flashButton(triggerBtn,"已复制 ✓");
   setStatus("已复制图片："+row[1]);
  }catch{
   setStatus("复制失败，可能是浏览器未授剪贴板权限，请点击「原图 ↗」右键复制。");
  }
 }
 function updateBatchBar(){
  $("album").classList.toggle("batchMode",batchMode);
  $("photoBatch").setAttribute("aria-pressed",String(batchMode));
  $("photoBatch").textContent=batchMode?"完成管理":"批量管理";
  $("photoBatchBar").hidden=!batchMode;
  $("photoSelected").textContent="已选 "+selected.size+" 张";
  $("photoBatchDelete").disabled=selected.size===0;
  for(const tile of tiles.children){
   const isSel=selected.has(tile.dataset.key);
   tile.classList.toggle("selected",isSel);
   const mark=tile.querySelector(".tileCheck");
   if(mark)mark.textContent=isSel?"✓":"";
  }
 }
 function toggleSelect(row){
  if(!row)return;
  const key=row[0];
  if(selected.has(key))selected.delete(key);
  else selected.add(key);
  updateBatchBar();
 }
 function askDelete(rows){
  const valid=rows.filter(Boolean);
  if(!valid.length)return;
  pendingDelete=valid;
  const previewNames=valid.slice(0,3).map(row=>folder(row)+" / "+row[1]).join("\n");
  const extra=valid.length>3?"\n……等共 "+valid.length+" 张":"";
  const text=(valid.length===1?"即将删除以下图片：\n":"即将批量删除 "+valid.length+" 张图片：\n")+
   previewNames+extra+"\n\n此操作将永久删除磁盘上的原图文件，无法恢复。";
  if(viewer.open){
   const box=$("photoConfirm");
   if(box.parentElement!==viewer)viewer.append(box);
  }else if(confirmDialog.parentElement!==$("album")){
   $("album").append(confirmDialog);
  }
  $("photoConfirmText").textContent=text;
  $("photoConfirmOk").disabled=false;
  $("photoConfirmOk").textContent="确认永久删除";
  if(confirmDialog.open)confirmDialog.close();
  confirmDialog.showModal();
 }
 function refreshFolders(){
  const counts=new Map();
  for(const row of items)counts.set(folder(row),(counts.get(folder(row))||0)+1);
  const options=[["","所有文件夹"],["all-comfy","ComfyUI · 全部输出"],...[...counts].sort((a,b)=>sortNames.compare(a[0],b[0])).map(([key,count])=>[key,(key==="ComfyUI"?"ComfyUI · 根目录":key)+" ("+count+")"])];
  fill("photoFolder",options,$("photoFolder").value);
 }
 async function confirmDelete(){
  if(!pendingDelete.length)return;
  const keys=pendingDelete.map(row=>row[0]);
  const btn=$("photoConfirmOk");
  btn.disabled=true;btn.textContent="删除中…";
  try{
   const result=await api("gallery_delete",{keys});
   const removed=new Set(result.deleted||[]);
   const failed=result.failed||[];
   const currentKey=viewer.open&&list[pointer]?list[pointer][0]:"";
   const prevScroll=grid.scrollTop;
   if(removed.size){
    items=items.filter(row=>!removed.has(row[0]));
    for(const key of removed){
     selected.delete(key);
     const cached=warmed.get(key);
     if(cached){cached.removeAttribute("src");warmed.delete(key)}
    }
    refreshFolders();
    filter();
    grid.scrollTop=Math.min(prevScroll,grid.scrollHeight);
    requestDraw();
    updateBatchBar();
   }
   confirmDialog.close();
   pendingDelete=[];
   if(viewer.open){
    if(removed.has(currentKey)){
     if(list.length)open(Math.min(pointer,list.length-1));
     else viewer.close();
    }else if(currentKey){
     const nextPos=list.findIndex(row=>row[0]===currentKey);
     if(nextPos>=0){
      pointer=nextPos;
      $("photoPosition").textContent=(pointer+1)+" / "+list.length;
      $("photoPrev").disabled=pointer===0;
      $("photoNext").disabled=pointer===list.length-1;
     }
    }
   }
   const summary="已删除 "+removed.size+" 张图片"+(failed.length?"，失败 "+failed.length+" 张（"+failed[0].error+"）":"");
   setStatus(summary);
  }catch(error){
   confirmDialog.close();
   pendingDelete=[];
   setStatus("删除失败："+error.message);
  }finally{
   btn.disabled=false;btn.textContent="确认永久删除";
  }
 }
 function requestDraw(){
  if(renderTicket)return;
  renderTicket=requestAnimationFrame(()=>{renderTicket=0;draw()});
 }
 function draw(){
  if($("album").hidden||!grid.clientWidth)return;
  const columns=Math.max(1,Math.floor((grid.clientWidth+12)/(Math.min(Number($("photoScale").value),grid.clientWidth)+12)));
  const cell=Math.floor((grid.clientWidth+12)/columns)-12;
  const height=Math.round(cell*1.14)+57;
  const first=Math.max(0,Math.floor(grid.scrollTop/height)-1)*columns;
  const end=Math.min(list.length,(Math.ceil((grid.scrollTop+grid.clientHeight)/height)+2)*columns);
  $("photoSpacer").style.height=Math.ceil(list.length/columns)*height+"px";
  const existing=new Map([...tiles.children].map(el=>[+el.dataset.position,el]));
  for(const [position,el] of existing){
   if(position<first||position>=end){el.querySelector("img").removeAttribute("src");el.remove()}
  }
  for(let position=first;position<end;position++){
   const row=list[position];
   let tile=existing.get(position);
   if(!tile){
    tile=document.createElement("div");
    tile.className="photoTile";
    tile.setAttribute("role","button");tile.tabIndex=0;
    tile.dataset.position=position;tile.dataset.key=row[0];
    tile.title=folder(row)+" · "+row[1]+" · "+size(row[5]);
    const check=document.createElement("span");
    check.className="tileCheck";check.setAttribute("aria-hidden","true");
    const tools=document.createElement("div");tools.className="tileActions";
    const copyBtn=document.createElement("button");
    copyBtn.type="button";copyBtn.className="tileBtn";copyBtn.dataset.act="copy";copyBtn.textContent="复制";
    copyBtn.title="复制图片到剪贴板";
    copyBtn.onclick=event=>{event.stopPropagation();copyImage(row,copyBtn)};
    const delBtn=document.createElement("button");
    delBtn.type="button";delBtn.className="tileBtn danger";delBtn.dataset.act="del";delBtn.textContent="删除";
    delBtn.title="永久删除此图片";
    delBtn.onclick=event=>{event.stopPropagation();askDelete([row])};
    tools.append(copyBtn,delBtn);
    const image=new Image();
    image.decoding="async";image.alt="";
    image.onerror=()=>{tile.classList.add("unreadable");image.alt="无法预览"};
    image.onload=()=>tile.classList.add("ready");
    const text=document.createElement("span"),date=document.createElement("small");
    text.textContent=row[1];date.textContent=time(row[4]);
    tile.append(check,tools,image,text,date);
    const activate=()=>batchMode?toggleSelect(row):open(position);
    tile.onclick=activate;
    tile.onkeydown=event=>{
     if(event.target!==tile)return;
     if(event.key==="Enter"||event.key===" "){event.preventDefault();activate()}
    };
    tiles.append(tile);
    image.fetchPriority=position<Math.ceil((grid.scrollTop+grid.clientHeight)/height)*columns?"auto":"low";
    image.src=url(row,"thumb");
   }
   const isSel=selected.has(row[0]);
   tile.classList.toggle("selected",isSel);
   const mark=tile.querySelector(".tileCheck");
   if(mark)mark.textContent=isSel?"✓":"";
   tile.style.width=cell+"px";tile.style.height=height-12+"px";
   tile.style.transform="translate("+(position%columns)*(cell+12)+"px,"+Math.floor(position/columns)*height+"px)";
  }
 }
 function filter(){
  const search=$("photoSearch").value.trim().toLowerCase(),category=$("photoFolder").value;
  const compare={latest:(a,b)=>b[4]-a[4],oldest:(a,b)=>a[4]-b[4],created:(a,b)=>b[6]-a[6],
   largest:(a,b)=>b[5]-a[5],smallest:(a,b)=>a[5]-b[5],name:(a,b)=>sortNames.compare(a[1],b[1]),nameDesc:(a,b)=>sortNames.compare(b[1],a[1])}[$("photoSort").value];
  list=items.filter(row=>(!category||folder(row)===category||category==="all-comfy"&&row[2]==="ComfyUI")&&
   (!search||(row[1]+" "+folder(row)).toLowerCase().includes(search)));
  list.sort((a,b)=>compare(a,b)||sortNames.compare(a[1],b[1]));
  $("photoCount").textContent=list.length.toLocaleString()+" 张";
  $("photoInfo").textContent=list.length?"点击看大图 · 悬停可复制或删除 · 左右键切换 · Ctrl+C 复制 · Del 删除 · Esc 返回。":
   items.length?"没有符合条件的图片。":"还没有图片，请检查连接设置中的 ComfyUI 目录。";
  grid.scrollTop=0;tiles.replaceChildren();requestDraw();
 }
 async function load(){
  const ticket=++version;
  $("photoInfo").textContent="正在读取目录…";
  try{
   const data=await api("gallery",{});
   if(ticket!==version)return;
   items=data.items;
   const alive=new Set(items.map(row=>row[0]));
   for(const key of [...selected])if(!alive.has(key))selected.delete(key);
   refreshFolders();
   const keep=grid.scrollTop;
   filter();draw();grid.scrollTop=keep;requestDraw();updateBatchBar();
   if(!data.configured)$("photoInfo").textContent="尚未配置 ComfyUI 目录，仅显示工作台出图。";
  }catch(error){$("photoInfo").textContent=error.message}
 }
 function warm(row){
  const key=row[0];
  if(!warmed.has(key)){
   const img=new Image();img.decoding="async";img.src=url(row,"preview");
   warmed.set(key,img);
  }
  return warmed.get(key);
 }
 async function open(position){
  if(!list[position])return;
  pointer=position;
  const row=list[position],ticket=++displayTicket;
  if(!viewer.open)viewer.showModal();
  $("photoName").textContent=row[1];
  $("photoMeta").textContent=folder(row)+" · "+time(row[4])+" · "+size(row[5]);
  $("photoPosition").textContent=(position+1)+" / "+list.length;
  $("photoActionMsg").textContent="";
  $("photoFull").href=url(row,"full");
  $("photoPrev").disabled=position===0;$("photoNext").disabled=position===list.length-1;
  $("photoLoading").textContent="加载中…";
  const neighbors=list.slice(Math.max(0,position-1),position+2);
  for(const key of warmed.keys()){
   if(!neighbors.some(item=>item[0]===key)){
    warmed.get(key).removeAttribute("src");
    warmed.delete(key);
   }
  }
  const current=warm(row);
  $("photoBig").src=url(row,"thumb");
  try{
   await current.decode();
   if(ticket!==displayTicket)return;
   $("photoBig").src=current.src;$("photoLoading").textContent="";
  }catch{
   if(ticket===displayTicket)$("photoLoading").textContent="预览不可用，请打开原图或刷新图库";
  }
  if(ticket!==displayTicket)return;
  for(const neighbor of neighbors)warm(neighbor);
 }
 function init(){
  grid.onscroll=requestDraw;
  new ResizeObserver(requestDraw).observe(grid);
  $("photoSearch").oninput=filter;
  $("photoSort").onchange=$("photoFolder").onchange=filter;
  $("photoScale").onchange=()=>{grid.scrollTop=0;requestDraw()};
  bind("photoRefresh",load);bind("photoClose",()=>viewer.close());
  bind("photoPrev",()=>open(pointer-1));bind("photoNext",()=>open(pointer+1));
  bind("photoCopy",()=>copyImage(list[pointer],$("photoCopy")));
  bind("photoDelete",()=>askDelete([list[pointer]]));
  bind("photoBatch",()=>{batchMode=!batchMode;if(!batchMode)selected.clear();updateBatchBar()});
  bind("photoSelectAll",()=>{for(const row of list)selected.add(row[0]);updateBatchBar()});
  bind("photoClearSel",()=>{selected.clear();updateBatchBar()});
  bind("photoBatchDelete",()=>askDelete(items.filter(row=>selected.has(row[0]))));
  bind("photoConfirmCancel",()=>{pendingDelete=[];confirmDialog.close()});
  bind("photoConfirmOk",confirmDelete);
  confirmDialog.oncancel=()=>{pendingDelete=[]};
  confirmDialog.onclose=()=>{if(confirmDialog.parentElement!==$("album"))$("album").append(confirmDialog)};
  viewer.onkeydown=event=>{
   if(confirmDialog.open)return;
   if(event.key==="ArrowLeft"||event.key==="ArrowRight"){
    event.preventDefault();open(pointer+(event.key==="ArrowRight"?1:-1));
   }else if(event.key==="Delete"){
    event.preventDefault();askDelete([list[pointer]]);
   }else if((event.ctrlKey||event.metaKey)&&event.key.toLowerCase()==="c"&&!window.getSelection()?.toString()){
    event.preventDefault();copyImage(list[pointer],$("photoCopy"));
   }
  };
  viewer.onclose=()=>{displayTicket++;clearTimeout(msgTimer);$("photoActionMsg").textContent="";$("photoBig").removeAttribute("src");warmed.clear()};
 }
 return {load,init};
})();
