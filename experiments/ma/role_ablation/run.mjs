import {readFile,mkdir,appendFile,writeFile} from 'node:fs/promises';
import {join} from 'node:path';
function orderRequests(rows,seed=20261208){
 if(!Array.isArray(rows)||rows.length!==48||new Set(rows.map(x=>x.id)).size!==48)throw Error("invalid frozen fixture");
 const arms=["full","user_only","assistant_only","none"],groups=new Map();
 for(const r of rows){
  if(!arms.includes(r.arm)||!Array.isArray(r.messages)||r.messages[0]?.role!=="system"||r.messages.at(-1)?.role!=="user"||r.messages.some(m=>typeof m.content!=="string"||!["system","user","assistant"].includes(m.role)))throw Error("invalid request");
  if(!groups.has(r.case))groups.set(r.case,[]);groups.get(r.case).push(r);
 }
 if(groups.size!==12)throw Error("invalid case count");
 for(const g of groups.values()){
  if(g.length!==4||new Set(g.map(x=>x.arm)).size!==4||new Set(g.map(x=>x.messages[0].content)).size!==1||new Set(g.map(x=>x.messages.at(-1).content)).size!==1)throw Error("inconsistent arms");
  const full=g.find(x=>x.arm==="full").messages;
  for(const x of g){
   const expected=[full[0],...full.slice(1,-1).filter(m=>x.arm==="full"||x.arm==="user_only"&&m.role==="user"||x.arm==="assistant_only"&&m.role==="assistant"),full.at(-1)];
   if(JSON.stringify(x.messages)!==JSON.stringify(expected))throw Error("ablation mismatch");
  }
 }
 const out=[...rows];let s=seed>>>0;
 for(let i=out.length-1;i>0;i--){s=(Math.imul(1664525,s)+1013904223)>>>0;const j=Math.floor(s/4294967296*(i+1));[out[i],out[j]]=[out[j],out[i]];}
 return out;
}
function bodyFor(r,model="deepseek-flash"){return {model,messages:r.messages,thinking:{type:"disabled"},temperature:0.5,max_tokens:256,stream:false};}
async function execute(rows,send,record,now,model="deepseek-flash"){
 let attempted=0,done=0,failed=0,halt=null;
 for(const r of rows){
  const t=now();await record({id:r.id,case:r.case,arm:r.arm,state:"attempted",at:t});attempted++;
  let x;
  try{x=await send(bodyFor(r,model));}catch{await record({id:r.id,state:"uncertain",elapsed_ms:now()-t});halt="transport_uncertain";failed++;break;}
  if(x.status!==200){
   await record({id:r.id,state:"http_error",http_status:x.status,error_code:typeof x.data?.error?.code==="string"?x.data.error.code.slice(0,100):null,elapsed_ms:now()-t});failed++;
   if(x.status!==400&&x.status!==422){halt="http_"+x.status;break;}continue;
  }
  const choice=x.data?.choices?.[0],answer=choice?.message?.content;
  if(typeof answer!=="string"){await record({id:r.id,state:"invalid_response",elapsed_ms:now()-t});halt="invalid_response";failed++;break;}
  await record({id:r.id,case:r.case,arm:r.arm,state:"done",http_status:x.status,answer,finish_reason:choice.finish_reason??null,model:x.data.model??null,response_id:x.data.id??null,system_fingerprint:x.data.system_fingerprint??null,usage:x.data.usage??null,elapsed_ms:now()-t});done++;
 }
 return {attempted,done,failed,halt,planned:rows.length};
}
const rows=orderRequests(JSON.parse(await readFile(new URL('./requests.json',import.meta.url),'utf8')));
if(!process.argv.includes('--run')){console.log(JSON.stringify({dry_run:true,planned:rows.length,model:'deepseek-flash',actual_calls:0},null,2));}else{
 const key=process.env.DEEPSEEK_API_KEY;if(!key){console.error('DEEPSEEK_API_KEY must be configured locally by the authorized operator.');process.exitCode=1;}else{
 const out=process.argv[process.argv.indexOf('--run')+1];if(!out||out.startsWith('-'))throw Error('Specify a new output directory after --run');
 await mkdir(out); // Refuse existing directories to avoid accidental repeats or overwriting.
 await writeFile(join(out,'manifest.json'),JSON.stringify({model:'deepseek-flash',thinking:'disabled',temperature:.5,max_tokens:256,seed:20261208,order:rows.map(r=>r.id)},null,2),{mode:0o600});
 const result=await execute(rows,async body=>{const response=await fetch('https://api.deepseek.com/chat/completions',{method:'POST',headers:{'Authorization':'Bearer '+key,'Content-Type':'application/json'},body:JSON.stringify(body),redirect:'error',signal:AbortSignal.timeout(60000)});let data=null;try{data=await response.json();}catch{}return {status:response.status,data};},async row=>appendFile(join(out,'receipts.jsonl'),JSON.stringify(row)+'\\n',{mode:0o600}),Date.now);
 await writeFile(join(out,'summary.json'),JSON.stringify(result,null,2),{mode:0o600});console.log(JSON.stringify(result,null,2));if(result.halt)process.exitCode=1;
 }}
