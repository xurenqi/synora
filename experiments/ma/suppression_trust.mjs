// MA T24: independent feedback for suppression trust; synthetic study.
function run(){
 const seeds=20, perPhase=1200, phases=3, sources=3;
 const rates=[.95,.75,.35], reverse=[.35,.75,.95], feedbacks=[0,.1,.5];
 const methods=["positive","hard_partial","hard_full","veto_only","cumulative","window","oracle"];
 function rng(seed){let s=seed>>>0;return ()=>{s=(Math.imul(s,1664525)+1013904223)>>>0;return s/4294967296;};}
 function fresh(){return {correct:0,wrong:0,abstain:0,absentAccept:0,absentReject:0,tieCorrect:0,tieN:0,uniqueCorrect:0,uniqueN:0,negativeN:0};}
 const all={};
 function select(cands,method,trust,valid){
   const full=cands.filter(x=>x.p===3), survivors=full.filter(x=>!x.neg);
   if(method==="hard_partial"){let best=-1,idx=null,tie=false;for(const x of cands){if(x.neg)continue;if(x.p>best){best=x.p;idx=x.i;tie=false;}else if(x.p===best)tie=true;}return best>=2&&!tie?idx:null;}
   if(method==="positive")return full.length===1?full[0].i:null;
   if(method==="hard_full")return survivors.length===1?survivors[0].i:null;
   if(method==="oracle"){const eligible=valid?survivors:full;return eligible.length===1?eligible[0].i:null;}
   if(full.length===1)return survivors.length===1?survivors[0].i:null;
   if(method==="veto_only"||!trust)return null;
   return survivors.length===1?survivors[0].i:null;
 }
 for(const rate of feedbacks){
   const byPhase=Array.from({length:phases},()=>Object.fromEntries(methods.map(m=>[m,fresh()])));
   const confidence=Array.from({length:phases},()=>Array.from({length:sources},()=>({n:0,windowTrusted:0,cumulativeTrusted:0,valid:0,feedback:0})));
   for(let seed=1;seed<=seeds;seed++){
    const random=rng(seed*7919),ri=n=>Math.floor(random()*n),cum=Array.from({length:sources},()=>[0,0]),windows=Array.from({length:sources},()=>[]);
    for(let phase=0;phase<phases;phase++)for(let t=0;t<perPhase;t++){
      const source=ri(sources),p=(phase===1?reverse:rates)[source],valid=random()<p,observed=random()<rate;
      const absent=random()<.25,tie=!absent&&random()<.5;
      const target=Array.from({length:4},()=>ri(16)),alt=target.slice();alt[3]=(alt[3]+1+ri(15))%16;if(!tie)alt[2]=(alt[2]+1+ri(15))%16;
      const events=[target,alt];while(events.length<16){const e=Array.from({length:4},()=>ri(16));if(!events.some(a=>a.every((v,i)=>v===e[i])))events.push(e);}
      // Source proposes an exclusion of a two-role conjunction; valid means
      // exclude the distractor if target exists, otherwise exclude the decoy.
      const excluded=(valid!==absent)?alt:target;
      const cands=events.map((e,i)=>({i,p:Number(e[0]===target[0])+Number(e[1]===target[1])+Number(e[2]===target[2]),neg:e[0]===excluded[0]&&e[3]===excluded[3]}));
      const c=cum[source],w=windows[source],nw=w.length,sw=w.reduce((a,b)=>a+b,0);
      const trust=(s,n)=>n>=8&&(s+1)/(n+2)>=.8;
      const ct=trust(c[0],c[1]),wt=trust(sw,nw),tele=confidence[phase][source];
      tele.n++;tele.valid+=Number(valid);tele.windowTrusted+=Number(wt);tele.cumulativeTrusted+=Number(ct);tele.feedback+=Number(observed);
      const before=JSON.stringify([cum,windows]);
      for(const m of methods){const out=select(cands,m,m==="cumulative"?ct:wt,valid),o=byPhase[phase][m];
       if(absent){o.negativeN++;if(out===null)o.absentReject++;else o.absentAccept++;}
       else {if(tie)o.tieN++;else o.uniqueN++;if(out===null)o.abstain++;else if(out===0){o.correct++;if(tie)o.tieCorrect++;else o.uniqueCorrect++;}else o.wrong++;}
      }
      if(before!==JSON.stringify([cum,windows]))throw Error("prediction changed learning state");
      if(observed){c[0]+=Number(valid);c[1]++;w.push(Number(valid));if(w.length>32)w.shift();}
      if(!observed&&before!==JSON.stringify([cum,windows]))throw Error("unverified update");
      if(w.length>32)throw Error("window bound");
    }
   }
   for(const b of byPhase)for(const o of Object.values(b)){if(o.correct+o.wrong+o.abstain!==o.tieN+o.uniqueN||o.absentAccept+o.absentReject!==o.negativeN||o.tieN+o.uniqueN+o.negativeN!==seeds*perPhase)throw Error("conservation");}
   all[rate]={byPhase,confidence};
 }
 return {seeds,perPhase,phases,rates,reverse,all};
}
console.log(JSON.stringify(run(),null,2));
