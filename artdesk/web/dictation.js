"use strict";
const dictation=(()=>{
 let current=null,refresh=()=>{};
 function report(text){
  $("micState").textContent=text;$("micState").hidden=!text;
 }
 function release(session){
  clearTimeout(session.timer);
  session.stream?.getTracks().forEach(track=>track.stop());
 }
 function finish(session,message){
  release(session);
  if(current!==session)return;
  current=null;
  $("micStart").setAttribute("aria-pressed","false");
  $("micStart").textContent="语音输入";
  report(message);refresh();
 }
 function cancel(){
  if(!current)return;
  const session=current;
  finish(session,"");
  if(session.recorder?.state==="recording")session.recorder.stop();
 }
 async function pcm(blob){
  const audio=new AudioContext();
  let decoded;
  try{decoded=await audio.decodeAudioData(await blob.arrayBuffer())}
  finally{await audio.close()}
  const frames=Math.min(720000,Math.round(decoded.duration*16000));
  if(frames<4000)throw Error("录音太短，请再说一次。");
  const target=new OfflineAudioContext(1,frames,16000);
  const source=target.createBufferSource();
  source.buffer=decoded;source.connect(target.destination);source.start();
  const samples=(await target.startRendering()).getChannelData(0);
  const bytes=new Uint8Array(frames*2),buffer=new DataView(bytes.buffer);
  for(let index=0;index<frames;index++){
   buffer.setInt16(index*2,Math.round(Math.max(-1,Math.min(1,samples[index]))*32767),true);
  }
  let raw="";
  for(let offset=0;offset<bytes.length;offset+=8192)raw+=String.fromCharCode(...bytes.subarray(offset,offset+8192));
  return btoa(raw);
 }
 async function transcribe(session){
  release(session);
  if(current!==session)return;
  $("micStart").textContent="取消转写";
  report("正在本机用 Handy 转写…");
  try{
   const data=await pcm(new Blob(session.buffers,{type:session.recorder.mimeType}));
   if(current!==session)return;
   const result=await api("voice_text",{pcm:data});
   if(current!==session)return;
   const input=$("aiText");
   if(!result.text.trim())throw Error("未识别到语音，请检查麦克风和识别模型。");
   const value=(input.value?input.value+" ":"")+result.text.trim();
   if(value.length>input.maxLength)throw Error("文字过长，请先精简输入框内容。");
   input.value=value;input.dispatchEvent(new Event("input"));input.focus({preventScroll:true});
   finish(session,"转写完成，核对文字后再发送。");
  }catch(error){finish(session,error.message)}
 }
 async function start(){
  if(current){
   if(current.recorder?.state==="recording")current.recorder.stop();else cancel();
   return;
  }
  if(!navigator.mediaDevices?.getUserMedia||!window.MediaRecorder||!window.OfflineAudioContext){
   report("此浏览器无法录音。请使用本机新版 Edge 或 Chrome，允许麦克风。");return;
  }
  const session={buffers:[]};current=session;refresh();
  report("正在检查 Handy…");$("micStart").textContent="取消";
  try{
   const check=await api("voice_status",{});
   if(current!==session)return;
   if(!check.ready)throw Error(check.message);
   report("请允许本站使用麦克风。");
   session.stream=await navigator.mediaDevices.getUserMedia({audio:{channelCount:1}});
   if(current!==session){release(session);return}
   const recorder=session.recorder=new MediaRecorder(session.stream);
   recorder.ondataavailable=event=>{if(event.data.size)session.buffers.push(event.data)};
   recorder.onstop=()=>transcribe(session);
   recorder.onerror=()=>finish(session,"录音中断，请检查麦克风。");
   recorder.start();
   $("micStart").textContent="结束录音";$("micStart").setAttribute("aria-pressed","true");
   report("正在录音 · 最长 45 秒。点结束录音转成文字，Esc 取消。");
   session.timer=setTimeout(()=>{if(recorder.state==="recording")recorder.stop()},45000);
  }catch(error){
   finish(session,error.name==="NotAllowedError"?"麦克风权限未开启，请检查系统和浏览器设置。":error.message);
  }
 }
 function init(update){
  refresh=update;$("micStart").onclick=start;
  $("micHelp").onclick=async()=>{
   modal("语音输入 · Handy Voice",'<p>需要 Handy 桌面版 0.10.3 或更新、Handy Voice 2.0 插件和 Node.js 22+。打开 Handy 完成初始设置，下载并选中支持中文的识别模型。此后不必让 Handy 常驻。</p><p>使用本机新版 Edge / Chrome，允许系统和浏览器访问麦克风。点「语音输入」后开始讲话，再点「结束录音」。录音交给本机 Handy，只有核对并发送后，文字才会交给所选模型。</p><p id="micCheck">检查安装中…</p>');
   const result=await api("voice_status",{}).catch(()=>({message:"语音服务检查失败"}));
   if($("micCheck"))$("micCheck").textContent=result.message;
  };
  document.addEventListener("keydown",event=>{if(event.key==="Escape")cancel()});
  window.addEventListener("pagehide",cancel);
  document.addEventListener("visibilitychange",()=>{if(document.hidden)cancel()});
 }
 return {init,cancel,active:()=>!!current};
})();
