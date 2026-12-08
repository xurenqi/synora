function runR6(){
 const high=30,batch=20,budget=24000;
 const nominal=n=>n<high?n:high-batch+(n-high)%batch;
 const block=(n,floor,step)=>n<floor?n:floor+(n-floor)%step;
 // Source-derived structural mirror of plan_context's default character measure,
 // contiguous suffix and batch rounding. Synthetic ASCII content avoids UTF-16 issues.
 const plan=(history,n,limit,step,required,ending)=>{
   const pairs=history.slice(Math.max(0,n-limit),n);let kept=0,units=required.reduce((s,m)=>s+m.length,0)+ending.reduce((s,m)=>s+m.length,0);
   if(units>budget)throw Error("required context exceeds budget");
   for(let j=pairs.length-1;j>=0;j--){const size=pairs[j].user.length+pairs[j].ai.length;if(units+size>budget)break;units+=size;kept++;}
   if(step>1&&kept<pairs.length){const dropped=pairs.length-kept,rounded=Math.ceil(dropped/step)*step,target=Math.max(Math.min(kept,5),pairs.length-rounded);kept=Math.min(kept,target);}
   const retained=kept?pairs.slice(-kept):[];
   const messages=[...required,...retained.flatMap(x=>[x.user,x.ai]),...ending];
   return {ids:retained.map(x=>x.id),messages,units:messages.reduce((s,m)=>s+m.length,0)};
 };
 const prefix=(a,b)=>{let c=0;for(let i=0;i<Math.min(a.length,b.length);i++){if(a[i]!==b[i])break;c+=b[i].length;}return c;};
 const policies={
  legacy:n=>[nominal(n),20],
  fixed5:n=>[Math.min(n,5),1],
  fixed10:n=>[Math.min(n,10),1],
  fixed20:n=>[Math.min(n,20),1],
  batch5_9:n=>[block(n,5,5),5],
  batch10_19:n=>[block(n,10,10),10],
 };
 const shapes=["short","mixed","long"],details=[],stats={},cuts={};
 const rnd=seed=>{let s=seed>>>0;return()=>{s=(Math.imul(s,1664525)+1013904223)>>>0;return s/4294967296;}};
 for(const [si,shape] of shapes.entries())for(let session=0;session<8;session++){
   const random=rnd(811+si*73+session);
   const rows=Array.from({length:120},(_,i)=>{
     const size=shape==="short"?100+Math.floor(random()*180):shape==="mixed"?100+Math.floor(random()*1100):600+Math.floor(random()*2000);
     return {id:i+1,user:`user-${i+1}:`+"u".repeat(Math.floor(size*.4)),ai:`ai-${i+1}:`+"a".repeat(Math.floor(size*.6))};
   });
   const required=["S".repeat(1500),"L".repeat(700)],prev={};
   const ages=[1,3,5,8,12,18,26,40];
   for(let n=1;n<120;n++){
     const type=n%10;
     const lags=type===0?[]:type===1?[Math.min(n,3),Math.min(n,18)]:[Math.min(n,ages[(n+session)%ages.length])];
     const need=[...new Set(lags.map(l=>n-l+1))];
     const ending=["history-end",`current-${n+1}:`+"q".repeat(85)];
     const expectedCut=n-nominal(n);
     const oldCut=n?((n-1)-nominal(n-1)):0;
     if(expectedCut>oldCut){const k=shape+":"+session;(cuts[k]??=[]).push({completed:n,cut:expectedCut});}
     for(const [name,policy] of Object.entries(policies)){
       const [limit,step]=policy(n);
       const p=plan(rows,n,limit,step,required,ending);
       const missing=need.filter(id=>!p.ids.includes(id));
       const key=shape+":"+name;
       const s=stats[key]??(stats[key]={n:0,chars:0,sharedPrefix:0,historyTurns:0,needs:0,visibleAll:0,oneRecallUpper:0,missingEvidence:0,cutMismatch:0,naiveCutMismatch:0,naiveEarly:0,transitions:0});
       s.n++;s.chars+=p.units;s.historyTurns+=p.ids.length;
       if(prev[name]){s.sharedPrefix+=prefix(prev[name],p.messages);s.transitions++;}
       prev[name]=p.messages;
       if(need.length){s.needs++;s.visibleAll+=Number(!missing.length);s.oneRecallUpper+=Number(missing.length<=1);s.missingEvidence+=missing.length;}
       // New candidate uses nominal cut independent of the selected visibility.
       const candidateCut=n-nominal(n),naiveCut=n-limit;
       s.cutMismatch+=Number(candidateCut!==expectedCut);
       s.naiveCutMismatch+=Number(naiveCut!==expectedCut);
       s.naiveEarly+=Number(naiveCut>expectedCut);
       details.push({shape,session,n,policy:name,need,visible:p.ids,units:p.units,expectedCut,candidateCut,naiveCut,missing});
     }
   }
 }
 const summary=Object.fromEntries(Object.entries(stats).map(([k,s])=>[k,{...s,avgChars:s.chars/s.n,avgTurns:s.historyTurns/s.n,visibleCoverage:s.visibleAll/s.needs,onePerfectRecallCeiling:s.oneRecallUpper/s.needs,prefixFraction:s.sharedPrefix/s.chars}]));
 // Validate implementation properties on actual generated results.
 const checks={
   no_cut_mismatch:details.every(x=>x.expectedCut===x.candidateCut),
   budget_respected:details.every(x=>x.units<=budget),
   visible_contiguous:details.every(x=>x.visible.every((id,i,a)=>!i||id===a[i-1]+1)),
   no_future_evidence:details.every(x=>x.visible.every(id=>id<=x.n)),
   legacy_cut_schedule:Object.values(cuts).every(a=>JSON.stringify(a.map(v=>v.completed))===JSON.stringify([30,50,70,90,110])),
 };
 return {description:"Synthetic structural context replay, no actual MA or model execution",checks,summary,cuts,details};
}
console.log(JSON.stringify(runR6(),null,2));
