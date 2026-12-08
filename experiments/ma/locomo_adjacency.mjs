// LoCoMo noncommercial research only. Source: snap-research/locomo, CC BY-NC 4.0.
// No dataset or derived weights distributed. Run: node locomo_adjacency.mjs /path/to/locomo10.json
import {readFileSync} from 'node:fs';
import {createHash} from 'node:crypto';
function run(raw){
 const conversations=JSON.parse(raw),ks=[5,10,20],methods=["bm25","adjacent","shuffled"],counts={total:0,adversarial:0,noEvidence:0,missingEvidence:0,eligible:0,multi:0};
 const aggregate={};const perConversation=[];
 const tokens=s=>String(s??"").normalize("NFKC").toLowerCase().match(/[\p{L}\p{N}]+/gu)??[];
 const seeded=(s)=>{let x=s>>>0;return()=>{x=(Math.imul(x,1664525)+1013904223)>>>0;return x/4294967296;}};
 function blank(){return {n:0,any:0,all:0,recallSum:0,multiN:0,multiAll:0,multiRecallSum:0,returned:0};}
 function record(o,gold,rank){const n=rank.filter(i=>gold.has(i)).length;o.n++;o.any+=+(n>0);o.all+=+(n===gold.size);o.recallSum+=n/gold.size;o.returned+=rank.length;if(gold.size>1){o.multiN++;o.multiAll+=+(n===gold.size);o.multiRecallSum+=n/gold.size;}}
 for(const k of ks){aggregate[k]={};for(const m of methods)aggregate[k][m]=blank();}
 for(let ci=0;ci<conversations.length;ci++){
  const item=conversations[ci],c=item.conversation,sessions=Object.keys(c).filter(x=>/^session_\d+$/.test(x)).sort((a,b)=>+a.slice(8)-+b.slice(8));
  const docs=[],groups=[];
  for(const s of sessions){const group=[];for(const t of c[s]){if(!t.dia_id)continue;const g=tokens((t.speaker??"")+" "+(t.text??""));const tf=new Map();for(const x of g)tf.set(x,(tf.get(x)||0)+1);group.push(docs.length);docs.push({id:t.dia_id,tf,len:g.length});}groups.push(group);}
  const ids=new Map(docs.map((d,i)=>[d.id,i]));if(ids.size!==docs.length)throw Error("duplicate dialogue ID");
  const inv=new Map();for(let i=0;i<docs.length;i++)for(const [x,f] of docs[i].tf){if(!inv.has(x))inv.set(x,[]);inv.get(x).push([i,f]);}
  const avg=docs.reduce((s,d)=>s+d.len,0)/docs.length;
  function edges(groups){const e=Array.from({length:docs.length},()=>[]);for(const g of groups)for(let j=0;j<g.length;j++){for(const delta of [-1,1])if(g[j+delta]!==undefined)e[g[j]].push(g[j+delta]);}return e;}
  const real=edges(groups),rand=seeded(7103+ci),scrambled=edges(groups.map(g=>{g=g.slice();for(let j=g.length-1;j>0;j--){const k=Math.floor(rand()*(j+1));[g[j],g[k]]=[g[k],g[j]];}return g;}));
  const per={sample:item.sample_id,turns:docs.length,questions:0,metrics:{}};for(const k of ks){per.metrics[k]={};for(const m of methods)per.metrics[k][m]=blank();}
  function retrieve(q){const scores=new Float64Array(docs.length);for(const x of new Set(tokens(q))){const post=inv.get(x);if(!post)continue;const idf=Math.log(1+(docs.length-post.length+.5)/(post.length+.5));for(const [i,f] of post)scores[i]+=idf*f*2.2/(f+1.2*(.25+.75*docs[i].len/avg));}const rank=Array.from(scores,(_,i)=>i).sort((a,b)=>scores[b]-scores[a]||a-b);return rank;}
  // Retain ceil(k/2) lexical seeds; reserve at most floor(k/2) slots for one-hop
  // neighboring turns, in seed-rank order. Fill from lexical rank if neighbors exhausted.
  // Equal budget and identical procedure for true vs within-session shuffled graph.
  function expand(rank,graph,k){const selected=rank.slice(0,Math.ceil(k/2)),seen=new Set(selected);for(const i of selected.slice()){for(const j of graph[i]){if(selected.length>=k)break;if(!seen.has(j)){selected.push(j);seen.add(j);}}if(selected.length>=k)break;}for(const i of rank){if(selected.length>=k)break;if(!seen.has(i)){selected.push(i);seen.add(i);}}return selected;}
  for(const q of item.qa){counts.total++;if(q.category===5){counts.adversarial++;continue;}if(!Array.isArray(q.evidence)||!q.evidence.length){counts.noEvidence++;continue;}
   const gold=new Set(q.evidence.map(x=>ids.get(x)));if(gold.has(undefined)){counts.missingEvidence++;continue;}counts.eligible++;counts.multi+=+(gold.size>1);per.questions++;
   const rank=retrieve(q.question);
   for(const k of ks){const result={bm25:rank.slice(0,k),adjacent:expand(rank,real,k),shuffled:expand(rank,scrambled,k)};for(const m of methods){const r=result[m];if(r.length!==k||new Set(r).size!==k)throw Error("budget");record(aggregate[k][m],gold,r);record(per.metrics[k][m],gold,r);}}
  }
  perConversation.push(per);
 }
 if(counts.total!==counts.adversarial+counts.noEvidence+counts.missingEvidence+counts.eligible)throw Error("count");
 return {counts,turns:perConversation.reduce((a,b)=>a+b.turns,0),aggregate,perConversation};
}
const b=readFileSync(process.argv[2]);if(createHash('sha1').update('blob '+b.length+'\0').update(b).digest('hex')!=='d95b872480b413d935821fdc3c84f8a8f5f29e73')throw Error('dataset mismatch');
console.log(JSON.stringify(run(b.toString('utf8')),null,2));
