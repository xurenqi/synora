// MA T23: structured synthetic signal competition, no language parser.
function run(){
 const roles=4, vocab=12, seeds=20, n=1000;
 function rng(seed){let s=seed>>>0;return ()=>{s=(Math.imul(s,1664525)+1013904223)>>>0;return s/4294967296;};}
 const methods=["positive","global","scoped","hard"];
 const modes=["clean_contrast","irrelevant","partial_negation","corrupt_scope","absent"];
 const summary={};for(const mode of modes)summary[mode]=Object.fromEntries(methods.map(m=>[m,{correct:0,wrong:0,abstain:0,falseAccept:0,negativeReject:0}]));
 const equal=(a,b)=>a.every((v,i)=>v===b[i]);
 function evaluate(events,pos,neg,method){
  const values=events.map((e,i)=>{const p=pos.reduce((s,[r,v])=>s+(e[r]===v),0);
   const hits=neg.reduce((s,[r,v])=>s+(e[r]===v),0);
   const match=neg.length>0&&hits===neg.length;
   const score=method==="positive"?p:method==="global"?p-.75*hits:method==="scoped"?p-1.5*Number(match):match?-Infinity:p;
   return {i,score};}).sort((a,b)=>b.score-a.score);
  const a=values[0],b=values[1];return a.score>=2&&a.score-b.score>=.5?a.i:null;
 }
 for(let seed=1;seed<=seeds;seed++){const random=rng(seed*1009), ri=k=>Math.floor(random()*k), other=v=>(v+1+ri(vocab-1))%vocab;
  for(let t=0;t<n;t++){
   const target=Array.from({length:roles},()=>ri(vocab));const distractor=target.slice();
   const order=[0,1,2,3];for(let j=3;j>0;j--){const k=ri(j+1);[order[j],order[k]]=[order[k],order[j]];}
   const [a,b,c,d]=order;distractor[c]=other(target[c]);distractor[d]=other(target[d]);
   const pos=[[a,target[a]],[b,target[b]]];if(random()<.45)pos.push([d,target[d]]);
   const events=[target,distractor];while(events.length<32){const e=Array.from({length:roles},()=>ri(vocab));if(!events.some(x=>equal(x,e)))events.push(e);}
   // Permute storage order to prevent index advantages.
   for(let j=events.length-1;j>0;j--){const k=ri(j+1);[events[j],events[k]]=[events[k],events[j]];}
   const tid=events.indexOf(target);
   const queries={
     clean_contrast:{pos,neg:[[a,target[a]],[c,distractor[c]]],id:tid},
     irrelevant:{pos,neg:[[c,other(target[c])],[d,other(target[d])]],id:tid},
     partial_negation:{pos,neg:[[a,target[a]]],id:tid},
     corrupt_scope:{pos,neg:[[a,target[a]],[c,target[c]]],id:tid},
     absent:{pos:[[a,target[a]],[b,target[b]],[c,target[c]]],neg:[[a,target[a]],[c,target[c]]],id:null}
   };
   // All query conditions use the same event pool, not independent samples.
   for(const mode of modes){const q=queries[mode];for(const method of methods){const p=evaluate(events,q.pos,q.neg,method),o=summary[mode][method];if(q.id===null){if(p===null)o.negativeReject++;else o.falseAccept++;}else if(p===null)o.abstain++;else if(p===q.id)o.correct++;else o.wrong++;}}
   if(t===0){const original=JSON.stringify(events);for(const m of methods){if(evaluate(events,pos,[],m)!==evaluate(events,pos,[],"positive"))throw Error("empty negative invariant");}
    if(original!==JSON.stringify(events))throw Error("read mutated events");
    const reversed=events.slice().reverse();for(const m of methods){const q=queries.clean_contrast;const x=evaluate(events,q.pos,q.neg,m),y=evaluate(reversed,q.pos,q.neg,m);if(x===null?y!==null:reversed[y]!==events[x])throw Error("permutation invariant");}}
  }
 }
 for(const mode of modes)for(const m of methods){const o=summary[mode][m];if(Object.values(o).reduce((a,b)=>a+b,0)!==seeds*n)throw Error("metric conservation");}
 return {seeds,n,roles,vocab,summary};
}
console.log(JSON.stringify(run(),null,2));
