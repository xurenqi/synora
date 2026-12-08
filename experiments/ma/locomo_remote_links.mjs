// LoCoMo noncommercial research only (CC BY-NC 4.0), no data or weights redistributed.
import {readFileSync} from 'node:fs';
import {createHash} from 'node:crypto';
function run(raw){
 const corpus=JSON.parse(raw),methods=["bm25","adjacent","remote","reciprocal","hybrid","remote_shuffled"],ks=[10,20],out={},per=[],counts={eligible:0,multi:0,cross:0},graphs=[];
 const tok=s=>String(s??"").normalize("NFKC").toLowerCase().match(/[\p{L}\p{N}]+/gu)??[];
 function blank(){return {n:0,all:0,any:0,recall:0,multiAll:0,crossAll:0,crossRecall:0,words:0};}
 for(const k of ks)out[k]=Object.fromEntries(methods.map(m=>[m,blank()]));
 for(let ci=0;ci<corpus.length;ci++){
 const c=corpus[ci].conversation,docs=[],sessions=[];
 for(const key of Object.keys(c).filter(x=>/^session_\d+$/.test(x)).sort((a,b)=>+a.slice(8)-+b.slice(8))){
 const s=sessions.length,g=[];for(const r of c[key]){if(!r.dia_id)continue;const a=tok((r.speaker??"")+" "+(r.text??"")),tf=new Map();for(const t of a)tf.set(t,(tf.get(t)||0)+1);g.push(docs.length);docs.push({id:r.dia_id,s,tf,len:a.length});}sessions.push(g);}
 const N=docs.length,ids=new Map(docs.map((d,i)=>[d.id,i])),inv=new Map();for(let i=0;i<N;i++)for(const [t,f] of docs[i].tf){if(!inv.has(t))inv.set(t,[]);inv.get(t).push([i,f]);}
 const avg=docs.reduce((s,d)=>s+d.len,0)/N,idf=t=>Math.log(1+(N-inv.get(t).length+.5)/(inv.get(t).length+.5));
 // Generic fixed TF-IDF cosine; no gold, no question-specific graph construction.
 const v=docs.map(d=>{const a=new Map();let norm=0;for(const [t,f] of d.tf){const w=(1+Math.log(f))*idf(t);a.set(t,w);norm+=w*w;}norm=Math.sqrt(norm)||1;for(const [t,w] of a)a.set(t,w/norm);return a;});
 const post=new Map();for(let i=0;i<N;i++)for(const [t,w] of v[i]){if(!post.has(t))post.set(t,[]);post.get(t).push([i,w]);}
 const adj=Array.from({length:N},()=>[]);for(const g of sessions)for(let j=0;j<g.length;j++)for(const delta of [-1,1])if(g[j+delta]!==undefined)adj[g[j]].push(g[j+delta]);
 const remote=v.map((x,i)=>{const a=new Map();for(const [t,w] of x)for(const [j,u] of post.get(t)){if(docs[j].s===docs[i].s)continue;a.set(j,(a.get(j)||0)+w*u);}return [...a].sort((a,b)=>b[1]-a[1]||a[0]-b[0]).slice(0,3).map(x=>x[0]);});
 const reciprocal=remote.map((a,i)=>a.filter(j=>remote[j].includes(i)));
 let seed=719+ci;const rand=()=>{seed=(Math.imul(seed,1664525)+1013904223)>>>0;return seed/4294967296;};
 // Preserve edge counts and target session for each edge, but randomly select turns in that session.
 const shuffled=remote.map((a,i)=>{const seen=new Set();return a.map(j=>{const pool=sessions[docs[j].s].filter(x=>!seen.has(x));if(!pool.length)throw Error("empty pool");const x=pool[Math.floor(rand()*pool.length)];seen.add(x);return x;});});
 const hybrid=adj.map((a,i)=>{const r=reciprocal[i];const z=[];for(let j=0;j<Math.max(a.length,r.length);j++){if(a[j]!==undefined)z.push(a[j]);if(r[j]!==undefined)z.push(r[j]);}return z;});
 graphs.push({n:N,remote:remote.reduce((s,a)=>s+a.length,0),reciprocal:reciprocal.reduce((s,a)=>s+a.length,0)});
 function rank(q){const s=new Float64Array(N);for(const t of new Set(tok(q))){if(!inv.has(t))continue;for(const [i,f] of inv.get(t))s[i]+=idf(t)*f*2.2/(f+1.2*(.25+.75*docs[i].len/avg));}return Array.from(s,(_,i)=>i).sort((a,b)=>s[b]-s[a]||a-b);}
 function expand(r,g,k){const a=r.slice(0,Math.ceil(k/2)),seen=new Set(a);for(const i of a.slice()){for(const j of g[i]){if(a.length>=k)break;if(!seen.has(j)){a.push(j);seen.add(j);}}if(a.length>=k)break;}for(const i of r){if(a.length>=k)break;if(!seen.has(i)){a.push(i);seen.add(i);}}return a;}
 const p={id:corpus[ci].sample_id,n:0,cross:0,at10:Object.fromEntries(methods.map(m=>[m,blank()]))};
 function record(o,r,gold,cross){const n=r.filter(i=>gold.has(i)).length;o.n++;o.all+=+(n===gold.size);o.any+=+(n>0);o.recall+=n/gold.size;o.multiAll+=+(gold.size>1&&n===gold.size);if(cross){o.crossAll+=+(n===gold.size);o.crossRecall+=n/gold.size;}o.words+=r.reduce((s,i)=>s+docs[i].len,0);}
 for(const q of corpus[ci].qa){if(q.category===5||!q.evidence?.length)continue;const gold=new Set(q.evidence.map(x=>ids.get(x)));if(gold.has(undefined))continue;const cross=new Set([...gold].map(i=>docs[i].s)).size>1;counts.eligible++;counts.multi+=+(gold.size>1);counts.cross+=+cross;p.n++;p.cross+=+cross;
 const r=rank(q.question);
 for(const k of ks){const a={bm25:r.slice(0,k),adjacent:expand(r,adj,k),remote:expand(r,remote,k),reciprocal:expand(r,reciprocal,k),hybrid:expand(r,hybrid,k),remote_shuffled:expand(r,shuffled,k)};for(const m of methods){if(a[m].length!==k||new Set(a[m]).size!==k)throw Error("budget");record(out[k][m],a[m],gold,cross);if(k===10)record(p.at10[m],a[m],gold,cross);}}
 }per.push(p);
 }
 if(counts.eligible!==1527||counts.multi!==405||out[10].bm25.all!==732||out[10].adjacent.all!==828||out[20].adjacent.all!==929)throw Error("baseline anchor");
 return {counts,graphs,out,per};
}
const b=readFileSync(process.argv[2]);if(createHash('sha1').update('blob '+b.length+'\0').update(b).digest('hex')!=='d95b872480b413d935821fdc3c84f8a8f5f29e73')throw Error('dataset mismatch');
console.log(JSON.stringify(run(b.toString('utf8')),null,2));
