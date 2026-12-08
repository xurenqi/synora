function decide(x){
 // Experimental adapter over an already validated legacy dispatch.
 // Evidence certificate is an input contract, NOT a certificate generator.
 const result=(route,reason,attach=false)=>({route,reason,attach,offer:false});
 const legacy=x.legacy;
 const keep=(reason,offer=false,attach=false)=>({route:legacy,reason,attach,offer});
 if(x.command||x.mode!=="auto"||!x.consume||x.isolated||!["A","B","C"].includes(legacy))return keep("unchanged");
 if(x.webConsent||x.needsExternal||x.reviewRequired||legacy==="C")return keep("preserve_external_or_review",!!x.offer&&x.cognitionAvailable&&["B","C"].includes(legacy));
 if(x.intent!=="historical_recall")return keep("not_bounded_recall",!!x.offer&&x.cognitionAvailable&&legacy==="B");
 const c=x.certificate??{};
 const visible=c.kind==="visible"&&c.complete===true&&c.conflict===false&&c.exactScope===true;
 const novel=c.kind==="historical"&&c.complete===true&&c.conflict===false&&c.exactScope===true&&c.sourceValid===true&&c.role==="user"&&c.novel===true&&c.budgetOK===true&&c.revalidated===true;
 // "complete" is independent evidence coverage, not score or source integrity.
 if((visible||novel)&&x.directViable&&["A","B"].includes(legacy))return result("A",visible?"visible_sufficient":"bounded_historical_evidence",novel);
 if(legacy==="A"&&x.cognitionAvailable&&x.preflightViable&&["missing","conflict","insufficient"].includes(c.kind))return {route:"B",reason:"unresolved_recall",attach:false,offer:!!x.offer};
 return keep("unresolved_or_unknown",!!x.offer&&x.cognitionAvailable&&legacy==="B");
}
function test(){
 const base={legacy:"B",mode:"auto",consume:true,isolated:false,command:false,webConsent:false,needsExternal:false,reviewRequired:false,intent:"historical_recall",directViable:true,preflightViable:true,cognitionAvailable:true,offer:true,certificate:{kind:"historical",complete:true,conflict:false,exactScope:true,sourceValid:true,role:"user",novel:true,budgetOK:true,revalidated:true}};
 const make=(name,over,route,attach=false)=>({name,input:{...base,...over},expected:{route,attach}});
 const cert=(over)=>({...base.certificate,...over});
 const cases=[
 make("explicit past user quote",{ }, "A",true),
 make("visible evidence",{certificate:{kind:"visible",complete:true,conflict:false,exactScope:true}}, "A"),
 make("already A with evidence",{legacy:"A"},"A",true),
 make("already A visible",{legacy:"A",certificate:{kind:"visible",complete:true,conflict:false,exactScope:true}},"A"),
 make("source changed",{certificate:cert({sourceValid:false})},"B"),
 make("stale after planning",{certificate:cert({revalidated:false})},"B"),
 make("assistant statement not user evidence",{certificate:cert({role:"ai"})},"B"),
 make("ambiguous scope",{certificate:cert({exactScope:false})},"B"),
 make("contradictory history",{certificate:cert({conflict:true})},"B"),
 make("duplicate visible excerpt",{certificate:cert({novel:false})},"B"),
 make("context overflow",{certificate:cert({budgetOK:false})},"B"),
 make("source alone not sufficient",{certificate:cert({complete:false})},"B"),
 make("explicit recall absent",{legacy:"A",certificate:{kind:"missing"}},"B"),
 make("explicit recall conflicting",{legacy:"A",certificate:{kind:"conflict"}},"B"),
 make("explicit recall insufficient",{legacy:"A",certificate:{kind:"insufficient"}},"B"),
 make("unknown is not missing",{legacy:"A",certificate:{kind:"unknown"}},"A"),
 make("no cognition available",{legacy:"A",cognitionAvailable:false,certificate:{kind:"missing"}},"A"),
 make("no B route",{legacy:"A",preflightViable:false,certificate:{kind:"missing"}},"A"),
 make("no direct route",{directViable:false},"B"),
 make("explicit web consent",{webConsent:true},"B"),
 make("external need",{needsExternal:true},"B"),
 make("C independent review",{legacy:"C"},"C"),
 make("review required",{reviewRequired:true},"B"),
 make("manual mode",{mode:"manual"},"B"),
 make("shadow mode",{mode:"shadow"},"B"),
 make("MA disabled",{consume:false},"B"),
 make("blocked input",{isolated:true},"B"),
 make("direct tool",{command:true,legacy:"D"},"D"),
 make("custom route",{legacy:"X"},"X"),
 make("current fact is not historical quote",{intent:"current_fact"},"B"),
 make("ordinary conversation",{legacy:"A",intent:"ordinary",certificate:{kind:"unknown"}},"A"),
 make("unknown evidence stays B",{certificate:null},"B"),
 ];
 const details=cases.map(c=>({...c,actual:decide(c.input)})).map(c=>({...c,pass:c.actual.route===c.expected.route&&c.actual.attach===c.expected.attach}));
 // Expose tradeoff rather than claim that route reductions are quality gains.
 const oldCalls=details.reduce((s,c)=>s+Number(["B","C"].includes(c.input.legacy)),0);
 const newCalls=details.reduce((s,c)=>s+Number(["B","C"].includes(c.actual.route)),0);
 return {tests:details.length,passed:details.filter(c=>c.pass).length,failed:details.filter(c=>!c.pass).length,nominal_cognition_calls:{baseline:oldCalls,candidate:newCalls,scope:"fixture counts only; ignores fallback, maintenance and extra tools"},details};
}
const results=test();console.log(JSON.stringify(results,null,2));if(results.failed)process.exitCode=1;
