// T34 paired context value. No model or production ACE.
import {readFileSync} from 'node:fs';
import {createHash} from 'node:crypto';
function run(data){
 const rows=data.rows,docs=rows.flatMap(([id,q,history])=>history.map((text,i)=>({id:id+":"+i,text})));
 const gram=s=>{s=s.replace(/[^\p{L}\p{N}]/gu,"");return new Set(Array.from({length:Math.max(0,s.length-1)},(_,i)=>s.slice(i,i+2)));};
 const sim=(a,b)=>{let n=0;for(const v of a)if(b.has(v))n++;return n/Math.sqrt(Math.max(1,a.size*b.size));};
 const grams=docs.map(d=>gram(d.text));
 const cases=rows.flatMap(([id,q,h,contexts])=>contexts.map(([ctx,g],i)=>({id,idx:i,q,ctx,gold:Object.fromEntries(g.map((v,j)=>[id+":"+j,v]))})));
 const modes=["none","query","context","combined","rerank6","combined_optout","rerank6_optout"];
 const out={};
 for(const mode of modes){
 let correct=0,partial=0,wrong=0,unwanted=0,abstain=0,negativeAbstain=0,net=0,transfers=0,offEpisode=0,byEpisode={};
 const detail=[];
 for(const c of cases){
 const q=gram(c.q),ctx=gram(c.ctx);
 const ranked=docs.map((d,i)=>({...d,q:sim(q,grams[i]),c:sim(ctx,grams[i])})).sort((a,b)=>b.q-a.q||a.id.localeCompare(b.id));
 // Explicit wording only, authored corpus; not a natural intent classifier.
 const stop=/先别提|不用回忆|不用找历史|别转移话题|不用展开历史|不要调用历史|不需要联想|不用额外联想|不要展开历史|不用历史|不需要回忆|先不谈以前/.test(c.ctx);
 let pick=null;
 if(mode!=="none"&&!(mode.endsWith("_optout")&&stop)){
 let pool=mode.startsWith("rerank6")?ranked.slice(0,6):ranked.slice();
 const f=mode==="query"?d=>d.q:mode==="context"?d=>d.c:d=>d.q+d.c;
 pool.sort((a,b)=>f(b)-f(a)||b.q-a.q||a.id.localeCompare(b.id));
 if(f(pool[0])>0)pick=pool[0];
 }
 const neg=c.idx===3;
 const grade=pick?(neg?-1:(c.gold[pick.id]??0)):0;
 correct+=+(grade===2);partial+=+(grade===1);wrong+=+(!!pick&&grade===0);unwanted+=+(grade===-1);
 abstain+=+(!pick);negativeAbstain+=+(neg&&!pick);offEpisode+=+(!!pick&&!pick.id.startsWith(c.id+":"));transfers+=+!!pick;net+=grade;
 (byEpisode[c.id]??=[]).push({idx:c.idx,pick:pick?.id??null,grade});
 detail.push({episode:c.id,context:c.idx,pick:pick?.id??null,grade});
 }
 const perfectSwitch=Object.values(byEpisode).filter(d=>d.slice(0,3).every(r=>r.grade===2)).length;
 const changed=Object.values(byEpisode).filter(d=>new Set(d.slice(0,3).map(r=>r.pick)).size>1).length;
 if(correct+partial+wrong+unwanted+abstain!==cases.length)throw Error("count");
 out[mode]={correct,partial,wrong,unwanted,abstain,negativeAbstain,net,transfers,offEpisode,perfectSwitch,changed,detail};
 }
 if(out.query.perfectSwitch!==0||out.query.changed!==0||out.none.abstain!==48||docs.length!==36)throw Error("invariant");
 return {documents:docs.length,cases:cases.length,out};
}
const b=readFileSync(process.argv[2]);if(createHash('sha1').update('blob '+b.length+'\0').update(b).digest('hex')!=='8271c8f3da781780d5d413bb69c14dcde90bcba2')throw Error('fixture mismatch');
console.log(JSON.stringify(run(JSON.parse(b.toString('utf8'))),null,2));
