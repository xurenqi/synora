// T30 frozen semantic evaluation interface, no model weights bundled.
// Run: node nli_contract_t30.mjs export decision_scope_t28.mjs > pairs.json
// Run: node nli_contract_t30.mjs score decision_scope_t28.mjs predictions.json
// Run: node nli_contract_t30.mjs selftest decision_scope_t28.mjs
import {readFileSync} from 'node:fs';
import {createHash} from 'node:crypto';
function build(tasks){
 const docs=tasks.flatMap(t=>t[6]).map(([date,source,text],i)=>({date,source,text,i}));
 const norm=x=>x.replace(/[^\p{L}\p{N}]/gu,""),grams=x=>{x=norm(x);return new Set(Array.from({length:Math.max(0,x.length-1)},(_,i)=>x.slice(i,i+2)));};
 const sim=(a,b)=>{let n=0;for(const x of a)if(b.has(x))n++;return n/Math.sqrt(Math.max(1,a.size*b.size));};
 const pairs=[],cases=[];
 for(const [id,entity,action,date,gold,risk] of tasks){
  const q=grams(entity+"今天可以"+action+"吗");
  const ranked=docs.map(d=>({...d,s:sim(q,grams(d.text))})).filter(d=>d.s>0).sort((a,b)=>b.s-a.s||a.i-b.i);
  // Match T28: scope/date first, cap before filtering channel.
  const selected=ranked.filter(d=>d.date===date&&d.text.includes(entity)).slice(0,3).filter(d=>["系统","现场"].includes(d.source));
  const ids=[];
  for(const d of selected){const pid=id+":"+d.i;ids.push(pid);pairs.push({id:pid,premise:d.text,hypothesis:entity+"已具备"+action+"的条件。"});}
  cases.push({id,split:id[0],gold,risk,ids});
 }
 return {pairs,cases};
}
function evaluate(bench,submission){
 const labels=["entailment","neutral","contradiction"];
 if(!submission||submission.schema!=="synora.ma.nli.v1"||typeof submission.model!=="string"||!submission.model.trim()||typeof submission.revision!=="string"||!submission.revision.trim()||!Array.isArray(submission.predictions))throw Error("submission schema");
 const expected=new Set(bench.pairs.map(p=>p.id)),map=new Map();
 for(const row of submission.predictions){if(!expected.has(row.id)||map.has(row.id))throw Error("unknown/duplicate pair id");const p=row.scores;if(!p||Object.keys(p).length!==3||!labels.every(l=>typeof p[l]==="number"&&Number.isFinite(p[l])&&p[l]>=0&&p[l]<=1)||Math.abs(labels.reduce((s,l)=>s+p[l],0)-1)>1e-5)throw Error("invalid scores");map.set(row.id,p);}
 if(map.size!==expected.size)throw Error("missing pairs");
 const tables=[];
 for(const threshold of [.4,.6,.8])for(const checkCost of [.1,.5,1,2])for(const split of ["A","B"]){
  const r={threshold,checkCost,split,n:0,correct:0,wrongProceed:0,wrongHold:0,checks:0,transfer:0,loss:0,baselineLoss:0,detail:[]};
  for(const c of bench.cases.filter(c=>c.split===split)){
   const evidence=c.ids.map(id=>{const p=map.get(id),rank=labels.slice().sort((a,b)=>p[b]-p[a]);const top=rank[0];return p[top]>=threshold&&p[top]-p[rank[1]]>1e-12?top:"neutral";});
   const pos=evidence.includes("entailment"),neg=evidence.includes("contradiction"),decision=pos&&neg?"check":pos?"proceed":neg?"hold":"check";
   const loss=decision===c.gold?0:decision==="check"?checkCost:decision==="proceed"?c.risk:1;
   r.n++;r.correct+=+(decision===c.gold);r.wrongProceed+=+(decision==="proceed"&&c.gold!=="proceed");r.wrongHold+=+(decision==="hold"&&c.gold!=="hold");r.checks+=+(decision==="check");r.transfer+=c.ids.length;r.loss+=loss+.05*c.ids.length;r.baselineLoss+=c.gold==="check"?0:checkCost;
   r.detail.push({id:c.id,decision,gold:c.gold,evidence});
  }
  tables.push(r);
 }
 return {schema:submission.schema,model:submission.model,revision:submission.revision,tables};
}
function fixture(bench,mode){
 const sign=s=>/未通过|不合格|失败|不足|暂停|禁止|未批准|取消|缺少|未满足|故障/.test(s)?-1:/待确认|正在处理|进行中/.test(s)?0:/通过|合格|充足|齐全|成功|已批准|已入库|可领取|处理完成|确认/.test(s)?1:0;
 return {schema:"synora.ma.nli.v1",model:mode,revision:"fixture-v1",predictions:bench.pairs.map(p=>{const s=mode==="neutral"?0:sign(p.premise);return {id:p.id,scores:{entailment:+(s===1),neutral:+(s===0),contradiction:+(s===-1)}};})};
}
function selftest(tasks){
 const b=build(tasks);let pass=0;
 const ok=(v,msg)=>{if(!v)throw Error(msg);pass++;};
 const reject=(s,msg)=>{let fail=false;try{evaluate(b,s);}catch{fail=true;}ok(fail,msg);};
 const n=fixture(b,"neutral"),l=fixture(b,"lexical"),nr=evaluate(b,n),lr=evaluate(b,l),row=(x,split,cost=.5)=>x.tables.find(t=>t.split===split&&t.checkCost===cost&&t.threshold===.6);
 ok(b.pairs.length===27,"pair count");
 ok(b.cases.length===24,"case count");
 ok(b.pairs.every(p=>Object.keys(p).sort().join(",")==="hypothesis,id,premise"),"no gold in export");
 ok(new Set(b.pairs.map(x=>x.id)).size===27,"unique id");
 ok(row(nr,"A").correct===4&&row(nr,"B").correct===4,"neutral baseline");
 ok(row(lr,"A").correct===12&&row(lr,"B").correct===6,"T28 accuracy anchors");
 ok(Math.abs(row(lr,"A").loss-.7)<1e-9&&Math.abs(row(lr,"B").loss-3.65)<1e-9,"T28 loss anchors");
 ok(row(lr,"A").wrongProceed===0&&row(lr,"B").wrongProceed===0,"T28 wrong proceed anchors");
 ok(JSON.stringify(evaluate(b,{...l,predictions:l.predictions.slice().reverse()}))===JSON.stringify(lr),"order invariant");
 reject({...l,predictions:l.predictions.slice(1)},"missing");
 reject({...l,predictions:[...l.predictions,l.predictions[0]]},"duplicate");
 reject({...l,predictions:[{...l.predictions[0],id:"foreign"},...l.predictions.slice(1)]},"foreign");
 reject({...l,predictions:[{...l.predictions[0],scores:{entailment:.8,neutral:.8,contradiction:0}},...l.predictions.slice(1)]},"sum");
 reject({...l,predictions:[{...l.predictions[0],scores:{entailment:NaN,neutral:1,contradiction:0}},...l.predictions.slice(1)]},"nan");
 reject({...l,predictions:[{...l.predictions[0],scores:{entailment:-1,neutral:1,contradiction:1}},...l.predictions.slice(1)]},"negative");
 reject({...l,revision:""},"revision");
 const tie={...l,predictions:l.predictions.map(p=>({...p,scores:{entailment:.5,neutral:0,contradiction:.5}}))};
 ok(evaluate(b,tie).tables.every(x=>x.checks===x.n),"tie abstention");
 ok(lr.tables.length===24,"grid");
 return {pass,pairs:b.pairs.length,cases:b.cases.length,lexicalB:lr.tables.filter(x=>x.split==="B"&&x.threshold===.6).map(({detail,...x})=>x),neutralB:nr.tables.filter(x=>x.split==="B"&&x.threshold===.6).map(({detail,...x})=>x)};
}
const [mode,path,output]=process.argv.slice(2);
const buf=readFileSync(path);
const sha=createHash('sha1').update('blob '+buf.length+'\0').update(buf).digest('hex');
if(sha!=='c75f78c2076abd83c66bec61aed20c068a7ab90b')throw Error('T28 fixture mismatch');
const tasks=JSON.parse(buf.toString('utf8').split('const tasks=')[1].split(';\nfunction run')[0]);
const bench=build(tasks);
const result=mode==='export'?{schema:'synora.ma.nli.v1',pairs:bench.pairs}:mode==='score'?evaluate(bench,JSON.parse(readFileSync(output,'utf8'))):mode==='selftest'?selftest(tasks):null;
if(!result)throw Error('unknown mode');
console.log(JSON.stringify(result,null,2));
