// T35 simulated feedback over frozen authored contexts, no real user feedback.
import {readFileSync} from 'node:fs';
import {createHash} from 'node:crypto';
function run(data,fixture){
 const gram=s=>{s=s.replace(/[^\p{L}\p{N}]/gu,"");return new Set(Array.from({length:Math.max(0,s.length-1)},(_,i)=>s.slice(i,i+2)));};
 const sim=(a,b)=>{let n=0;for(const v of a)if(b.has(v))n++;return n/Math.sqrt(Math.max(1,a.size*b.size));};
 const docs=data.rows.flatMap(([id,q,h])=>h.map((text,i)=>({id:id+":"+i,episode:id,g:gram(text)})));
 const train=data.rows.flatMap(([id,q,h,contexts])=>contexts.slice(0,3).map(([ctx,reward],i)=>({id,q:gram(q),ctx:gram(ctx),reward})));
 const test=data.rows.flatMap(([id,q,h,contexts])=>fixture.variants[id].map((ctx,i)=>({id,q:gram(q),ctx:gram(ctx),reward:i===3?[-1,-1,-1]:contexts[i][1],i})));
 const bases=["query","combined"],modes=["mean","conditioned","conditioned_abstain"];
 function evaluate(mode,logs,heldout=false){
 const o={useful:0,possible:0,irrelevant:0,unwanted:0,abstain:0,net:0,positiveAbstain:0,offEpisode:0};
 for(const c of test){
 const available=heldout?logs.filter(l=>l.episode!==c.id):logs;
 const rank=docs.map(d=>{const q=sim(c.q,d.g),context=sim(c.ctx,d.g);
 let total=0,w=0;for(const l of available){if(l.id!==d.id)continue;const weight=mode==="mean"?1:sim(c.ctx,l.ctx);w+=weight;total+=weight*(l.reward/2);}
 const gain=w?total/w:0; // bounded empirical reward estimate, no confidence calibration
 const score=mode==="query"?q:mode==="combined"?q+context:q+context+gain*w/(1+w);
 return {...d,q,context,gain,w,score};}).sort((a,b)=>b.score-a.score||b.q-a.q||a.id.localeCompare(b.id));
 const top=rank[0],picked=top.score>0&&!(mode==="conditioned_abstain"&&(top.w===0||top.gain<.5));
 const grade=!picked?0:c.i===3?-1:top.episode===c.id?c.reward[Number(top.id.split(":")[1])]:0;
 o.useful+=+(grade===2);o.possible+=+(grade===1);o.irrelevant+=+(picked&&grade===0);o.unwanted+=+(grade===-1);o.abstain+=+!picked;o.positiveAbstain+=+(!picked&&c.i<3);o.net+=grade;o.offEpisode+=+(picked&&top.episode!==c.id);
 }
 if(o.useful+o.possible+o.irrelevant+o.unwanted+o.abstain!==48)throw Error("counts");return o;
 }
 const base=Object.fromEntries(bases.map(m=>[m,evaluate(m,[])]));
 const results={};
 for(const budget of [1,3]){
 const n=budget===1?100:1;const stats={};
 for(let seed=1;seed<=n;seed++){let state=seed;const rand=()=>{state=(Math.imul(state,1664525)+1013904223)>>>0;return state/4294967296;};
 const logs=train.flatMap(c=>{const ids=[0,1,2];for(let i=2;i>0;i--){const j=Math.floor(rand()*(i+1));[ids[i],ids[j]]=[ids[j],ids[i]];}return ids.slice(0,budget).map(i=>({id:c.id+":"+i,episode:c.id,ctx:c.ctx,reward:c.reward[i]}));});
 if(logs.length!==36*budget)throw Error("feedback budget");
 for(const m of modes){const v=evaluate(m,logs);const s=stats[m]??=Object.fromEntries(Object.keys(v).map(k=>[k,0]));for(const k in v)s[k]+=v[k]/n;}
 }
 results[budget]={seeds:n,feedbackPerRun:36*budget,stats};
 }
 const full=train.flatMap(c=>[0,1,2].map(i=>({id:c.id+":"+i,episode:c.id,ctx:c.ctx,reward:c.reward[i]})));
 // Cold-start exclusion: per-record feedback unavailable for target episode; other-episode logs may still influence distractors.
 const cold=Object.fromEntries(modes.map(m=>[m,evaluate(m,full,true)]));
 return {documents:docs.length,train:train.length,test:test.length,base,results,cold};
}
function load(p,sha){const b=readFileSync(p);if(createHash('sha1').update('blob '+b.length+'\0').update(b).digest('hex')!==sha)throw Error('fixture mismatch');return JSON.parse(b);}
console.log(JSON.stringify(run(load(process.argv[2],'8271c8f3da781780d5d413bb69c14dcde90bcba2'),load(process.argv[3],'53ae460a806654d664c722ac29a1fe2eabde3d8a')),null,2));
