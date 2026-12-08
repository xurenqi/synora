// LoCoMo noncommercial research only (CC BY-NC 4.0); no dataset distributed.
import {readFileSync} from 'node:fs';
import {createHash} from 'node:crypto';
function run(raw){
 const corpus=JSON.parse(raw),policies=["bm25","adj5","adj8","remote5","remote8","bridge5","bridge8","residual5","residual8","globalResidual5","globalResidual8"],budgets=[10,260],results={},diagnostics={n:0,baseComplete:0,seedPoolComplete:0,adjPoolComplete:0,remotePoolComplete:0,bothPoolComplete:0,baseLossAdj5:0,baseGainAdj5:0,baseLossBridge8:0,baseGainBridge8:0},per=[];
 const tok=s=>String(s??"").normalize("NFKC").toLowerCase().match(/[\p{L}\p{N}]+/gu)??[];
 function blank(){return {n:0,all:0,crossN:0,crossAll:0,recall:0,words:0,records:0};}
 for(const b of budgets)results[b]=Object.fromEntries(policies.map(m=>[m,blank()]));
 for(let ci=0;ci<corpus.length;ci++){
 const c=corpus[ci].conversation,docs=[],sessions=[];
 for(const key of Object.keys(c).filter(x=>/^session_\d+$/.test(x)).sort((a,b)=>+a.slice(8)-+b.slice(8))){
 const s=sessions.length,g=[];for(const r of c[key]){if(!r.dia_id)continue;const a=tok((r.speaker??"")+" "+(r.text??"")),tf=new Map();for(const t of a)tf.set(t,(tf.get(t)||0)+1);g.push(docs.length);docs.push({id:r.dia_id,s,tf,len:a.length});}sessions.push(g);}
 const N=docs.length,ids=new Map(docs.map((d,i)=>[d.id,i])),inv=new Map();for(let i=0;i<N;i++)for(const [t,f] of docs[i].tf){if(!inv.has(t))inv.set(t,[]);inv.get(t).push([i,f]);}
 const avg=docs.reduce((s,d)=>s+d.len,0)/N,idf=t=>Math.log(1+(N-inv.get(t).length+.5)/(inv.get(t).length+.5));
 const v=docs.map(d=>{const a=new Map();let norm=0;for(const [t,f] of d.tf){const w=(1+Math.log(f))*idf(t);a.set(t,w);norm+=w*w;}norm=Math.sqrt(norm)||1;for(const [t,w] of a)a.set(t,w/norm);return a;});
 const post=new Map();for(let i=0;i<N;i++)for(const [t,w] of v[i]){if(!post.has(t))post.set(t,[]);post.get(t).push([i,w]);}
 const adj=Array.from({length:N},()=>[]);for(const g of sessions)for(let j=0;j<g.length;j++)for(const delta of [-1,1])if(g[j+delta]!==undefined)adj[g[j]].push(g[j+delta]);
 const remote=v.map((x,i)=>{const a=new Map();for(const [t,w] of x)for(const [j,u] of post.get(t)){if(docs[j].s===docs[i].s)continue;a.set(j,(a.get(j)||0)+w*u);}return [...a].sort((a,b)=>b[1]-a[1]||a[0]-b[0]).slice(0,3).map(x=>x[0]);});
 const p={id:corpus[ci].sample_id,metrics:Object.fromEntries(budgets.map(b=>[b,Object.fromEntries(policies.map(m=>[m,blank()]))]))};
 function record(o,r,gold,cross){const h=r.filter(i=>gold.has(i)).length;o.n++;o.all+=+(h===gold.size);o.recall+=h/gold.size;o.crossN+=+cross;o.crossAll+=+(cross&&h===gold.size);o.words+=r.reduce((s,i)=>s+docs[i].len,0);o.records+=r.length;}
 for(const q of corpus[ci].qa){if(q.category===5||!q.evidence?.length)continue;const gold=new Set(q.evidence.map(x=>ids.get(x)));if(gold.has(undefined))continue;
 const cross=new Set([...gold].map(i=>docs[i].s)).size>1,terms=[...new Set(tok(q.question))].filter(t=>inv.has(t)),score=new Float64Array(N);
 for(const t of terms)for(const [i,f] of inv.get(t))score[i]+=idf(t)*f*2.2/(f+1.2*(.25+.75*docs[i].len/avg));
 const rank=Array.from(score,(_,i)=>i).sort((a,b)=>score[b]-score[a]||a-b);
 function select(mode,budget){
 const word=budget===260,max=word?260:10;
 const a=[],seen=new Set();let used=0;
 const add=i=>{const cost=word?docs[i].len:1;if(seen.has(i)||used+cost>max)return false;a.push(i);seen.add(i);used+=cost;return true;};
 if(mode==="bm25"){for(const i of rank)add(i);return a;}
 const n=Number(mode.slice(-1)),seedCap=word?max*n/10:n;
 for(const i of rank){if(used>=seedCap)break;const cost=word?docs[i].len:1;if(used+cost<=seedCap)add(i);}
 const seeds=a.slice(),pool=[...new Set(seeds.flatMap(i=>mode.startsWith("adj")?adj[i]:mode.startsWith("remote")?remote[i]:[...adj[i],...remote[i]]))];
 if(mode.startsWith("globalResidual"))pool.splice(0,pool.length,...rank);
 const order=mode.startsWith("bridge")||mode.toLowerCase().includes("residual");
 if(order){
 const covered=new Set(terms.filter(t=>seeds.some(i=>docs[i].tf.has(t))));
 const missing=terms.filter(t=>!covered.has(t)),den=missing.reduce((s,t)=>s+idf(t),0)||1,top=score[rank[0]]||1;
 const val=i=>score[i]/top+(mode.toLowerCase().includes("residual")?missing.reduce((s,t)=>s+(docs[i].tf.has(t)?idf(t):0),0)/den:0);
 pool.sort((a,b)=>val(b)-val(a)||score[b]-score[a]||a-b);
 }
 for(const i of pool)add(i);for(const i of rank)add(i);return a;
 }
 const complete=r=>[...gold].every(i=>r.includes(i));
 const seed=rank.slice(0,5),ap=[...new Set([...seed,...seed.flatMap(i=>adj[i])])],rp=[...new Set([...seed,...seed.flatMap(i=>remote[i])])],bp=[...new Set([...ap,...rp])];
 if(cross){diagnostics.n++;diagnostics.baseComplete+=+complete(rank.slice(0,10));diagnostics.seedPoolComplete+=+complete(seed);diagnostics.adjPoolComplete+=+complete(ap);diagnostics.remotePoolComplete+=+complete(rp);diagnostics.bothPoolComplete+=+complete(bp);}
 for(const budget of budgets){const ranked={};for(const mode of policies){const a=select(mode,budget);ranked[mode]=a;const w=a.reduce((s,i)=>s+docs[i].len,0);if(new Set(a).size!==a.length||(budget===10?a.length!==10:w>260))throw Error("budget");record(results[budget][mode],a,gold,cross);record(p.metrics[budget][mode],a,gold,cross);}
 if(budget===10){const base=complete(ranked.bm25),adj=complete(ranked.adj5),bridge=complete(ranked.bridge8);diagnostics.baseLossAdj5+=+(base&&!adj);diagnostics.baseGainAdj5+=+(!base&&adj);diagnostics.baseLossBridge8+=+(base&&!bridge);diagnostics.baseGainBridge8+=+(!base&&bridge);}
 }
 }per.push(p);
 }
 if(results[10].bm25.all!==732||results[10].adj5.all!==828||results[10].remote5.all!==661||diagnostics.n!==326)throw Error("anchor");
 const calibration=per.slice(0,5),heldout=per.slice(5);
 function sum(group,b,m){const z=blank();for(const p of group)for(const k of Object.keys(z))z[k]+=p.metrics[b][m][k];return z;}
 const split={};for(const b of budgets){const cal=Object.fromEntries(policies.map(m=>[m,sum(calibration,b,m)]));const best=policies.slice().sort((a,c)=>cal[c].all-cal[a].all||cal[c].crossAll-cal[a].crossAll)[0];split[b]={best,cal:cal[best],test:sum(heldout,b,best),testBm:sum(heldout,b,"bm25"),testAdj:sum(heldout,b,"adj5")};}
 return {results,diagnostics,split,per};
}
const b=readFileSync(process.argv[2]);if(createHash('sha1').update('blob '+b.length+'\0').update(b).digest('hex')!=='d95b872480b413d935821fdc3c84f8a8f5f29e73')throw Error('dataset mismatch');
console.log(JSON.stringify(run(b.toString('utf8')),null,2));
