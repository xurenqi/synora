// T33 re-score already recorded Codex results, no rerun or model weights.
import {readFileSync} from 'node:fs';
import {createHash} from 'node:crypto';
function run(annotation,dialogue,semantic){
 const labels=annotation.cases,rankings={...dialogue.rankings,bge:Object.fromEntries(semantic.cases.map(x=>[x.case,x.top3.map(y=>y.ref)]))};
 if(dialogue.sha256!==semantic.dialogue_challenge_protocol_sha256)throw Error("protocol mismatch");
 const keys=Object.keys(labels),strictN=keys.filter(k=>labels[k].strict.length).length,lenientN=keys.filter(k=>labels[k].strict.length+labels[k].possible.length).length;
 function metric(ranks,k){
  let strictHit=0,lenientHit=0,strict=0,possible=0,repeat=0,other=0,returned=0,emptyValue=0,strictNoValue=0;
  for(const id of keys){const l=labels[id],top=ranks[id].slice(0,k);
   if(new Set(top).size!==top.length)throw Error("duplicate");
   strictHit+=+top.some(x=>l.strict.includes(x));lenientHit+=+top.some(x=>l.strict.includes(x)||l.possible.includes(x));emptyValue+=+(!l.strict.length&&!l.possible.length&&top.length>0);strictNoValue+=+(!l.strict.length&&top.length>0);
   for(const x of top){returned++;if(l.strict.includes(x))strict++;else if(l.possible.includes(x))possible++;else if(l.repeat.includes(x))repeat++;else other++;}
  }
  if(strict+possible+repeat+other!==returned)throw Error("count");
  return {strictHit,lenientHit,strict,possible,repeat,other,returned,emptyValue,strictNoValue};
 }
 const out=Object.fromEntries(Object.entries(rankings).map(([m,r])=>[m,{top1:metric(r,1),top3:metric(r,3)}]));
 const union=Object.fromEntries(keys.map(k=>[k,[...new Set([...rankings.predictive[k],...rankings.bge[k]])]]));
 const complement=keys.map(id=>({id,predictive:rankings.predictive[id].filter(r=>labels[id].strict.includes(r)),bge:rankings.bge[id].filter(r=>labels[id].strict.includes(r))}));
 return {strictN,lenientN,out,union:metric(union,6),complement};
}
function load(p,expected){const b=readFileSync(p);if(createHash('sha1').update('blob '+b.length+'\0').update(b).digest('hex')!==expected)throw Error('fixture mismatch: '+p);return JSON.parse(b);}
console.log(JSON.stringify(run(load(process.argv[2],'32bcd84106dc8f016ae9a29710bd58ceba69758e'),load(process.argv[3],'d90a1a7c901215e46fd4eb1a05561ff3204a0ae3'),load(process.argv[4],'33b195f7fe10b2f87a3b3e086f53ac771d01fa14')),null,2));
