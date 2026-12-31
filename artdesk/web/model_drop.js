"use strict";
const modelDrop=(()=>{
 const types={character:"人物 LoRA",style:"画风 LoRA",lora:"LoRA · 待分类",diffusion_models:"扩散模型",
  checkpoints:"整合模型",vae:"VAE",text_encoders:"文本编码器",controlnet:"ControlNet",
  model_patches:"模型补丁",clip_vision:"视觉编码器",pose:"MOSS 姿态控制"};
 const queue=[];
 let running=false,checking=0,request=null;
 function transfer(item,body,preview){
  return new Promise((resolve,reject)=>{
   const xhr=new XMLHttpRequest();
   if(!preview)request=xhr;
   xhr.open("POST","/api/"+(preview?"classify":"import"));
   xhr.responseType="json";
   for(const [key,value] of Object.entries({"Content-Type":"application/octet-stream","X-ArtDesk":config.nonce,
    "X-Model-Name":encodeURIComponent(item.file.name),"X-Model-Size":String(item.file.size),"X-Model-Kind":item.select.value})){
    xhr.setRequestHeader(key,value);
   }
   xhr.upload.onprogress=event=>{
    if(!preview&&event.lengthComputable)item.status.textContent=event.loaded===event.total?"正在核验文件…":"正在写入 "+Math.floor(100*event.loaded/event.total)+"%";
   };
   xhr.onerror=()=>reject(new Error("导入连接中断，请刷新模型库核对结果"));
   xhr.onabort=()=>reject(new Error("已停止传输，请核对已完成的文件"));
   xhr.onload=()=>xhr.status===200&&xhr.response?resolve(xhr.response):reject(new Error(xhr.response?.error||"导入失败，请刷新页面"));
   xhr.send(body);
  });
 }
 function update(){
  const total=queue.length,ready=queue.filter(item=>item.select.value&&!item.done&&!item.invalid).length;
  $("importQueue").hidden=$("importActions").hidden=!total;
  $("importPick").disabled=running||checking>0;
  $("importCancel").disabled=checking>0;
  $("importCancel").textContent=running?"停止导入":"清空列表";
  $("importGo").disabled=running||checking>0||!ready;
  $("importMessage").textContent=checking?"正在识别文件…":running?"本机导入中，请勿关闭页面。":
    "共 "+total+" 项 · 已导入 "+queue.filter(item=>item.done).length+" · 待导入 "+ready+"。未选类别或无效文件将跳过。";
 }
 async function inspectFile(item){
  const file=item.file;
  if(!/\.(safetensors|gguf)$/i.test(file.name)||file.size<16||file.size>64*1024**3)throw Error("仅支持完整的 SafeTensors 或 GGUF，最大 64 GiB");
  const first=await file.slice(0,8).arrayBuffer();
  const gguf=/\.gguf$/i.test(file.name);
  const length=gguf?0:Number(new DataView(first).getBigUint64(0,true));
  if(length>32*1024**2||length+8>=file.size)throw Error("文件头异常，请检查是否下载完整");
  const result=await transfer(item,file.slice(0,8+length),true);
  const candidates=gguf?["diffusion_models","text_encoders"]:result.kind==="pose"?["pose"]:Object.keys(types).filter(key=>key!=="pose");
  for(const key of candidates)item.select.add(new Option(types[key],key));
  if(candidates.includes(result.kind))item.select.value=result.kind;
  item.select.disabled=false;
  item.select.onchange=()=>{
   item.hint.textContent=item.select.value?"models/"+config.modelFolders[item.select.value]+"/":"请选择类别";
   item.status.textContent=result.reason;
   update();
  };
  item.select.onchange();
 }
 async function add(files){
  if(!files.length||running||checking)return;
  if(!config.settings.directory){note("请先在连接设置里填写本机 ComfyUI 目录。",true);return}
  const pending=[];
  for(const file of files){
   if(queue.some(item=>item.file?.name===file.name&&item.file.size===file.size))continue;
   const line=document.createElement("div");
   line.className="importRow";
   line.innerHTML='<div class="grow"><b></b><small></small></div><select aria-label="选择模型类别" disabled><option value="">请确认类别</option></select><span></span>';
   line.querySelector("b").textContent=file.name+" · "+(file.size/1048576).toFixed(1)+" MiB";
   const item={file,select:line.querySelector("select"),hint:line.querySelector("small"),status:line.querySelector("span")};
   item.status.textContent="等候识别";
   queue.push(item);pending.push(item);$("importQueue").append(line);
  }
  checking=pending.length;update();
  for(const item of pending){
   try{await inspectFile(item)}
   catch(error){item.invalid=true;item.status.textContent=error.message;item.status.className="importError"}
   checking--;update();
  }
 }
 async function install(){
  if(running||checking)return;
  running=true;update();
  for(const item of queue)item.select.disabled=true;
  for(const item of queue){
   if(!running)break;
   if(item.done||item.invalid||!item.select.value)continue;
   try{
    const entry=await transfer(item,item.file,false);
    item.done=true;item.known=entry.known;
    item.status.textContent=entry.known?"已导入，已匹配内置人物卡":(["character","lora","style"].includes(entry.kind)?"已导入 · 请在待分类里登记":"已导入");
    item.status.className="importGood";
    item.file=null;
   }catch(error){item.status.textContent=error.message;item.status.className="importError"}
   finally{request=null}
  }
  running=false;
  for(const item of queue)item.select.disabled=!!(item.done||item.invalid);
  currentTab=queue.some(item=>item.done&&["character","lora","style"].includes(item.select.value)&&!item.known)?"unknown":currentTab;
  update();await inspect(true);
 }
 function init(){
  bind("importPick",()=>$("importFiles").click());
  $("importFiles").onchange=event=>{add([...event.target.files]);event.target.value=""};
  bind("importGo",install);
  bind("importCancel",()=>{
   if(running){running=false;request?.abort();return}
   queue.length=0;$("importQueue").replaceChildren();update();
  });
  for(const eventName of ["dragover","drop"])document.addEventListener(eventName,event=>{
   if(!event.dataTransfer?.types.includes("Files"))return;
   event.preventDefault();
   if(eventName==="dragover"){event.dataTransfer.dropEffect="copy";$("dropArea").classList.add("dragOver");return}
   $("dropArea").classList.remove("dragOver");
   if(!document.querySelector("dialog[open]")){
    if($("library").hidden)view("library");
    add([...event.dataTransfer.files]);
   }
  });
  document.addEventListener("dragleave",event=>{if(!event.relatedTarget)$("dropArea").classList.remove("dragOver")});
 }
 return {init};
})();
