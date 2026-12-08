// Research-only adapter for shapes read from ace.teaching_window, ma_observe.view and dispatch receipts.
// Inputs are synthetic; caller must establish owner, source version, causal snapshot and confirmed teacher receipt.
// No writes to production learning tables. Never treat projection as proof of reliance.
function buildReview(row, observation, dispatch){
 if(!row?.visible_context?.complete || !observation?.recorded || !dispatch || observation.turn!==row.turn) return {ref:row?.ref,status:"unknown"};
 const candidates=observation.candidates.filter(c=>typeof c.ref==="string"&&typeof c.quote==="string"&&c.offered===true).slice(0,3).map(c=>({ref:c.ref,role:c.role,quote:c.quote.slice(0,360),projected:c.projected===true}));
 const projected=observation.selection==="projected";
 if(projected&&(!candidates.some(c=>c.projected)||observation.generation!=="completed"))return {ref:row.ref,status:"unknown"};
 return {ref:row.ref,status:"reviewable",route:dispatch.route??null,selection:observation.selection,reason:observation.reason,candidates,projectionConfirmed:projected,source:"historical receipt; not proof of reliance"};
}
function proposals(review, feedback){
 if(review.status!=="reviewable"||feedback?.ref!==review.ref)return [];
 const result=[];
 if(feedback.ma&&["relevant","irrelevant"].includes(feedback.ma.label)&&review.candidates.some(c=>c.ref===feedback.ma.ref))result.push({module:"MA",ref:feedback.ma.ref,label:feedback.ma.label,mode:"shadow"});
 if(["A","B","C"].includes(feedback.route)&&feedback.route!==review.route)result.push({module:"ACE",label:feedback.route,mode:"shadow"});
 if(feedback.interpretation==="incorrect"&&review.projectionConfirmed)result.push({module:"DS",label:"review_interpretation",mode:"diagnostic"});
 return result;
}
function test(){
const r={ref:"1",turn:"t",visible_context:{complete:true}},o={turn:"t",recorded:true,candidates:[{ref:"s:user",role:"user",quote:"example",offered:true,projected:true}],selection:"projected",generation:"completed"},d={route:"B"};
const f={ref:"1",ma:{ref:"s:user",label:"relevant"},route:"A",interpretation:"incorrect"};
const cases=[
["complete",r,o,d,f,3],["missing snapshot",{...r,visible_context:{}},o,d,f,0],["missing observation",r,null,d,f,0],["wrong turn",r,{...o,turn:"other"},d,f,0],["missing dispatch",r,o,null,f,0],["projection unconfirmed",r,{...o,generation:"unknown"},d,f,0],["not offered",r,{...o,candidates:[{...o.candidates[0],offered:false}]},d,f,0],["unknown ref",r,o,d,{...f,ref:"2"},0],["forged candidate",r,o,d,{...f,ma:{ref:"x",label:"irrelevant"}},2],["unknown labels",r,o,d,{ref:"1",route:"D",ma:{ref:"s:user",label:"unknown"}},0],["same route",r,o,d,{ref:"1",route:"B"},0],["no projection",r,{...o,selection:"no_selection",candidates:[{...o.candidates[0],projected:false}]},d,f,2]];
const details=cases.map(([name,row,obs,dispatch,feedback,expected])=>{const review=buildReview(row,obs,dispatch),out=proposals(review,feedback);return {name,expected,actual:out.length,pass:expected===out.length}});
return {total:details.length,passed:details.filter(x=>x.pass).length,details};
}
console.log(JSON.stringify(test(),null,2));
