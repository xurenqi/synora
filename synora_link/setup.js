"use strict";
const $=id=>document.getElementById(id);
let busy=false;
function el(tag,text,cls){const n=document.createElement(tag);if(text!==undefined)n.textContent=text;if(cls)n.className=cls;return n;}
function notice(text){$("notice").textContent=text;}
async function api(path,data){
 const opts={cache:"no-store"};
 if(data!==undefined){opts.method="POST";opts.headers={"Content-Type":"application/json"};opts.body=JSON.stringify(data);}
 const r=await fetch("/admin/api/"+path,opts);
 const d=await r.json();if(!r.ok)throw Error(d.error||"操作未完成");return d;
}
async function action(fn){
 if(busy)return;busy=true;document.querySelectorAll("button").forEach(n=>n.disabled=true);
 try{await fn();}catch(e){notice("操作未完成："+e.message);}
 finally{busy=false;document.querySelectorAll("button").forEach(n=>n.disabled=false);}
}
async function refresh(){
 const d=await api("state");const list=$("identities");list.replaceChildren();
 for(const [id,label] of [["owner","所有者"],["mio","星澪"]]){
  const row=el("div",undefined,"actions");const desc=el("span",label+" · "+(d.identities[id]?"已签发":"未签发"));
  const revoke=el("button","撤销","quiet"),issue=el("button",d.identities[id]?"重置":"签发");
  revoke.onclick=()=>action(async()=>{if(!confirm("撤销 "+label+" 的通信凭证？"))return;await api("credential",{participant:id,action:"revoke"});hide();await refresh();notice("已撤销。");});
  issue.onclick=()=>action(async()=>{if(d.identities[id]&&!confirm("重置会使旧凭证失效，确认继续？"))return;hide();const r=await api("credential",{participant:id,action:"issue"});$("token").value=r.token;$("issued").hidden=false;await refresh();notice(label+" 的新凭证已签发。");});
  row.append(desc,revoke,issue);list.append(row);
 }
 $("recipient-state").textContent=d.recipient_configured&&d.identities.yuexi?"已配置独立接收身份（实际处理状态以消息回执为准）":"未配置，消息将保留等待处理";
}
function hide(){$("token").value="";$("issued").hidden=true;}
$("dismiss").onclick=hide;
$("copy").onclick=()=>action(async()=>{await navigator.clipboard.writeText($("token").value);notice("已复制，请仅在对应的通信入口使用。");});
$("configure").onclick=()=>action(async()=>{const password=$("password").value;$("password").value="";if(password.length<12)throw Error("请填写专用账号密码");await api("recipient",{action:"configure",password});await refresh();notice("专用普通账号登录核验通过，接收身份已配置。");});
$("pause").onclick=()=>action(async()=>{if(!confirm("停用月汐接收端？"))return;await api("recipient",{action:"pause"});await refresh();notice("接收身份已撤销。");});
action(refresh);
