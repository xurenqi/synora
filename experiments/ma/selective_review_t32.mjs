// T32 OCNLI CC BY-NC 2.0 research only; no dataset or weights redistributed.
import {readFileSync} from 'node:fs';
import {createHash} from 'node:crypto';
function run(raw){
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
 const pair=fit("pair"),hyp=fit("hypothesis"),argmax=p=>p.indexOf(Math.max(...p)),entropy=p=>-p.reduce((s,v)=>s+v*Math.log(Math.max(v,1e-12)),0)/Math.log(3);
 function item(r,i){const p=pair(r.sentence1,r.sentence2),h=hyp(r.sentence1,r.sentence2),a=argmax(p),b=argmax(h),A=grams(r.sentence1),B=grams(r.sentence2);let common=0;for(const x of B)if(A.has(x))common++;
 const conf=1-Math.max(...p),dis=p.reduce((s,v,j)=>s+Math.abs(v-h[j]),0)/2,margin=1-(p.slice().sort((x,y)=>y-x)[0]-p.slice().sort((x,y)=>y-x)[1]);
 return {i,error:+(a!==labels.indexOf(r.label)),conf,dis,margin,entropy:entropy(p),x:[1,conf,entropy(p),dis,+(a!==b),common/Math.max(1,B.size),Math.min(3,A.size/Math.max(1,B.size))/3,...p,...h]};}
 const calibration=buckets[1].map(item),test=buckets[2].map(item),w=Array(calibration[0].x.length).fill(0),sig=z=>1/(1+Math.exp(-z));
 const score=(x)=>sig(x.reduce((a,v,i)=>a+v*w[i],0));
 for(let e=0;e<200;e++){const grad=w.map(()=>0);for(const r of calibration){const d=score(r.x)-r.error;for(let j=0;j<w.length;j++)grad[j]+=d*r.x[j];}for(let j=0;j<w.length;j++)w[j]-=.2*(grad[j]/calibration.length+(j?0.01*w[j]:0));}
 const errors=test.reduce((a,r)=>a+r.error,0),methods={confidence:r=>r.conf,margin:r=>r.margin,entropy:r=>r.entropy,disagreement:r=>r.dis,learned:r=>score(r.x)};
 const out={};
 for(const [name,f] of Object.entries(methods)){const ranked=test.slice().sort((a,b)=>f(b)-f(a)||a.i-b.i);out[name]=[.1,.25,.5].map(rate=>{const budget=Math.round(rate*test.length),caught=ranked.slice(0,budget).reduce((s,r)=>s+r.error,0);return {budget,caught,randomExpected:budget*errors/test.length,remainingErrorRate:(errors-caught)/(test.length-budget),capture:caught/errors};});}
 if(test.length!==564||errors!==269)throw Error("T29 baseline anchor");
 return {split:buckets.map(b=>b.length),errors,out};
}
const b=readFileSync(process.argv[2]);if(createHash('sha1').update('blob '+b.length+'\0').update(b).digest('hex')!=='562b7c18c7ec7cdca0650df37bcd88e07bb2ee2b')throw Error('dataset mismatch');
console.log(JSON.stringify(run(b.toString('utf8')),null,2));
