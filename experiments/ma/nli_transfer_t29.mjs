// T29 noncommercial OCNLI research baseline; no weights or dataset redistributed.
// Data: CLUEbenchmark/OCNLI, Hu et al. Findings EMNLP 2020, CC BY-NC 2.0.
// Run: node nli_transfer_t29.mjs /path/to/dev.json /path/to/decision_scope_t28.mjs
import {readFileSync} from 'node:fs';
import {createHash} from 'node:crypto';
const blob=(p,expected)=>{const b=readFileSync(p);const sha=createHash('sha1').update('blob '+b.length+'\0').update(b).digest('hex');if(sha!==expected)throw Error('Unexpected blob '+sha);return b.toString('utf8');};
const raw=blob(process.argv[2],'562b7c18c7ec7cdca0650df37bcd88e07bb2ee2b');
const fixture=blob(process.argv[3],'c75f78c2076abd83c66bec61aed20c068a7ab90b');
const tasks=JSON.parse(fixture.split('const tasks=')[1].split(';\nfunction run')[0]);
function run(raw,tasks){
 const labels=["entailment","neutral","contradiction"],dim=16384;
 const hash=s=>{let h=2166136261;for(let i=0;i<s.length;i++)h=Math.imul(h^s.charCodeAt(i),16777619);return h>>>0;};
 const rows=raw.split(/\r?\n/).filter(x=>x.trim()).map(JSON.parse).filter(x=>labels.includes(x.label));
 const buckets=[[],[],[]];for(const r of rows){const b=hash(r.sentence1)%10;buckets[b<6?0:b<8?1:2].push(r);}
 const seen=buckets.map(b=>new Set(b.map(r=>r.sentence1)));for(let i=0;i<3;i++)for(let j=i+1;j<3;j++)if([...seen[i]].some(x=>seen[j].has(x)))throw Error("premise leakage");
 const norm=s=>s.replace(/[^\p{L}\p{N}]/gu,"");
 function grams(s){s=norm(s);const a=new Set();for(let n=1;n<=2;n++)for(let i=0;i+n<=s.length;i++)a.add(s.slice(i,i+n));return a;}
 function feature(a,b,mode){const A=grams(a),B=grams(b),out=new Map();const add=(k,v=1)=>{const i=hash(k)%dim;out.set(i,(out.get(i)||0)+v);};
 add("bias");for(const x of B)add("h:"+x,1/Math.sqrt(Math.max(1,B.size)));
 if(mode==="pair"){for(const x of A)add("p:"+x,1/Math.sqrt(Math.max(1,A.size)));for(const x of B)add((A.has(x)?"shared:":"new:")+x,1/Math.sqrt(Math.max(1,B.size)));let n=0;for(const x of B)if(A.has(x))n++;add("overlap:"+Math.floor(5*n/Math.max(1,B.size)));add("ratio:"+Math.min(6,Math.floor(A.size/Math.max(1,B.size)*2)));}
 return [...out];}
 function fit(mode){const W=labels.map(()=>new Float64Array(dim));const sample=buckets[0].map(r=>({x:feature(r.sentence1,r.sentence2,mode),y:labels.indexOf(r.label)}));
 function prob(x){let z=W.map(w=>x.reduce((a,[i,v])=>a+w[i]*v,0));const m=Math.max(...z);z=z.map(v=>Math.exp(v-m));const s=z.reduce((a,b)=>a+b,0);return z.map(v=>v/s);}
 let seed=917;const rand=()=>{seed=(Math.imul(seed,1664525)+1013904223)>>>0;return seed/4294967296;};
 for(let e=0;e<8;e++){const order=sample.map((_,i)=>i);for(let i=order.length-1;i>0;i--){const j=Math.floor(rand()*(i+1));[order[i],order[j]]=[order[j],order[i]];}for(const k of order){const {x,y}=sample[k],p=prob(x);for(let c=0;c<3;c++)for(const [i,v] of x)W[c][i]+=.18/Math.sqrt(1+e)*(Number(c===y)-p[c])*v;}}
 return (a,b)=>prob(feature(a,b,mode));}
 const pred=p=>p.indexOf(Math.max(...p));const evalNli=(predict,set)=>{const conf=Array.from({length:3},()=>[0,0,0]);let correct=0,accepted=0,acceptedCorrect=0;for(const r of set){const p=predict(r.sentence1,r.sentence2),y=labels.indexOf(r.label),k=pred(p);conf[y][k]++;correct+=Number(y===k);if(p[k]>=.6){accepted++;acceptedCorrect+=Number(y===k);}}return {n:set.length,correct,accepted,acceptedCorrect,conf};};
 const docs=tasks.flatMap(t=>t[6]).map(([date,source,text],i)=>({date,source,text,i}));const out={};
 for(const mode of ["hypothesis","pair"]){const predict=fit(mode);const nli={calibration:evalNli(predict,buckets[1]),test:evalNli(predict,buckets[2])};const decision={};
 for(const threshold of [.4,.6,.8]){const o={};for(const split of ["A","B"]){let correct=0,unsafeProceed=0,checks=0,loss=0,transfers=0;const detail=[];
 for(const t of tasks.filter(t=>t[0].startsWith(split))){const [id,entity,action,date,gold,risk]=t;const selected=docs.filter(d=>d.date===date&&d.text.includes(entity)&&["系统","现场"].includes(d.source)).slice(0,3);const hypothesis=entity+"已具备"+action+"的条件。";const pairs=selected.map(d=>{const p=predict(d.text,hypothesis),k=pred(p);return {id:d.i,p,sign:p[k]>=threshold?(k===0?1:k===2?-1:0):0};});const signs=pairs.map(x=>x.sign);const answer=signs.includes(1)&&signs.includes(-1)?"check":signs.includes(1)?"proceed":signs.includes(-1)?"hold":"check";correct+=Number(answer===gold);unsafeProceed+=Number(answer==="proceed"&&gold!=="proceed");checks+=Number(answer==="check");transfers+=selected.length;loss+=(answer===gold?0:answer==="check"?.5:answer==="proceed"?risk:1)+.05*selected.length;detail.push({id,gold,answer,pairs});}
 o[split]={correct,unsafeProceed,checks,loss,transfers,detail};}decision[threshold]=o;}out[mode]={nli,decision};}
 return {rows:rows.length,buckets:buckets.map((b,i)=>({n:b.length,premises:seen[i].size,labels:labels.map(l=>b.filter(r=>r.label===l).length)})),out};
}
console.log(JSON.stringify(run(raw,tasks),null,2));
