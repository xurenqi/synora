// Typed synthetic evidence only: no NLP, no production integration.
function certificate(q,rows,now){
 const scoped=rows.filter(r=>r.owner===q.owner&&r.subject===q.subject&&r.key===q.key&&r.valid&&r.role==="user"&&r.time<=now);
 if(q.intent!=="historical_recall"||!q.exactScope)return {kind:"unknown"};
 const eligible=scoped.filter(r=>q.asOf==null||r.time<=q.asOf);
 if(!eligible.length)return {kind:"missing"};
 const superseded=new Set(eligible.filter(r=>r.supersedes&&eligible.some(s=>s.id===r.supersedes&&s.time<r.time)).map(r=>r.supersedes));
 const active=eligible.filter(r=>!superseded.has(r.id));
 if(new Set(active.map(r=>r.value)).size!==1)return {kind:"conflict"};
 const r=active.sort((a,b)=>b.time-a.time)[0];
 if(!r.integrity||!r.budget)return {kind:"insufficient"};
 return {kind:r.visible?"visible":"historical",complete:true,conflict:false,exactScope:true,sourceValid:true,role:"user",novel:!r.visible,budgetOK:true,revalidated:true,id:r.id};
}
function route(legacy,c){if(legacy==="C")return "C";if(["visible","historical"].includes(c.kind))return "A";if(["missing","conflict","insufficient"].includes(c.kind))return "B";return legacy}
function experiment(){
 const q={owner:"o",subject:"self",key:"color",intent:"historical_recall",exactScope:true};
 const a={id:"1",owner:"o",subject:"self",key:"color",value:"blue",time:1,role:"user",valid:true,integrity:true,budget:true};
 const b={...a,id:"2",time:2,value:"red",supersedes:"1"};
 const cases=[
 ["original",[a],{},"historical"],["explicit correction",[a,b],{},"historical"],["historical as-of",[a,b],{asOf:1},"historical"],["unlinked contradiction",[a,{...b,supersedes:null}],{},"conflict"],["wrong owner",[{...a,owner:"other"}],{},"missing"],["wrong subject",[{...a,subject:"friend"}],{},"missing"],["assistant only",[{...a,role:"assistant"}],{},"missing"],["invalid source",[{...a,valid:false}],{},"missing"],["integrity failure",[{...a,integrity:false}],{},"insufficient"],["budget failure",[{...a,budget:false}],{},"insufficient"],["visible",[{...a,visible:true}],{},"visible"],["unknown scope",[a],{exactScope:false},"unknown"],["current external",[a],{intent:"current_fact"},"unknown"],["future source",[{...a,time:4}],{},"missing"],["duplicate agreement",[a,{...a,id:"3",time:2}],{},"historical"],["broken supersession",[a,{...b,supersedes:"missing"}],{},"conflict"]
 ];
 const details=cases.flatMap(([name,rows,over,expected])=>["A","B","C"].map(legacy=>{const c=certificate({...q,...over},rows,3);const actual=route(legacy,c);const expectedRoute=legacy==="C"?"C":expected==="unknown"?legacy:["visible","historical"].includes(expected)?"A":"B";return {name,legacy,kind:c.kind,expected,actual,expectedRoute,pass:c.kind===expected&&actual===expectedRoute}}));
 return {passed:details.filter(x=>x.pass).length,total:details.length,baseline:details.filter(x=>x.legacy!=="A").length,candidate:details.filter(x=>x.actual!=="A").length,details};
}
console.log(JSON.stringify(experiment(),null,2));
