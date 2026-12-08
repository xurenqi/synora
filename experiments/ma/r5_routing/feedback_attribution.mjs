// Synthetic oracle/noisy teacher simulation; not a measured model or production policy.
function experiment(){
 const modules=["MA","ACE","DS"];
 const cases=[
 ["retrieval_miss",["MA"],["MA"],true],
 ["wrong_retrieval",["MA"],["MA"],true],
 ["bad_route",["ACE"],["ACE"],true],
 ["misread_correct_evidence",["DS"],["DS"],true],
 ["retrieval_and_route",["MA","ACE"],["MA","ACE"],true],
 ["unknown_cause",["DS"],[],false],
 ["future_evidence",["MA"],["MA"],false],
 ["incomplete_snapshot",["ACE"],["ACE"],false],
 ["correct_answer",[],[],true]
 ];
 const details=cases.map(([name,truth,observed,valid])=>{
 const naive=truth.length?["MA","ACE"]:[];const gated=valid?observed:[];
 const score=p=>({wrong:p.filter(m=>!truth.includes(m)).length,miss:truth.filter(m=>!p.includes(m)).length});
 return {name,truth,naive,gated,naiveScore:score(naive),gatedScore:score(gated)}});
 // Synthetic noisy teacher stress: deterministic PRNG, held-out fixture classes not claimed.
 let seed=42;const rand=()=>((seed=(Math.imul(seed,1664525)+1013904223)>>>0)/4294967296);
 const stress=[];
 for(const noise of [0,.15,.35]){
 let naiveWrong=0,gatedWrong=0,gatedMiss=0,naiveMiss=0,abstain=0;
 for(let i=0;i<12000;i++){
 const truth=[modules[Math.floor(rand()*3)]];
 const valid=rand()>.2;const observed=rand()<noise?modules[(modules.indexOf(truth[0])+1+Math.floor(rand()*2))%3]:truth[0];
 const naive=["MA","ACE"],gated=valid?[observed]:[];
 naiveWrong+=naive.filter(m=>!truth.includes(m)).length;gatedWrong+=gated.filter(m=>!truth.includes(m)).length;
 naiveMiss+=truth.filter(m=>!naive.includes(m)).length;gatedMiss+=truth.filter(m=>!gated.includes(m)).length;abstain+=Number(!valid);
 }
 stress.push({noise,n:12000,naiveWrong,gatedWrong,naiveMiss,gatedMiss,abstain});
 }
 return {details,stress};
}
console.log(JSON.stringify(experiment(),null,2));
