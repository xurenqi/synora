// LoCoMo CC BY-NC 4.0, research only; no corpus redistributed.
// Gold-seed diagnostic, not end-to-end retrieval or learned graph.
import {readFileSync} from 'node:fs';
import {createHash} from 'node:crypto';
function run(raw){
 const corpus=JSON.parse(raw),methods=["cosine","rare","novelRare"],ks=[1,3,10],out={},stats={questions:0,pairs:0,withSharedRare:0,withNovelRare:0,top5Any:0,top5All:0,top5AndOracleBridgeAll:0,top5AndRemoteAll:0},per=[];
 const tok=s=>String(s??"").normalize("NFKC").toLowerCase().match(/[\p{L}\p{N}]+/gu)??[];
 const blank=()=>({pairs:0,hits:0,rr:0});
 for(const m of methods)out[m]=Object.fromEntries(ks.map(k=>[k,blank()]));
 for(const item of corpus){
 const c=item.conversation,docs=[],sessions=Object.keys(c).filter(k=>/^session_\d+$/.test(k)).sort((a,b)=>+a.slice(8)-+b.slice(8));
 for(let s=0;s<sessions.length;s++)for(const r of c[sessions[s]]){if(!r.dia_id)continue;const words=tok(r.text),tf=new Map();for(const t of words)tf.set(t,(tf.get(t)||0)+1);docs.push({id:r.dia_id,s,tf,len:words.length});}
 const N=docs.length,ids=new Map(docs.map((d,i)=>[d.id,i])),df=new Map();for(const d of docs)for(const t of d.tf.keys())df.set(t,(df.get(t)||0)+1);
 const idf=t=>Math.log(1+(N-(df.get(t)||0)+.5)/((df.get(t)||0)+.5)),rare=t=>t.length>=4&&df.get(t)<=Math.max(2,N*.02);
 const vec=docs.map(d=>{const v=new Map();let norm=0;for(const [t,f] of d.tf){const w=(1+Math.log(f))*idf(t);v.set(t,w);norm+=w*w;}norm=Math.sqrt(norm)||1;for(const [t,w] of v)v.set(t,w/norm);return v;});
 const avg=docs.reduce((s,d)=>s+d.len,0)/N,p={id:item.sample_id,questions:0,pairs:0,shared:0,novel:0};
 function rank(i,query,method){
 const scores=[];for(let j=0;j<N;j++){if(docs[i].s===docs[j].s)continue;let s=0;for(const [t,w] of vec[i])if(vec[j].has(t)){if(method==="cosine")s+=w*vec[j].get(t);else if(rare(t)&&(method!=="novelRare"||!query.has(t)))s+=idf(t);}
 if(s>0)scores.push([j,s]);}return scores.sort((a,b)=>b[1]-a[1]||a[0]-b[0]).map(x=>x[0]);}
 for(const q of item.qa){if(q.category===5||!q.evidence?.length)continue;const gold=[...new Set(q.evidence.map(x=>ids.get(x)))];if(gold.includes(undefined)||new Set(gold.map(i=>docs[i].s)).size<2)continue;
 stats.questions++;p.questions++;const query=new Set(tok(q.question));
 // Separate gold-seed diagnostic from actual query retrieval. No speaker tokens in this diagnostic.
 const direct=docs.map((d,i)=>[i,[...query].reduce((s,t)=>{const f=d.tf.get(t)||0;return s+idf(t)*2.2*f/(f+1.2*(.25+.75*d.len/Math.max(1,avg)));},0)]).sort((a,b)=>b[1]-a[1]||a[0]-b[0]).slice(0,5).map(x=>x[0]);
 stats.top5Any+=+gold.some(i=>direct.includes(i));stats.top5All+=+gold.every(i=>direct.includes(i));
 const goldSeed=direct.filter(i=>gold.includes(i)),oraclePool=new Set([...direct,...goldSeed.flatMap(i=>rank(i,query,"novelRare").slice(0,10))]),realPool=new Set([...direct,...direct.flatMap(i=>rank(i,query,"novelRare").slice(0,10))]);
 stats.top5AndOracleBridgeAll+=+gold.every(i=>oraclePool.has(i));stats.top5AndRemoteAll+=+gold.every(i=>realPool.has(i));
 for(const i of gold){const targets=gold.filter(j=>docs[j].s!==docs[i].s);if(!targets.length)continue;const ranks=Object.fromEntries(methods.map(m=>[m,rank(i,query,m)]));
 for(const j of targets){stats.pairs++;p.pairs++;const shared=[...docs[i].tf.keys()].filter(t=>docs[j].tf.has(t)&&rare(t));stats.withSharedRare+=+!!shared.length;p.shared+=+!!shared.length;const novel=shared.some(t=>!query.has(t));stats.withNovelRare+=+novel;p.novel+=+novel;
 for(const m of methods){const r=ranks[m].indexOf(j)+1;for(const k of ks){const z=out[m][k];z.pairs++;z.hits+=+(r>0&&r<=k);z.rr+=r>0&&r<=k?1/r:0;}}
 }}}
 per.push(p);
 }
 if(stats.questions!==326||methods.some(m=>ks.some(k=>out[m][k].pairs!==stats.pairs)))throw Error("stratum mismatch");
 return {stats,out,per};
}
const b=readFileSync(process.argv[2]);if(createHash('sha1').update('blob '+b.length+'\0').update(b).digest('hex')!=='d95b872480b413d935821fdc3c84f8a8f5f29e73')throw Error('dataset mismatch');
console.log(JSON.stringify(run(b.toString('utf8')),null,2));
