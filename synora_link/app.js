"use strict";
const $=id=>document.getElementById(id);
let credential="",identity="",box="inbox",cursor=null,items=[],pending=null,busy=false;
const claims=new Map();
const states={queued:"等待处理",processing:"处理中",done:"已回复",failed:"失败",uncertain:"待确认"};
function notice(text){$("notice").textContent=text;}
function key(){return crypto.randomUUID().replaceAll("-","");}
function el(tag,text,cls){const n=document.createElement(tag);if(text!==undefined)n.textContent=text;if(cls)n.className=cls;return n;}
async function api(path,method="GET",data){
  const options={method,headers:{"Authorization":"Bearer "+credential},cache:"no-store"};
  if(data!==undefined){options.headers["Content-Type"]="application/json";options.body=JSON.stringify(data);}
  const response=await fetch(path,options);
  const result=await response.json();
  if(!response.ok)throw Error(result.error||"请求失败");
  return result;
}
async function action(fn){
  if(busy)return;busy=true;
  const controls=[...document.querySelectorAll("button")];controls.forEach(n=>n.disabled=true);
  try{await fn();}catch(e){notice("操作未完成："+e.message+"。若发送状态未确认，保留原文重试。");}
  finally{busy=false;document.querySelectorAll("button").forEach(n=>n.disabled=false);}
}
async function refresh(append=false){
  const params=new URLSearchParams({box,limit:"30"});
  if(append&&cursor)params.set("before",cursor);
  const data=await api("/api/messages?"+params.toString());
  items=append?[...items,...data.messages]:data.messages;cursor=data.next;
  $("more").hidden=!cursor;render();
}
function render(){
  const list=$("messages");list.replaceChildren();
  if(!items.length){list.append(el("p","这里还没有消息。","empty"));return;}
  for(const m of items){
    const row=el("article"),head=el("div",undefined,"message-head");
    head.append(el("strong",box==="inbox"?m.sender+" → "+identity:identity+" → "+m.recipient),el("span",states[m.state]||m.state,"state"));
    row.append(head,el("div",m.body,"message-text"),el("div",new Date(m.created*1000).toLocaleString()+" · "+m.conversation,"message-time"));
    if(m.reply){const reply=el("div",undefined,"reply");reply.append(el("label","回复"),el("p",m.reply,"reply-text"));row.append(reply);}
    if(m.error)row.append(el("p","处理失败："+m.error,"muted"));
    if(box==="inbox"&&(m.state==="queued"||((m.state==="processing"||m.state==="uncertain")&&claims.has(m.id)))){
      const form=el("div",undefined,"reply-form");
      const field=el("textarea");field.rows=3;field.maxLength=4000;field.placeholder="输入回复";field.setAttribute("aria-label","回复");
      const button=el("button","回复","small");
      button.onclick=()=>action(async()=>{
        const text=field.value.trim();if(!text)throw Error("请填写回复");
        let draft=claims.get(m.id);
        if(draft&&draft.reply!==text)throw Error("请保留原回复，避免重复处理");
        if(!draft){draft={key:key(),reply:text};claims.set(m.id,draft);}
        if(m.state==="queued")await api("/api/messages/"+m.id+"/claim","POST",{claim_key:draft.key});
        await api("/api/messages/"+m.id+"/finish","POST",{claim_key:draft.key,state:"done",reply:draft.reply});
        claims.delete(m.id);await refresh();notice("回复已保存。");
      });
      if(claims.has(m.id))field.value=claims.get(m.id).reply;
      form.append(field,button);row.append(form);
    }
    list.append(row);
  }
}
$("connect").onclick=()=>action(async()=>{
  credential=$("credential").value.trim();if(!credential)throw Error("请输入凭证");
  const me=await api("/api/me");identity=me.participant;
  $("identity").textContent=identity+" 已连接";$("recipient").replaceChildren(...me.peers.map(p=>{const o=el("option",p);o.value=p;return o;}));
  $("credential").value="";$("login").hidden=true;$("workspace").hidden=false;$("logout").hidden=false;
  await refresh();notice("连接成功。");
});
$("logout").onclick=()=>{credential="";identity="";pending=null;claims.clear();items=[];cursor=null;$("messages").replaceChildren();$("body").value="";$("conversation").value="";$("recipient").replaceChildren();$("identity").textContent="";$("workspace").hidden=true;$("logout").hidden=true;$("login").hidden=false;notice("已断开。");};
$("send").onclick=()=>action(async()=>{
  const body=$("body").value.trim(),to=$("recipient").value,conversation=$("conversation").value.trim()||(pending?pending.conversation:key());
  if(!body||!to)throw Error("请填写消息和收件人");
  const data={to,conversation,body,request_key:pending?pending.request_key:key()};
  if(pending&&JSON.stringify(pending)!==JSON.stringify(data))throw Error("上一条投递未确认，请使用原内容重试");
  pending=data;$("conversation").value=conversation;
  await api("/api/messages","POST",data);pending=null;$("body").value="";
  box="sent";tabs();await refresh();notice("已投递，等待收件人处理。");
});
function tabs(){for(const name of ["inbox","sent"]){$(name).classList.toggle("active",name===box);$(name).setAttribute("aria-pressed",String(name===box));}}
for(const name of ["inbox","sent"])$(name).onclick=()=>action(async()=>{box=name;tabs();await refresh();});
$("refresh").onclick=()=>action(()=>refresh());$("more").onclick=()=>action(()=>refresh(true));
