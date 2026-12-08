// LoCoMo CC BY-NC 4.0 noncommercial research; no corpus redistributed.
// Context windows are indexing features, never extra returned evidence.
import {readFileSync} from 'node:fs';
import {createHash} from 'node:crypto';
function run(raw){
 const corpus=JSON.parse(raw),modes=["raw","context1","context2","past2","random2"],policies=["bm25","adj8","context1","context2","past2","random2","context2_adj8"],out={},pairs={},stats={eligible:0,cross:0,pairs:0},per=[];
 const tok=s=>String(s??"").normalize("NFKC").toLowerCase().match(/[\p{L}\p{N}]+/gu)??[];
 const blank=()=>({n:0,all:0,crossAll:0,crossRecall:0,any:0,recall:0,words:0});
 for(const k of [10,260])out[k]=Object.fromEntries(policies.map(m=>[m,blank()]));
 for(const m of modes)pairs[m]={n:0,h1:0,h3:0,h10:0};
 for(let ci=0;ci<corpus.length;ci++){
 const item=corpus[ci],c=item.conversation,docs=[],groups=[];
 for(const key of Object.keys(c).filter(k=>/^session_\d+$/.test(k)).sort((a,b)=>+a.slice(8)-+b.slice(8))){
 const s=groups.length,g=[];for(const r of c[key]){if(!r.dia_id)continue;const words=tok((r.speaker??"")+" "+(r.text??"")),tf=new Map();for(const t of words)tf.set(t,(tf.get(t)||0)+1);g.push(docs.length);docs.push({id:r.dia_id,s,tf,len:words.length});}groups.push(g);}
 const N=docs.length,ids=new Map(docs.map((d,i)=>[d.id,i])),df=new Map();for(const d of docs)for(const t of d.tf.keys())df.set(t,(df.get(t)||0)+1);
 const idf=t=>Math.log(1+(N-(df.get(t)||0)+.5)/((df.get(t)||0)+.5)),avg=docs.reduce((s,d)=>s+d.len,0)/N;
 let seed=20261208+ci;const rng=()=>{seed=(Math.imul(seed,1664525)+1013904223)>>>0;return seed/4294967296;};
 const neighbors={};for(const m of modes)neighbors[m]=Array.from({length:N},()=>[]);
 for(const g of groups)for(let j=0;j<g.length;j++){
 const i=g[j];for(const delta of [-2,-1,1,2]){if(g[j+delta]===undefined)continue;const t=g[j+delta];neighbors.context2[i].push(t);if(Math.abs(delta)===1)neighbors.context1[i].push(t);if(delta<0)neighbors.past2[i].push(t);}
 const pool=g.filter(x=>x!==i);for(let k=0;k<neighbors.context2[i].length;k++){const u=Math.floor(rng()*pool.length);neighbors.random2[i].push(pool.splice(u,1)[0]);}
 }
 // Raw weights 1, each neighbor .5; use raw archive DF for all representations.
 const representations={};
 for(const m of modes)representations[m]=docs.map((d,i)=>{
 const tf=new Map(d.tf);for(const j of neighbors[m][i])for(const [t,f] of docs[j].tf)tf.set(t,(tf.get(t)||0)+.5*f);
 const v=new Map();let norm=0;for(const [t,f] of tf){const w=f*idf(t);v.set(t,w);norm+=w*w;}norm=Math.sqrt(norm)||1;for(const [t,w] of v)v.set(t,w/norm);return v;});
 const links={};
 for(const m of modes){
 const v=representations[m],post=new Map();for(let i=0;i<N;i++)for(const [t,w] of v[i]){if(!post.has(t))post.set(t,[]);post.get(t).push([i,w]);}
 links[m]=v.map((a,i)=>{const z=new Map();for(const [t,w] of a)for(const [j,u] of post.get(t)){if(docs[j].s===docs[i].s)continue;z.set(j,(z.get(j)||0)+w*u);}return [...z].sort((a,b)=>b[1]-a[1]||a[0]-b[0]).slice(0,10).map(x=>x[0]);});
 }
 const p={id:item.sample_id,n:0,cross:0,metrics:Object.fromEntries([10,260].map(k=>[k,Object.fromEntries(policies.map(m=>[m,blank()]))]))};
 function record(o,r,gold,cross){const h=r.filter(i=>gold.has(i)).length;o.n++;o.all+=+(h===gold.size);o.any+=+(h>0);o.recall+=h/gold.size;o.words+=r.reduce((s,i)=>s+docs[i].len,0);if(cross){o.crossAll+=+(h===gold.size);o.crossRecall+=h/gold.size;}}
 for(const q of item.qa){
 if(q.category===5||!q.evidence?.length)continue;const gold=new Set(q.evidence.map(x=>ids.get(x)));if(gold.has(undefined))continue;
 const cross=new Set([...gold].map(i=>docs[i].s)).size>1;stats.eligible++;stats.cross+=+cross;p.n++;p.cross+=+cross;
 if(cross)for(const i of gold)for(const j of gold){if(docs[i].s===docs[j].s)continue;stats.pairs++;for(const m of modes){const r=links[m][i].indexOf(j)+1,z=pairs[m];z.n++;z.h1+=+(r===1);z.h3+=+(r>0&&r<=3);z.h10+=+(r>0&&r<=10);}}
 const query=[...new Set(tok(q.question))],scores=docs.map(d=>query.reduce((s,t)=>{const f=d.tf.get(t)||0;return s+idf(t)*2.2*f/(f+1.2*(.25+.75*d.len/avg));},0)),rank=Array.from(scores,(_,i)=>i).sort((a,b)=>scores[b]-scores[a]||a-b);
 function select(mode,budget){
 const a=[],seen=new Set();let used=0;const cost=i=>budget===10?1:docs[i].len;
 function add(i,cap=budget){if(seen.has(i)||used+cost(i)>cap)return false;a.push(i);seen.add(i);used+=cost(i);return true;}
 if(mode==="bm25"){for(const i of rank)add(i);return a;}
 const cap=budget*.8;for(const i of rank){if(used>=cap)break;add(i,cap);}
 const seeds=a.slice();const pool=[];
 for(const i of seeds){
 const local=neighbors.context1[i].slice().sort((a,b)=>a-b);
 if(mode==="adj8")pool.push(...local);
 else if(mode==="context2_adj8"){const remote=links.context2[i];for(let j=0;j<Math.max(local.length,remote.length);j++){if(local[j]!==undefined)pool.push(local[j]);if(remote[j]!==undefined)pool.push(remote[j]);}}
 else pool.push(...links[mode][i]);
 }
 for(const i of pool)add(i);for(const i of rank)add(i);return a;
 }
 for(const k of [10,260])for(const m of policies){const r=select(m,k);if(new Set(r).size!==r.length||(k===10?r.length!==10:r.reduce((s,i)=>s+docs[i].len,0)>k))throw Error("budget");record(out[k][m],r,gold,cross);record(p.metrics[k][m],r,gold,cross);}
 }
 per.push(p);
 }
 if(stats.eligible!==1527||stats.cross!==326||stats.pairs!==3116||out[10].bm25.all!==732||out[10].adj8.all!==829||out[260].adj8.all!==799)throw Error("anchors");
 return {stats,pairs,out,per};
}
const b=readFileSync(process.argv[2]);if(createHash('sha1').update('blob '+b.length+'\0').update(b).digest('hex')!=='d95b872480b413d935821fdc3c84f8a8f5f29e73')throw Error('dataset mismatch');
console.log(JSON.stringify(run(b.toString('utf8')),null,2));
